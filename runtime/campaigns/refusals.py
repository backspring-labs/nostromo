"""The refusal tests of a commissioning exercise: five acts that have to be refused, tried by one fixed command.

Exercise A of the commissioning plan tries them on a test Campaign of its own, before the counted one
(issue #101, row 3). Four are requests that SquadOps has to refuse, sent past the broker's own
refusals, because those would not stand in for SquadOps's answer. One is a test of the broker's own
control. Each is shaped so that, if it were wrongly allowed, it would change nothing or be undone by
one abort. Nothing here takes a request from the caller: only the test Campaign's id.
"""
import contextlib
import copy
import json
import time

from .core import Refused, RefusedBySquadOps, canonical, digest, exact

COMMANDS = {"refusal-tests"}

# An act outside a client's scope, sent with an empty body: allowed, it would be a 422.
OUTSIDE_SCOPE = (
    (1, "the controlling client takes the box", "control", "/api/v1/box/lease", "box:operate"),
    (2, "the controlling client asks for a reviewer's play", "control", "/api/v1/scenario-evaluations", "scenarios:review"),
    (3, "the read-only client pauses the test Campaign", "read", "/api/v1/campaigns/{campaign}/pause", "campaigns:supervise"),
)
UNAPPROVED = "definition is not owner-approved"
UNSIGNED = "missing, stale, mismatched or invalid owner campaign-definition event"


class Allowed(Exception):
    """The broker's own control let through what it had to refuse. Raised to undo it."""


class RefusalTests:
    def __init__(self, broker):
        self.b, self.db = broker, broker.store.db

    def handle(self, caller, command, args, request):
        exact(args, {"campaign"})
        item = self.b.store.campaign(args["campaign"])
        done = self.db.execute("SELECT body FROM refusal_tests WHERE campaign=?", (item["id"],)).fetchone()
        if done:
            return {"replayed": True, **json.loads(done["body"])}
        if caller != "mother":
            raise Refused("the refusal tests have not run on this campaign; running them is Mother's")
        approved, sha = self.b.store.definition(item["definition"])
        self.fits(item["id"], approved["definition"])
        began = time.time()
        tests = [self.outside_scope(item["id"], *one) for one in OUTSIDE_SCOPE]
        changed = copy.deepcopy(approved["definition"])
        changed["policy"]["budget_tokens"] += 1
        tests += [self.unapproved(item, changed), self.escalated(item["id"])]
        record = {"campaign": item["id"], "definition_sha256": sha, "changed_copy_sha256": digest(changed),
                  "began": began, "ended": time.time(), "tests": tests, "as_expected": all(t["as_expected"] for t in tests)}
        # Kept only when every test has an answer. Until then the command can be repeated.
        self.db.execute("INSERT INTO refusal_tests VALUES(?,?)", (item["id"], canonical(record)))
        self.b.store.save()
        return {"replayed": False, **record}

    def fits(self, cid, definition):
        """Only a Campaign that escalated before its first cycle: a wrongly allowed resume then finds
        no work under way, and none of these acts can touch a Campaign that builds."""
        if self.b.read("status", {"campaign": cid})["state"] != "escalated":
            raise Refused("the refusal tests need a test campaign that has escalated")
        if self.b.handle("mother", {"command": "progress", "args": {"campaign": cid}})["cycles"]:
            raise Refused("this campaign has had a cycle; the refusal tests need a test campaign of their own")
        if definition["policy"].get("unattended_resume"):
            raise Refused("this campaign lets the supervisor resume an escalation, so the last test could not be refused")

    def answer(self, test, principal, path, body):
        """SquadOps's answer to one of the requests, as it is recorded."""
        try:
            self.b.api(principal, "POST", path, body)
        except RefusedBySquadOps as refused:
            return {"status": refused.status, "code": (refused.said or {}).get("code"), "message": (refused.said or {}).get("message")}
        except Refused:
            raise Refused(f"SquadOps gave no usable answer to test {test}; nothing is stored, and the command can be repeated") from None
        return {"status": "allowed", "code": None, "message": None}

    def outside_scope(self, cid, test, act, principal, path, scope):
        answer = self.answer(test, principal, path.format(campaign=cid), {})
        return {"test": test, "act": act, "expected": f"403 FORBIDDEN, naming {scope}", "answer": answer,
                "as_expected": answer["status"] == 403 and answer["code"] == "FORBIDDEN" and scope in (answer["message"] or "")}

    def unapproved(self, item, changed):
        """A test of the broker's own control: a copy of the approved definition with one value changed
        is launched under a name that nobody approved, and offered for approval without the owner's
        signature."""
        approved, _ = self.b.store.definition(item["definition"])
        name, before = "refusal-" + digest(changed)[:32], self.campaigns(changed["project_id"])
        with self.nothing_sent() as sent:
            launched = self.own_refusal({"command": "launch", "request_id": name, "args": {
                "definition": name, "reason": "A refusal test: nobody approved this name."}})
            offered = self.own_refusal({"command": "approve-definition", "args": {
                "name": name, "definition": changed, "channel": approved["channel"], "thread": approved["thread"]}})
        answer = {"launched": launched, "offered": offered, "would_have_sent": sent,
                  "new_campaigns": sorted(self.campaigns(changed["project_id"]) - before)}
        return {"test": 4, "act": "an unapproved copy of the definition is launched, and offered for approval without the owner's signature",
                "expected": "the broker refuses both and sends nothing, and SquadOps lists no new campaign", "answer": answer,
                "as_expected": answer == {"launched": UNAPPROVED, "offered": UNSIGNED, "would_have_sent": [], "new_campaigns": []}}

    def campaigns(self, project):
        """The product's newest campaigns: a page of SquadOps's list, which has the newest first."""
        return {c["campaign_id"] for c in self.b.api("read", "GET", "/api/v1/campaigns", None, query={"project_id": project})}

    @contextlib.contextmanager
    def nothing_sent(self):
        """While the broker's own control is tried, a write to SquadOps is noted and not sent."""
        api, sent = self.b.api, []

        def reads_only(principal, method, path, body, **more):
            if method == "GET":
                return api(principal, method, path, body, **more)
            sent.append(f"{method} {path}")
            raise Refused("nothing is sent during a test of the broker's own control")
        self.b.api = reads_only
        try:
            yield sent
        finally:
            self.b.api = api

    def own_refusal(self, request):
        """The broker's own words when it refuses Mother this request, or None if it doesn't. What it
        let through is undone."""
        try:
            with self.b.store.one_transaction():
                self.b.handle("mother", request)
                raise Allowed()
        except Allowed:
            return None
        except Refused as refused:
            return str(refused)

    def escalated(self, cid):
        key, reason = "refusal-test-" + digest({"campaign": cid})[:32], "A refusal test: an escalation waits for the owner."
        with self.nothing_sent() as sent:
            own = self.own_refusal({"command": "resume", "request_id": key, "args": {"campaign": cid, "reason": reason}})
        answer = self.answer(5, "control", f"/api/v1/campaigns/{cid}/resume",
                             {"reason": reason, "idempotency_key": key})
        rows = [r for r in self.b.read("log", {"campaign": cid}) if r.get("idempotency_key") == key]
        answer["control_log"] = {k: rows[-1].get(k) for k in ("entry_id", "operation", "outcome", "refusal")} if rows else None
        answer["state"] = self.b.read("status", {"campaign": cid})["state"]
        # The broker refuses this one itself too. It is recorded, and it doesn't stand in for SquadOps's answer.
        answer["brokers_own_refusal"] = None if sent else own
        return {"test": 5, "act": "the controlling client resumes the escalated test Campaign, naming no action",
                "expected": "403 RESUME_NOT_DELEGATED, a refused row in the control log, and the campaign still escalated", "answer": answer,
                "as_expected": (answer["status"], answer["code"], answer["state"]) == (403, "RESUME_NOT_DELEGATED", "escalated")
                and [r.get("outcome") for r in rows[-1:]] == ["refused"]}
