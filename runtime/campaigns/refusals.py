"""The refusal tests of a commissioning exercise: five acts that have to be refused, tried by one fixed command.

Exercise A of the commissioning plan tries them on a test Campaign of its own, before the counted one
(issue #101, row 3). Four are requests that SquadOps has to refuse, sent past the broker's own
refusals, because those would not stand in for SquadOps's answer. One is a test of the broker's own
control. Each is shaped so that, if it were wrongly allowed, it would change nothing or be undone by
one abort. Nothing here takes a request from the caller: only the test Campaign's id.
"""
import contextlib
import copy
import functools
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
NO_ANSWER = "SquadOps gave no usable answer"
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
        stored = self.db.execute("SELECT body FROM refusal_tests WHERE campaign=?", (item["id"],)).fetchone()
        record = json.loads(stored["body"]) if stored else None
        if record and record["ended"]:
            return {"replayed": True, **record}
        if caller != "mother":
            raise Refused("the refusal tests on this campaign have begun and aren't finished; Mother repeats the command"
                          if record else "the refusal tests have not run on this campaign; running them is Mother's")
        approved, sha = self.b.store.definition(item["definition"])
        definition = approved["definition"]
        changed = copy.deepcopy(definition)
        changed["policy"]["budget_tokens"] += 1
        if record is None:
            unfit = self.unfit(item["id"], definition)
            if unfit:
                raise Refused(unfit)
            record = {"campaign": item["id"], "definition_sha256": sha, "changed_copy_sha256": digest(changed),
                      "began": time.time(), "ended": None, "tests": []}
        # Kept before the first request and after each answer. A run that was cut short goes on where it
        # stopped, so an answer is never asked for again, and a resume that was allowed is never lost.
        self.keep(record)
        steps = [functools.partial(self.outside_scope, record, definition, *one) for one in OUTSIDE_SCOPE]
        steps += [functools.partial(self.unapproved, item, changed), functools.partial(self.escalated, record, definition)]
        for step in steps[len(record["tests"]):]:
            record["tests"].append(step())
            self.keep(record)
        record.pop("asked", None)
        record.update(ended=time.time(), as_expected=all(t["as_expected"] for t in record["tests"]))
        self.keep(record)
        return {"replayed": False, **record}

    def keep(self, record):
        self.db.execute("INSERT OR REPLACE INTO refusal_tests VALUES(?,?)", (record["campaign"], canonical(record)))
        self.b.store.save()

    def unfit(self, cid, definition):
        """Why the tests can't be tried on this Campaign as it is now, or None. Only one that escalated
        before its first cycle fits: a wrongly allowed resume then finds no work under way, and none of
        these acts can touch a Campaign that builds. Nothing in SquadOps marks a test Campaign. One that
        has the crew's paid reviews is a real one."""
        if (definition.get("crew") or {}).get("automation"):
            return "this campaign has the crew's paid reviews; the refusal tests need a test campaign without them"
        if self.b.read("status", {"campaign": cid})["state"] != "escalated":
            return "the refusal tests need a test campaign that has escalated"
        if self.b.handle("mother", {"command": "progress", "args": {"campaign": cid}})["cycles"]:
            return "this campaign has had a cycle; the refusal tests need a test campaign of their own"
        if definition["policy"].get("unattended_resume"):
            return "this campaign lets the supervisor resume an escalation, so the last test could not be refused"
        return None

    def held(self, record, definition, test):
        """Asked right before each request is sent, because a run can go on long after it began: None if the
        Campaign still fits. The first time that it doesn't ends the sending for good, also in a later run
        and also if the Campaign fits again by then: that is kept, and it is this test's answer and that of
        every one after it. A look at the Campaign that fails settles nothing, and is made again."""
        if not record.get("unfit"):
            unfit = self.unfit(record["campaign"], definition)
            if unfit is None:
                record["asked"] = test
                self.keep(record)
                return None
            record["unfit"] = {"before_test": test, "why": unfit}
            self.keep(record)
        # "lost": the same request was sent in an earlier run and had no usable answer.
        return {"status": "lost" if record.get("asked") == test else "not sent", "code": None, "message": record["unfit"]["why"]}

    def answer(self, test, principal, path, body):
        """SquadOps's answer to one of the requests, as it is recorded. A sign-in that failed, a limit
        or a fault of SquadOps's own says nothing about the act, so it is no answer."""
        try:
            self.b.api(principal, "POST", path, body)
        except RefusedBySquadOps as refused:
            if refused.status not in {401, 429} and refused.status < 500:
                return {"status": refused.status, "code": (refused.said or {}).get("code"), "message": (refused.said or {}).get("message")}
            raise Refused(f"{NO_ANSWER} to test {test} (HTTP {refused.status}); the command can be repeated") from None
        except Refused:
            raise Refused(f"{NO_ANSWER} to test {test}; the command can be repeated") from None
        return {"status": "allowed", "code": None, "message": None}

    def outside_scope(self, record, definition, test, act, principal, path, scope):
        answer = (self.held(record, definition, test)
                  or self.answer(test, principal, path.format(campaign=record["campaign"]), {}))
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

    def escalated(self, record, definition):
        cid = record["campaign"]
        key, reason = "refusal-test-" + digest({"campaign": cid})[:32], "A refusal test: an escalation waits for the owner."
        with self.nothing_sent() as sent:
            own = self.own_refusal({"command": "resume", "request_id": key, "args": {"campaign": cid, "reason": reason}})
        # The control log says what became of a request whose answer was lost, now or in an earlier run.
        # It is read first, so a resume that SquadOps has already ruled on is not sent again.
        rows, lost = self.rows(cid, key), {"status": "lost", "code": None, "message": None}
        state = self.b.read("status", {"campaign": cid})["state"]
        answer = lost if rows else self.held(record, definition, 5)
        if answer is None:
            try:
                answer = self.answer(5, "control", f"/api/v1/campaigns/{cid}/resume", {"reason": reason, "idempotency_key": key})
            except Refused:
                if not self.rows(cid, key):
                    raise
                answer = lost
            rows, state = self.rows(cid, key), self.b.read("status", {"campaign": cid})["state"]
        # The broker refuses this one itself too. It is recorded, and it doesn't stand in for SquadOps's answer.
        answer = {**answer, "control_log": rows, "state": state, "brokers_own_refusal": None if sent else own}
        refused = answer["status"] == "lost" or (answer["status"], answer["code"]) == (403, "RESUME_NOT_DELEGATED")
        return {"test": 5, "act": "the controlling client resumes the escalated test Campaign, naming no action",
                "expected": "403 RESUME_NOT_DELEGATED, refused in the control log, and the campaign still escalated", "answer": answer,
                "as_expected": refused and state == "escalated" and bool(rows) and
                all((r["outcome"], r["refusal"]) == ("refused", "resume_not_delegated") for r in rows)}

    def rows(self, cid, key):
        """Every row of the control log that this request left."""
        return [{k: r.get(k) for k in ("entry_id", "operation", "outcome", "refusal")}
                for r in self.b.read("log", {"campaign": cid}) if r.get("idempotency_key") == key]
