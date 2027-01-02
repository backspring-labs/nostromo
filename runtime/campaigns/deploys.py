"""SquadOps's deployments, asked for by the crew (SIP-0119 there, D-N26 here).

SquadOps's deploy service takes a revision and an action, never a command, and makes every check of its own: the
owner's authorization, live Campaigns, the backup, and that nobody verifies what the same client asked for. Here is
only what it can't know: which role may ask for what, that the crew deploys `next` alone, and where its result is told.
"""
import json
import re
import time
from datetime import datetime

from .core import NotSent, Refused, RefusedBySquadOps, SIGN_IN_AWAY, canonical, digest, exact, identifier

# One role for each act, never two. If Lambert can't request deploys, a reviewed pull request gives that to Parker here (D-N26).
ASKS = {"deploy-request": "lambert", "deploy-rollback": "mother", "deploy-verify": "brett"}
ACTIONS = {"deploy-request": "deploy", "deploy-rollback": "rollback"}
# SquadOps keeps whoever asks apart from whoever verifies by the client, so the two never share one.
CLIENTS = {"deploy-request": "deploy", "deploy-rollback": "deploy", "deploy-verify": "verify"}
COMMANDS = {*ASKS, "deploy-current", "deploy-record", "deploy-tracked", "deploy-unanswered"}
SAFE_TO_REPEAT = "Send it again with the same request id: SquadOps takes that as the same request, so nothing is done twice"


def record_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"dpl_[0-9a-f]{12}", value):
        raise Refused("a deploy record is named dpl_ and twelve hexadecimal digits")
    return value


def revision(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        raise Refused("a revision is the full commit id, forty hexadecimal digits")
    return value


def seen(record):
    """What the crew needs of a record. People's names, the scripts' output and image ids stay out."""
    read = record.get("verification")
    return {"record": record["record_id"],
            **{k: record.get(k) for k in ("kind", "revision", "state", "refusal", "said", "found", "leaves", "requested_at")},
            "steps": [{k: s.get(k) for k in ("step", "result", "started_at", "overdue_at", "ended_at")}
                      for s in record.get("steps") or []],
            "verification": read and {"result": read["result"], "at": read["at"],
                                      "not_ok": [r for r in read["readings"] if not r.get("ok")]}}


def requested(record):
    """When SquadOps took a request, by its own clock, which is this host's."""
    return datetime.fromisoformat(record["requested_at"]).timestamp()


def shown(attempts, **more):
    """A request without an answer, by its attempts, oldest first."""
    last = attempts[-1]
    return {"by": last["caller"], **{k: last[k] for k in ("id", "action", "revision", "channel", "thread", "sent")},
            "attempts": len(attempts), "refused": 0, "said": None, "unsure": None, **more}


def refusal(error):
    """SquadOps's own words. A request holds a commit, a record and a key, so they can repeat nothing private."""
    told = error.said or {}
    names = {"refusal": "reason", "record_id": "record", "would_return_to": "a rollback returns to", "backup": "backup"}
    more = "; ".join(f"{names[k]}: {v}" for k, v in (told.get("deploy") or {}).items())
    return f"SquadOps refused (HTTP {error.status}): {told.get('message') or 'it gave no reason'}" + (f" ({more})" if more else "")


class Deploys:
    def __init__(self, broker):
        self.b, self.db = broker, broker.store.db

    def handle(self, caller, command, args, request):
        if command == "deploy-tracked":
            # For the watcher: what the crew asked for, newest first as SquadOps took it. An answer that comes late,
            # to a request sent again, puts nothing old in front of what came after it.
            exact(args, set())
            return [dict(row) for row in self.db.execute("SELECT * FROM deploys ORDER BY asked DESC")]
        if command == "deploy-unanswered":
            exact(args, set())
            return {**self.unanswered(), "unheard": [dict(row) for row in self.db.execute(
                "SELECT * FROM deploys_unheard WHERE at>? ORDER BY at", (time.time() - 86400,))]}
        if not {"deploy", "verify"} <= set(self.b.policy.get("clients", {})):
            raise Refused("the crew can't deploy SquadOps yet: the owner has to create its two logins first")
        if command == "deploy-current":
            exact(args, set())
            return self.b.api("verify", "GET", "/api/v1/deploys/current", None)
        if command == "deploy-record":
            exact(args, {"record"})
            return seen(self.b.api("verify", "GET", "/api/v1/deploys/" + record_id(args["record"]), None))
        return self.ask(caller, command, args, request)

    def ask(self, caller, command, args, request):
        if caller != ASKS[command]:
            raise Refused(f"{command} belongs to {ASKS[command].capitalize()}")
        rid = identifier(request.get("request_id"))
        if command == "deploy-verify":
            exact(args, {"record"})
            path, body = f"/api/v1/deploys/{record_id(args['record'])}/verifications", {}
        else:
            exact(args, {"revision", "reason"})
            if not isinstance(args["reason"], str) or not args["reason"].strip():
                raise Refused("reason is required")
            path, body = "/api/v1/deploys", {"action": ACTIONS[command], "revision": revision(args["revision"]),
                                             "idempotency_key": digest(rid)}
        fingerprint = digest({"caller": caller, "command": command, "args": args})
        old = self.db.execute("SELECT * FROM receipts WHERE id=?", (rid,)).fetchone()
        if old:
            if old["caller"] != caller or old["hash"] != fingerprint:
                raise Refused("request id already binds different content")
            if old["state"] == "done":
                record = json.loads(old["result"])
                self.b.heard = lambda: self.heard(rid, record if command == "deploy-verify" else None)
                return {"replayed": True, "result": record}
            if old["state"] == "refused":
                self.b.heard = lambda: self.heard(rid)
                raise Refused(json.loads(old["result"]) + ". A new attempt needs a new request id")
        # SquadOps takes main as well. What the crew deploys is `next` only, whoever authorized it. A request sent again
        # is asked too: the first one may never have arrived, and the commit may have left `next` since.
        if command == "deploy-request" and not self.b.api.on_next(args["revision"]):
            raise Refused("SquadOps's branch `next` doesn't hold this commit, and the crew deploys nothing else"
                          + (". The first request may have arrived all the same: read deploy-current" if old else ""))
        if old:  # The answer was lost. Its decision was checked before the receipt was written.
            place = json.loads(old["result"])
        else:
            event = request.get("decision_event")
            self.b.verify_event(event, caller, "squadops-deploy", {"command": command, "args": args, "request_id": rid})
            place = self.place(event)
            self.db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?)",
                            (rid, caller, fingerprint, "pending", canonical(place), time.time()))
        # Written before it is sent: whatever stops the answer, `unanswered` finds out what became of it.
        attempt, sent = None, time.time()
        if command != "deploy-verify":
            attempt = self.db.execute(
                "INSERT INTO deploy_attempts(id,caller,action,revision,channel,thread,sent) VALUES(?,?,?,?,?,?,?)",
                (rid, caller, ACTIONS[command], args["revision"], *place, sent)).lastrowid
        self.b.store.save()
        self.b.heard = lambda: self.heard(rid)
        try:
            record = self.send(command, rid, attempt, path, body)
        except Refused as error:
            # An attempt that stays open is looked for. Of any other refusal nobody else knows, until the role has read it.
            if not self.db.execute("SELECT 1 FROM deploy_attempts WHERE id=? AND ended IS NULL", (rid,)).fetchone():
                self.db.execute("INSERT OR REPLACE INTO deploys_unheard VALUES(?,?,?,?,?,?,?,?)",
                                (rid, caller, ACTIONS.get(command, "verification"), args.get("revision") or args["record"], *place,
                                 str(error), time.time()))
                self.b.store.save()
            raise
        if command == "deploy-verify":
            self.b.heard = lambda: self.heard(rid, record)
        elif record["state"] == "refused":  # by a check that had ended before the answer was written
            self.b.heard = lambda: self.heard(rid, record)
            self.follow(ACTIONS[command], record, place)  # until SquadOps has given its box back
            self.refuse(rid, "SquadOps refused: " + str(record["said"]), record["record"])
        elif record["state"] != "verified":
            self.follow(ACTIONS[command], record, place)
        self.db.execute("UPDATE receipts SET state='done', result=? WHERE id=?", (canonical(record), rid))
        # SquadOps answers a request for what is verified and in service already with the record of that, whoever asked for it.
        # So the record isn't this request's for certain, and another one whose answer got lost may have made it.
        its_own = record["state"] != "verified" or requested(record) >= sent
        self.answered(rid, record["record"] if its_own else None)
        return {"replayed": False, "result": record}

    def send(self, command, rid, attempt, path, body):
        try:
            return seen(self.b.api(CLIENTS[command], "POST", path, body))
        except NotSent as error:
            self.forget(attempt)  # nothing of it ever left here, and the role is told so now
            raise Refused(f"{error}. Send it again with the same request id" if str(error) == SIGN_IN_AWAY else
                          f"{error}. Nothing was sent to SquadOps") from None
        except RefusedBySquadOps as error:
            its_own = (error.said or {}).get("deploy")  # of its deploy service, which had looked for an earlier attempt first
            if error.status >= 500:
                if its_own:  # so the role has its answer
                    self.answered(rid)
                raise Refused(f"{refusal(error)}. {SAFE_TO_REPEAT}") from None
            if not its_own and self.db.execute("SELECT 1 FROM deploy_attempts WHERE id=? AND ended IS NULL AND n!=?",
                                               (rid, attempt)).fetchone():
                self.forget(attempt)
                raise Refused(f"{refusal(error)}. An earlier attempt got no answer and may have arrived: its result is told in "
                              "the thread") from None
            self.refuse(rid, refusal(error))
        except Refused:
            raise Refused(f"SquadOps's answer didn't arrive. {SAFE_TO_REPEAT}") from None

    def heard(self, rid, record=None):
        """The role says that it has read the answer, so the watcher doesn't tell it again. Until then it counts as lost.
        `record`: how it ended, when the answer said that."""
        self.db.execute("DELETE FROM deploys_unheard WHERE id=?", (rid,))
        if record:
            self.db.execute("UPDATE deploys SET heard=? WHERE record=?", (record["state"], record["record"]))
        self.b.store.save()

    def refuse(self, rid, text, record=None):
        self.db.execute("UPDATE receipts SET state='refused', result=? WHERE id=?", (canonical(text), rid))
        self.answered(rid, record)
        raise Refused(text) from None

    def follow(self, action, record, place):
        self.db.execute("INSERT OR IGNORE INTO deploys VALUES(?,?,?,?,?,?,NULL)",
                        (record["record"], action, record["revision"], *place, requested(record)))

    def forget(self, attempt):
        self.db.execute("DELETE FROM deploy_attempts WHERE n=?", (attempt,))
        self.b.store.save()

    def answered(self, rid, record=None):
        """An answer to the last attempt settles every earlier one: SquadOps looks for a request's own record first."""
        now = time.time()
        self.db.execute("UPDATE deploy_attempts SET heard=?, record=? WHERE n=(SELECT max(n) FROM deploy_attempts WHERE id=? AND ended IS NULL)",
                        (now, record, rid))
        self.db.execute("UPDATE deploy_attempts SET ended=? WHERE id=? AND ended IS NULL", (now, rid))
        self.b.store.save()

    def unanswered(self):
        """The requests of the last day whose answer never came, once each has been looked for in SquadOps's own list.

        SquadOps shows no request's key, so a record is told apart by its act, its commit and when it was asked for:
        - One that began is followed from here on like any other. It is a request's own if no other could have made it.
        - Every attempt that SquadOps refuses leaves a record. So a request was refused once all of its attempts are.
        - What could be more than one request's is nobody's: it is followed, and the owner is told that it is unclear.
        Nothing is sent again: that stays with the role.
        """
        now = time.time()
        rows = [dict(row) for row in self.db.execute("SELECT * FROM deploy_attempts WHERE sent>? ORDER BY n", (now - 86400,))]
        waiting = [a for a in rows if a["ended"] is None]
        settled = [a for a in rows if a["ended"] and a["heard"] is None]  # by the answer to a later attempt
        if not waiting and not any(a["sent"] > now - 3600 for a in settled):  # by then none is still on its way
            return {"read": True, "requests": []}
        requests = {}
        for attempt in waiting:
            requests.setdefault(attempt["id"], []).append(attempt)
        try:
            records = self.b.api("verify", "GET", "/api/v1/deploys", None)["deploys"]
            ours = self.b.policy["clients"]["deploy"]["client_id"]
            records = sorted((r for r in records if r["requested_by"]["client"] == ours), key=requested)
        except (Refused, KeyError, TypeError, ValueError):
            return {"read": False, "requests": [shown(attempts) for attempts in requests.values()]}
        # An attempt can reach SquadOps after the next one was refused, and begin. But no request has two records that stand.
        standing = {r["record_id"] for r in records if r["state"] != "refused"}
        begun = {a["id"] for a in rows if a["record"] in standing}
        late = {a["n"] for a in settled if a["sent"] > now - 3600 and a["id"] not in begun}
        records = self.unclaimed(records, rows)

        def whose(record):
            """An attempt of each request that could have made this record."""
            return {a["id"]: a for a in settled + waiting if not a["record"] and self.made(a, record)
                    and (record["state"] == "refused" or not a["ended"] or a["n"] in late)}
        for record in records:
            could, began = whose(record), record["state"] != "refused"
            if not could:
                continue
            # A request makes one record that begins, never two. So with a second one it's unclear which is its own.
            if len(could) > 1 or began and any(other is not record and other["state"] != "refused" and whose(other).keys() == could.keys()
                                               for other in records):
                if began:
                    first = min(could.values(), key=lambda a: a["n"])
                    self.follow(first["action"], seen(record), (first["channel"], first["thread"]))
                for attempt in waiting:
                    if attempt["id"] in could:
                        attempt["unsure"] = " ".join(dict.fromkeys([*(attempt["unsure"] or "").split(), record["record_id"]]))
                        self.db.execute("UPDATE deploy_attempts SET unsure=? WHERE n=?", (attempt["unsure"], attempt["n"]))
                continue
            [(rid, attempt)] = could.items()
            if not began:
                attempt.update(record=record["record_id"], said=record["said"])
            elif rid in requests:
                self.settle(requests.pop(rid), seen(record))
                waiting = [a for a in waiting if a["id"] != rid]
            else:  # a late one, and its role was told of a refusal
                self.follow(attempt["action"], seen(record), (attempt["channel"], attempt["thread"]))
        left = []
        answers = {row["record"] for row in self.db.execute("SELECT record FROM deploy_attempts WHERE record IS NOT NULL")}
        for attempts in requests.values():
            refused = [a for a in attempts if a["record"]]
            # Unclear no longer, once the other request was answered with that record.
            unsure = next((r for a in attempts for r in (a["unsure"] or "").split() if r not in answers), None)
            if len(refused) == len(attempts):
                self.settle(attempts, seen(next(r for r in records if r["record_id"] == refused[-1]["record"])))
            else:
                left.append(shown(attempts, refused=len(refused), said=refused[-1]["said"] if refused else None, unsure=unsure))
        self.b.store.save()
        return {"read": True, "requests": left}

    def settle(self, attempts, record):
        """The answer that never came, written down as if it had."""
        rid = attempts[0]["id"]
        self.follow(attempts[0]["action"], record, (attempts[0]["channel"], attempts[0]["thread"]))
        for attempt in attempts:
            self.db.execute("UPDATE deploy_attempts SET record=? WHERE n=?", (attempt["record"], attempt["n"]))
        state, result = (("refused", "SquadOps refused: " + str(record["said"])) if record["state"] == "refused" else ("done", record))
        self.db.execute("UPDATE receipts SET state=?, result=? WHERE id=?", (state, canonical(result), rid))
        self.answered(rid, record["record"])

    def unclaimed(self, records, rows):
        """The records that no answer of ours accounts for.

        SquadOps's refusal often names another record than its own: the one that is in the way. So a refused attempt claims
        the record that SquadOps wrote between its sending and its answer. The broker sends one request at a time.
        """
        known = {row["record"] for table in ("deploys", "deploy_attempts")
                 for row in self.db.execute(f"SELECT record FROM {table} WHERE record IS NOT NULL")}
        left = [r for r in records if r["record_id"] not in known]
        for attempt in rows:
            if attempt["heard"] and not attempt["record"]:
                own = next((r for r in left if r["state"] == "refused" and self.made(attempt, r)), None)
                if own:
                    left.remove(own)
        return left

    @staticmethod
    def made(attempt, record):
        """Whether it could have. One that is settled can't have been refused later, but it can still have begun."""
        return ((record["kind"], record["revision"]) == (attempt["action"], attempt["revision"]) and attempt["sent"] <= requested(record)
                and (record["state"] != "refused" or not attempt["ended"] or requested(record) <= attempt["ended"]))

    @staticmethod
    def place(event):
        """The channel and the thread of the signed request, where its result is told."""
        tags = event["tags"]
        channel = next(t[1] for t in tags if len(t) == 2 and t[0] == "h")  # the one that the signature's check allowed
        for marker in ("root", "reply"):
            for t in tags:
                if len(t) >= 4 and t[0] == "e" and t[3] == marker:
                    return [channel, t[1]]
        return [channel, event["id"]]
