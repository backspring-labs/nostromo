"""The crew's durable work record (plan §2.1, D-N2): one tracking issue in this repository for each item of
engineering work, written by nothing but this.

Every change is checked first, against `crew/lifecycle.yaml` (which moves there are) and `crew/work.yaml` (who
may make them). Then it is written to the journal, then to GitHub, and then marked done. If the writer is killed
or GitHub is away in between, the journal says what was meant, and `settle` completes it or takes it back. Until
then the item is unconfirmed, and nothing else about it is taken.

The issue is the record that everyone reads. The journal is what the writer compares it with: an issue that says
anything else was changed outside, and its item waits for the owner.
"""
import copy
import difflib
import fcntl
import json
import re
import sqlite3
import time
from pathlib import Path

import yaml

from ..campaigns.core import Refused, canonical, digest, exact, identifier
from .github import SQUADOPS, Away

LABEL = "crew-item"
CREW = Path(__file__).resolve().parents[2] / "crew"
READS = {"show", "list", "history"}
WRITES = {"open", "move", "assign", "amend", "link", "restore"}
TEXTS = {"objective": 1200, "scope": 2000, "excluded": 1200, "reservation": 120}
LISTS = {"acceptance": 12, "validation": 12, "evidence_required": 12, "escalate_when": 12}
LONGEST = 60000  # GitHub takes 65,536 characters in an issue
PROTECTED = ("scope", "excluded", "acceptance", "validation", "reviewers", "acceptor", "class", "reservation")
KINDS = {"pull_request", "campaign", "evidence", "review"}
# These stop the work or record what has happened. Every other state spends, so its reservation has to be good.
SPENDS_NOTHING = {"BLOCKED", "ESCALATED", "MERGED", "CLOSED"}
# A creation whose answer was lost may still be on its way. It is looked for, and not made again before this.
CREATE_AGAIN_S = 120
SETTLES_FOR_S = 30


class NoLedger:
    """Without a budget ledger, nothing is known of the spending, and nothing is admitted (plan §2.10)."""
    commands = ()

    def refusal(self, reservation, item):
        return "there is no budget ledger yet, so no reservation can be checked and nothing is admitted"

    def used_up(self):
        return []


class Writer:
    def __init__(self, path, github, ledger=None, now=time.time, crew=CREW):
        self.github, self.ledger, self.now = github, ledger or NoLedger(), now
        self.reached = 0  # the issue at which the last comparison was cut off
        # One writer at a time, whoever starts a second.
        self.lock = open(str(path) + ".lock", "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Refused("another work writer is running on this journal") from None
        self.lanes = yaml.safe_load((crew / "lifecycle.yaml").read_text())["lanes"]
        self.rules = yaml.safe_load((crew / "work.yaml").read_text())
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY, number INTEGER UNIQUE, body TEXT NOT NULL, blocked TEXT, found TEXT);
            CREATE TABLE IF NOT EXISTS journal(seq INTEGER PRIMARY KEY, request TEXT NOT NULL UNIQUE, caller TEXT NOT NULL,
                hash TEXT NOT NULL, item TEXT NOT NULL, before TEXT, after TEXT NOT NULL, note TEXT NOT NULL,
                state TEXT NOT NULL, created REAL NOT NULL, tried REAL, settled REAL, result TEXT, looked INTEGER);
        """)

    def close(self):
        self.db.close()
        self.lock.close()

    # ---- requests --------------------------------------------------------------------------------
    def handle(self, caller, request):
        exact(request, {"command", "args"}, {"request_id"})
        command, args = request["command"], request["args"]
        if command in self.ledger.commands:
            return self.ledger.handle(caller, request)
        if command in READS:
            return self.show(caller, args) if command == "show" else getattr(self, command)(args)
        if command not in WRITES:
            raise Refused("unknown command; the work record takes " + ", ".join(sorted(READS | WRITES)))
        rid, fingerprint = identifier(request.get("request_id")), digest([caller, command, args])
        old = self.entry(rid)
        if old:
            if old["hash"] != fingerprint:
                raise Refused("this request id belongs to another request")
            if old["state"] == "pending":
                self.settle(old)
            return self.outcome(rid, replayed=True)
        self.settle_all()  # what an earlier run left comes first
        item, after, note = getattr(self, command)(caller, args)
        note = {"request": rid, "by": caller, "command": command, "at": self.now(), **note}
        after["revision"], after["request"] = after["revision"] + 1, rid
        if len(rendered(after)["body"]) > LONGEST:
            raise Refused("the item is too long for one issue; shorten it, or link the detail")
        self.db.execute("INSERT INTO journal(request,caller,hash,item,before,after,note,state,created) VALUES(?,?,?,?,?,?,?,'pending',?)",
                        (rid, caller, fingerprint, after["id"], canonical(item) if item else None, canonical(after), canonical(note), self.now()))
        self.settle(self.entry(rid))
        return self.outcome(rid)

    def entry(self, rid):
        return self.db.execute("SELECT * FROM journal WHERE request=?", (rid,)).fetchone()

    def outcome(self, rid, replayed=False):
        row = self.entry(rid)
        if row["state"] == "refused":
            raise Refused(row["result"])
        after = json.loads(row["after"])
        item = self.db.execute("SELECT number,blocked FROM items WHERE id=?", (row["item"],)).fetchone()
        answer = {"item": row["item"], "issue": item and item["number"], "state": after["state"], "holder": after["holder"],
                  "revision": after["revision"], "confirmed": row["state"] == "done", "replayed": replayed,
                  "blocked_by_an_edit": item and item["blocked"]}
        if row["state"] == "pending":
            answer["waiting"] = row["result"] + "; it is in the journal and will be completed. Nothing else about this item is taken until then"
        elif row["result"]:
            answer["history_missing"] = row["result"]
        return answer

    # ---- reads -----------------------------------------------------------------------------------
    def show(self, caller, args):
        exact(args, {"item"})
        row = self.db.execute("SELECT * FROM items WHERE id=?", (identifier(args["item"]),)).fetchone()
        if row is None:
            raise Refused(f"its opening isn't confirmed: {self.waits(args['item'])}" if self.pending(args["item"]) else "there is no such item")
        item = json.loads(row["body"])
        answer = {**item, "issue": row["number"], **self.standing(item["id"], row["blocked"]),
                  "next": {to: move["by"] for to, move in self.moves(item).items()}}
        if row["blocked"]:
            found = json.loads(row["found"])
            answer["edit"] = edit(found)
            if caller == "owner":  # who rules on it. For the crew these are words that nobody has checked
                answer["edited"] = edited(found, seen(rendered(item)))
        return answer

    def list(self, args):
        exact(args, set(), {"holder", "state"})
        found = [(json.loads(r["body"]), r["number"], r["blocked"]) for r in self.db.execute("SELECT * FROM items ORDER BY number")]
        # An opening that isn't confirmed has no issue yet that the journal knows of.
        found += [(json.loads(r["after"]), None, None) for r in self.db.execute(
            "SELECT after FROM journal WHERE state='pending' AND before IS NULL ORDER BY seq")]
        return [{"item": i["id"], "issue": number, "title": i["title"], "lane": i["lane"], "state": i["state"], "holder": i["holder"],
                 "revision": i["revision"], **self.standing(i["id"], blocked)}
                for i, number, blocked in found if i["state"] != "CLOSED" or args.get("state") == "CLOSED"
                if all(i[k] == v for k, v in args.items())]

    def history(self, args):
        """An item as GitHub has it, with every confirmed change after the revision that the caller knows."""
        exact(args, {"item", "after"})
        row = self.db.execute("SELECT * FROM items WHERE id=?", (identifier(args["item"]),)).fetchone()
        if row is None or type(args["after"]) is not int:
            raise Refused("there is no such item, or its opening isn't confirmed" if row is None else "name the last revision that you know")
        item, changes = json.loads(row["body"]), []
        for made in self.db.execute("SELECT after,note FROM journal WHERE item=? AND state='done' ORDER BY seq", (item["id"],)):
            after, note = json.loads(made["after"]), json.loads(made["note"])
            if after["revision"] > args["after"]:
                changes.append({"revision": after["revision"], "state": after["state"], **{k: note.get(k) for k in ("by", "said", "reason")}})
        steps = self.lanes[item["lane"]]["states"].get(item["state"]) or (self.moves(item) if item["state"] == "BLOCKED" else {})
        return {"item": item, "issue": row["number"], "changes": changes, "blocked_by_an_edit": row["blocked"],
                "edit": edit(json.loads(row["found"])) if row["blocked"] else None,
                "waits_for": sorted(self.people(item, {who for step in steps.values() for who in step["by"]}))}

    def pending(self, item):
        return self.db.execute("SELECT 1 FROM journal WHERE item=? AND state='pending'", (item,)).fetchone() is not None

    def waits(self, item):
        """Why the last change isn't confirmed, or None if it is."""
        row = self.db.execute("SELECT result FROM journal WHERE item=? AND state='pending'", (item,)).fetchone()
        return row and (row["result"] or "it hasn't been tried yet")

    def standing(self, item, blocked):
        """What stands between the item and its issue."""
        missing = self.db.execute("SELECT count(*) FROM journal WHERE item=? AND state='done' AND result IS NOT NULL", (item,)).fetchone()[0]
        return {"confirmed": not self.pending(item), "waiting": self.waits(item), "blocked_by_an_edit": blocked, "history_missing": missing}

    # ---- what each command checks, and what it would change: (the item now, the item after, what to say) ----
    def current(self, args):
        """The item as the caller last saw it. Another state or revision is refused, never merged."""
        row = self.db.execute("SELECT * FROM items WHERE id=?", (identifier(args["item"]),)).fetchone()
        if self.pending(args["item"]):
            raise Refused("the last change to this item isn't confirmed on GitHub yet; nothing else is taken until it is")
        if row is None:
            raise Refused("there is no such item")
        item = json.loads(row["body"])
        if row["blocked"]:
            raise Refused("the tracking issue was changed outside the writer; the item waits for the owner")
        if item["state"] == "CLOSED":
            raise Refused("the item is closed")
        if (args["state"], args["revision"]) != (item["state"], item["revision"]) or type(args["revision"]) is not int:
            raise Refused(f"the item is in {item['state']} at revision {item['revision']} now; read it again")
        return item

    def open(self, caller, args):
        fields = {"title", "lane", "squadops_issue", "authorized_by", "accountable", "holder", "reviewers", "acceptor", "class", *TEXTS, *LISTS}
        exact(args, fields, {"thread"})
        planner, args = self.rules["planner"], copy.deepcopy(args)
        if caller not in {planner, "owner"}:
            raise Refused(f"only {planner} or the owner opens an item")
        if caller != "owner" and args["authorized_by"] not in self.rules["plan_items"]:
            raise Refused("name the step of the adopted plan that this serves; anything else is the owner's to open")
        if caller == "owner" and args["authorized_by"] not in {*self.rules["plan_items"], "owner"}:
            raise Refused('"authorized_by" is a step of the adopted plan, or "owner"')
        if args["accountable"] not in {planner, "owner"}:
            raise Refused(f"the accountable owner of an item is {planner} or the owner")
        if args["lane"] not in self.lanes:
            raise Refused("the lane is a (design and architecture) or b (findings and defects)")
        if type(args["squadops_issue"]) is not int or args["squadops_issue"] < 1:
            raise Refused("name the SquadOps issue by its number")
        if "thread" in args and not (isinstance(args["thread"], str) and re.fullmatch(r"[0-9a-f]{64}", args["thread"])):
            raise Refused("the thread is the id of a Buzz message, 64 characters of 0-9 and a-f")
        text("title", args["title"], 120, lines=False)
        item = {**args, "id": f"NW-{1 + self.db.execute('SELECT count(DISTINCT item) FROM journal').fetchone()[0]}",
                "state": self.lanes[args["lane"]]["initial"], "held_by": [args["holder"]], "links": [], "revision": 0}
        self.whole(caller, item)
        self.may_hold(item, args["holder"])
        self.reserved(item)
        if self.read(self.github.squadops_issue, args["squadops_issue"]) is None:
            raise Refused("SquadOps has no such issue")
        return None, item, {"said": f"opened, held by {name(args['holder'])}"}

    def move(self, caller, args):
        exact(args, {"item", "state", "revision", "to"}, {"reason"})
        item = self.current(args)
        after, to, reason = copy.deepcopy(item), args["to"], args.get("reason")
        if reason is not None:
            text("reason", reason, 600)
        moves = self.moves(item)
        if not isinstance(to, str) or to not in moves:
            raise Refused(f"an item in {item['state']} can go to {', '.join(moves) or 'nothing'}")
        move = moves[to]
        if caller != "owner" and caller not in self.people(item, move["by"]):
            raise Refused(f"the move to {to} is for its {' or '.join(move['by'])}, not for {name(caller)}")
        needs = set(move.get("needs", ()))
        if "reason" in needs and reason is None:
            raise Refused(f"the move to {to} needs a reason")
        fresh = [link for link in item["links"] if not link.get("earlier")]
        if "evidence" in needs and not any(link["kind"] == "evidence" for link in fresh):
            raise Refused("there is no evidence linked since the last change to the work or to what is asked of it")
        if "reviews" in needs:
            missing = [r for r in item["reviewers"] if not any(link["kind"] == "review" and link["by"] == r for link in fresh)]
            if missing:
                raise Refused("no review is linked since the last change by " + " and ".join(map(name, missing)))
        if "merged" in needs:
            self.merged(item)
        if to == "BLOCKED":
            after["blocked_from"] = item["state"]
        elif item["state"] == "BLOCKED":
            del after["blocked_from"]
        elif to in {"IMPLEMENTING", "INVESTIGATING"}:
            earlier(after)  # what was shown before the work changes proves nothing about it afterwards
        if to not in SPENDS_NOTHING:
            self.reserved(item)
        if to == "CLOSED":
            after["outcome"] = "accepted" if item["state"] == "OBSERVING" else "dropped"
        after["state"], after["lane"] = to, move.get("lane", item["lane"])
        self.may_hold(after, item["holder"])
        return item, after, {"said": f"{item['state']} → {to}", "reason": reason}

    def assign(self, caller, args):
        exact(args, {"item", "state", "revision", "holder", "reason"})
        item = self.current(args)
        text("reason", args["reason"], 600)
        if caller not in {self.rules["planner"], "owner"}:
            raise Refused(f"only {self.rules['planner']} or the owner changes who holds an item")
        state = item.get("blocked_from", item["state"])
        if caller != "owner" and state in self.lanes[item["lane"]].get("one_holder", ()):
            raise Refused(f"between the investigation and the proof an item keeps its holder ({state}); only the owner changes it")
        if args["holder"] == item["holder"]:
            raise Refused(f"{name(item['holder'])} holds it already")
        after = copy.deepcopy(item)
        after["holder"] = args["holder"]
        if args["holder"] not in after["held_by"]:
            after["held_by"].append(args["holder"])
        self.may_hold(after, args["holder"])
        if item["state"] not in SPENDS_NOTHING:
            self.reserved(after)
        return item, after, {"said": f"holder: {name(item['holder'])} → {name(args['holder'])}", "reason": args["reason"]}

    def amend(self, caller, args):
        """The protected fields. Whoever holds the item, or ever held it, can't reach them, by any way round."""
        exact(args, {"item", "state", "revision", "change", "reason"})
        item = self.current(args)
        text("reason", args["reason"], 600)
        if caller not in {self.rules["planner"], "owner"}:
            raise Refused(f"only {self.rules['planner']} or the owner changes what is asked of an item")
        if caller in item["held_by"]:
            raise Refused(f"{name(caller)} holds this item, or has held it, so what is asked of it is the owner's to change")
        exact(args["change"], set(), PROTECTED)
        change = {k: v for k, v in args["change"].items() if v != item[k]}
        if not change:
            raise Refused("that changes nothing")
        after = {**copy.deepcopy(item), **copy.deepcopy(change)}
        self.whole(caller if "class" in change else "owner", after)
        self.may_hold(after, item["holder"])
        self.reserved(after)
        earlier(after)
        return item, after, {"said": "changed: " + ", ".join(sorted(change)), "reason": args["reason"],
                             "old": {k: item[k] for k in sorted(change)}}

    def link(self, caller, args):
        exact(args, {"item", "state", "revision", "kind", "to"})
        item = self.current(args)
        kind, to = args["kind"], args["to"]
        if kind not in KINDS:
            raise Refused("a link is a " + ", ".join(sorted(KINDS)))
        allowed = set(item["reviewers"]) if kind == "review" else {item["holder"], *item["reviewers"], self.rules["planner"], "mother", "owner"}
        if caller not in allowed:
            raise Refused(f"a {kind} is linked by " + " or ".join(sorted(map(name, allowed))))
        if kind == "review" and item["state"] not in {"REVIEW", "READY_TO_MERGE", "DALLAS_CHALLENGE"}:
            raise Refused(f"the item isn't in review (it is in {item['state']})")
        state = item.get("blocked_from", item["state"])  # being blocked changes nothing about what was reviewed or merged
        if kind == "pull_request":
            if state in {"MERGED", "OBSERVING"}:
                raise Refused("the item is merged, and what was merged is what gets accepted. Another pull request is another item's")
            if type(to) is not int or self.read(self.github.merged, to) is None:
                raise Refused("SquadOps has no such pull request; name it by its number")
        elif kind == "campaign":
            identifier(to)
        elif not isinstance(to, str) or not re.fullmatch(r"https://[!-~]{4,400}", to) or re.search(r"[<>()\[\]`\"\\]", to):
            raise Refused("link it by its https address")
        if any((link["kind"], link["to"]) == (kind, to) and not link.get("earlier") for link in item["links"]):
            raise Refused("it is linked already")
        after = copy.deepcopy(item)
        if kind == "pull_request" and state in {"REVIEW", "READY_TO_MERGE"}:
            earlier(after)  # what was reviewed isn't all that would be merged any more
        after["links"].append({"kind": kind, "to": to, "by": caller})
        return item, after, {"said": f"linked {kind.replace('_', ' ')}: {address({'kind': kind, 'to': to})}"}

    def restore(self, caller, args):
        """The owner's ruling on an issue that was changed outside: it says again what the journal says. It is
        about one edit of one revision, which the owner has read, and it writes over nothing else."""
        exact(args, {"item", "state", "revision", "edit", "reason"})
        text("reason", args["reason"], 600)
        if caller != "owner":
            raise Refused("only the owner rules on a change that was made outside the writer")
        row = self.db.execute("SELECT * FROM items WHERE id=?", (identifier(args["item"]),)).fetchone()
        if self.pending(args["item"]):
            raise Refused("the last change to this item isn't confirmed on GitHub yet; nothing else is taken until it is")
        if row is None or not row["blocked"]:
            raise Refused("this item isn't blocked by an outside change")
        item, now = json.loads(row["body"]), edit(json.loads(row["found"]))
        if (args["state"], args["revision"]) != (item["state"], item["revision"]) or type(args["revision"]) is not int:
            raise Refused(f"the item is in {item['state']} at revision {item['revision']} now; read it again")
        live = self.read(self.github.issue, row["number"])
        if live is None:
            raise Refused("the issue is gone, so there is nothing to put the record back on")
        if not same(live, rendered(item)) and edit(seen(live)) != now:
            self.changed_outside(item["id"], row["number"], live)
            now = edit(seen(live))
        if args["edit"] != now:
            raise Refused(f"the outside change that waits for the owner is {now}; read what it says before you name it")
        return item, copy.deepcopy(item), {"said": "restored after a change outside the writer", "reason": args["reason"], "edit": now}

    # ---- the rules -------------------------------------------------------------------------------
    def moves(self, item):
        """Every state that may follow, as in the lifecycle, with the moves that every item has. Once it is
        merged it can't be dropped or become design work: it is observed, and its acceptor closes it."""
        lane, state = self.lanes[item["lane"]], item["state"]
        if state == "CLOSED":
            return {}
        moves, crossing = {}, lane.get("crosses_to")
        if item.get("blocked_from", state) not in {"MERGED", "OBSERVING"}:
            moves["CLOSED"] = {"by": ["planner"], "needs": ["reason"]}
            if crossing and state != "BLOCKED":
                moves[crossing["state"]] = {"by": crossing["by"], "needs": ["reason"], "lane": crossing["lane"]}
        if state == "BLOCKED":
            return {**moves, item["blocked_from"]: {"by": ["holder", "planner"], "needs": ["reason"]}}
        return {**moves, "BLOCKED": {"by": ["holder", "planner", "coordinator"], "needs": ["reason"]}, **lane["states"][state]}

    def people(self, item, roles):
        named = {"holder": [item["holder"]], "reviewer": item["reviewers"], "acceptor": [item["acceptor"]],
                 "planner": [self.rules["planner"]], "coordinator": ["mother"], "owner": ["owner"]}
        return {person for role in roles for person in named[role]}

    def whole(self, caller, item):
        """Every field of GOVERNANCE.md §4 is there, and the reviewers and the acceptor are the item's own."""
        for field, most in TEXTS.items():
            text(field, item[field], most)
        for field, most in LISTS.items():
            if not isinstance(item[field], list) or not 1 <= len(item[field]) <= most:
                raise Refused(f"{field} is a list of 1 to {most} entries")
            for one in item[field]:
                text(field, one, 400)
        if item["class"] not in self.rules["classes"] + self.rules["discretionary"]:
            raise Refused("the work class is one of " + ", ".join(self.rules["classes"] + self.rules["discretionary"]))
        if item["class"] in self.rules["discretionary"] and caller != "owner":
            raise Refused("discretionary work isn't admitted yet; only the owner opens it")
        crew = self.rules["reviewers"] + [r for more in self.rules["also_reviewed"].values() for r in more]
        if not isinstance(item["reviewers"], list) or len(set(map(str, item["reviewers"]))) != len(item["reviewers"]) \
                or not set(self.rules["reviewers"]) <= set(map(str, item["reviewers"])) <= set(crew):
            raise Refused("the reviewers are " + ", ".join(self.rules["reviewers"]) + ", and for some holders another")
        if item["acceptor"] not in self.rules["acceptors"]:
            raise Refused("the acceptor is " + " or ".join(self.rules["acceptors"]))

    def may_hold(self, item, holder):
        if holder not in self.rules["holders"]:
            raise Refused("an item is held by one of " + ", ".join(self.rules["holders"]))
        # Whoever worked on it can't be the one who judges it, also after it was handed on.
        judges = {*item["reviewers"], item["acceptor"]} & set(item["held_by"])
        if judges:
            raise Refused(f"{name(min(judges))} would review or accept work that they hold, or have held")
        missing = [r for h in item["held_by"] for r in self.rules["also_reviewed"].get(h, ()) if r not in item["reviewers"]]
        if missing:
            raise Refused(f"what {name(holder)} has worked on is also reviewed by " + " and ".join(map(name, missing)))
        if item["state"] in self.lanes[item["lane"]].get("never_held_by", {}).get(holder, ()):
            raise Refused(f"{name(holder)} doesn't hold an item of this lane in {item['state']}")

    def reserved(self, item):
        refusal = self.ledger.refusal(item["reservation"], item)
        if refusal:
            raise Refused(refusal)

    def merged(self, item):
        pulls = [link["to"] for link in item["links"] if link["kind"] == "pull_request"]
        if not pulls:
            raise Refused("no SquadOps pull request is linked")
        for pull in pulls:
            if self.read(self.github.merged, pull) is not True:
                raise Refused(f"SquadOps's pull request {pull} isn't merged")

    def read(self, ask, *args):
        try:
            return ask(*args)
        except Away as error:
            raise Refused(f"{error}; nothing was changed, and the request can be made again") from None

    # ---- GitHub, from the journal ----------------------------------------------------------------
    def settle_all(self):
        """The change that was last tried longest ago comes first, so slow ones don't keep the others from their
        turn. An item has only one at a time, so nothing of its own is overtaken."""
        until = time.monotonic() + SETTLES_FOR_S
        for row in self.db.execute("SELECT * FROM journal WHERE state='pending' ORDER BY coalesce(looked,0), seq").fetchall():
            if time.monotonic() < until:  # the rest has its turn a minute later; a caller is waiting now
                self.settle(row)

    def turn(self, row):
        """This one is tried now, and goes to the end of the line first: whatever comes of it, a kill included."""
        self.db.execute("UPDATE journal SET looked=(SELECT coalesce(max(looked),0)+1 FROM journal) WHERE seq=?", (row["seq"],))

    def settle(self, row):
        """Complete one change that the journal holds, or take it back. Each step can be done twice without harm."""
        self.turn(row)
        before, after, note = (json.loads(row[k]) if row[k] else None for k in ("before", "after", "note"))
        meant = rendered(after)
        try:
            if before is None:
                number, live = self.created(row, meant)
            else:
                number, was = self.db.execute("SELECT number,blocked FROM items WHERE id=?", (row["item"],)).fetchone()
                live = self.found_out(self.github.issue, number)
                if live is None:
                    return self.changed_outside(row["item"], number, None, row)
                if not same(live, meant):
                    # What the record said last may be written over, and the one edit that the owner has ruled on.
                    if not same(live, rendered(before)) and note.get("edit") != edit(seen(live)):
                        return self.changed_outside(row["item"], number, live, row)
                    self.github.update(number, {**meant, "labels": sorted({*meant["labels"], *others(live)})})
        except Away as error:
            self.db.execute("UPDATE journal SET result=? WHERE seq=?", (str(error), row["seq"]))
            return None
        except Refused as error:
            self.db.execute("UPDATE journal SET state='refused',result=?,settled=? WHERE seq=?", (str(error), self.now(), row["seq"]))
            return None
        said = None
        try:
            self.tell(number, f"nostromo-request: {row['request']}", history(note))
        except Away as error:
            # The issue has the change, and its history doesn't yet. The entry stays open until it does.
            self.db.execute("UPDATE journal SET result=? WHERE seq=?", (str(error), row["seq"]))
            return None
        except Refused as error:
            said = unsaid(error)
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("INSERT INTO items(id,number,body,blocked) VALUES(?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET body=excluded.body,blocked=NULL,found=NULL",
                        (row["item"], number, row["after"]))
        self.db.execute("UPDATE journal SET state='done',result=?,settled=? WHERE seq=?", (said, self.now(), row["seq"]))
        self.db.execute("COMMIT")
        if before is None and live is not None and not same(live, meant):
            self.changed_outside(row["item"], number, live)
        return None

    @staticmethod
    def found_out(ask, *args):
        """A read that settling needs. Refused, it leaves open whether an earlier try has arrived, so it takes
        nothing back. Only a write that GitHub refuses does."""
        try:
            return ask(*args)
        except Refused as error:
            raise Away(str(error)) from None

    def created(self, row, meant):
        """The issue's number, and the issue if it was there already. A creation without an answer is looked for
        before it is made again, among all that the App has written here and the journal has no item for."""
        if row["tried"] is not None:
            known = {r["number"] for r in self.db.execute("SELECT number FROM items")}
            marks = {marker(r["item"], r["request"]): r["seq"] for r in
                     self.db.execute("SELECT seq,item,request FROM journal WHERE state='pending' AND before IS NULL")}
            its, unknown = [], []
            for issue in self.found_out(self.github.written):
                if issue["number"] not in known:
                    whose = [seq for mark, seq in marks.items() if mark in (issue.get("body") or "")]
                    if row["seq"] in whose:
                        its.append(issue)
                    elif not whose:
                        unknown.append(issue["number"])
            if len(its) == 1:
                return its[0]["number"], its[0]
            if its:
                raise Away("issues " + " and ".join(str(i["number"]) for i in its) + " are both this item's. The owner deletes one of them")
            if unknown:  # it may be this one, and a second issue for the same item is one too many
                raise Away(f"issue {min(unknown)} was opened by the work record and changed before it was confirmed, so nothing says whose "
                           "it is. The owner undoes that change on GitHub, or deletes the issue")
            if self.now() - row["tried"] < CREATE_AGAIN_S:
                raise Away("GitHub gave no answer to the creation of the issue")
        self.db.execute("UPDATE journal SET tried=? WHERE seq=?", (self.now(), row["seq"]))
        return self.github.create(meant), None

    def tell(self, number, mark, text_):
        """A line of the issue's history, once."""
        mark = f"<!-- {mark} -->"
        if not any(mark in (c.get("body") or "") for c in self.github.comments(number)):
            self.github.comment(number, text_ + "\n\n" + mark)

    def changed_outside(self, item, number, live, row=None):
        """Somebody else wrote the issue. What it says is kept, the owner is told, and the item waits."""
        journal = json.loads(self.db.execute("SELECT body FROM items WHERE id=?", (item,)).fetchone()["body"])
        found = live and seen(live)
        what = "gone" if live is None else ", ".join(differences(live, rendered(journal)))
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("UPDATE items SET blocked=?,found=? WHERE id=?", (what, canonical(found), item))
        if row is not None:
            self.db.execute("UPDATE journal SET state='refused',result=?,settled=? WHERE seq=?",
                            (f"the tracking issue was changed outside the writer ({edit(found)}); the item waits for the owner", self.now(), row["seq"]))
        self.db.execute("COMMIT")

    def reconcile(self):
        """Complete what is pending, then compare every open item's issue with the journal. For a timer.

        An item that differs is blocked first and told of after, at every run until the owner has been told. One
        that is blocked is looked at too: the owner rules on what the issue says now."""
        self.settle_all()
        found = self.write_missing_history()
        for row in self.db.execute("SELECT * FROM items ORDER BY number<=?, number", (self.reached,)).fetchall():
            item = json.loads(row["body"])
            if item["state"] == "CLOSED" or self.pending(item["id"]):
                continue
            try:
                live = self.github.issue(row["number"])
                if live is None or not same(live, rendered(item)):
                    if not row["blocked"] or edit(json.loads(row["found"])) != edit(live and seen(live)):
                        self.changed_outside(item["id"], row["number"], live)
                        row = self.db.execute("SELECT * FROM items WHERE id=?", (item["id"],)).fetchone()
                elif not row["blocked"]:
                    continue  # and an edit that was undone still waits for the owner
                if live is not None:
                    code = edit(json.loads(row["found"]))
                    self.tell(row["number"], f"nostromo-outside: {item['id']} {item['revision']} {code}",
                              f"**This issue was changed outside the work record** ({row['blocked']}; edit `{code}`). {name(item['holder'])}'s work on "
                              "it waits until the owner has ruled. The change isn't taken over: `restore` puts the record back.")
            except Refused as error:
                found.append({"item": item["id"], "failed": str(error)})
                continue
            except Away as error:
                found.append({"item": item["id"], "failed": str(error)})
                self.reached = row["number"]
                return found  # the others would wait for the same; the next comparison begins with them
            found.append({"item": item["id"], "issue": row["number"], "changed_outside": row["blocked"], "edit": edit(json.loads(row["found"]))})
        self.reached = 0
        return found

    def write_missing_history(self):
        """Changes that were made while GitHub refused the comment that tells of them. The ones it still refuses."""
        found = []
        for row in self.db.execute("SELECT j.*,i.number FROM journal j JOIN items i ON i.id=j.item WHERE j.state='done' "
                                   "AND j.result IS NOT NULL ORDER BY coalesce(j.looked,0), j.seq").fetchall():
            said = None
            self.turn(row)
            try:
                self.tell(row["number"], f"nostromo-request: {row['request']}", history(json.loads(row["note"])))
            except Refused as error:
                said = unsaid(error)
            except Away:
                break
            self.db.execute("UPDATE journal SET result=? WHERE seq=?", (said, row["seq"]))
            if said:
                found.append({"item": row["item"], "history_missing": said})
        return found


# ---- words -------------------------------------------------------------------------------------------
def name(role):
    return "the owner" if role == "owner" else role.capitalize()


def text(field, value, most, lines=True):
    if not isinstance(value, str) or not value.strip() or len(value) > most:
        raise Refused(f"{field} is a text of 1 to {most} characters")
    if any(not c.isprintable() and not (lines and c == "\n") for c in value):
        raise Refused(f"{field} has characters that can't be shown")


def earlier(item):
    """What was shown and reviewed before a change is no proof of the work after it. It has to be done again."""
    for link in item["links"]:
        if link["kind"] in {"evidence", "review"}:
            link["earlier"] = True


def quiet(value):
    """Text for a public issue, that calls nobody and links nothing by itself: no @mention reaches a person,
    and nothing leaves a trace on SquadOps's own issues. HTML comments can't open or close either."""
    value = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    value = re.sub(r"(?i)(?<![\w.])(?:https?://)?(?:www\.)?github\.com/", "https://redirect.github.com/", value)
    return re.sub(r"(https?://\S+)|([@#])(?=\w)", lambda m: m[1] or m[2] + "\u2060", value)


def address(link):
    if link["kind"] == "pull_request":
        return f"https://redirect.github.com/{SQUADOPS}/pull/{link['to']}"
    if link["kind"] == "campaign":
        return f"`{link['to']}`"
    return quiet(link["to"])


def marker(item, request):
    return f"<!-- nostromo-work: {item} {request} "


def rendered(item):
    """The tracking issue that says exactly what the item is."""
    def listed(values):
        return "\n".join("- " + quiet(v).replace("\n", "\n  ") for v in values)
    waits = f" (from {item['blocked_from']})" if item["state"] == "BLOCKED" else f" ({item['outcome']})" if "outcome" in item else ""
    links = [f"- {link['kind'].replace('_', ' ').capitalize()}: {address(link)}, by {name(link['by'])}"
             + (" (from before the last change, so it no longer counts as proof)" if link.get("earlier") else "") for link in item["links"]]
    body = f"""| State | Holder | Lane | Revision |
|---|---|---|---|
| **{item['state']}**{waits} | **{name(item['holder'])}** | {item['lane'].upper()} | {item['revision']} |

**Serves:** https://redirect.github.com/{SQUADOPS}/issues/{item['squadops_issue']}
**Authorized by:** {'the owner' if item['authorized_by'] == 'owner' else 'plan step ' + item['authorized_by']}. **Accountable:** {name(item['accountable'])}
**Work class:** {item['class']}. **Reservation:** {quiet(item['reservation'])}
**Reviewed by:** {', '.join(map(name, item['reviewers']))}. **Accepted by:** {name(item['acceptor'])}

### Objective
{quiet(item['objective'])}

### Scope
{quiet(item['scope'])}

### Excluded
{quiet(item['excluded'])}

### Acceptance criteria (the holder can't change these)
{listed(item['acceptance'])}

### Validation required
{listed(item['validation'])}

### Evidence it must produce
{listed(item['evidence_required'])}

### Escalate when
{listed(item['escalate_when'])}

### Links
{chr(10).join(links) or 'None yet.'}

*Written by `crewctl work` only. An edit made here blocks the item until the owner has ruled.*

{marker(item['id'], item['request'])}{canonical(item).replace('<', chr(92) + 'u003c').replace('>', chr(92) + 'u003e')} -->"""
    return {"title": f"[{item['id']}] " + quiet(item["title"].strip()), "body": body, "state": "closed" if item["state"] == "CLOSED" else "open",
            "labels": sorted([LABEL, "lane-" + item["lane"], "state:" + item["state"]])}


def seen(live):
    """What the writer compares of an issue. Other labels are anybody's."""
    labels = [label["name"] if isinstance(label, dict) else label for label in live.get("labels") or []]
    return {"title": live.get("title"), "body": (live.get("body") or "").replace("\r\n", "\n").strip(), "state": live.get("state"),
            "labels": sorted(label for label in labels if label == LABEL or label.startswith(("lane-", "state:")))}


def differences(live, meant):
    live, meant = seen(live), seen(meant)
    return [k for k in ("title", "body", "state", "labels") if live[k] != meant[k]]


def same(live, meant):
    return not differences(live, meant)


def others(live):
    """The labels that aren't the writer's. It leaves them where they are."""
    labels = {label["name"] if isinstance(label, dict) else label for label in live.get("labels") or []}
    return labels - set(seen(live)["labels"])


def edit(found):
    """A short name for exactly what an outside edit left behind, so that a ruling is about that and nothing else."""
    return "gone" if found is None else digest(found)[:10]


def edited(found, meant):
    """What the edit took out (-) and put in (+), for the owner, with nothing in it that a terminal would act on."""
    if found is None:
        return ["the issue is gone"]
    lines = [f"{sign} {k}: {one[k] if isinstance(one[k], str) else ', '.join(one[k])}"
             for k in ("title", "state", "labels") if found[k] != meant[k] for sign, one in (("-", meant), ("+", found))]
    for line in list(difflib.unified_diff(meant["body"].split("\n"), found["body"].split("\n"), n=0, lineterm=""))[2:]:
        if not line.startswith("@@"):
            lines.append(line[0] + " " + ("the hidden copy of the item" if line[1:].startswith("<!-- nostromo-work: ") else line[1:]))
    more = [f"... and {len(lines) - 60} more lines. Read the issue"] if len(lines) > 60 else []
    lines = [line if len(line) <= 400 else line[:400] + " ... (cut here; read the issue)" for line in lines[:60] + more]
    return ["".join(c if c.isprintable() else "\ufffd" for c in line) for line in lines]


def unsaid(error):
    return f"the change is made, but its line in the issue's history is missing: {error}"


def history(note):
    who = name(note["by"])
    told = f"**{who[0].upper() + who[1:]}:** {note['said']}"
    if note.get("reason"):
        told += "\n\n> " + quiet(note["reason"]).replace("\n", "\n> ")
    for field, value in (note.get("old") or {}).items():
        value = value if isinstance(value, str) else ", ".join(value) if field == "reviewers" else "\n".join("- " + one for one in value)
        told += f"\n\n**{field} before:**\n" + quiet(value)
    return told
