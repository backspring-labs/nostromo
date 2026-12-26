"""A definition is put to SquadOps's own check before the owner's approval of it is stored (#101, row 6).

Exercise A's reading 5 asks for the record: each definition was checked before it was approved, and
its creation then answered what the check had read.
"""
import copy
import io
import json
import time
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime.campaigns.auth import API, said
from runtime.campaigns.core import Broker, Refused, RefusedBySquadOps, Store, digest, reading
from squadops_standin import CHECK, checked, has_no_check, refuses

# What SquadOps's own route code answered, at its main and at the deployed 2.10.0 (the file names both).
KEPT = json.loads((Path(__file__).parent / "fixtures" / "squadops-definition-check.json").read_text())
NOW = 1792983600.0
DEFINITION = {"project_id": "group_run",
              "objective": {"statement": "one bounded increment", "allowed_scope": ["backend/**"],
                            "measurement": "actual verification", "target_accepted_increments": 1,
                            "work_class": {"prd_tier": "tier-1", "attendance": "unattended"}},
              "policy": {"max_cycles": 2, "max_elapsed_s": 3600, "budget_tokens": 1000000},
              "crew": {"inference_mode": "shared", "require_dallas": True, "paid_dispatches": 0}}


class SquadOps:
    """Its check and its creation. ``check`` is how it answers a check: a function of the request,
    or the refusal it raises."""

    def __init__(self):
        self.check, self.creation = checked, None
        self.checks, self.created = [], []

    def __call__(self, principal, method, path, body):
        if path == CHECK:
            self.checks.append((principal, method, copy.deepcopy(body)))
            if isinstance(self.check, Exception):
                raise self.check
            return self.check(body)
        assert (principal, method, path) == ("control", "POST", "/api/v1/campaigns"), (principal, method, path)
        campaign = {"campaign_id": body["campaign_id"], "state": "draft", **checked(body)}
        if self.creation:
            self.creation(campaign)
        self.created.append(campaign)
        return {"campaign": copy.deepcopy(campaign)}


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: NOW)
    api = SquadOps()
    database = tmp_path / "broker.sqlite3"
    return Broker(Store(database), api, {}, lambda *proof: None), api


def approve(broker, name="pilot", definition=DEFINITION):
    return broker.handle("owner", {"command": "approve-definition", "args": {
        "name": name, "definition": copy.deepcopy(definition), "channel": "channel", "thread": "thread"}})


def record(broker, name="pilot"):
    return broker.handle("ripley", {"command": "approval", "args": {"definition": name}})


def approved(broker, name="pilot"):
    return broker.store.db.execute("SELECT count(*) FROM definitions WHERE name=?", (name,)).fetchone()[0] == 1


def create(broker, name="pilot"):
    return broker.handle("mother", {"command": "create", "args": {"definition": name, "reason": "commission"},
                                    "request_id": "create-1"})["result"]["campaign"]


# The approval

def test_a_definition_squadops_takes_is_approved_with_the_check_on_record(world):
    broker, api = world
    result = approve(broker)
    was_read = reading(checked(DEFINITION))
    assert result == {"name": "pilot", "sha256": digest(DEFINITION), "approved": True,
                      "squadops_check": {"checked": True, "reading_sha256": was_read, "at": NOW}}
    assert record(broker) == {"name": "pilot", "sha256": digest(DEFINITION), "creation": None,
                              "squadops_check": {"checked": True, "reading_sha256": was_read, "at": NOW}}
    # One request, under the client that will create, and nothing created.
    [(principal, method, sent)] = api.checks
    assert (principal, method) == ("control", "POST") and api.created == []


def test_the_check_is_sent_the_request_that_the_creation_sends(world):
    broker, api = world
    approve(broker)
    create(broker)
    [(_, _, check)], [campaign] = api.checks, api.created
    # The same body, but for what names this one request: an ID, a key and a reason of its own.
    assert {k: check[k] for k in ("project_id", "objective", "policy", "definition")} == {
        "project_id": "group_run", "objective": DEFINITION["objective"], "policy": DEFINITION["policy"],
        "definition": {"path": "buzz-approved:pilot", "sha256": digest(DEFINITION)}}
    assert set(check) == {"project_id", "objective", "policy", "definition", "campaign_id", "idempotency_key", "reason"}
    assert check["campaign_id"].startswith("cmp_") and check["campaign_id"] != campaign["campaign_id"]
    assert check["idempotency_key"] != "create-1" and "check" in check["reason"]


def test_squadopss_own_answer_to_a_check_is_taken(world):
    """Its real answer, kept in the fixture, to the creation its own tests send."""
    broker, api = world
    kept = KEPT["main"]["a check it passes"]
    assert kept["status"] == 200
    definition = {"project_id": kept["body"]["project_id"], "crew": DEFINITION["crew"],
                  "objective": {k: v for k, v in kept["body"]["objective"].items() if v is not None},
                  "policy": {k: v for k, v in kept["body"]["policy"].items() if v not in (None, [])}}
    assert checked(definition) == kept["body"]  # the stand-in reads it as SquadOps did
    api.check = lambda body: copy.deepcopy(kept["body"])
    assert approve(broker, definition=definition)["squadops_check"]["reading_sha256"] == reading(kept["body"])


REFUSED = {
    "a field it doesn't know": (refuses("policy.unattended_resum: Extra inputs are not permitted", "policy.unattended_resum"),
                                "SquadOps would refuse this definition: policy.unattended_resum: Extra inputs are not permitted"),
    "a rule of its own": (refuses("objective.work_class is required: its prd_tier and its attendance, declared (SIP-0113 §4.6)"),
                          "SquadOps would refuse this definition: objective.work_class is required"),
    "a refusal that gives no reason": (RefusedBySquadOps(422), r"SquadOps refused the check of this definition \(HTTP 422\)"),
    "a client that may not create": (RefusedBySquadOps(403, {"code": "FORBIDDEN", "message": "Missing required scopes", "fields": []}),
                                     r"SquadOps refused the check of this definition \(HTTP 403\)"),
    "a path or a project that isn't there": (RefusedBySquadOps(404), r"SquadOps refused the check of this definition \(HTTP 404\)"),
    "a fault of its own": (RefusedBySquadOps(500), r"SquadOps refused the check of this definition \(HTTP 500\)"),
    "no answer at all": (Refused("SquadOps response unreadable; do not infer success or retry a write"),
                         "^SquadOps gave no usable answer to the check of this definition; nothing is stored, and the request can be repeated$"),
    "no token": (Refused("service authentication failed; ask the owner to check provisioning"),
                 "^SquadOps gave no usable answer to the check"),
}


@pytest.mark.parametrize("answer,told", REFUSED.values(), ids=REFUSED.keys())
def test_a_definition_squadops_would_refuse_is_not_approved(world, answer, told):
    broker, api = world
    api.check = answer
    with pytest.raises(Refused, match=told):
        approve(broker)
    assert not approved(broker) and broker.store.db.execute("SELECT count(*) FROM definition_checks").fetchone()[0] == 0
    with pytest.raises(Refused, match="not owner-approved"):
        record(broker)
    # Nothing is held against the name: once SquadOps takes the definition, it is approved.
    api.check = checked
    assert approve(broker)["approved"] is True


def change(part, field, value):
    def answer(body):
        read = checked(body)
        read[part][field] = value
        return read
    return answer


READ_DIFFERENTLY = {
    "a bound it reads as another": change("policy", "budget_tokens", 2000000),
    "a field it leaves out": lambda body: {**checked(body), "policy": {k: v for k, v in checked(body)["policy"].items() if k != "max_cycles"}},
    "a setting of its own that nobody wrote": change("policy", "unattended_resume", ["plan_gate"]),
    "a default of a new kind": change("objective", "added_later", "default"),
    "another work class": change("objective", "work_class", {"prd_tier": "core", "attendance": "unattended"}),
    # Python has 1 == True. The outside review of the launch's own comparison found it, and this check shares that.
    "true for an approved 1": change("objective", "target_accepted_increments", True),
    "another project": lambda body: {**checked(body), "project_id": "another"},
    "no objective": lambda body: {k: v for k, v in checked(body).items() if k != "objective"},
    "an answer that is no object": lambda body: [checked(body)],
    "no content": lambda body: None,
}


@pytest.mark.parametrize("answer", READ_DIFFERENTLY.values(), ids=READ_DIFFERENTLY.keys())
def test_a_definition_squadops_reads_as_something_else_is_not_approved(world, answer):
    broker, api = world
    api.check = answer
    with pytest.raises(Refused, match="SquadOps reads this definition as something other than what is written"):
        approve(broker)
    assert not approved(broker)


def test_what_squadops_adds_to_its_answer_later_does_not_stop_an_approval(world):
    broker, api = world
    api.check = lambda body: {**change("policy", "added_later", None)(body), "warnings": []}
    assert approve(broker)["squadops_check"]["checked"] is True


def test_only_the_definition_as_squadops_reads_it_is_compared_with_the_creation(world):
    broker, api = world
    api.check = lambda body: {**checked(body), "warnings": ["said beside its reading"]}
    approve(broker)
    campaign = create(broker)
    assert record(broker)["creation"] == {"campaign": campaign["campaign_id"], "same_as_checked": True}


def test_a_squadops_that_has_no_check_yet_changes_nothing_and_the_record_says_so(world):
    """2.10.0 answers 405: the path matches only its reading of a campaign."""
    broker, api = world
    assert KEPT["deployed"]["a check it passes"]["status"] == 405 and has_no_check().status == 405
    api.check = has_no_check()
    result = approve(broker)
    assert result["approved"] is True
    assert result["squadops_check"] == {"checked": False, "why": "this SquadOps has no check of a definition", "at": NOW}
    campaign = create(broker)
    assert record(broker)["creation"] == {"campaign": campaign["campaign_id"], "same_as_checked": None}


def test_the_brokers_own_check_comes_first_and_asks_squadops_nothing(world):
    broker, api = world
    with pytest.raises(Refused, match="explicit scope and increment target"):
        approve(broker, definition={**DEFINITION, "objective": {"statement": "no scope"}})
    assert api.checks == []


def test_an_approval_that_is_repeated_asks_nothing_again_and_keeps_its_record(world, monkeypatch):
    broker, api = world
    first = approve(broker)
    monkeypatch.setattr(time, "time", lambda: NOW + 3600)
    api.check = refuses("it has changed its mind")
    assert approve(broker) == first and len(api.checks) == 1
    # Another text under the name is refused as before, and SquadOps isn't asked about it.
    with pytest.raises(Refused, match="approved definitions are immutable"):
        approve(broker, definition={**DEFINITION, "project_id": "another"})
    assert len(api.checks) == 1


def test_an_approval_from_before_the_check_has_no_record_of_one(world):
    broker, api = world
    approve(broker)
    broker.store.db.execute("DELETE FROM definition_checks")
    broker.store.save()
    assert record(broker)["squadops_check"] == {"checked": False, "why": "approved before the broker asked for one"}
    assert approve(broker)["squadops_check"]["checked"] is False and len(api.checks) == 1  # repeating it doesn't check it late
    create(broker)
    assert record(broker)["creation"] is None


# The creation

def test_a_creation_that_answers_what_the_check_read_is_recorded_so(world):
    broker, api = world
    before = approve(broker)["squadops_check"]
    campaign = create(broker)
    assert record(broker) == {"name": "pilot", "sha256": digest(DEFINITION), "squadops_check": before,
                              "creation": {"campaign": campaign["campaign_id"], "same_as_checked": True}}


def test_a_creation_that_answers_something_else_is_recorded_so(world):
    """A SquadOps deployed between the check and the creation may render a field more. The launch's
    own comparison decides whether it starts. This only keeps what reading 5 asks."""
    broker, api = world
    approve(broker)
    api.creation = lambda campaign: campaign["policy"].update(added_since=None)
    campaign = create(broker)
    assert record(broker)["creation"] == {"campaign": campaign["campaign_id"], "same_as_checked": False}


def test_the_creation_is_recorded_once(world):
    broker, api = world
    approve(broker)
    campaign = create(broker)
    broker.created_as_checked("pilot", {**campaign, "policy": {}})  # a later reading of the campaign
    assert record(broker)["creation"] == {"campaign": campaign["campaign_id"], "same_as_checked": True}


def test_the_record_is_read_by_any_role_and_only_for_an_approved_name(world):
    broker, _ = world
    approve(broker)
    for role in ("mother", "ripley", "dallas", "owner", "watcher"):
        assert broker.handle(role, {"command": "approval", "args": {"definition": "pilot"}})["name"] == "pilot"
    with pytest.raises(Refused, match="not owner-approved"):
        record(broker, "another")
    with pytest.raises(Refused, match="missing or unexpected request fields"):
        broker.handle("owner", {"command": "approval", "args": {}})


# The client: SquadOps's own words for a refusal

def http_error(status, body):
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return urllib.error.HTTPError("http://squadops:8001/api/v1/campaigns/validate", status, "refused", {}, io.BytesIO(raw))


def test_the_client_keeps_squadopss_words_for_a_refusal_in_its_one_shape():
    kept = KEPT["main"]
    assert said(http_error(422, kept["a check of a misspelled field"]["body"])) == {
        "code": "VALIDATION_ERROR", "message": "policy.unattended_resum: Extra inputs are not permitted",
        "fields": ["policy.unattended_resum"]}
    assert said(http_error(422, kept["a check with no work class"]["body"])) == {
        "code": "VALIDATION_ERROR", "fields": [],
        "message": "objective.work_class is required: its prd_tier and its attendance, declared (SIP-0113 §4.6)"}
    assert said(http_error(403, kept["a check by a client that may not create"]["body"]))["code"] == "FORBIDDEN"


NOT_ITS_ONE_SHAPE = {
    # 2.10.0 answers an unreadable request with the framework's list, which repeats the value sent.
    "the older shape, which repeats what was sent": KEPT["deployed"]["a creation with a bound of the wrong type"]["body"],
    "no such route": KEPT["deployed"]["a check it passes"]["body"],
    "no JSON": b"<html>Bad Gateway</html>",
    "nothing": b"",
    "a code that is no code": {"detail": {"error": {"code": "see the secret: hunter2", "message": "m"}}},
    "a message that is no text": {"detail": {"error": {"code": "VALIDATION_ERROR", "message": {"secret": "hunter2"}}}},
    "more than the client reads": {"detail": {"error": {"code": "VALIDATION_ERROR", "message": "x" * 70000}}},
}


@pytest.mark.parametrize("body", NOT_ITS_ONE_SHAPE.values(), ids=NOT_ITS_ONE_SHAPE.keys())
def test_the_client_reads_nothing_from_any_other_answer(body):
    assert KEPT["deployed"]["a creation with a bound of the wrong type"]["body"]["detail"][0]["input"] == "six"
    assert said(http_error(422, body)) is None


def test_what_the_client_keeps_is_bounded_and_one_line():
    told = said(http_error(422, {"detail": {"error": {
        "code": "VALIDATION_ERROR", "message": "first line\nsecond\x1b[31m line " + "x" * 1000,
        "details": {"fields": [{"field": f"policy.field_{n}\n" + "y" * 500} for n in range(50)] + ["no object", {"field": 7}]}}}}))
    assert told["message"].startswith("first line second [31m line ") and len(told["message"]) == 400
    assert len(told["fields"]) == 20 and all(len(f) == 120 and "\n" not in f for f in told["fields"])


def test_a_refusal_reads_as_it_did_and_carries_its_status_and_words():
    api = API({"api_url": "http://squadops:8001", "clients": {}})
    api.token = lambda principal: "fixture-only"

    def refuse(request, **kwargs):
        raise http_error(422, KEPT["main"]["a check of a misspelled field"]["body"])
    api.opener = SimpleNamespace(open=refuse)
    with pytest.raises(RefusedBySquadOps) as caught:
        api("control", "POST", CHECK, {})
    # The text every caller is shown is the one it was: the status, and never the body.
    assert str(caught.value) == "SquadOps refused the operation (HTTP 422); inspect its control log"
    assert caught.value.status == 422 and caught.value.said["fields"] == ["policy.unattended_resum"]
    assert isinstance(caught.value, Refused)
