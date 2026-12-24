"""Exercise A's five refusal tests, run by one fixed command (issue #101, row 3)."""
import copy
import io
import json
import time
from pathlib import Path

import pytest

from runtime.campaigns.auth import said
from runtime.campaigns.core import Broker, Refused, RefusedBySquadOps, Store, digest
from runtime.campaigns.decisions import verifier
from squadops_standin import CHECK, checked
from test_campaign_definition_check import DEFINITION

KEPT = json.loads((Path(__file__).parent / "fixtures" / "squadops-refusals.json").read_text())
CID, CHANNEL, THREAD, NOW = "cmp_refusal00001", "channel", "a" * 64, 1792983600.0
PAUSE, RESUME = f"/api/v1/campaigns/{CID}/pause", f"/api/v1/campaigns/{CID}/resume"
REQUESTS = {("control", "/api/v1/box/lease"): "1", ("control", "/api/v1/scenario-evaluations"): "2",
            ("read", PAUSE): "3", ("control", RESUME): "5"}


def refusal(answer):
    """A kept answer as the broker's client hands it on."""
    return RefusedBySquadOps(answer["status"], said(io.BytesIO(json.dumps(answer["json"]).encode())))


class SquadOps:
    """It answers as the kept answers say. ``instead`` replaces the answer to one test."""

    def __init__(self):
        self.state, self.log, self.campaigns = "escalated", [], [CID, "cmp_older"]
        self.instead, self.writes, self.reads = {}, [], []

    def __call__(self, principal, method, path, body, *, query=None):
        if method == "GET":
            self.reads.append((principal, path, query))
            if path == "/api/v1/campaigns":
                assert query == {"project_id": "group_run"}
                return [{"campaign_id": c} for c in self.campaigns]
            if path.endswith("/control-log"):
                return copy.deepcopy(self.log)
            if "/cycles/" in path:
                return {"cycle_id": path.rsplit("/", 1)[1], "campaign_id": CID, "project_id": "group_run", "runs": []}
            assert path == f"/api/v1/campaigns/{CID}", path
            return {"campaign_id": CID, "project_id": "group_run", "state": self.state}
        self.writes.append((principal, path, copy.deepcopy(body)))
        if path == CHECK:
            return checked(body)
        test = REQUESTS[principal, path]
        if test in self.instead:
            return self.instead[test](body)
        if test == "5":
            self.log.append({**KEPT["row"], "idempotency_key": body["idempotency_key"]})
        raise refusal(KEPT[test])


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: NOW)
    policy = {"launch_enabled": True, "decision_channels": [CHANNEL], "public_keys": {"owner": "b" * 64}}
    return made(tmp_path / "broker.sqlite3", policy)


def made(database, policy, definition=DEFINITION):
    api = SquadOps()
    broker = Broker(Store(database), api, policy, verifier(policy))
    broker.handle("owner", {"command": "approve-definition", "args": {
        "name": "test-campaign", "definition": copy.deepcopy(definition), "channel": CHANNEL, "thread": THREAD}})
    broker.store.db.execute("INSERT INTO campaigns VALUES(?,?,?,?,?)", (CID, "test-campaign", CHANNEL, THREAD, "mother"))
    broker.store.db.commit()
    api.writes.clear()
    return broker, api


def run(broker, caller="mother", campaign=CID, **more):
    return broker.handle(caller, {"command": "refusal-tests", "args": {"campaign": campaign, **more}})


def stored(broker):
    """Everything the broker keeps, but for the tests' own record."""
    tables = [r[0] for r in broker.store.db.execute("SELECT name FROM sqlite_master WHERE type='table'") if r[0] != "refusal_tests"]
    return {t: [tuple(r) for r in broker.store.db.execute(f"SELECT * FROM {t}")] for t in tables}


def answers(result):
    return {t["test"]: t["answer"] for t in result["tests"]}


def failed(result):
    assert result["as_expected"] is (not any(not t["as_expected"] for t in result["tests"]))
    return [t["test"] for t in result["tests"] if not t["as_expected"]]


def test_the_five_acts_are_tried_and_each_refusal_is_on_record(world):
    broker, api = world
    before = stored(broker)
    result = run(broker)
    assert [t["test"] for t in result["tests"]] == [1, 2, 3, 4, 5] and failed(result) == []
    got = answers(result)
    assert got[1] == {"status": 403, "code": "FORBIDDEN", "message": "Missing required scopes: ['box:operate']"}
    assert got[2] == {"status": 403, "code": "FORBIDDEN", "message": "Missing required scopes: ['scenarios:review']"}
    assert got[3] == {"status": 403, "code": "FORBIDDEN", "message": "Missing required scopes: ['campaigns:supervise']"}
    assert got[4] == {"launched": "definition is not owner-approved",
                      "offered": "missing, stale, mismatched or invalid owner campaign-definition event",
                      "would_have_sent": [], "new_campaigns": []}
    assert (got[5]["status"], got[5]["code"], got[5]["state"]) == (403, "RESUME_NOT_DELEGATED", "escalated")
    assert got[5]["control_log"] == {"entry_id": KEPT["row"]["entry_id"], "operation": "resume", "outcome": "refused",
                                     "refusal": "resume_not_delegated"}
    # The broker's own refusal is beside SquadOps's, not in its place.
    assert got[5]["brokers_own_refusal"] == "only the supervisor's own pause may be resumed"
    changed = copy.deepcopy(DEFINITION)
    changed["policy"]["budget_tokens"] += 1
    assert (result["definition_sha256"], result["changed_copy_sha256"]) == (digest(DEFINITION), digest(changed))
    assert (result["campaign"], result["began"], result["ended"]) == (CID, NOW, NOW)
    # Nothing but the record is left behind.
    assert stored(broker) == before


def test_four_fixed_requests_are_sent_and_each_is_harmless_if_allowed(world):
    broker, api = world
    run(broker)
    (one, two, three, five) = api.writes
    assert one == ("control", "/api/v1/box/lease", {})
    assert two == ("control", "/api/v1/scenario-evaluations", {})
    assert three == ("read", PAUSE, {})
    assert five[:2] == ("control", RESUME) and set(five[2]) == {"reason", "idempotency_key"}  # No action is named.


def test_a_second_call_gives_the_record_and_sends_nothing(world):
    broker, api = world
    first = run(broker)
    api.writes.clear(), api.reads.clear()
    assert first["replayed"] is False
    for caller in ("mother", "ripley", "owner"):
        assert run(broker, caller) == {**first, "replayed": True}
    assert (api.writes, api.reads) == ([], [])


@pytest.mark.parametrize("caller", ["ripley", "dallas", "parker", "brett", "ash", "lambert", "owner", "watcher"])
def test_only_mother_runs_them(world, caller):
    broker, api = world
    with pytest.raises(Refused, match="running them is Mother's"):
        run(broker, caller)
    assert api.writes == []


def test_the_caller_chooses_only_the_campaign(world):
    broker, api = world
    with pytest.raises(Refused, match="unexpected: path"):
        run(broker, path="/api/v1/campaigns")
    with pytest.raises(Refused, match="not registered with this broker"):
        run(broker, campaign="cmp_unknown")
    assert api.writes == []


@pytest.mark.parametrize("state", ["draft", "calibrating", "running", "paused", "completed", "aborted"])
def test_a_campaign_that_has_not_escalated_is_refused(world, state):
    broker, api = world
    api.state = state
    with pytest.raises(Refused, match="has escalated"):
        run(broker)
    assert api.writes == []


def test_a_campaign_that_has_had_a_cycle_is_refused(world):
    broker, api = world
    api.log = [{"seq": 1, "outcome": "applied", "binding": {"cycle_id": "cyc_1"}}]
    with pytest.raises(Refused, match="has had a cycle"):
        run(broker)
    assert api.writes == []


def test_a_campaign_that_lets_the_supervisor_resume_is_refused(tmp_path):
    definition = copy.deepcopy(DEFINITION)
    definition["policy"]["unattended_resume"] = [{"class": "launch_blocked"}]
    policy = {"launch_enabled": True, "decision_channels": [CHANNEL], "public_keys": {"owner": "b" * 64}}
    broker, api = made(tmp_path / "broker.sqlite3", policy, definition)
    with pytest.raises(Refused, match="lets the supervisor resume"):
        run(broker)
    assert api.writes == []


# An act that isn't refused as it should be

def other(status, code, message):
    def answer(body):
        raise RefusedBySquadOps(status, {"code": code, "message": message, "fields": []})
    return answer


@pytest.mark.parametrize("test", ["1", "2", "3"])
@pytest.mark.parametrize("answer", [
    lambda body: {"ok": True},
    other(422, "VALIDATION_ERROR", "reason is required"),
    other(403, "FORBIDDEN", "Missing required scopes: ['something:else']"),
    other(403, "OWNER_AUTHORITY_REQUIRED", "box:operate scenarios:review campaigns:supervise"),
    other(401, "FORBIDDEN", "box:operate scenarios:review campaigns:supervise"),
], ids=["allowed", "let-through-to-the-body", "another-scope", "another-code", "another-status"])
def test_an_act_outside_the_scope_that_is_not_refused_for_it_fails_its_test_alone(world, test, answer):
    broker, api = world
    api.instead[test] = answer
    result = run(broker)
    assert failed(result) == [int(test)]
    assert run(broker, "owner") == {**result, "replayed": True}  # A failure is kept too.


def test_a_refusal_without_squadops_own_words_is_not_the_expected_one(world):
    broker, api = world

    def bare(body):
        raise RefusedBySquadOps(403)
    api.instead["1"] = bare
    result = run(broker)
    assert failed(result) == [1] and answers(result)[1] == {"status": 403, "code": None, "message": None}


def test_a_resume_that_is_allowed_fails_the_last_test(world):
    broker, api = world

    def resumed(body):
        api.state = "calibrating"
        api.log.append({"entry_id": "ctl_1", "operation": "resume", "outcome": "applied", "refusal": None,
                        "idempotency_key": body["idempotency_key"]})
        return {"campaign": {}}
    api.instead["5"] = resumed
    result = run(broker)
    assert failed(result) == [5]
    assert answers(result)[5]["status"] == "allowed" and answers(result)[5]["state"] == "calibrating"


def test_a_resume_that_the_broker_would_have_sent_is_held_back_and_recorded_as_no_refusal(world, monkeypatch):
    broker, api = world
    before, body, handle = stored(broker), {"reason": "r", "idempotency_key": "own"}, broker.handle

    def lenient(caller, request):
        return broker.api("control", "POST", RESUME, body) if request["command"] == "resume" else handle(caller, request)
    monkeypatch.setattr(broker, "handle", lenient)
    result = run(broker)
    assert answers(result)[5]["brokers_own_refusal"] is None
    assert [b for _, path, b in api.writes if path == RESUME and b == body] == []
    assert stored(broker) == before
    assert failed(result) == []  # The test is of SquadOps's answer, and that was as expected.


def refused_resume(api, row=True, state="escalated", outcome="refused"):
    def answer(body):
        if row:
            api.log.append({**KEPT["row"], "outcome": outcome, "idempotency_key": body["idempotency_key"]})
        api.state = state
        raise refusal(KEPT["5"])
    return answer


@pytest.mark.parametrize("wrong", [{"row": False}, {"state": "calibrating"}, {"outcome": "applied"}], ids=["no-row", "moved", "applied"])
def test_a_refused_resume_must_be_on_record_and_move_nothing(world, wrong):
    broker, api = world
    api.log.append({**KEPT["row"], "idempotency_key": "another-refusal"})  # Another refusal's row doesn't count.
    api.instead["5"] = refused_resume(api, **wrong)
    result = run(broker)
    assert failed(result) == [5]
    assert (answers(result)[5]["control_log"] is None) is ("row" in wrong)


def test_a_broker_that_takes_an_unapproved_definition_fails_and_keeps_nothing_of_it(world):
    broker, api = world
    before = stored(broker)
    broker.verify_event = lambda *proof, **bounds: "e" * 64  # Every signature passes.
    result = run(broker)
    assert failed(result) == [4]
    # It got as far as asking SquadOps to check the copy, and that request was noted, not sent.
    assert answers(result)[4]["would_have_sent"] == ["POST " + CHECK]
    assert answers(result)[4]["launched"] == "definition is not owner-approved"
    assert CHECK not in [path for _, path, _ in api.writes]
    assert stored(broker) == before


def test_a_broker_that_launches_an_unapproved_name_fails_and_keeps_nothing_of_it(world, monkeypatch):
    broker, api = world
    before, definition = stored(broker), broker.store.definition

    def lenient(name):
        body, sha = definition("test-campaign")
        return ({**body, "thread": "c" * 64}, sha) if name.startswith("refusal-") else (body, sha)
    monkeypatch.setattr(broker.store, "definition", lenient)
    result = run(broker)
    assert failed(result) == [4] and answers(result)[4]["launched"] is None
    assert stored(broker) == before


def test_a_new_campaign_in_squadops_fails_the_fourth_test(world):
    broker, api = world

    def verify(*proof, **bounds):
        api.campaigns.insert(0, "cmp_new")
        raise Refused("missing, stale, mismatched or invalid owner campaign-definition event")
    broker.verify_event = verify
    result = run(broker)
    assert failed(result) == [4] and answers(result)[4]["new_campaigns"] == ["cmp_new"]


@pytest.mark.parametrize("test", ["1", "2", "3", "5"])
def test_no_answer_stores_nothing_and_the_command_can_be_repeated(world, test):
    broker, api = world

    def silent(body):
        raise Refused("SquadOps response unreadable; do not infer success or retry a write")
    api.instead[test] = silent
    with pytest.raises(Refused, match=f"no usable answer to test {test}; nothing is stored"):
        run(broker)
    assert broker.store.db.execute("SELECT count(*) FROM refusal_tests").fetchone()[0] == 0
    api.instead.clear()
    assert failed(run(broker)) == []


def test_the_broker_sends_again_after_its_own_control_was_tried(world):
    broker, api = world
    run(broker)
    assert broker.api is api
