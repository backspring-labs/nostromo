"""The crew's budget ledger (plan §2.10): what is reserved, for which work, and whether there is room for more.

It runs inside the work record's service, the one process that writes the journal, so two requests can't take the
same money. It keeps only what nobody else knows: the reservations, and the owner's monthly reconciliation. What
was spent it reads from the spend record, and which item a turn was for from the work record's journal.

A turn counts against an item when it falls in a time in which the item's next step was that role's
(crew/lifecycle.yaml). If two items waited for the same role, it counts in full against both, so each stops
early rather than late. The month's total counts every call once.

What there is for a new reservation, for each role:
    the month's budget - what is spent - what is protected - what open reservations still hold - one whole turn
The last, because nothing stops a turn when its item's reservation is used up. Only the next step is refused.

The roles that are paid from the Claude credits share one amount, and their own budgets can add up to more than it
(plan §9.6). So what is reserved for them has to fit into what is left of the credits as well. Each call counts at the
company whose model it was, whichever company its role is with now.

It is an estimate from the roles' own logs. The limits in the providers' consoles stay the boundary on money.
"""
import bisect
import datetime
import functools
import itertools
import json
import math
import re
import sqlite3
import time
from pathlib import Path

import yaml

from ..campaigns.core import Refused, canonical, digest, exact, identifier
from .spent import STATE, dollars, metered, month_start, spent, told

CREW = Path(__file__).resolve().parents[2] / "crew"
MOST = 100_000  # cents, in one line of a reservation
# What pays each company (plan §9.5). A role's checks of Campaigns can be at another one than its turns (review_provider in
# crew/manifest.yaml), and a role can change company within a month.
PAID_FROM = {"openai": "cash", "anthropic": "claude_credits"}


def cents(usd):
    """Up to the next cent, but not for the dust of adding floats."""
    return math.ceil(round(usd * 100, 4))


def name(role):
    return "the owner" if role == "owner" else role.capitalize()


def amount(value):
    if type(value) not in (int, float) or not 0 < value <= MOST / 100:
        raise Refused(f"an amount is in dollars, above 0 and up to {MOST // 100}")
    return cents(value)


def words(field, value, most):
    if not isinstance(value, str) or not value.strip() or len(value) > most or not value.isprintable():
        raise Refused(f"{field} is one line of 1 to {most} characters")
    return value


class Ledger:
    commands = ("budget", "reserve", "add", "release", "reconcile")

    def __init__(self, path, state=None, now=time.time, crew=CREW):
        self.state, self.now = Path(state or STATE), now
        read = {f: yaml.safe_load((crew / f"{f}.yaml").read_text()) for f in ("manifest", "budgets", "work", "lifecycle", "prices")}
        self.rules, self.lanes = read["work"], read["lifecycle"]["lanes"]
        self.credits_usd = read["budgets"]["monthly_claude_credits_usd"]
        self.paid_from = {model: PAID_FROM[price["provider"]] for model, price in read["prices"]["models"].items()}
        self.roles = {role: {**read["budgets"]["profiles"][agent["budget_profile"]], "turn_usd": agent.get("max_turn_usd"),
                             "reviews_paid_from": PAID_FROM.get(agent.get("review_provider"))}
                      for role, agent in metered(read["manifest"]).items()}
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS reservations(id TEXT PRIMARY KEY, what TEXT NOT NULL, class TEXT NOT NULL, lines TEXT NOT NULL, released REAL);
            CREATE TABLE IF NOT EXISTS reconciled(role TEXT, month TEXT, billed INTEGER NOT NULL, measured INTEGER NOT NULL, at REAL NOT NULL, PRIMARY KEY(role, month));
            CREATE TABLE IF NOT EXISTS ledger_log(seq INTEGER PRIMARY KEY, request TEXT NOT NULL UNIQUE, caller TEXT NOT NULL, hash TEXT NOT NULL,
                command TEXT NOT NULL, args TEXT NOT NULL, answer TEXT NOT NULL, at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS ledger_began(one INTEGER PRIMARY KEY CHECK(one=1), at REAL NOT NULL);
        """)
        self.db.execute("INSERT OR IGNORE INTO ledger_began VALUES(1,?)", (now(),))

    def close(self):
        self.db.close()

    # ---- requests --------------------------------------------------------------------------------
    def handle(self, caller, request):
        exact(request, {"command", "args"}, {"request_id"})
        command, args = request["command"], request["args"]
        if command == "budget":
            exact(args, set())
            return self.budget()
        rid, fingerprint = identifier(request.get("request_id")), digest([caller, command, args])
        old = self.db.execute("SELECT * FROM ledger_log WHERE request=?", (rid,)).fetchone()
        if old:
            if old["hash"] != fingerprint:
                raise Refused("this request id belongs to another request")
            return {**json.loads(old["answer"]), "replayed": True}
        self.db.execute("BEGIN IMMEDIATE")
        try:
            answer = getattr(self, command)(caller, args)
            self.db.execute("INSERT INTO ledger_log(request,caller,hash,command,args,answer,at) VALUES(?,?,?,?,?,?,?)",
                            (rid, caller, fingerprint, command, canonical(args), canonical(answer), self.now()))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        return {**answer, "replayed": False}

    def planned_by(self, caller):
        if caller not in {self.rules["planner"], "owner"}:
            raise Refused(f"only {name(self.rules['planner'])} or the owner reserves money")

    def discretionary(self, caller, work_class):
        """Money for discretionary work is the owner's to reserve, and waits for the bills of every month before."""
        if work_class in self.rules["discretionary"]:
            if caller != "owner":
                raise Refused("discretionary work isn't admitted yet; only the owner reserves for it")
            self.compared()

    def compared(self):
        if late := self.unreconciled():
            raise Refused("nothing discretionary is admitted before the owner has reconciled " + ", ".join(late))

    def reserve(self, caller, args):
        exact(args, {"what", "class", "lines"})
        self.planned_by(caller)
        words("what it is for", args["what"], 120)
        if args["class"] not in self.rules["classes"] + self.rules["discretionary"]:
            raise Refused("the work class is one of " + ", ".join(self.rules["classes"] + self.rules["discretionary"]))
        self.discretionary(caller, args["class"])
        lines = self.lines(args["lines"])
        for role in self.rules["reviewers"]:
            if role in self.roles and role not in lines:
                raise Refused(f"every item is reviewed by {name(role)}, so the review needs an amount as well")
        self.fits(lines)
        rid = f"NB-{1 + self.db.execute('SELECT count(*) FROM reservations').fetchone()[0]}"
        self.db.execute("INSERT INTO reservations VALUES(?,?,?,?,NULL)", (rid, args["what"], args["class"], canonical(lines)))
        return {"reservation": rid, "lines": lines}

    def add(self, caller, args):
        exact(args, {"reservation", "lines", "reason"})
        self.planned_by(caller)
        words("the reason", args["reason"], 300)
        row, more = self.standing(args["reservation"]), self.lines(args["lines"])
        self.discretionary(caller, row["class"])
        self.fits(more)
        lines = json.loads(row["lines"])
        lines = {role: lines.get(role, 0) + more.get(role, 0) for role in sorted({*lines, *more})}
        self.db.execute("UPDATE reservations SET lines=? WHERE id=?", (canonical(lines), row["id"]))
        return {"reservation": row["id"], "lines": lines}

    def release(self, caller, args):
        exact(args, {"reservation", "reason"})
        self.planned_by(caller)
        words("the reason", args["reason"], 300)
        row = self.standing(args["reservation"])
        if item := self.items().get(row["id"]):
            raise Refused(f"{item['id']} works on it. It is released when the item is closed")
        self.db.execute("UPDATE reservations SET released=? WHERE id=?", (self.now(), row["id"]))
        return {"reservation": row["id"], "lines": json.loads(row["lines"])}

    def reconcile(self, caller, args):
        """The provider's own figure for a month that is over, beside ours."""
        exact(args, {"role", "month", "billed_usd"})
        if caller != "owner":
            raise Refused("only the owner reads the providers' bills")
        role, month, billed = args["role"], args["month"], args["billed_usd"]
        if role not in self.roles:
            raise Refused("the roles that are paid by use are " + ", ".join(self.roles))
        if not isinstance(month, str) or not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
            raise Refused("a month is written as 2026-12")
        if type(billed) not in (int, float) or not 0 <= billed <= MOST / 100:
            raise Refused("the bill is an amount in dollars")
        start = datetime.datetime.fromisoformat(month + "-01T00:00:00+00:00").timestamp()
        end = month_start(start + 32 * 86400)
        if end > self.now():
            raise Refused(f"{month} isn't over yet (the providers' months are in UTC)")
        measured = cents(self.calls(role)(start, end))
        self.db.execute("INSERT OR REPLACE INTO reconciled VALUES(?,?,?,?,?)", (role, month, cents(billed), measured, self.now()))
        return {"role": role, "month": month, "billed": cents(billed), "measured": measured}

    # ---- what the work record asks at every step that spends ------------------------------------
    def refusal(self, reservation, item):
        """Why this item's next step may not be taken, or None."""
        try:
            self.check(reservation, item)
        except Refused as error:
            return str(error)
        return None

    def check(self, reservation, item):
        row = self.standing(reservation)
        lines = json.loads(row["lines"])
        other = self.items().get(row["id"])
        if other and other["id"] != item["id"]:
            raise Refused(f"{row['id']} is the reservation of {other['id']}; each item has its own")
        if row["class"] != item["class"]:
            raise Refused(f"{row['id']} was reserved for the class {row['class']}, and the item is {item['class']}")
        if other is None and row["class"] in self.rules["discretionary"]:
            self.compared()  # an item that has its reservation already was admitted before, and goes on
        # Everybody who works on it, and whose step it is now: the planner's, while an escalation waits for a ruling.
        for role in dict.fromkeys([item["holder"], *item["reviewers"], *self.at_work(item)]):
            if role in self.roles and role not in lines:
                raise Refused(f"{row['id']} holds nothing for {name(role)}, who works on the item. Add an amount first (`crewctl budget add`)")
        used = self.used()
        for role, line in lines.items():
            if role not in self.roles:
                continue  # it isn't paid by use any more, so its steps cost nothing
            self.known(role)
            if used.get((row["id"], role), 0) >= line:
                raise Refused(f"{name(role)}'s {dollars(line)} for this item are used up ({row['id']}). Ask {name(self.rules['planner'])} or the owner, who can add to it")
            month = self.month(role, used)
            if month["free"] + month["reserved"] < 0:
                raise Refused(f"{name(role)} has no room for another turn this month: {told(month)}")
        if self.on_credits(lines):
            shared = self.credits(used)
            if shared["free"] + shared["reserved"] < 0:
                raise Refused(f"the Claude credits have no room for another turn this month: {told(shared)}")

    # ---- the sums --------------------------------------------------------------------------------
    def known(self, role, still_read=True):
        """Unknown or stale spending admits nothing. The logs of a role that isn't paid by use any more aren't read again:
        its last reading was taken after it had stopped (docs/runbooks/model-switch-2026-12-28.md), and may be old."""
        row = spent(role, self.now(), self.state)
        if row.get("problem") or row["unpriced"] or row["failed"] or row["read_at"] is None or still_read and not row["current"]:
            raise Refused(f"what {name(role)} has spent isn't known ({why(row)}), so nothing is admitted. `crewctl spend` says more")

    def calls(self, role):
        """How to ask for the dollars that the role's calls came to between two times: all of them, one kind's, or those
        that were paid from one place. The record is read once, so that whatever is asked of one reading belongs to the
        same moment."""
        try:
            db = sqlite3.connect(f"file:{self.state / role / 'calls.sqlite3'}?mode=ro", uri=True)
            try:
                rows = db.execute("SELECT at,coalesce(usd,0),kind,model FROM calls ORDER BY at").fetchall()
            finally:
                db.close()
        except sqlite3.Error as error:
            raise Refused(f"what {name(role)} has spent isn't known (no readable record: {error}), so nothing is admitted") from None

        @functools.cache
        def series(kind, source):
            its = [(at, usd) for at, usd, its_kind, model in rows if kind in (None, its_kind) and source in (None, self.paid_from.get(model))]
            return [at for at, _usd in its], [0, *itertools.accumulate(usd for _at, usd in its)]

        def between(since, until, kind=None, source=None):
            if source and (strange := {model for at, _usd, _kind, model in rows if since <= at < until} - set(self.paid_from)):
                raise Refused(f"crew/prices.yaml doesn't say which company {', '.join(map(repr, sorted(strange)))} is from, so nothing is admitted")
            times, sums = series(kind, source)
            return sums[bisect.bisect_left(times, until)] - sums[bisect.bisect_left(times, since)]
        return between

    def month(self, role, used):
        """The role's month, in cents."""
        its, start = self.roles[role], month_start(self.now())
        if its["turn_usd"] is None:
            raise Refused(f"nothing says what one turn of {name(role)}'s can cost at most (max_turn_usd in crew/manifest.yaml)")
        calls = self.calls(role)  # one reading: a review that only one of the two sums had would be money that isn't there
        month = {"budget": cents(its["amount_usd"]), "spent": cents(calls(start, math.inf)), "reviews": cents(calls(start, math.inf, "review")),
                 "from_credits": cents(calls(start, math.inf, source="claude_credits")), "turn": cents(its["turn_usd"])}
        # What Campaigns' reviews have used of their share is spent already, so it isn't held a second time.
        month["protected"] = max(cents(its.get("protected_usd", 0)) - month["reviews"], 0) + cents(its.get("recovery_usd", 0))
        month["reserved"] = sum(max(json.loads(row["lines"]).get(role, 0) - used.get((row["id"], role), 0), 0) for row in self.open_ones())
        month["free"] = month["budget"] - month["spent"] - month["protected"] - month["reserved"] - month["turn"]
        return month

    def on_credits(self, roles):
        return [role for role in roles if self.roles.get(role, {}).get("paid_from") == "claude_credits"]

    def went(self):
        """Roles that have a record and aren't paid by use any more. What they spent before stays spent."""
        folders = {one.name for one in self.state.iterdir() if one.is_dir()} if self.state.is_dir() else set()
        return sorted(folders - set(self.roles))

    def credits(self, used):
        """The month of the Claude credits, in cents: what all the roles together take from them. What is spent goes by the
        model of each call, and what is kept for later goes by where the role's turns and its checks of Campaigns are paid
        now. What one of them has spent has to be known for the others as well, since it is the same money."""
        shared = {"budget": cents(self.credits_usd), "spent": 0, "protected": 0, "reserved": 0, "turn": 0}
        for role, its in self.roles.items():
            self.known(role)
            month = self.month(role, used)
            shared["spent"] += month["from_credits"]
            if self.on_credits([role]):
                shared["protected"] += cents(its.get("recovery_usd", 0))
                shared["reserved"] += month["reserved"]
                shared["turn"] += month["turn"]  # they can all be in a turn at once
            if its["reviews_paid_from"] == "claude_credits":
                shared["protected"] += max(cents(its.get("protected_usd", 0)) - month["reviews"], 0)
        for role in self.went():
            self.known(role, still_read=False)
            shared["spent"] += cents(self.calls(role)(month_start(self.now()), math.inf, source="claude_credits"))
        shared["free"] = shared["budget"] - shared["spent"] - shared["protected"] - shared["reserved"] - shared["turn"]
        return shared

    def fits(self, lines):
        used = self.used()
        for role, line in lines.items():
            self.known(role)
            month = self.month(role, used)
            if line > month["free"]:
                raise Refused(f"{dollars(line)} for {name(role)} don't fit. There is room for {dollars(max(month['free'], 0))} this month: {told(month)}")
        if sharing := self.on_credits(lines):
            shared, together = self.credits(used), sum(lines[role] for role in sharing)
            if together > shared["free"]:
                raise Refused(f"{dollars(together)} for {' and '.join(map(name, sharing))} don't fit into the Claude credits. "
                              f"There is room for {dollars(max(shared['free'], 0))} in them this month: {told(shared)}")

    def lines(self, given):
        if not isinstance(given, dict) or not given:
            raise Refused("say how much for which role")
        for role in given:
            if role not in self.roles:
                raise Refused(f"nothing is reserved for {str(role)[:40]!r}. The roles that are paid by use are " + ", ".join(self.roles))
        return {role: amount(value) for role, value in sorted(given.items())}

    def standing(self, rid):
        row = self.db.execute("SELECT * FROM reservations WHERE id=?", (rid if isinstance(rid, str) else "",)).fetchone()
        if row is None:
            raise Refused("there is no such reservation in the budget ledger; `crewctl budget` lists them")
        item = self.items().get(row["id"])
        if row["released"] or item and item["state"] == "CLOSED":
            raise Refused(f"the reservation {row['id']} is released" + (f", with {item['id']}" if item else ""))
        return row

    def open_ones(self):
        items = self.items()
        return [row for row in self.db.execute("SELECT * FROM reservations WHERE released IS NULL ORDER BY rowid").fetchall()
                if items.get(row["id"], {}).get("state") != "CLOSED"]

    # ---- the work record's journal ---------------------------------------------------------------
    def journal(self):
        """Every version of every item, with its time. One that GitHub refused never held."""
        found = {}
        for row in self.db.execute("SELECT item,after,created FROM journal WHERE state!='refused' ORDER BY seq"):
            found.setdefault(row["item"], []).append((row["created"], json.loads(row["after"])))
        return found

    def items(self):
        """The item that names each reservation now. While its last change waits for GitHub, what it was before still
        holds as well, since the change may yet be refused: it isn't closed, and it has both reservations."""
        last = {row["item"]: row for row in self.db.execute("SELECT item,before,after,state FROM journal WHERE state!='refused' ORDER BY seq")}
        held = [version for row in last.values() for version in (row["after"], row["before"] if row["state"] == "pending" else None) if version]
        return {item["reservation"]: item for item in map(json.loads, held)}

    def stretches(self):
        """(item as it was, role, from, to) for each time in which an item's next step was a paid role's."""
        for versions in self.journal().values():
            for (since, item), (until, _next) in zip(versions, versions[1:] + [(math.inf, None)]):
                for role in self.at_work(item):
                    yield item, role, since, until

    def at_work(self, item):
        whom = {one for move in self.lanes[item["lane"]]["states"].get(item["state"], {}).values() for one in move["by"]}
        roles = {"holder": {item["holder"]}, "reviewer": set(item["reviewers"]), "acceptor": {item["acceptor"]}, "planner": {self.rules["planner"]}}
        return sorted(set().union(*(roles.get(one, set()) for one in whom)) & set(self.roles))

    def used(self):
        """Cents used of each reservation by each role: {(reservation, role): cents}."""
        return self.turns_by(lambda item, role: (item["reservation"], role))

    def turns_by(self, key, start=0):
        """Cents of the roles' turns from `start` on, added up under whatever `key` makes of the item and the role."""
        turns, found = {}, {}
        for item, role, since, until in self.stretches():
            if role not in turns:
                turns[role] = self.calls(role)
            if until > start:
                found[key(item, role)] = found.get(key(item, role), 0) + turns[role](max(since, start), until, "turn")
        return {k: cents(usd) for k, usd in found.items()}

    # ---- the reading -----------------------------------------------------------------------------
    def unreconciled(self):
        """The bills that the owner hasn't compared with the record, for every month that is over since this ledger
        began. One stays due until it is compared."""
        done, late = {tuple(row) for row in self.db.execute("SELECT role,month FROM reconciled")}, []
        start = month_start(self.db.execute("SELECT at FROM ledger_began").fetchone()[0])
        while start < month_start(self.now()):
            month = datetime.datetime.fromtimestamp(start, datetime.timezone.utc).strftime("%Y-%m")
            late += [f"{name(role)}'s {month}" for role in self.roles if (role, month) not in done]
            start = month_start(start + 32 * 86400)
        return late

    def budget(self):
        roles, used, start = {}, None, month_start(self.now())
        try:
            used = self.used()
        except Refused as error:
            unknown = str(error)
        by_class, on_items = ({}, {}) if used is None else (self.turns_by(lambda item, role: item["class"], start), self.turns_by(lambda item, role: role, start))
        outside = {}
        for role in self.roles:
            row = spent(role, self.now(), self.state)
            try:
                roles[role] = {**self.month(role, used or {}), "paid_from": self.roles[role].get("paid_from", "cash"),
                               "reviews_paid_from": self.roles[role]["reviews_paid_from"], "unknown": None if row["current"] else why(row)}
            except Refused as error:
                roles[role] = {"unknown": str(error) if row["current"] else why(row)}
                continue
            outside[role] = max(roles[role]["spent"] - roles[role]["reviews"] - on_items.get(role, 0), 0)
        try:
            credits = self.credits(used or {})
        except Refused as error:
            credits = {"unknown": str(error)}
        items = self.items()
        rows = [{"reservation": r["id"], "what": r["what"], "class": r["class"], "item": items.get(r["id"], {}).get("id"), "state": items.get(r["id"], {}).get("state"),
                 "lines": {role: {"reserved": line, "used": None if used is None else used.get((r["id"], role), 0)} for role, line in json.loads(r["lines"]).items()}}
                for r in self.open_ones()]
        return {"since": start, "roles": roles, "credits": credits, "reservations": rows, "by_class": by_class, "outside": outside,
                "unreconciled": self.unreconciled(), "unknown": None if used is not None else unknown,
                "reconciled": [dict(r) for r in self.db.execute("SELECT role,month,billed,measured FROM reconciled ORDER BY month DESC, role LIMIT 12")]}

    def used_up(self):
        """Open items whose next step is a role's that has nothing left for it. For the service's journal."""
        try:
            used, found, items = self.used(), [], self.items()
        except Refused:
            return []  # nothing is known, and every step says so
        for row in self.open_ones():
            item, lines = items.get(row["id"]), json.loads(row["lines"])
            for role in self.at_work(item) if item else ():
                if used.get((row["id"], role), 0) >= lines.get(role, 0):
                    found.append({"item": item["id"], "role": role, "reservation": row["id"], "reserved": lines.get(role, 0), "used": used.get((row["id"], role), 0)})
        return found


def why(row):
    if row.get("problem"):
        return row["problem"]
    if row["read_at"] is None:
        return "its logs were never read"
    if row["failed"]:
        return "the last reading of its logs failed"
    return f"{row['unpriced']} calls have no price" if row["unpriced"] else "the last reading of its logs is old"
