"""Durable launch fault cases through the real broker/worker, without model or network calls."""
import copy
import base64
import hashlib
import json
from pathlib import Path

import pytest

from runtime.campaigns.core import Broker, Refused, Store
from runtime.campaigns.decisions import helpers, verifier
from runtime.campaigns.launch import LAUNCH_SECONDS, NOTICE_LEASE_SECONDS
from runtime.campaigns.launch_worker import Publisher, run, submit_event
from squadops_standin import CHECK, LEFT_OUT, checked, rendered

CHANNEL = "60cf6624-62d1-4c37-9522-f6dbf884fd25"
THREAD = "a" * 64
KEY = "0" * 63 + "1"
DEFINITION = {"project_id": "group_run",
              "objective": {"statement": "one bounded increment", "allowed_scope": ["backend/**"],
                            "measurement": "actual verification", "target_accepted_increments": 1},
              "policy": {"max_cycles": 2, "max_elapsed_s": 3600, "budget_tokens": 1000000},
              "crew": {"inference_mode": "shared", "require_dallas": True, "paid_dispatches": 0}}


class Crash(BaseException):
    pass


class Runtime:
    def __init__(self):
        self.campaigns, self.logs, self.writes, self.checks = {}, {}, [], []
        self.fault = None
        self.rendering = None  # a test's change to the campaign as this runtime holds and renders it

    def __call__(self, principal, method, path, body):
        if path == CHECK:
            self.checks.append((principal, method, copy.deepcopy(body)))
            return checked(body)
        if method == "POST":
            self.writes.append((principal, path, copy.deepcopy(body)))
            command = "create" if path == "/api/v1/campaigns" else path.rsplit("/", 1)[-1]
            if self.fault == "before_" + command:
                raise OSError("lost before runtime commit")
            if command == "create":
                cid = body["campaign_id"]
                assert cid not in self.campaigns, "duplicate create reached runtime"
                self.campaigns[cid] = {k: copy.deepcopy(body[k]) for k in ("campaign_id", "project_id", "objective", "policy")}
                for part in LEFT_OUT:
                    self.campaigns[cid][part] = rendered(part, self.campaigns[cid][part])
                if self.rendering:
                    self.rendering(self.campaigns[cid])
                self.campaigns[cid]["state"] = "draft"
                self.logs[cid] = []
            elif command == "start":
                cid = path.split("/")[-2]
                assert self.campaigns[cid]["state"] == "draft", "duplicate start reached runtime"
                self.campaigns[cid]["state"] = "calibrating"
            else:
                raise AssertionError(path)
            entry = {"operation": command, "idempotency_key": body["idempotency_key"], "outcome": "applied",
                     "binding": {"definition": body["definition"]} if command == "create" else {}}
            self.logs[cid].append(entry)
            if self.fault == "after_" + command:
                raise OSError("lost response after runtime commit")
            return {"campaign": copy.deepcopy(self.campaigns[cid]), "entry": entry}
        cid = path.split("/")[4]
        if cid not in self.campaigns:
            raise Refused("SquadOps refused the operation (HTTP 404); inspect its control log")
        if path.endswith("/control-log"):
            return copy.deepcopy(self.logs[cid])
        return copy.deepcopy(self.campaigns[cid])


@pytest.fixture
def world(tmp_path, monkeypatch):
    clock = [1792983600.0]
    monkeypatch.setattr("time.time", lambda: clock[0])
    api = Runtime()
    policy = {"launch_enabled": True, "decision_channels": [CHANNEL],
              "public_keys": {"mother": helpers().xonly_pubkey(KEY)}}
    database = tmp_path / "broker.sqlite3"
    def restart():
        return Broker(Store(database), api, policy, verifier(policy, now=lambda: clock[0]))
    broker = restart()
    broker.approve({"name": "pilot", "definition": copy.deepcopy(DEFINITION), "channel": CHANNEL, "thread": THREAD})
    return broker, api, clock, restart


def rpc(broker, role, command, args=None, **extra):
    return broker.handle(role, {"command": command, "args": args or {}, **extra})


def queue(broker):
    return rpc(broker, "mother", "launch", {"definition": "pilot", "reason": "owner-approved pilot"}, request_id="pilot-launch")


def proof(job, thread=THREAD):
    return helpers().sign_event(KEY, 9, job["content"], [["h", CHANNEL], ["e", thread, "", "reply"]])


def tick(broker, publish=proof):
    return run(rpc=lambda request: broker.handle("mother", request), publish=publish)


def status(broker):
    return rpc(broker, "owner", "launch-status", {"launch": "pilot-launch"})


def test_one_intent_finishes_after_model_exits_and_broker_restarts(world):
    broker, api, _, restart = world
    accepted = queue(broker)
    assert accepted["state"] == "queued" and api.writes == []
    assert queue(broker) == accepted
    tick(restart())  # Independent timer; no model continuation after accepting the intent.
    assert status(broker)["state"] == "announced"
    tick(restart())
    result = status(broker)
    assert result["state"] == "started" and result["completion_event"]
    assert len(api.writes) == 2
    assert [x[1].rsplit("/", 1)[-1] for x in api.writes] == ["campaigns", "start"]
    assert api.writes[0][2]["idempotency_key"] == result["create_request"]
    assert api.writes[1][2]["idempotency_key"] == result["start_request"]
    assert api.writes[0][2]["policy"] == DEFINITION["policy"]
    assert api.writes[0][2]["objective"] == DEFINITION["objective"]
    assert broker.store.db.execute("SELECT count(*) FROM review_jobs").fetchone()[0] == 0
    assert queue(broker)["state"] == "started"
    tick(restart())
    assert len(api.writes) == 2


@pytest.mark.parametrize("command", ["create", "start"])
def test_lost_committed_response_reconciles_without_repeating_control_write(world, command):
    broker, api, _, restart = world
    queue(broker)
    if command == "start":
        tick(broker)
    api.fault = "after_" + command
    tick(broker)
    assert status(broker)["state"] == ("creating" if command == "create" else "starting")
    api.fault = None
    tick(restart())
    if command == "create":
        tick(restart())
    assert status(broker)["state"] == "started"
    assert len(api.writes) == 2
    assert sum(x[1] == "/api/v1/campaigns" for x in api.writes) == 1


def test_crash_before_receipt_reservation_continues_with_original_request_id(world):
    broker, api, _, restart = world
    queued = queue(broker)
    original = broker.handle
    def interrupted(caller, request):
        if request["command"] == "create":
            raise Crash()
        return original(caller, request)
    broker.handle = interrupted
    with pytest.raises(Crash):
        tick(broker)
    assert api.writes == []
    resumed = restart()
    tick(resumed)
    tick(resumed)
    assert status(resumed)["state"] == "started"
    assert api.writes[0][2]["idempotency_key"] == queued["create_request"]


def test_unknown_create_outcome_never_gets_reposted_and_expires_visibly(world):
    broker, api, clock, restart = world
    queue(broker)
    api.fault = "before_create"
    tick(broker)
    api.fault = None
    for _ in range(2):
        tick(restart())
    assert len(api.writes) == 1 and status(broker)["state"] == "creating"
    clock[0] += LAUNCH_SECONDS + 1
    notices = []
    tick(restart(), lambda job: notices.append(job) or proof(job))
    assert status(broker)["state"] == "blocked"
    assert notices[0]["phase"] == "failure"
    assert notices[0]["content"].startswith("@jladd The campaign didn't start: launch deadline reached") and notices[0]["mention_owner"] is True
    assert status(broker)["completion_event"]
    assert len(api.writes) == 1


def test_deadline_between_announcement_and_start_prevents_late_launch(world):
    broker, api, clock, restart = world
    queue(broker)
    tick(broker)
    clock[0] += LAUNCH_SECONDS + 1
    tick(restart())
    assert status(broker)["state"] == "blocked"
    assert status(broker)["completion_event"]
    assert len(api.writes) == 1
    assert list(api.campaigns.values())[0]["state"] == "draft"


def test_signed_outbox_survives_crash_after_delivery_without_duplicate_notice(world, tmp_path):
    broker, api, clock, restart = world
    queue(broker)
    events = {THREAD: {"id": THREAD, "kind": 9, "tags": [["h", CHANNEL]]}}
    submissions = []
    crashing = [True]
    def submit(event, key, auth_tag):
        submissions.append(copy.deepcopy(event))
        events[event["id"]] = event
        if crashing[0]:
            raise Crash()
    publisher = Publisher(tmp_path / "outbox", KEY, ["auth", "fixture"], submit=submit, lookup=events.__getitem__)
    with pytest.raises(Crash):
        tick(broker, publisher)
    assert len(submissions) == 1
    assert status(broker)["state"] == "announcing"
    clock[0] += NOTICE_LEASE_SECONDS + 1
    crashing[0] = False
    resumed = restart()
    publisher = Publisher(tmp_path / "outbox", KEY, ["auth", "fixture"], submit=submit, lookup=events.__getitem__)
    tick(resumed, publisher)
    assert status(resumed)["state"] == "announced"
    assert len(submissions) == 1  # The persisted event was read back; no new event was signed/sent.
    tick(resumed, publisher)
    assert status(resumed)["state"] == "started" and len(submissions) == 2
    assert submissions[0]["id"] != submissions[1]["id"]  # Announcement and final receipt.
    assert all(path.stat().st_mode & 0o077 == 0 for path in (tmp_path / "outbox").glob("*.json"))


def test_ambiguous_notice_resubmits_exact_event_id_if_not_yet_readable(world, tmp_path):
    broker, _, _, _ = world
    queue(broker)
    events = {THREAD: {"id": THREAD, "kind": 9, "tags": [["h", CHANNEL]]}}
    sent = []
    fail = [True]
    def submit(event, key, tag):
        sent.append(event)
        if fail[0]:
            raise OSError("lost response; never log a secret-shaped response")
        events[event["id"]] = event
    publisher = Publisher(tmp_path / "outbox", KEY, ["auth", "fixture"], submit=submit, lookup=events.__getitem__)
    with pytest.raises(Refused, match="notice failed"):
        tick(broker, publisher)
    fail[0] = False
    tick(broker, publisher)
    assert len(sent) == 2 and sent[0] == sent[1]
    assert status(broker)["state"] == "announced"


@pytest.mark.parametrize("role", ["owner", "ripley", "dallas", "brett", "watcher"])
def test_other_roles_cannot_submit_or_advance_launches(world, role):
    broker, api, _, _ = world
    with pytest.raises(Refused, match="belong to Mother"):
        rpc(broker, role, "launch", {"definition": "pilot", "reason": "attempt"}, request_id="probe")
    with pytest.raises(Refused, match="belong to Mother"):
        rpc(broker, role, "launch-advance")
    assert api.writes == []


def test_launch_reserves_definition_and_refuses_manual_bypass(world):
    broker, api, _, _ = world
    queued = queue(broker)
    with pytest.raises(Refused, match="another launch"):
        rpc(broker, "mother", "launch", {"definition": "pilot", "reason": "second"}, request_id="second")
    with pytest.raises(Refused, match="different content"):
        rpc(broker, "mother", "launch", {"definition": "pilot", "reason": "changed"}, request_id="pilot-launch")
    with pytest.raises(Refused, match="durable launch"):
        rpc(broker, "mother", "create", {"definition": "pilot", "reason": "bypass"}, request_id="bypass")
    rpc(broker, "mother", "launch-advance")
    with pytest.raises(Refused, match="durable launch"):
        rpc(broker, "mother", "start", {"campaign": queued["campaign"], "reason": "owner-approved pilot"},
            request_id=queued["start_request"])
    assert len(api.writes) == 1


def test_wrong_thread_signed_notice_cannot_unlock_start(world):
    broker, api, _, _ = world
    queue(broker)
    rpc(broker, "mother", "launch-advance")
    job = rpc(broker, "mother", "launch-notice-claim")
    # Refused by render and verify (the message isn't in the campaign's thread) or the thread check.
    with pytest.raises(Refused, match="mismatched or invalid mother message|approved campaign thread"):
        rpc(broker, "mother", "launch-notice-result", {"launch": job["id"], "phase": job["phase"]},
            decision_event=proof(job, thread="b" * 64))
    rpc(broker, "mother", "launch-advance")
    assert len(api.writes) == 1


def test_reused_campaign_thread_cannot_accept_new_launch(world):
    broker, api, _, _ = world
    broker.store.db.execute("INSERT INTO campaigns VALUES('cmp_old','old',?,?,'mother')", (CHANNEL, THREAD))
    broker.store.save()
    with pytest.raises(Refused, match="own campaign thread"):
        queue(broker)
    assert api.writes == []


def test_failed_notices_are_bounded_and_never_allow_start(world):
    broker, api, _, _ = world
    queue(broker)
    def unavailable(job):
        raise OSError("unavailable")
    for _ in range(3):
        with pytest.raises(Refused):
            tick(broker, unavailable)
    tick(broker)  # Records the exhausted announcement attempt as an incomplete launch.
    tick(broker)  # Posts the failure notice instead of starting.
    assert status(broker)["state"] == "blocked" and status(broker)["completion_event"]
    assert len(api.writes) == 1


def test_missing_worker_commissioning_cannot_silently_queue(world):
    broker, api, _, _ = world
    broker.policy["launch_enabled"] = False
    with pytest.raises(Refused, match="not commissioned"):
        queue(broker)
    assert api.writes == []


def test_expired_queued_intent_never_creates_a_campaign(world):
    broker, api, clock, restart = world
    queue(broker)
    clock[0] += LAUNCH_SECONDS + 1
    tick(restart())
    assert status(broker)["state"] == "blocked" and status(broker)["completion_event"]
    assert api.writes == []


def test_pending_start_requires_exact_control_log_and_approved_policy(world):
    broker, api, clock, restart = world
    queued = queue(broker)
    tick(broker)
    api.fault = "after_start"
    tick(broker)
    api.fault = None
    api.logs[queued["campaign"]][-1]["idempotency_key"] = "unrelated"
    resumed = restart()
    tick(resumed)
    assert status(resumed)["state"] == "starting"
    api.logs[queued["campaign"]][-1]["idempotency_key"] = queued["start_request"]
    api.campaigns[queued["campaign"]]["policy"]["budget_tokens"] += 1
    tick(resumed)
    assert status(resumed)["state"] == "starting"
    clock[0] += LAUNCH_SECONDS + 1
    tick(resumed)
    assert status(resumed)["state"] == "blocked" and len(api.writes) == 2
    # SquadOps started it before the answer was lost. Blocking the launch doesn't stop the campaign.
    assert api.campaigns[queued["campaign"]]["state"] == "calibrating"


def test_launch_keeps_paid_allowance_and_original_automation_cutoff(world):
    broker, api, clock, restart = world
    broker.policy["automation_enabled"] = True
    rpc(broker, "owner", "approve-budget", {"name": "shared", "cap_microusd": 5000000,
        "max_dispatches": 8, "expires_at": "2026-10-26T12:00:00Z"})
    spec = copy.deepcopy(DEFINITION)
    spec["crew"].update(paid_dispatches=3, automation={"budget": "shared", "not_after": "2026-10-26T06:00:00Z"})
    broker.approve({"name": "paid", "definition": spec, "channel": CHANNEL, "thread": THREAD})
    accepted = rpc(broker, "mother", "launch", {"definition": "paid", "reason": "existing allowance"}, request_id="paid-launch")
    tick(broker)
    tick(broker)
    cid = accepted["campaign"]
    control = rpc(broker, "mother", "automation", {"campaign": cid})["control"]
    assert control["deadline"] == clock[0] + DEFINITION["policy"]["max_elapsed_s"]
    assert broker.store.definition("paid")[0]["definition"]["crew"]["paid_dispatches"] == 3
    assert broker.store.db.execute("SELECT count(*) FROM review_jobs").fetchone()[0] == 0
    clock[0] += 100
    tick(restart())
    assert rpc(broker, "mother", "automation", {"campaign": cid})["control"]["deadline"] == control["deadline"]
    assert len(api.writes) == 2


def test_outbox_refuses_wrong_root_and_tampered_event(world, tmp_path):
    broker, api, _, _ = world
    queue(broker)
    events = {THREAD: {"id": THREAD, "kind": 9, "tags": [["h", "wrong-channel"]]}}
    sent = []
    def unavailable(event, key, tag):
        sent.append(event)
        raise OSError("no acknowledgment")
    publisher = Publisher(tmp_path / "outbox", KEY, ["auth", "fixture"], submit=unavailable, lookup=events.__getitem__)
    with pytest.raises(Refused, match="notice failed"):
        tick(broker, publisher)
    assert sent == []
    events[THREAD]["tags"] = [["h", CHANNEL]]
    with pytest.raises(Refused, match="notice failed"):
        tick(broker, publisher)
    target = next((tmp_path / "outbox").glob("*.json"))
    saved = json.loads(target.read_text())
    saved["content"] = "tampered"
    target.write_text(json.dumps(saved))
    with pytest.raises(Refused, match="notice failed"):
        tick(broker, publisher)
    assert len(sent) == 1 and len(api.writes) == 1


def test_ambiguous_create_cannot_claim_scenario_pin_from_create_transaction(world):
    broker, api, _, _ = world
    spec = copy.deepcopy(DEFINITION)
    spec["scenario_suite"] = "b" * 64
    broker.approve({"name": "suite", "definition": spec, "channel": CHANNEL, "thread": THREAD})
    rpc(broker, "mother", "launch", {"definition": "suite", "reason": "approved suite"}, request_id="suite-launch")
    api.fault = "after_create"
    tick(broker)
    api.fault = None
    tick(broker)
    state = rpc(broker, "owner", "launch-status", {"launch": "suite-launch"})
    assert state["state"] == "creating" and "scenario suite pin" in state["diagnostic"]["reason"]
    assert len(api.writes) == 1


def test_http_publication_binds_auth_to_exact_event_and_requires_exact_receipt(monkeypatch):
    event = proof({"content": "launch receipt"})
    acknowledgment = {"accepted": True, "event_id": event["id"]}
    requests = []
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, bound):
            assert bound == 65537
            return json.dumps(acknowledgment).encode()
    class Opener:
        def open(self, request, timeout):
            assert timeout == 20
            requests.append(request)
            return Response()
    monkeypatch.setattr("urllib.request.build_opener", lambda handler: Opener())
    submit_event(event, KEY, ["auth", "fixture"])
    request = requests[0]
    assert request.full_url == "https://nostromo.backspring.xyz/events"
    assert json.loads(request.data) == event
    assert json.loads(request.get_header("X-auth-tag")) == ["auth", "fixture"]
    auth = json.loads(base64.b64decode(request.get_header("Authorization").split(" ", 1)[1]))
    assert auth["kind"] == 27235 and auth["pubkey"] == event["pubkey"]
    assert ["u", request.full_url] in auth["tags"] and ["method", "POST"] in auth["tags"]
    assert ["payload", hashlib.sha256(request.data).hexdigest()] in auth["tags"]
    assert helpers().schnorr_verify(bytes.fromhex(auth["id"]), auth["pubkey"], auth["sig"])
    acknowledgment["event_id"] = "wrong"
    with pytest.raises(Refused, match="exact launch event"):
        submit_event(event, KEY, ["auth", "fixture"])


def test_an_announcement_can_serve_only_its_own_launch(world):
    """Review N3: notice texts carry no launch identity, so the event itself is bound to one launch."""
    broker, api, _, _ = world
    queue(broker)
    rpc(broker, "mother", "launch-advance")
    job = rpc(broker, "mother", "launch-notice-claim")
    event = proof(job)
    # Another launch has already recorded this exact event as its own announcement.
    row = dict(broker.store.db.execute("SELECT * FROM launch_workflows").fetchone())
    other = {**row, "id": "other-launch", "definition": "other", "campaign": "cmp_other",
             "create_request": "c2", "start_request": "s2", "announcement_event": event["id"]}
    columns = ",".join(other)
    broker.store.db.execute(f"INSERT INTO launch_workflows({columns}) VALUES({','.join('?' * len(other))})", tuple(other.values()))
    broker.store.save()
    with pytest.raises(Refused, match="already belongs to another launch"):
        rpc(broker, "mother", "launch-notice-result", {"launch": job["id"], "phase": job["phase"]}, decision_event=event)


# The launch's own check of the campaign SquadOps created: is it the one the owner approved? (#101, row 1)

def change(part, field, value):
    def rendering(campaign):
        campaign[part][field] = value
    return rendering


def drop(part, field):
    def rendering(campaign):
        del campaign[part][field]
    return rendering


def within(part, field, change):
    """A change inside an object that the campaign holds, such as its work class."""
    def rendering(campaign):
        campaign[part][field] = change(dict(campaign[part][field]))
    return rendering


THE_APPROVED_ONE = {
    "as SquadOps renders it today": None,
    "with a field SquadOps adds later, left out": change("policy", "added_later", None),
    "with a list SquadOps adds later, empty": change("objective", "added_later", []),
    # SquadOps has answered so since it can reserve the engine (#101, row 8): `false` where the request left it out.
    "with a switch SquadOps added, off": change("policy", "engine_reserved", False),
    "with none of the optional fields, as an older SquadOps renders it":
        lambda campaign: [campaign[part].pop(field) for part, fields in LEFT_OUT.items() for field in fields],
}


@pytest.mark.parametrize("rendering", THE_APPROVED_ONE.values(), ids=THE_APPROVED_ONE.keys())
def test_the_approved_campaign_starts_however_squadops_renders_what_was_left_out(world, rendering):
    broker, api, _, _ = world
    api.rendering = rendering
    queue(broker)
    tick(broker)
    tick(broker)
    assert status(broker)["state"] == "started"
    assert [path.rsplit("/", 1)[-1] for _, path, _ in api.writes] == ["campaigns", "start"]


NOT_THE_APPROVED_ONE = {
    "an approved bound is higher": change("policy", "budget_tokens", DEFINITION["policy"]["budget_tokens"] + 1),
    "an approved bound is gone": drop("policy", "max_elapsed_s"),
    "an approved text is another": change("objective", "statement", "another objective"),
    "the scope is wider": change("objective", "allowed_scope", ["backend/**", "frontend/**"]),
    "a delegation nobody approved": change("policy", "unattended_resume", ["plan_gate"]),
    "a goal set nobody approved": change("objective", "goals", {"goal_set": "group_run", "revision": "current"}),
    "a stop rule nobody approved": change("objective", "stop_when", "backlog_done"),
    "a requirements source nobody approved": change("objective", "requirements", "repo:file:docs/goals.md@current"),
    "a work class nobody approved": change("objective", "work_class", {"prd_tier": "core", "attendance": "attended"}),
    "a stack nobody approved": change("policy", "stack", "python-fastapi"),
    "scripts nobody approved": change("policy", "llm_scripts", ["answers@1"]),
    "a development profile nobody approved": change("policy", "development_profile", "web"),
    "the engine reserved, and nobody approved it": change("policy", "engine_reserved", True),
    # What a field of a new kind means when it isn't null, an empty list or a switch that is off is for a
    # person to read first. Nought equals false in Python, and it is a number.
    "a new field that is nought": change("policy", "added_later", 0),
    "a new field that is empty text": change("objective", "added_later", ""),
    "a new field that is an empty object": change("objective", "added_later", {}),
    "no policy": lambda campaign: campaign.pop("policy"),
    "an objective that is no object": lambda campaign: campaign.update(objective=None),
    "another project": lambda campaign: campaign.update(project_id="another"),
}


@pytest.mark.parametrize("rendering", NOT_THE_APPROVED_ONE.values(), ids=NOT_THE_APPROVED_ONE.keys())
def test_a_campaign_that_is_not_the_approved_one_is_never_started(world, rendering):
    broker, api, clock, restart = world
    api.rendering = rendering
    queued = queue(broker)
    tick(broker)
    held = status(broker)
    assert held["state"] == "creating"
    assert held["diagnostic"]["reason"] == "runtime campaign does not match the approved launch"
    tick(restart())  # It reads its own receipt again. SquadOps is never asked for a second campaign.
    assert status(broker)["state"] == "creating"
    with pytest.raises(Refused, match="durable launch"):
        rpc(broker, "mother", "start", {"campaign": queued["campaign"], "reason": "owner-approved pilot"}, request_id="by-hand")
    clock[0] += LAUNCH_SECONDS + 1
    notices = []
    tick(restart(), lambda job: notices.append(job) or proof(job))
    assert status(broker)["state"] == "blocked"
    assert notices[0]["phase"] == "failure" and notices[0]["mention_owner"] is True
    # The approval and its thread are spent: another try needs a new name in a new thread.
    with pytest.raises(Refused, match="already reserved for a campaign"):
        rpc(broker, "mother", "launch", {"definition": "pilot", "reason": "once more"}, request_id="once-more")
    broker.approve({"name": "renamed", "definition": copy.deepcopy(DEFINITION), "channel": CHANNEL, "thread": THREAD})
    with pytest.raises(Refused, match="thread already belongs to another launch"):
        rpc(broker, "mother", "launch", {"definition": "renamed", "reason": "same thread"}, request_id="renamed-launch")
    assert [path for _, path, _ in api.writes] == ["/api/v1/campaigns"]
    assert api.campaigns[queued["campaign"]]["state"] == "draft"


def test_a_campaign_under_another_id_is_never_started(world):
    """The launch's own check, should a reading ever answer with another campaign's body. SquadOps
    itself files a campaign under the ID it reports, so there the reading finds nothing (HTTP 404)."""
    broker, api, clock, restart = world
    api.rendering = lambda campaign: campaign.update(campaign_id="cmp_" + "0" * 24)
    queued = queue(broker)
    tick(broker)  # The creation's own check refuses the answer, so the write stays unresolved.
    assert status(broker)["diagnostic"]["reason"] == "API returned an unexpected campaign identity"
    tick(restart())  # Read back from SquadOps, it still isn't the approved campaign.
    assert status(broker)["state"] == "creating"
    assert status(broker)["diagnostic"]["reason"] == "runtime campaign does not match the approved launch"
    clock[0] += LAUNCH_SECONDS + 1
    tick(restart())
    assert status(broker)["state"] == "blocked"
    assert [path for _, path, _ in api.writes] == ["/api/v1/campaigns"]
    assert api.campaigns[queued["campaign"]]["state"] == "draft"


def every_field(broker):
    """A definition that names each optional field, and its launch."""
    spec = copy.deepcopy(DEFINITION)
    spec["objective"].update(work_class={"attendance": "unattended", "prd_tier": "tier-1"},
                             goals={"goal_set": "group_run", "revision": 3}, stop_when="backlog_done")
    spec["policy"].update(stack=None, unattended_resume=["plan_gate", "launch_blocked"], llm_scripts=[],
                          development_profile="fullstack_fastapi_react", ruling_bound_s=1800.0)
    broker.approve({"name": "full", "definition": spec, "channel": CHANNEL, "thread": THREAD})
    rpc(broker, "mother", "launch", {"definition": "full", "reason": "every optional field"}, request_id="full-launch")
    return lambda: rpc(broker, "owner", "launch-status", {"launch": "full-launch"})


NAMED_AND_AS_APPROVED = {
    "as it was sent": None,
    # SquadOps renders an object with its fields in its own order.
    "a work class in another order": within("objective", "work_class", lambda held: dict(reversed(held.items()))),
    "a field SquadOps adds later inside the work class, left out": within(
        "objective", "work_class", lambda held: {**held, "added_later": None}),
    "a list SquadOps adds later inside the goals, empty": within("objective", "goals", lambda held: {**held, "added_later": []}),
    "a switch SquadOps adds later inside the goals, off": within("objective", "goals", lambda held: {**held, "added_later": False}),
    # The approval says null, and a SquadOps that doesn't know the field says nothing: neither sets it.
    "an approved null that isn't rendered at all": drop("policy", "stack"),
    # SquadOps reads 1800.0 as the whole number and renders 1800. It is the bound the owner approved.
    "a whole number approved with a decimal point": change("policy", "ruling_bound_s", 1800),
}


@pytest.mark.parametrize("rendering", NAMED_AND_AS_APPROVED.values(), ids=NAMED_AND_AS_APPROVED.keys())
def test_optional_fields_the_owner_approved_come_back_as_approved(world, rendering):
    broker, api, _, _ = world
    api.rendering = rendering
    full = every_field(broker)
    tick(broker)
    tick(broker)
    assert full()["state"] == "started"
    sent = api.writes[0][2]
    assert sent["policy"]["unattended_resume"] == ["plan_gate", "launch_blocked"] and sent["objective"]["stop_when"] == "backlog_done"


NAMED_AND_NOT_AS_APPROVED = {
    "no delegation": change("policy", "unattended_resume", []),
    "one of the two delegations": change("policy", "unattended_resume", ["plan_gate"]),
    "the delegations in another order": change("policy", "unattended_resume", ["launch_blocked", "plan_gate"]),
    "one delegation more": change("policy", "unattended_resume", ["plan_gate", "launch_blocked", "in_cycle_failure"]),
    "null for the delegations": change("policy", "unattended_resume", None),
    "another work class": within("objective", "work_class", lambda held: {**held, "prd_tier": "core"}),
    "a work class short of a field": within("objective", "work_class", lambda held: {"attendance": held["attendance"]}),
    "a setting nobody approved inside the work class": within(
        "objective", "work_class", lambda held: {**held, "added_later": "unattended"}),
    "a switch nobody approved inside the work class": within("objective", "work_class", lambda held: {**held, "added_later": True}),
    "the goals at another revision": within("objective", "goals", lambda held: {**held, "revision": 4}),
    "no goals": change("objective", "goals", None),
    "the goals as a list": change("objective", "goals", [{"goal_set": "group_run", "revision": 3}]),
    "a stack where null was approved": change("policy", "stack", "python-fastapi"),
    "another bound": change("policy", "ruling_bound_s", 1801),
}


@pytest.mark.parametrize("rendering", NAMED_AND_NOT_AS_APPROVED.values(), ids=NAMED_AND_NOT_AS_APPROVED.keys())
def test_an_approved_optional_field_that_comes_back_changed_starts_nothing(world, rendering):
    broker, api, clock, restart = world
    api.rendering = rendering
    full = every_field(broker)
    tick(broker)
    assert full()["state"] == "creating"
    assert full()["diagnostic"]["reason"] == "runtime campaign does not match the approved launch"
    clock[0] += LAUNCH_SECONDS + 1
    tick(restart())
    blocked = full()
    assert blocked["state"] == "blocked"
    # At the deadline the reason is the deadline's, and the mismatch is kept under it.
    assert blocked["diagnostic"]["reason"] == "launch deadline reached; no further create/start is authorized"
    assert blocked["diagnostic"]["previous"]["reason"] == "runtime campaign does not match the approved launch"
    assert [path for _, path, _ in api.writes] == ["/api/v1/campaigns"]


def launch_with(world, part, field, approved, rendered):
    """A launch whose approval has `approved` in one field, where SquadOps then renders `rendered`."""
    broker, api, _, _ = world
    spec = copy.deepcopy(DEFINITION)
    spec[part][field] = approved
    api.rendering = change(part, field, rendered)
    broker.approve({"name": "typed", "definition": spec, "channel": CHANNEL, "thread": THREAD})
    rpc(broker, "mother", "launch", {"definition": "typed", "reason": "what JSON tells apart"}, request_id="typed-launch")
    return lambda: rpc(broker, "owner", "launch-status", {"launch": "typed-launch"})


@pytest.mark.parametrize("part, field, approved, rendered", [
    ("objective", "target_accepted_increments", 1, True),  # the outside review's case
    ("objective", "target_accepted_increments", True, 1),
    ("policy", "a_number", 0, False), ("policy", "a_number", 1.0, True), ("policy", "a_switch", False, 0), ("policy", "a_switch", True, 1.0),
    ("policy", "a_list", [1, 0], [True, 0]), ("policy", "a_list", [[2, 1]], [[2, True]]),
    ("policy", "an_object", {"n": 1}, {"n": True}), ("policy", "an_object", {"in": {"n": False}}, {"in": {"n": 0}}),
    ("policy", "an_object", {"list": [{"n": 1}]}, {"list": [{"n": True}]}), ("policy", "a_list", [{"n": 0}], [{"n": False}]),
    # Inside a list nothing may be added, not even null, and nothing may be missing.
    ("policy", "a_list", [{"n": 1}], [{"n": 1, "added_later": None}]), ("policy", "a_list", [{"n": 1, "m": None}], [{"n": 1}]),
    ("policy", "a_list", [1, 2], [1]), ("policy", "a_list", [1], [1, 2]), ("policy", "a_list", [1], {"0": 1}),
])
def test_true_is_never_taken_for_a_number_nor_a_number_for_true(world, part, field, approved, rendered):
    """Python has 1 == True, also inside a list or an object. The owner approved the one and not the other."""
    broker, api, clock, restart = world
    launched = launch_with(world, part, field, approved, rendered)
    tick(broker)
    tick(restart())  # its own receipt, read again
    assert launched()["state"] == "creating"
    assert launched()["diagnostic"]["reason"] == "runtime campaign does not match the approved launch"
    clock[0] += LAUNCH_SECONDS + 1
    tick(restart())
    assert launched()["state"] == "blocked"
    assert [path for _, path, _ in api.writes] == ["/api/v1/campaigns"]
    assert api.campaigns[launched()["campaign"]]["state"] == "draft"


@pytest.mark.parametrize("approved, rendered", [
    (1, 1.0), (1800.0, 1800), (True, True), (False, False), ([1, 2.0, True], [1.0, 2, True]),
    ({"n": 0, "on": False}, {"n": 0.0, "on": False}), ([{"n": 3.0}], [{"n": 3}]), ({"list": [{"n": 1}]}, {"list": [{"n": 1.0}]}),
])
def test_a_whole_number_is_the_same_with_or_without_a_decimal_point(world, approved, rendered):
    launched = launch_with(world, "policy", "a_setting", approved, rendered)
    tick(world[0])
    tick(world[0])
    assert launched()["state"] == "started"


def test_squadopss_own_answer_to_a_creation_is_the_approved_campaign(world):
    """What SquadOps's code answered to the creation its own tests send, kept as a fixture (its source
    is in the file). The stand-in above is written by hand, and this is what it stands in for."""
    broker, api, _, _ = world
    kept = json.loads((Path(__file__).parent / "fixtures" / "squadops-campaign-creation.json").read_text())
    for part in ("objective", "policy"):
        assert {**LEFT_OUT[part], **kept["request"][part]} == kept["campaign"][part]  # the stand-in renders it so too
    api.rendering = lambda campaign: campaign.update({part: copy.deepcopy(kept["campaign"][part]) for part in ("objective", "policy")})
    broker.approve({"name": "kept", "definition": {**copy.deepcopy(kept["request"]), "crew": DEFINITION["crew"]},
                    "channel": CHANNEL, "thread": THREAD})
    rpc(broker, "mother", "launch", {"definition": "kept", "reason": "SquadOps's own creation"}, request_id="kept-launch")
    tick(broker)
    tick(broker)
    assert rpc(broker, "owner", "launch-status", {"launch": "kept-launch"})["state"] == "started"
    assert {part: api.writes[0][2][part] for part in ("project_id", "objective", "policy")} == kept["request"]


# Exercise A's reading 5: the creation answered what SquadOps's check had read before the approval.

def checked_then_created(broker):
    return rpc(broker, "owner", "approval", {"definition": "pilot"})


def test_the_launch_records_that_the_creation_answered_what_the_check_read(world):
    broker, api, _, _ = world
    assert checked_then_created(broker)["squadops_check"]["checked"] is True and len(api.checks) == 1
    queued = queue(broker)
    tick(broker)
    tick(broker)
    assert status(broker)["state"] == "started"
    assert checked_then_created(broker)["creation"] == {"campaign": queued["campaign"], "same_as_checked": True}


def test_the_record_is_made_from_the_campaign_read_back_when_the_creations_answer_was_lost(world):
    broker, api, _, restart = world
    queued = queue(broker)
    api.fault = "after_create"
    tick(broker)
    assert checked_then_created(broker)["creation"] is None
    api.fault = None
    tick(restart())
    assert checked_then_created(broker)["creation"] == {"campaign": queued["campaign"], "same_as_checked": True}


def test_a_creation_that_answers_a_field_more_than_the_check_read_starts_and_is_recorded_as_different(world):
    broker, api, _, _ = world
    api.rendering = change("policy", "added_since_the_check", None)
    queued = queue(broker)
    tick(broker)
    tick(broker)
    assert status(broker)["state"] == "started"
    assert checked_then_created(broker)["creation"] == {"campaign": queued["campaign"], "same_as_checked": False}
