"""SquadOps's deployments, asked for by the crew (SIP-0119 there, D-N26 here).

SquadOps's deploy service takes a revision and an action, never a command, and makes every check of its own: the
owner's authorization, live Campaigns, the backup, and that nobody verifies what the same client asked for. Here is
only what it can't know: which role may ask for what, that the crew deploys `next` alone, and where its result is told.
"""
import json
import re
import time
from datetime import datetime

from .core import Refused, RefusedBySquadOps, SIGN_IN_AWAY, canonical, digest, exact, identifier

# One role for each act, never two. If Lambert can't request deploys, a reviewed pull request gives that to Parker here (D-N26).
ASKS = {"deploy-request": "lambert", "deploy-rollback": "mother", "deploy-verify": "brett"}
ACTIONS = {"deploy-request": "deploy", "deploy-rollback": "rollback"}
# SquadOps keeps whoever asks apart from whoever verifies by the client, so the two never share one.
CLIENTS = {"deploy-request": "deploy", "deploy-rollback": "deploy", "deploy-verify": "verify"}
COMMANDS = {*ASKS, "deploy-current", "deploy-record", "deploy-tracked"}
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
                return {"replayed": True, "result": json.loads(old["result"])}
            if old["state"] == "refused":
                raise Refused(json.loads(old["result"]) + ". A new attempt needs a new request id")
            # The answer was lost. Its decision was checked before the receipt was written.
            place = json.loads(old["result"])
        else:
            event = request.get("decision_event")
            self.b.verify_event(event, caller, "squadops-deploy", {"command": command, "args": args, "request_id": rid})
            place = self.place(event)
        # SquadOps takes main as well. What the crew deploys is `next` only, whoever authorized it. A request sent again
        # is asked too: the first one may never have arrived, and the commit may have left `next` since.
        if command == "deploy-request" and not self.b.api.on_next(args["revision"]):
            raise Refused("SquadOps's branch `next` doesn't hold this commit, and the crew deploys nothing else"
                          + (". The first request may have arrived all the same: read deploy-current" if old else ""))
        if not old:
            self.db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?)",
                            (rid, caller, fingerprint, "pending", canonical(place), time.time()))
            self.b.store.save()
        try:
            record = seen(self.b.api(CLIENTS[command], "POST", path, body))
        except RefusedBySquadOps as error:
            if error.status >= 500:
                raise Refused(f"{refusal(error)}. {SAFE_TO_REPEAT}") from None
            self.refuse(rid, refusal(error))
        except Refused as error:
            if str(error) == SIGN_IN_AWAY:
                raise Refused(f"{error}. Send it again with the same request id") from None
            raise Refused(f"SquadOps's answer didn't arrive. {SAFE_TO_REPEAT}") from None
        if record["state"] == "refused":  # by a check that had ended before the answer was written
            self.refuse(rid, "SquadOps refused: " + str(record["said"]))
        if command != "deploy-verify" and record["state"] != "verified":
            self.db.execute("INSERT OR REPLACE INTO deploys VALUES(?,?,?,?,?,?)",
                            (record["record"], ACTIONS[command], record["revision"], *place,
                             datetime.fromisoformat(record["requested_at"]).timestamp()))
        self.db.execute("UPDATE receipts SET state='done', result=? WHERE id=?", (canonical(record), rid))
        self.b.store.save()
        return {"replayed": False, "result": record}

    def refuse(self, rid, text):
        self.db.execute("UPDATE receipts SET state='refused', result=? WHERE id=?", (canonical(text), rid))
        self.b.store.save()
        raise Refused(text) from None

    @staticmethod
    def place(event):
        """The channel and the thread of the signed request, where its result is told."""
        tags = event["tags"]
        channel = next(t[1] for t in tags if len(t) >= 2 and t[0] == "h")
        for marker in ("root", "reply"):
            for t in tags:
                if len(t) >= 4 and t[0] == "e" and t[3] == marker:
                    return [channel, t[1]]
        return [channel, event["id"]]
