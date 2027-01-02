"""The crew's deployments of SquadOps: who may ask for what, what a lost answer does, and who is told how it ended (#128).

`Service` answers as SquadOps's deploy service does (SIP-0119, read at its e24055f9): one record for one key, unless that
was refused; a refusal in its one shape, that often names the record in the way and not its own; no verification by the
client that asked, nor of what isn't waiting for one; the old record for what is verified and in service already.
"""
import io
import json
import os
import re
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime.campaigns import auth, cli, service, watch
from runtime.campaigns.auth import API, said
from runtime.campaigns.core import SIGN_IN_AWAY, Broker, NotSent, Refused, RefusedBySquadOps, Store
from runtime.campaigns.deploys import ASKS, CLIENTS
from runtime.campaigns.watch import STILL_HELD, UNANSWERED, UNREAD_DEPLOY, Watcher, mention

NEXT, MAIN_ONLY, OLD = "a" * 40, "b" * 40, "c" * 40
NOSTROMO = "e36650a0bc4f237b899252183f5352821ec7d711"
CHANNEL, THREAD = "d31a788c", "f" * 64


class Service:
    def __init__(self):
        self.calls, self.records, self.keys, self.held = [], {}, {}, {NEXT}
        self.authorized, self.lose, self.overdue, self.holds = {NEXT, MAIN_ONLY}, None, False, None
        self.sick, self.at_once, self.matches, self.frees, self.down = False, "running", True, True, False

    def on_next(self, revision):
        return revision in self.held

    def refuse(self, status, refusal, message, **details):
        body = {"detail": {"error": {"code": "DEPLOY_REFUSED", "message": message, "details": {"refusal": refusal, **details}}}}
        raise RefusedBySquadOps(status, said(urllib.error.HTTPError("x", status, "", {}, io.BytesIO(json.dumps(body).encode()))))

    def record(self, kind, revision, client, state="running"):
        rid = f"dpl_{len(self.records):012x}"
        self.records[rid] = {
            "record_id": rid, "kind": kind, "revision": revision, "state": state, "refusal": None, "said": "", "found": {},
            "leaves": None, "requested_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"), "requested_by": {"name": "a person", "client": client, "role": "deployer"},
            "steps": [{"step": "deploy", "started_at": "x", "overdue_at": "y", "ended_at": None, "result": None,
                       "facts": {"tail": ["a script's output"]}}], "images": {"runtime": "sha256:1"}, "verification": None}
        return self.records[rid]

    def __call__(self, client, method, path, body):
        self.calls.append((client, method, path, body))
        if self.lose == "before":
            raise NotSent(SIGN_IN_AWAY)
        if self.lose == "on its way":
            raise Refused("SquadOps response unreadable; do not infer success or retry a write")
        try:
            return json.loads(json.dumps(self.answer(client, method, path, body)))
        finally:
            if self.lose == "after" and method == "POST":  # a refusal is an answer too
                raise Refused("SquadOps response unreadable; do not infer success or retry a write")

    def answer(self, client, method, path, body):
        if path == "/api/v1/deploys/current":
            # The newest that isn't settled. A refused one never stood for anything, unless it still holds the box.
            held = self.holds if self.holds and self.records[self.holds]["state"] == "refused" else None
            return {"act_on": max((k for k, r in self.records.items() if r["state"] not in {"refused", "verified"}), default=held),
                    "recovery_overdue": self.overdue, "box_held_by": self.holds}
        if (method, path) == ("GET", "/api/v1/deploys"):
            return {"deploys": [self.records[k] for k in sorted(self.records, reverse=True)]}  # newest first
        if method == "GET":
            return self.records[path.rsplit("/", 1)[1]]
        if self.down:  # whatever is asked of it
            self.refuse(503, "host_unreadable", "docker doesn't answer")
        if path.endswith("/verifications"):
            record = self.records[path.split("/")[4]]
            if record["requested_by"]["client"] == client:
                self.refuse(403, "verifier_is_deployer", "whoever asked for a record doesn't verify it", record_id=record["record_id"])
            if record["verification"] is None:
                if record["state"] != "waiting_for_verification":
                    self.refuse(409, "not_waiting", f"the record is {record['state']}", record_id=record["record_id"])
                record["state"] = "verified" if self.matches else "not_matched"
                record["verification"] = {"result": "matched" if self.matches else "not_matched", "by": {"name": "a person"}, "at": "x",
                                          "readings": [{"reading": "images", "ok": self.matches, "said": "as built"}]}
            if self.frees and self.holds == record["record_id"]:  # and asked for again, it tries only this again
                self.holds = None
            return record
        earlier = self.records.get(self.keys.get(body["idempotency_key"]))
        if earlier and earlier["state"] != "refused":  # its History.by_key: a refused one made nothing, so its key is free
            return earlier
        deploys = body["action"] == "deploy"
        good = next((r for r in reversed(self.records.values()) if r["state"] == "verified"), None)
        running = next((r for r in self.records.values() if r["state"] == "running"), None)
        refusal = ((503, "host_unreadable", "docker doesn't answer") if self.sick else
                   (409, "deploy_in_progress", f"{running['record_id']} is under way") if deploys and running else
                   (409, "not_authorized", "no live authorization covers this for this revision")
                   if deploys and body["revision"] not in self.authorized else None)
        if deploys and not refusal and good and good["revision"] == body["revision"]:
            return good
        record = self.record(body["action"], body["revision"], client, "refused" if refusal else self.at_once)
        self.keys[body["idempotency_key"]] = record["record_id"]
        if refusal:
            record["said"] = refusal[2]
            self.refuse(*refusal, record_id=(running if "progress" in refusal[1] else record)["record_id"])
        return record


@pytest.fixture
def world(tmp_path):
    service, policy = Service(), {"clients": {"deploy": {"client_id": "deploy"}, "verify": {"client_id": "verify"}}}

    def verify(event, signer, prefix, expected):
        if not event or (event["signer"], event["prefix"], event["payload"]) != (signer, prefix, expected):
            raise Refused("decision is not an exact signed message")
    path = tmp_path / "b.sqlite3"
    return SimpleNamespace(service=service, policy=policy, path=path, broker=Broker(Store(path), service, policy, verify))


def ask(world, caller, command, rid="ask-1", signer=None, signed=None, tags=None, reads=True, **args):
    request = {"command": command, "args": args, "request_id": rid}
    event = {"signer": signer or caller, "prefix": "squadops-deploy", "payload": signed or dict(request), "id": "9" * 64,
             "tags": tags or [["h", CHANNEL], ["e", THREAD, "", "root"], ["e", "8" * 64, "", "reply"]]}
    world.broker.heard = None  # the service has a new broker for each caller
    try:
        return world.broker.handle(caller, {**request, "decision_event": event})
    finally:
        if reads and world.broker.heard:  # as the service does, once `campaignctl` has confirmed the answer
            world.broker.heard()


def deploy(world, caller="lambert", revision=NEXT, **more):
    return ask(world, caller, "deploy-request", revision=revision, reason="batch 3 is merged", **more)["result"]


def writes(world):
    return [c for c in world.service.calls if c[1] == "POST"]


def read(world, command, caller="brett", **args):
    return world.broker.handle(caller, {"command": command, "args": args})


# Who may ask for what.

ARGS = {"deploy-request": {"revision": NEXT, "reason": "r"}, "deploy-rollback": {"revision": OLD, "reason": "r"},
        "deploy-verify": {"record": "dpl_000000000000"}}


@pytest.mark.parametrize("command", ASKS)
@pytest.mark.parametrize("caller", ["mother", "ripley", "dallas", "parker", "brett", "ash", "lambert", "owner"])
def test_each_act_belongs_to_one_role_and_every_other_is_refused(world, caller, command):
    world.service.record("deploy", NEXT, "deploy", "waiting_for_verification")
    if caller == ASKS[command]:
        assert ask(world, caller, command, **ARGS[command])["replayed"] is False
        assert [c[0] for c in writes(world)] == [CLIENTS[command]]
    else:
        with pytest.raises(Refused, match=f"{command} belongs to {ASKS[command].capitalize()}"):
            ask(world, caller, command, **ARGS[command])
        assert world.service.calls == []


def test_one_role_deploys_another_verifies_and_they_never_share_a_login():
    assert len(set(ASKS.values())) == len(ASKS)
    assert CLIENTS["deploy-verify"] not in {CLIENTS["deploy-request"], CLIENTS["deploy-rollback"]}


# What may be deployed.

def test_a_commit_that_only_main_holds_is_refused_even_when_it_is_authorized(world):
    assert MAIN_ONLY in world.service.authorized
    with pytest.raises(Refused, match="`next` doesn't hold this commit"):
        deploy(world, revision=MAIN_ONLY)
    assert world.service.calls == []


def test_nostromo_itself_cant_be_deployed(world):
    with pytest.raises(Refused, match="`next` doesn't hold this commit"):
        deploy(world, revision=NOSTROMO)
    with pytest.raises(Refused, match="unexpected: repository"):
        ask(world, "lambert", "deploy-request", revision=NEXT, reason="r", repository="nostromo")
    assert world.service.calls == []


def test_a_commit_the_owner_did_not_authorize_is_refused_in_squadops_own_words(world):
    world.service.authorized.clear()
    with pytest.raises(Refused, match="HTTP 409.*no live authorization covers this.*reason: not_authorized; record: dpl_000000000000"):
        deploy(world)
    # The same request again repeats the refusal and asks nobody. With a new id it is a new attempt.
    world.service.authorized.add(NEXT)
    with pytest.raises(Refused, match="new attempt needs a new request id"):
        deploy(world)
    assert len(writes(world)) == 1
    assert deploy(world, rid="ask-2")["state"] == "running"


@pytest.mark.parametrize("value", ["a" * 9, "next", "A" * 40, None, NEXT + "\n"])
def test_only_a_full_commit_id_is_a_revision(world, value):
    with pytest.raises(Refused, match="full commit id"):
        deploy(world, revision=value)


@pytest.mark.parametrize("value", ["dpl_1", "../deploys", None])
def test_only_a_record_id_gets_into_a_path(world, value):
    for caller, command in (("brett", "deploy-verify"), ("mother", "deploy-record")):
        with pytest.raises(Refused, match="deploy record is named"):
            ask(world, caller, command, record=value)
    assert world.service.calls == []


# The signed request and its receipt.

@pytest.mark.parametrize("wrong", [{"signer": "ripley"}, {"signed": {"command": "deploy-request", "request_id": "ask-1",
                                                                      "args": {"revision": OLD, "reason": "batch 3 is merged"}}}])
def test_a_request_needs_its_own_roles_signature_on_this_very_commit(world, wrong):
    with pytest.raises(Refused, match="exact signed message"):
        deploy(world, **wrong)
    assert world.service.calls == []


def test_a_finished_request_is_answered_from_its_receipt_and_its_id_binds_it(world):
    first = deploy(world)
    again = ask(world, "lambert", "deploy-request", revision=NEXT, reason="batch 3 is merged")
    assert again == {"replayed": True, "result": first} and len(writes(world)) == 1
    with pytest.raises(Refused, match="already binds different content"):
        deploy(world, revision=OLD)


@pytest.mark.parametrize("lose, arrives", [("after", 1), ("before", 0)])
def test_a_lost_answer_is_asked_for_again_and_deploys_once(world, lose, arrives):
    world.service.lose = lose
    with pytest.raises(Refused, match="again with the same request id"):
        deploy(world)
    assert len(world.service.records) == arrives
    world.service.lose = None
    # Half an hour later its signature is too old to be taken again. It was checked the first time.
    world.broker.verify_event = lambda *_: pytest.fail("checked twice")
    assert deploy(world)["record"] == "dpl_000000000000" and len(world.service.records) == 1
    assert read(world, "deploy-tracked")[0]["thread"] == THREAD


@pytest.mark.parametrize("lose", ["after", "before"])
def test_a_request_sent_again_deploys_only_what_next_still_holds(world, lose):
    """The outside review of 2027-01-01: the first one may never have arrived, and SquadOps would take a commit of main."""
    world.service.lose = lose
    with pytest.raises(Refused):
        deploy(world)
    world.service.lose, sent = None, len(writes(world))
    world.service.held.clear()
    with pytest.raises(Refused, match="`next` doesn't hold this commit.*may have arrived all the same: read deploy-current"):
        deploy(world)
    assert len(writes(world)) == sent
    world.service.held.add(NEXT)  # Nothing was settled by that: the same request still stands, with its one key.
    assert deploy(world)["record"] == "dpl_000000000000" and len(world.service.records) == 1
    assert len({c[3]["idempotency_key"] for c in writes(world)}) == 1


def test_what_next_doesnt_hold_is_refused_before_anybody_signs_for_it(world):
    """So the refusal can be shown from a role's account without its Buzz key, before it is started (the plan's §2.14)."""
    with pytest.raises(Refused, match="`next` doesn't hold this commit, and the crew deploys nothing else$"):
        world.broker.handle(ASKS["deploy-request"], {"command": "deploy-request", "request_id": "check-1",
                                                     "args": {"revision": MAIN_ONLY, "reason": "a check"}})
    assert world.service.calls == [] and world.broker.store.db.execute("SELECT count(*) FROM receipts").fetchone()[0] == 0


def test_the_runbooks_three_checks_of_lambert_answer_what_it_says(world):
    """What the owner compares by eye before Lambert is started: each command as it is written there, from her account."""
    runbook = (Path(__file__).resolve().parents[1] / "docs/runbooks/campaign-control.md").read_text()
    steps = runbook[runbook.index("### Starting Lambert"):runbook.index("## The refusal tests of an exercise")]
    commands = re.findall(r"""ssh lambert@spark 'echo "(.+)" \| campaignctl (\S+) --request-id (\S+)'""", steps)
    answers = re.findall(r"^   - (`+)(.+)\1$", steps, re.M)
    assert [c[1] for c in commands] == ["deploy-verify", "deploy-rollback", "deploy-request"] and len(answers) == 3
    for (args, command, rid), (_, answer) in zip(commands, answers):
        args = json.loads(args.replace('\\"', '"').replace("COMMIT", MAIN_ONLY))
        with pytest.raises(Refused) as refused:
            world.broker.handle("lambert", {"command": command, "args": args, "request_id": rid})
        assert str(refused.value) == answer
    assert world.service.calls == []


def test_only_a_deploy_is_asked_about_next(world):
    world.service.held.clear()
    record = ask(world, "mother", "deploy-rollback", revision=OLD, reason="the deploy failed")["result"]["record"]
    world.service.records[record]["state"] = "waiting_for_verification"
    assert ask(world, "brett", "deploy-verify", rid="v-1", record=record)["result"]["state"] == "verified"


def test_a_refusal_whose_answer_was_lost_is_asked_for_again_and_refused_again(world):
    world.service.authorized.clear()
    answer = world.service.answer

    def lost(*call):
        try:
            return answer(*call)
        except RefusedBySquadOps:
            raise RefusedBySquadOps(503) from None
    world.service.answer = lost
    with pytest.raises(Refused, match="HTTP 503.*again with the same request id"):
        deploy(world)
    world.service.answer = answer
    with pytest.raises(Refused, match="no live authorization"):
        deploy(world)
    assert read(world, "deploy-tracked") == [] and len(world.service.records) == 2  # SquadOps looked at it afresh
    sent = len(writes(world))
    with pytest.raises(Refused, match="A new attempt needs a new request id"):
        deploy(world)
    assert len(writes(world)) == sent


# Rolling back, verifying and reading.

def test_a_rollback_needs_no_authorization_of_ours_and_is_verified_like_a_deploy(world):
    world.service.authorized.clear()
    record = ask(world, "mother", "deploy-rollback", revision=OLD, reason="the deploy failed")["result"]
    assert writes(world)[0][3]["action"] == "rollback" and record["kind"] == "rollback"
    world.service.records[record["record"]]["state"] = "waiting_for_verification"
    assert ask(world, "brett", "deploy-verify", rid="v-1", record=record["record"])["result"]["verification"] == {
        "result": "matched", "at": "x", "not_ok": []}


def test_a_restore_without_the_owners_word_names_the_backup_to_authorize(world):
    world.service.answer = lambda *_: world.service.refuse(
        409, "restore_not_authorized", "this rollback restores a backup, which needs the owner's authorization",
        backup="before-dpl_1.dump", rows_lost={"cycles": 3}, record_id="dpl_00000000000a")
    with pytest.raises(Refused, match="needs the owner's authorization.*backup: before-dpl_1.dump"):
        ask(world, "mother", "deploy-rollback", revision=OLD, reason="r")


def test_a_record_shows_no_person_no_script_output_and_no_image(world):
    record = deploy(world)["record"]
    shown = json.dumps(read(world, "deploy-record", record=record))
    assert '"state": "running"' in shown and '"step": "deploy"' in shown
    for private in ("a person", "a script's output", "sha256"):
        assert private not in shown
    assert read(world, "deploy-current")["act_on"] == record
    assert {c[0] for c in world.service.calls if c[1] == "GET"} == {"verify"}


def test_nothing_is_asked_before_the_owner_has_made_both_logins(world):
    for clients in ({}, {"deploy": {}}):
        world.policy["clients"] = clients
        for call in (lambda: deploy(world), lambda: read(world, "deploy-current")):
            with pytest.raises(Refused, match="has to create its two logins first"):
                call()
    assert read(world, "deploy-tracked") == [] and world.service.calls == []  # so the watcher has nothing to fail on


# The broker's own client.

def http(status, body):
    return urllib.error.HTTPError("x", status, "", {}, io.BytesIO(json.dumps(body).encode()))


def client(answer):
    api, sent = API({"api_url": "http://runtime", "clients": {"deploy": {"api_url": "http://deployer"}, "read": {}}}), []
    api.tokens = {"deploy": ("t", time.time() + 300), "read": ("t", time.time() + 300)}

    def open_(request, timeout):
        sent.append((request.full_url, timeout, request.get_header("Authorization")))
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(json.dumps(answer).encode())
    api.opener = SimpleNamespace(open=open_)
    return api, sent


def test_only_the_deploy_logins_go_to_the_deploy_service():
    api, sent = client({})
    api("deploy", "GET", "/api/v1/deploys/current", None)
    api("read", "GET", "/api/v1/campaigns", None)
    assert [(url, timeout) for url, timeout, _ in sent] == [("http://deployer/api/v1/deploys/current", 70), ("http://runtime/api/v1/campaigns", 30)]


@pytest.mark.parametrize("answer, held", [({"status": "ahead"}, True), ({"status": "identical"}, True), ({"status": "behind"}, False),
                                          ({"status": "diverged"}, False), (http(404, {}), False)])
def test_github_says_whether_next_holds_a_commit_and_gets_no_login(answer, held):
    api, sent = client(answer)
    assert api.on_next(NEXT) is held
    assert sent == [(f"https://api.github.com/repos/backspring-labs/squad-ops/compare/{NEXT}...next?per_page=1&page=2", 10, None)]


@pytest.mark.parametrize("answer", [http(403, {}), http(500, {}), urllib.error.URLError("away"), TimeoutError(), [], {}])
def test_an_unread_answer_about_next_deploys_nothing(answer):
    with pytest.raises(Refused, match="GitHub didn't say"):
        client(answer)[0].on_next(NEXT)


def test_a_refusal_keeps_only_the_named_details_in_their_own_shape():
    details = {"refusal": "box_held", "record_id": "dpl_00000000000a", "would_return_to": "not a commit", "log": "/home/somebody/x"}
    body = {"detail": {"error": {"code": "DEPLOY_REFUSED", "message": "m", "details": details}}}
    assert said(http(409, body))["deploy"] == {"refusal": "box_held", "record_id": "dpl_00000000000a"}


def test_explain_prints_the_line_to_sign(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.json").write_text(json.dumps({"revision": NEXT, "reason": "r"}))
    monkeypatch.setattr("sys.argv", ["campaignctl", "deploy-request", "--args", str(tmp_path / "a.json"), "--request-id", "ask-1", "--explain"])
    assert cli.main() == 0
    prefix, line = capsys.readouterr().out.strip().split(": ", 1)
    assert prefix == "squadops-deploy"
    assert json.loads(line) == {"command": "deploy-request", "args": {"revision": NEXT, "reason": "r"}, "request_id": "ask-1"}


# Who is told how it ended.

@pytest.fixture
def watched(world):
    world.posts, world.db, world.away = [], sqlite3.connect(":memory:"), False

    def rpc(request):
        if world.away and request["command"] in {"deploy-current", "deploy-record"}:
            raise Refused("SquadOps's sign-in server unreadable")
        return world.broker.handle("mother", request)

    world.rpc = rpc

    def poll(times=1):
        for _ in range(times):  # a new watcher each time, as after a restart
            Watcher(world.db, lambda request: world.rpc(request), lambda item, text, whom: world.posts.append((item["thread"], whom, text)), None).tell_deploy()
        new, world.posts = world.posts, []
        return new
    world.poll = poll
    return world


def ended(world, state, said="", action="deploy"):
    if action == "deploy":
        record = deploy(world)["record"]
    else:
        record = ask(world, "mother", "deploy-rollback", revision=OLD, reason="r")["result"]["record"]
    world.service.records[record].update(state=state, said=said)
    return record


def test_a_finished_deploy_wakes_brett_once_in_the_thread_of_the_request(watched):
    record = ended(watched, "running")
    assert watched.poll(3) == []
    watched.service.records[record]["state"] = "waiting_for_verification"
    [(thread, whom, text)] = watched.poll(3)
    assert (thread, whom) == (THREAD, "brett") and record in text and text.endswith("Next: Brett.")
    ask(watched, "brett", "deploy-verify", rid="v-1", record=record)
    assert watched.poll(2) == []  # Brett read the result, and says it himself
    watched.service.calls.clear()
    assert watched.poll(2) == [] and watched.service.calls == []  # and a verified one isn't read again


def test_a_program_wakes_no_paid_role():
    keys = {role: role + "'s key" for role in ("owner", "brett", "parker", "ripley", "dallas", "mother", "lambert")}
    assert (mention(False, keys), mention(True, keys), mention("brett", keys), mention("lambert", keys)) == (
        [], ["--mention", "owner's key"], ["--mention", "brett's key"], ["--mention", "lambert's key"])
    for paid in ("parker", "ripley", "dallas"):
        with pytest.raises(KeyError):
            mention(paid, keys)


def test_a_finished_rollback_wakes_brett_too(watched):
    ended(watched, "waiting_for_verification", action="rollback")
    [(_, whom, text)] = watched.poll(2)
    assert whom == "brett" and text.startswith("**SquadOps rollback finished:**")


def test_a_failed_deploy_goes_through_brett_because_mother_ignores_her_own_posts(watched):
    ended(watched, "failed", "the revision's *deploy* script failed")
    [(_, whom, text)] = watched.poll(2)
    assert whom == "brett" and r"the revision's \*deploy\* script failed" in text and "tell Mother what failed" in text


@pytest.mark.parametrize("action, state", [("rollback", "failed"), ("deploy", "interrupted"), ("rollback", "interrupted")])
def test_what_the_crew_cant_recover_from_goes_to_the_owner(watched, action, state):
    watched.service.overdue = state == "interrupted"  # as SquadOps reads it from the first moment
    ended(watched, state, "the service was started again", action=action)
    [(_, whom, text)] = watched.poll(3)
    assert whom is True and text.startswith(f"@jladd **SquadOps {action} {state}:**") and text.endswith("Next: you.")


@pytest.mark.parametrize("state", ["running", "waiting_for_verification", "failed", "not_matched"])
def test_one_that_nobody_finishes_in_time_goes_to_the_owner_once(watched, state):
    ended(watched, state)
    watched.poll()
    watched.service.overdue = True
    [(_, whom, text)] = watched.poll(3)
    assert whom is True and "overdue" in text and text.endswith("Next: you.")


def test_a_restart_of_squadops_is_no_news_but_half_an_hour_without_an_answer_is(watched):
    ended(watched, "running")
    watched.away = True
    assert watched.poll(UNREAD_DEPLOY - 1) == []
    [(_, whom, text)] = watched.poll(3)
    assert whom is True and "nothing is assumed" in text


def test_what_a_later_request_has_answered_is_not_told(watched):
    ended(watched, "failed")
    ask(watched, "mother", "deploy-rollback", rid="back", revision=OLD, reason="r")
    assert watched.poll() == []  # the failure has been acted on, and the rollback still runs


def test_an_old_request_sent_again_hides_no_rollback(watched):
    """The outside review of 2027-01-01: A's answer is lost, A fails, rollback B waits for its verification, and only then
    A is sent again. Brett has to hear of B, or SquadOps's box stays held."""
    watched.service.lose = "after"
    with pytest.raises(Refused):
        deploy(watched)
    watched.service.lose = None
    [failed] = watched.service.records
    watched.service.records[failed].update(state="failed", said="the revision's deploy script failed")
    back = ask(watched, "mother", "deploy-rollback", rid="back", revision=OLD, reason="A failed")["result"]["record"]
    watched.service.records[back]["state"] = "waiting_for_verification"
    assert deploy(watched)["record"] == failed
    assert [row["record"] for row in read(watched, "deploy-tracked")] == [back, failed]
    [(_, whom, text)] = watched.poll(3)
    assert whom == "brett" and text.startswith("**SquadOps rollback finished:**") and back in text
    ask(watched, "brett", "deploy-verify", rid="v-1", record=back)
    watched.poll()
    watched.broker.store.db.execute("UPDATE deploy_attempts SET sent=sent-3600")
    watched.service.calls.clear()
    assert watched.poll(3) == [] and watched.service.calls == []  # A failed, and B settled it


def test_a_deploy_refused_after_its_answer_is_told_once_with_its_reason(watched):
    record = ended(watched, "running")
    assert watched.poll(2) == []
    watched.service.records[record].update(state="refused", said="the model qwen3.8-27b isn't loaded")
    [(thread, whom, text)] = watched.poll(31)
    assert thread == THREAD and whom == "lambert" and "refused:" in text and "the model qwen3.8-27b isn't loaded. Nothing in service changed" in text
    assert "there is nothing to roll back" in text and f"record `{record}`" in text and text.endswith("Next: Lambert.")
    watched.service.calls.clear()
    assert watched.poll(2) == [] and watched.service.calls == []


def test_a_refused_rollback_reaches_mother_and_what_it_was_to_replace_is_followed_again(watched):
    failed = ended(watched, "failed", "its deploy script failed")
    assert len(watched.poll()) == 1
    back = ask(watched, "mother", "deploy-rollback", rid="back", revision=OLD, reason="r")["result"]["record"]
    watched.service.records[back].update(state="refused", said="a model it needs isn't there")
    [(_, whom, text)] = watched.poll(3)
    assert whom == "brett" and "still stands" in text and "Brett, tell Mother" in text
    watched.service.overdue = True
    [(_, whom, text)] = watched.poll(3)
    assert whom is True and text.startswith("@jladd **SquadOps deploy overdue:**") and failed in watched.service.records


def test_the_one_that_waits_for_somebody_is_followed_beside_a_newer_one(watched):
    waits = ended(watched, "waiting_for_verification")
    back = ask(watched, "mother", "deploy-rollback", rid="back", revision=OLD, reason="r")["result"]["record"]
    watched.service.records[back].update(state="refused", said="a model it needs isn't there")
    told = watched.poll()  # both at the first look, before the refused one is over
    assert [whom for _, whom, _ in told] == ["brett", "brett"]
    assert "rollback refused" in told[0][2] and "deploy finished" in told[1][2] and waits in told[1][2]


def test_what_could_not_be_posted_is_told_at_the_next_poll(watched):
    record = ended(watched, "refused", "its checks failed")
    item, = read(watched, "deploy-tracked")

    def away(*_):
        raise RuntimeError("the relay is away")
    with pytest.raises(RuntimeError):
        Watcher(watched.db, lambda request: watched.broker.handle("mother", request), away, None).tell_deploy()
    assert item["record"] == record and len(watched.poll(3)) == 1


def test_one_post_that_always_fails_keeps_nothing_else_from_being_told(watched):
    waits = ended(watched, "waiting_for_verification")
    back = ask(watched, "mother", "deploy-rollback", rid="back", revision=OLD, reason="r")["result"]["record"]
    watched.service.records[back].update(state="refused", said="a model it needs isn't there")
    posts = []

    def publish(item, text, whom):
        if item["record"] == back:
            raise RuntimeError("its thread is gone")
        posts.append(text)
    for _ in range(3):
        with pytest.raises(RuntimeError, match="its thread is gone"):
            Watcher(watched.db, lambda request: watched.broker.handle("mother", request), publish, None).tell_deploy()
    assert len(posts) == 1 and waits in posts[0]


@pytest.mark.parametrize("tags, thread", [([["h", CHANNEL]], "9" * 64), ([["h", CHANNEL], ["e", THREAD, "", "reply"]], THREAD),
                                          ([["h", "elsewhere", ""], ["h", CHANNEL]], "9" * 64)])
def test_the_thread_is_the_requests_own(world, tags, thread):
    deploy(world, tags=tags)
    [row] = read(world, "deploy-tracked")
    assert (row["channel"], row["thread"]) == (CHANNEL, thread)


# A request whose answer never came (the review of 2027-01-01: nobody followed it until its role sent it again).

ACTS = {"deploy": ("lambert", "deploy-request", NEXT), "rollback": ("mother", "deploy-rollback", OLD)}
DEPLOYER_WOKEN = "lambert"  # by what its own request was refused for: that model is local


def lost(world, how="after", action="deploy", rid="ask-1"):
    caller, command, commit = ACTS[action]
    world.service.lose = how
    with pytest.raises(Refused, match="answer didn't arrive"):
        ask(world, caller, command, rid=rid, revision=commit, reason="batch 3 is merged")
    world.service.lose = None
    return max(world.service.records, default=None)


@pytest.mark.parametrize("action", ACTS)
def test_a_request_without_an_answer_is_followed_although_nobody_sends_it_again(watched, action):
    record, sent = lost(watched, action=action), len(writes(watched))
    watched.service.records[record]["state"] = "waiting_for_verification"
    [(thread, whom, text)] = watched.poll(3)
    assert (thread, whom) == (THREAD, "brett") and f"SquadOps {action} finished" in text and record in text
    caller, command, commit = ACTS[action]  # and sent again after that, it is answered without asking SquadOps
    assert ask(watched, caller, command, revision=commit, reason="batch 3 is merged")["replayed"] is True and len(writes(watched)) == sent


def test_one_that_next_no_longer_holds_cant_be_sent_again_and_is_followed_all_the_same(watched):
    record = lost(watched)
    watched.service.held.clear()
    with pytest.raises(Refused, match="may have arrived all the same"):
        deploy(watched)
    watched.service.records[record].update(state="failed", said="its deploy script failed")
    [(_, whom, text)] = watched.poll(3)
    assert whom == "brett" and "SquadOps deploy failed" in text


def test_a_broker_that_stopped_in_the_middle_finds_its_request_again(watched, tmp_path):
    answer = watched.service.answer

    def stopped(*call):
        answer(*call)
        raise KeyboardInterrupt
    watched.service.answer = stopped
    with pytest.raises(KeyboardInterrupt):
        deploy(watched)
    watched.service.answer = answer
    watched.broker = Broker(Store(tmp_path / "b.sqlite3"), watched.service, watched.policy, None)
    watched.service.records["dpl_000000000000"]["state"] = "waiting_for_verification"
    assert [whom for _, whom, _ in watched.poll(3)] == ["brett"]


def test_one_that_never_arrived_reaches_the_owner_once_and_can_still_be_sent_again(watched):
    lost(watched, "on its way")
    assert watched.poll(UNANSWERED - 1) == []
    [(thread, whom, text)] = watched.poll(30)
    assert (thread, whom) == (THREAD, True) and "nothing began" in text and "Lambert's, with the same request id" in text
    assert deploy(watched)["state"] == "running" and len(watched.service.records) == 1
    assert read(watched, "deploy-unanswered") == {"read": True, "requests": [], "unheard": []}


def test_while_squadops_list_cant_be_read_nothing_is_said_to_have_failed(watched):
    record = lost(watched)
    watched.service.lose = "before"
    assert watched.poll(UNREAD_DEPLOY - 1) == []
    [(_, whom, text)] = watched.poll(5)
    assert whom is True and "nothing is assumed" in text and "nothing began" not in text
    watched.service.lose = None
    watched.poll()
    assert [row["record"] for row in read(watched, "deploy-tracked")] == [record]


def test_a_refusal_that_nobody_heard_is_told_with_its_reason(watched):
    record = lost(watched)
    watched.service.records[record].update(state="refused", said="no live authorization covers this")
    [(_, whom, text)] = watched.poll(3)
    assert whom == "lambert" and "no live authorization covers this" in text
    with pytest.raises(Refused, match="no live authorization covers this.*new attempt needs a new request id"):
        deploy(watched)


@pytest.mark.parametrize("authorized", [True, False])
def test_what_another_request_was_answered_with_isnt_taken_for_the_lost_one(world, authorized):
    lost(world, "on its way")
    if authorized:
        deploy(world, rid="ask-2")
    else:
        world.service.authorized.clear()
        with pytest.raises(Refused, match="no live authorization"):
            deploy(world, rid="ask-2")
    assert [row["id"] for row in read(world, "deploy-unanswered")["requests"]] == ["ask-1"]


@pytest.mark.parametrize("client, kind, commit", [("squadops-cli", "deploy", NEXT), ("deploy", "rollback", NEXT), ("deploy", "deploy", OLD)])
def test_somebody_elses_record_isnt_taken_for_ours(world, client, kind, commit):
    lost(world, "on its way")
    world.service.record(kind, commit, client)
    assert len(read(world, "deploy-unanswered")["requests"]) == 1


def test_a_record_from_before_the_request_isnt_taken_for_it(world):
    world.service.record("deploy", NEXT, "deploy")
    lost(world, "on its way")
    assert len(read(world, "deploy-unanswered")["requests"]) == 1


def test_without_an_open_request_squadops_isnt_asked_for_its_list(world):
    deploy(world)
    world.service.calls.clear()
    assert read(world, "deploy-unanswered") == {"read": True, "requests": [], "unheard": []} and world.service.calls == []


def test_what_was_not_sent_is_no_lost_answer_unless_an_earlier_one_is(watched):
    watched.service.lose = "before"
    with pytest.raises(Refused, match="the request was not sent. Send it again with the same request id"):
        deploy(watched)
    assert read(watched, "deploy-unanswered")["requests"] == []  # its role has heard it
    lost(watched)
    watched.service.lose = "before"
    with pytest.raises(Refused, match="the request was not sent"):
        deploy(watched)
    watched.service.lose = None
    watched.poll()
    assert len(read(watched, "deploy-tracked")) == 1


@pytest.mark.parametrize("fault, said", [(http(401, {}), "service authentication failed; ask the owner to check provisioning"),
                                         (http(400, {}), "service authentication failed; ask the owner to check provisioning"),
                                         (http(503, {}), "the request was not sent. Send it again"), (None, "client signing key must be")])
def test_a_refused_sign_in_is_told_as_what_it_is(world, monkeypatch, tmp_path, fault, said):
    """The review of 2027-01-01: each of these read "SquadOps's answer didn't arrive. Send it again", for ever."""
    login = {"client_id": "deploy", "token_url": "http://keycloak/t", "api_url": "http://deployer", "kid": "k", "key_file": str(tmp_path / "none.pem")}
    api, _ = client(fault)
    api.config["clients"]["deploy"], api.tokens, api.on_next = login, {}, lambda revision: True
    if fault:
        monkeypatch.setattr(auth, "assertion", lambda c: "signed")
    world.broker.api = api
    with pytest.raises(Refused, match=said) as refused:
        deploy(world)
    assert "didn't arrive" not in str(refused.value)
    assert ("Send it again" in str(refused.value)) is ("503" in str(getattr(fault, "code", "")))
    assert read(world, "deploy-unanswered")["requests"] == []


def test_squadops_own_refusal_with_a_5xx_is_an_answer_and_any_other_isnt(world):
    answer = world.service.answer
    for told, waits in ((lambda *_: world.service.refuse(503, "host_unreadable", "docker doesn't answer", record_id="dpl_00000000000a"), 0),
                        (lambda *_: (_ for _ in ()).throw(RefusedBySquadOps(502)), 1)):
        world.service.answer = told
        with pytest.raises(Refused, match="again with the same request id"):
            deploy(world)
        world.service.answer = answer
        assert len(read(world, "deploy-unanswered")["requests"]) == waits


def test_a_revision_that_is_verified_already_is_not_followed(world):
    answer = world.service.answer
    world.service.answer = lambda *call: {**answer(*call), "state": "verified"}
    assert deploy(world)["state"] == "verified" and read(world, "deploy-tracked") == []


# Which attempt a record belongs to (the outside review of 2027-01-01, and what random runs on SquadOps's own service found).

def states(world):
    return {row["id"]: row["state"] for row in world.broker.store.db.execute("SELECT id,state FROM receipts")}


def refused(world, match, rid="ask-1"):
    with pytest.raises(Refused, match=match):
        deploy(world, rid=rid)


def test_a_refusal_the_role_has_heard_isnt_taken_for_the_answer_to_its_next_attempt(watched):
    """The outside review: refused with 503, sent again, begun, its answer lost. The crew was told "refused", and nobody
    followed the live deploy."""
    watched.service.sick = True
    refused(watched, "docker doesn't answer.*same request id")
    watched.service.sick = False
    record = lost(watched)
    watched.service.records[record]["state"] = "waiting_for_verification"
    [(_, whom, text)] = watched.poll(UNANSWERED + 3)
    assert whom == "brett" and record in text and states(watched)["ask-1"] == "done"


def test_an_attempt_that_began_counts_and_not_the_refused_one_before_it(watched):
    watched.service.sick = True
    lost(watched)
    watched.service.sick = False
    record = lost(watched)
    assert [r["state"] for r in watched.service.records.values()] == ["refused", "running"]
    watched.service.records[record]["state"] = "waiting_for_verification"
    [(_, whom, text)] = watched.poll(UNANSWERED + 3)
    assert whom == "brett" and record in text and states(watched)["ask-1"] == "done"


def test_a_request_is_refused_only_when_every_attempt_is(watched):
    watched.service.sick = True
    lost(watched)
    lost(watched, "on its way")
    assert watched.poll(UNANSWERED - 1) == [] and states(watched)["ask-1"] == "pending"
    [(_, whom, text)] = watched.poll(5)
    assert whom is True and "sent it 2 times. SquadOps refused 1: docker doesn't answer." in text and "nothing began" in text
    lost(watched)
    watched.poll(UNANSWERED + 3)
    assert states(watched)["ask-1"] == "pending"  # two refusals for three attempts


def test_refused_each_time_it_is_told_once(watched):
    watched.service.sick = True
    lost(watched)
    lost(watched)
    [(_, whom, text)] = watched.poll(UNANSWERED + 3)
    assert whom == "lambert" and "refused:" in text and "docker doesn't answer" in text and states(watched)["ask-1"] == "refused"


def test_a_refusal_that_names_the_record_in_the_way_says_nothing_of_it(watched):
    """SquadOps's refusal names the deploy that is under way. That is the lost one, live, and was taken for a refused one."""
    record = lost(watched)
    refused(watched, f"{record} is under way", rid="ask-2")
    watched.service.records[record]["state"] = "waiting_for_verification"
    [(_, whom, text)] = watched.poll(UNANSWERED + 3)
    assert whom == "brett" and record in text and states(watched) == {"ask-1": "done", "ask-2": "refused"}


def test_another_requests_refusal_isnt_taken_for_the_lost_one_though_it_names_another_record(watched):
    lost(watched, "on its way")
    watched.service.record("deploy", OLD, "squadops-cli")
    refused(watched, "is under way", rid="ask-2")
    [(_, whom, text)] = watched.poll(UNANSWERED + 3)
    assert whom is True and "isn't in SquadOps's list" in text and states(watched)["ask-1"] == "pending"


def test_what_could_be_either_requests_is_followed_and_called_unclear(watched):
    lost(watched, "on its way")
    record = lost(watched, rid="ask-2")
    assert watched.poll(UNANSWERED - 1) == [] and [row["record"] for row in read(watched, "deploy-tracked")] == [record]
    told = watched.poll(10)
    assert [whom for _, whom, _ in told] == [True, True] and all(record in text and "can't tell" in text for _, _, text in told)
    assert set(states(watched).values()) == {"pending"}
    watched.service.records[record]["state"] = "waiting_for_verification"
    assert [whom for _, whom, _ in watched.poll(10)] == ["brett"]
    lost(watched, "on its way")  # sent again in vain, it is no clearer, and never "nothing began"
    assert all("can't tell" in text for _, _, text in watched.poll(10))
    assert deploy(watched, rid="ask-2")["record"] == record  # now it is clear whose it is, and that the other one never arrived
    lost(watched, "on its way")
    [(_, whom, text)] = watched.poll(10)
    assert whom is True and "nothing began" in text


def test_of_two_records_that_began_neither_is_called_its_own(watched):
    """One request makes one record that begins. So somebody else used our login, or our own memory of a request is gone."""
    lost(watched, "on its way")
    both = {watched.service.record("deploy", NEXT, "deploy", state)["record_id"] for state in ("failed", "waiting_for_verification")}
    told = watched.poll(UNANSWERED + 3)
    assert {row["record"] for row in read(watched, "deploy-tracked")} == both and states(watched)["ask-1"] == "pending"
    assert [whom for _, whom, _ in told] == ["brett", True] and "can't tell" in told[1][2]


def test_a_plain_refusal_of_the_next_attempt_says_nothing_of_the_one_before(watched):
    """Not of SquadOps's deploy service but of its sign-in, before anybody looked for the earlier attempt."""
    record, answer = lost(watched), watched.service.answer
    watched.service.answer = lambda *_: (_ for _ in ()).throw(RefusedBySquadOps(401))
    refused(watched, "HTTP 401.*earlier attempt got no answer and may have arrived")
    watched.service.answer = answer
    watched.service.records[record]["state"] = "waiting_for_verification"
    assert [whom for _, whom, _ in watched.poll(3)] == ["brett"] and states(watched)["ask-1"] == "done"
    watched.service.answer = lambda *_: (_ for _ in ()).throw(RefusedBySquadOps(401))
    refused(watched, "HTTP 401", rid="ask-2")  # and alone it is an answer
    watched.service.answer = answer
    assert states(watched)["ask-2"] == "refused" and read(watched, "deploy-unanswered")["requests"] == []


def test_the_old_record_that_answers_a_new_request_is_still_the_lost_ones(watched):
    record = lost(watched)
    watched.service.records[record]["state"] = "verified"
    assert deploy(watched, rid="ask-2")["record"] == record
    told = watched.poll(UNANSWERED + 3)
    assert [whom for _, whom, _ in told] == [False] and "verified" in told[0][2] and states(watched)["ask-1"] == "done"


def test_an_old_record_that_either_could_have_made_is_unclear(watched):
    lost(watched, "on its way", rid="ask-2")
    record = lost(watched)
    watched.service.records[record]["state"] = "verified"
    assert deploy(watched, rid="ask-2")["record"] == record
    told = [text for _, whom, text in watched.poll(UNANSWERED + 3) if whom is True]
    assert len(told) == 1 and "can't tell" in told[0] and states(watched)["ask-1"] == "pending"


@pytest.mark.parametrize("begun", [False, True])
def test_an_attempt_that_arrives_after_the_next_one_was_refused_is_followed(watched, begun):
    lost(watched, "on its way")
    watched.service.sick = True
    refused(watched, "docker doesn't answer")
    watched.service.sick = False
    if begun:  # and refused a moment after its answer
        first = deploy(watched)["record"]
        watched.service.records[first].update(state="refused", said="a model is missing")
        assert [whom for _, whom, _ in watched.poll()] == ["lambert"]
    assert watched.poll(3) == []
    record = watched.service.record("deploy", NEXT, "deploy", "waiting_for_verification")["record_id"]
    [(_, whom, text)] = watched.poll(UNANSWERED + 3)
    assert whom == "brett" and record in text


def test_each_of_two_refused_requests_gets_its_own_refusal(watched):
    watched.service.sick = True
    lost(watched)
    lost(watched, rid="ask-2")
    assert read(watched, "deploy-unanswered")["requests"] == [] and states(watched) == {"ask-1": "refused", "ask-2": "refused"}
    assert [whom for _, whom, _ in watched.poll(UNANSWERED + 3)] == ["lambert", "lambert"]


def test_an_attempt_that_was_plainly_refused_isnt_waited_for(watched):
    watched.service.sick = True
    lost(watched)
    answer, watched.service.answer = watched.service.answer, lambda *_: (_ for _ in ()).throw(RefusedBySquadOps(401))
    refused(watched, "HTTP 401")
    watched.service.answer = answer
    assert [whom for _, whom, _ in watched.poll(UNANSWERED + 3)] == ["lambert"] and states(watched)["ask-1"] == "refused"


def test_what_brett_has_heard_isnt_told_again_when_the_request_is_cleared_up(watched):
    lost(watched, "on its way")
    record = lost(watched, rid="ask-2")
    watched.service.records[record]["state"] = "waiting_for_verification"
    assert [whom for _, whom, _ in watched.poll(2)] == ["brett"]
    watched.service.matches = False
    assert ask(watched, "brett", "deploy-verify", rid="v-1", record=record)["result"]["state"] == "not_matched"
    assert deploy(watched, rid="ask-2")["record"] == record
    assert [whom for _, whom, _ in watched.poll(UNANSWERED + 3)] == [True]  # the owner, about the other request


def test_a_late_attempt_is_looked_for_during_one_hour(watched):
    lost(watched, "on its way")
    watched.service.sick = True
    refused(watched, "docker doesn't answer")
    for age, looks in ((3500, 1), (200, 0)):
        watched.broker.store.db.execute("UPDATE deploy_attempts SET sent=sent-?", (age,))
        watched.service.calls.clear()
        assert watched.poll() == [] and len(watched.service.calls) == looks


def test_each_record_that_could_be_a_requests_own_is_remembered(watched):
    """Random runs found it: a third request was answered with the one record, and the owner then read that "nothing began"."""
    lost(watched, "on its way")
    first = lost(watched, rid="ask-2")
    watched.service.records[first]["state"] = "failed"
    second = lost(watched, rid="ask-3")
    watched.poll()
    assert deploy(watched, rid="ask-3")["record"] == second
    unclear = [text for _, whom, text in watched.poll(UNANSWERED + 3) if whom is True]
    assert len(unclear) == 2 and all(first in text and "can't tell" in text for text in unclear)


def test_a_settled_request_isnt_settled_again(watched):
    """Random runs found it: the watcher's every look failed from then on."""
    lost(watched, "on its way")
    watched.service.record("deploy", NEXT, "deploy", "verified")
    assert deploy(watched)["state"] == "verified"
    lost(watched, "on its way", action="rollback", rid="back")
    told = watched.poll(UNANSWERED + 3)
    assert [whom for _, whom, _ in told] == [False, True] and "verified" in told[0][2] and "rollback without an answer" in told[1][2]


def test_a_refusal_between_two_attempts_of_another_request_is_unclear(watched):
    lost(watched, "on its way")
    watched.service.sick = True
    lost(watched, rid="ask-2")
    refused(watched, "docker doesn't answer")
    [(_, whom, text)] = watched.poll(UNANSWERED + 3)
    assert whom is True and "can't tell" in text and states(watched)["ask-2"] == "pending"


def test_a_refusal_after_the_other_request_was_settled_is_clear(watched):
    lost(watched, "on its way")
    watched.service.sick = True
    refused(watched, "docker doesn't answer")
    lost(watched, rid="ask-2")
    assert [whom for _, whom, _ in watched.poll(UNANSWERED + 3)] == ["lambert"] and states(watched)["ask-2"] == "refused"


def test_one_that_begins_while_another_is_refused_is_the_lost_one(watched):
    lost(watched, "on its way")
    answer = watched.service.answer

    def late(*call):  # the lost one gets there just before
        watched.service.answer = answer
        watched.service.record("deploy", NEXT, "deploy")
        return answer(*call)
    watched.service.answer = late
    refused(watched, "is under way", rid="ask-2")
    assert watched.poll(UNANSWERED + 3) == [] and states(watched) == {"ask-1": "done", "ask-2": "refused"}
    assert len(read(watched, "deploy-tracked")) == 1


def test_a_record_that_a_delayed_attempt_could_have_made_too_is_unclear(watched):
    """Random runs found it: the open request was called done with the record that the delayed one had made."""
    lost(watched, "on its way")
    lost(watched, "on its way", rid="ask-2")
    watched.service.sick = True
    refused(watched, "docker doesn't answer", rid="ask-2")
    watched.service.sick = False
    record = watched.service.record("deploy", NEXT, "deploy", "waiting_for_verification")["record_id"]
    told = watched.poll(UNANSWERED + 3)
    assert [whom for _, whom, _ in told] == ["brett", True] and record in told[0][2] and "can't tell" in told[1][2]


def test_an_attempt_older_than_an_hour_makes_nothing_unclear(watched):
    lost(watched, "on its way")
    watched.service.sick = True
    refused(watched, "docker doesn't answer")
    watched.service.sick = False
    watched.broker.store.db.execute("UPDATE deploy_attempts SET sent=sent-3600")
    lost(watched, rid="ask-2")
    watched.poll()
    assert states(watched)["ask-2"] == "done"


def test_a_request_whose_record_stands_makes_no_other_one(watched):
    lost(watched, "on its way")
    first = deploy(watched)["record"]
    watched.service.records[first]["state"] = "failed"
    watched.poll()
    lost(watched, rid="ask-2")
    watched.poll()
    assert states(watched) == {"ask-1": "done", "ask-2": "done"}


# Every ending, with the box given back or not, and with the answer that tells of it received, lost on its way to the broker,
# or never read by the role.

@pytest.mark.parametrize("held", [False, True], ids=["free", "held"])
@pytest.mark.parametrize("answer", ["received", "lost", "unread"])
@pytest.mark.parametrize("action", ACTS)
@pytest.mark.parametrize("state", ["refused", "verified", "not_matched"])
def test_each_ending_reaches_whose_move_it_is_once(watched, state, action, answer, held):
    service = watched.service
    service.matches, service.frees = state != "not_matched", not held
    if state == "refused":  # by a check that had ended before SquadOps wrote its answer
        caller, command, commit = ACTS[action]
        service.at_once, service.lose = "refused", "after" if answer == "lost" else None
        with pytest.raises(Refused, match="didn't arrive" if answer == "lost" else "SquadOps refused"):
            ask(watched, caller, command, reads=answer != "unread", revision=commit, reason="r")
        [record] = service.records
        service.holds = record if held else None
    else:
        record = ended(watched, "waiting_for_verification", action=action)
        service.holds = record
        assert [whom for _, whom, _ in watched.poll(2)] == ["brett"]
        service.lose = "after" if answer == "lost" else None
        if answer == "lost":
            with pytest.raises(Refused, match="didn't arrive"):
                ask(watched, "brett", "deploy-verify", rid="v-1", record=record)
        else:
            assert ask(watched, "brett", "deploy-verify", rid="v-1", reads=answer != "unread", record=record)["result"]["state"] == state
    service.lose = None
    told = [whom for _, whom, _ in watched.poll(STILL_HELD + 30)]
    # The answer itself told the role whose move it is. Lost, it is told here: Brett, who passes it on to Mother, or nobody woken.
    expected = [] if answer == "received" else [
        {"refused": "lambert" if action == "deploy" else "brett", "verified": False, "not_matched": "brett"}[state]]
    if state == "not_matched":  # It holds the box until it is rolled back. SquadOps says when that takes too long.
        assert told == expected
        service.overdue = True
        assert [whom for _, whom, _ in watched.poll(30)] == [True]
        return
    assert told == expected + [True] * held
    if held and state == "verified":  # what the owner is told to have done
        service.frees = True
        ask(watched, "brett", "deploy-verify", rid="v-2", record=record)
    service.holds = None
    assert watched.poll(3) == []
    service.calls.clear()
    assert watched.poll(3) == [] and service.calls == []  # over


def test_a_verification_that_doesnt_match_tells_mother_through_brett(watched):
    record = ended(watched, "waiting_for_verification")
    watched.poll()
    watched.service.records[record]["state"] = "not_matched"
    [(thread, whom, text)] = watched.poll(3)
    assert (thread, whom) == (THREAD, "brett") and "not matched:" in text and f"`{record}`, and tell Mother what" in text


def test_a_verified_revision_that_keeps_the_box_reaches_the_owner_with_what_helps(watched):
    record = ended(watched, "waiting_for_verification")
    watched.poll()
    watched.service.holds, watched.service.frees = record, False
    ask(watched, "brett", "deploy-verify", rid="v-1", record=record)
    assert watched.poll(STILL_HELD - 1) == []
    [(_, whom, text)] = watched.poll(30)
    assert whom is True and "still holds its box" in text and "is verified" in text and "a new request id" in text and text.endswith("Next: you.")


# The answer on its last way, from the broker to the role, over the broker's own socket.

@pytest.fixture
def served(watched, monkeypatch):
    """The real service and `campaignctl`'s own call. `served.ask(how)`: the caller reads the answer, is gone before it
    comes, or is gone once it has arrived and before it is read."""
    with tempfile.TemporaryDirectory(prefix="campaign-answer-") as directory:
        path, asked, gone = directory + "/s", threading.Event(), threading.Event()
        config = {"callers": {}, "clients": {}, "database": str(watched.path), "window_flag": directory + "/flag"}
        server = service.Server(path, config)
        config["clients"] = watched.policy["clients"]

        def api(*call):
            asked.set()
            assert gone.wait(5)
            return watched.service(*call)
        api.on_next = watched.service.on_next
        server.api, server.faults = api, []
        server.handle_error = lambda *_: server.faults.append(sys.exc_info()[1])  # it would go into the journal
        monkeypatch.setattr(service, "verifier", lambda _: lambda *_: None)
        if sys.platform != "linux":  # who calls is Linux's to say, and has its own tests
            monkeypatch.setattr(service.Handler, "peer", lambda _: os.getuid())

        def send(caller, command, how="reads", rid=None, **args):
            request = {"command": command, "args": args}
            if rid:
                request.update(request_id=rid, decision_event={"id": "9" * 64, "tags": [["h", CHANNEL], ["e", THREAD, "", "root"]]})
            config["callers"] = {str(os.getuid()): caller}
            asked.clear()
            gone.clear() if how == "gone" else gone.set()
            if how == "reads":
                return cli.call(request, path)
            with socket.socket(socket.AF_UNIX) as sock:
                sock.settimeout(5)
                sock.connect(path)
                sock.sendall(json.dumps(request).encode() + b"\n")
                if how == "gone":
                    assert asked.wait(5)  # so the broker knows by now who called
                elif how == "unread":
                    assert sock.recv(1, socket.MSG_PEEK) == b"{"
                elif how == "stays":  # an older `campaignctl`, or one that hangs
                    return json.loads(sock.makefile("rb").readline()), sock.recv(1)
            gone.set()
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        watched.send = send
        watched.rpc = lambda request: send("mother", request["command"], **request["args"])
        try:
            yield watched
        finally:
            gone.set()
            server.shutdown()
            thread.join(5)
            server.server_close()
        assert server.faults == []


@pytest.mark.parametrize("how", ["reads", "gone", "unread"])
@pytest.mark.parametrize("answer", ["not_matched", "verified", "refused_in_its_record", "deploy_refused", "rollback_refused",
                                    "verification_refused", "nothing_sent"])
def test_an_answer_that_its_role_didnt_read_is_told_in_the_thread(served, answer, how):
    """The review of 2027-01-02: a mismatch counted as heard before it was sent, so a caller that was gone kept it from everybody."""
    stand_in, wakes, says = served.service, "brett", "test says no"
    caller, command, args = "mother", "deploy-rollback", {"revision": OLD, "reason": "r"}
    if answer in {"not_matched", "verified", "verification_refused"}:
        record = ended(served, "waiting_for_verification")
        assert len(served.poll(2)) == 1
        caller, command, args = "brett", "deploy-verify", {"record": record}
        stand_in.matches = answer == "not_matched" and False or answer == "verified"
        wakes, says = ("brett", "tell Mother what") if answer == "not_matched" else (False, "everything read of it matched")
    elif answer in {"refused_in_its_record", "deploy_refused"}:
        caller, command, args = ASKS["deploy-request"], "deploy-request", {"revision": NEXT, "reason": "r"}
        wakes, says = DEPLOYER_WOKEN, "Nothing in service changed" if answer == "refused_in_its_record" else "no live authorization"
        stand_in.at_once = "refused"
        if answer == "deploy_refused":
            stand_in.authorized = set()
    if answer in {"rollback_refused", "verification_refused"}:
        wakes, says = "brett", "docker doesn't answer"
        stand_in.down = True
    elif answer == "nothing_sent":
        says, stand_in.lose = "sign-in", "before"
    if how == "reads" and answer not in {"not_matched", "verified"}:
        with pytest.raises(Refused):
            served.send(caller, command, how, rid="r-1", **args)
    else:
        served.send(caller, command, how, rid="r-1", **args)
    served.send("brett", "deploy-tracked")  # the broker is done with the one before
    stand_in.down, stand_in.lose = False, None
    told = served.poll(20)
    if how == "reads":
        assert told == []
        return
    [(thread, whom, text)] = told
    assert thread == THREAD and whom == wakes and says in text


def test_a_caller_that_reads_and_doesnt_say_so_is_told_again_and_holds_the_broker_only_shortly(served, monkeypatch):
    monkeypatch.setattr(service, "CONFIRM_S", 0.05)
    record = ended(served, "waiting_for_verification")
    served.poll()
    served.service.matches = False
    answer, hung_up = served.send("brett", "deploy-verify", "stays", rid="v-1", record=record)
    assert answer["ok"] and answer["confirm"] and hung_up == b""
    assert [whom for _, whom, _ in served.poll(5)] == ["brett"]


def test_only_the_three_acts_are_confirmed(served):
    answer, hung_up = served.send("brett", "deploy-tracked", "stays")
    assert answer == {"ok": True, "result": []} and hung_up == b""


def test_an_answer_read_on_the_second_try_isnt_told(served):
    record = ended(served, "waiting_for_verification")
    served.poll()
    served.service.matches = False
    served.send("brett", "deploy-verify", "unread", rid="v-1", record=record)
    assert served.send("brett", "deploy-verify", rid="v-1", record=record)["replayed"] is True
    served.service.authorized = set()
    asks = {"caller": ASKS["deploy-request"], "command": "deploy-request", "rid": "r-1", "revision": NEXT, "reason": "r"}
    served.send(how="unread", **asks)
    with pytest.raises(Refused, match="A new attempt needs a new request id"):
        served.send(**asks)
    assert served.poll(5) == []


@pytest.mark.parametrize("arrives", [True, False])
def test_an_answer_lost_on_both_ways_is_told_once(watched, arrives):
    watched.service.lose = "after" if arrives else "on its way"
    with pytest.raises(Refused, match="didn't arrive"):
        ask(watched, ASKS["deploy-request"], "deploy-request", reads=False, revision=NEXT, reason="r")
    watched.service.lose = None
    for record in watched.service.records.values():
        record["state"] = "waiting_for_verification"
    [(_, whom, text)] = watched.poll(UNANSWERED + 5)
    assert (whom, "finished:" in text, "nothing began" in text) == (("brett", True, False) if arrives else (True, False, True))


def test_a_refusal_that_couldnt_be_posted_is_told_at_the_next_poll_and_once(watched):
    watched.service.authorized = set()
    with pytest.raises(Refused, match="no live authorization"):
        ask(watched, ASKS["deploy-request"], "deploy-request", reads=False, revision=NEXT, reason="r")

    def away(*_):
        raise RuntimeError("Buzz publication failed")
    with pytest.raises(RuntimeError):
        Watcher(watched.db, watched.rpc, away, None).tell_deploy()
    assert len(watched.poll(3)) == 1


# What one thing told must not silence.

@pytest.mark.parametrize("later", ["failed", "waiting_for_verification", "not_matched"])
def test_a_slow_step_told_as_overdue_silences_nothing_later(watched, later):
    """The review of 2027-01-01: after the slow step, an overdue failure that held SquadOps's box was told to nobody."""
    record = ended(watched, "running")
    watched.service.overdue = True
    assert [whom for _, whom, _ in watched.poll(3)] == [True]
    watched.service.overdue = False
    watched.service.records[record]["state"] = later
    watched.poll(3)
    watched.service.overdue = True
    [(_, whom, text)] = watched.poll(3)
    assert whom is True and "overdue" in text and later.replace("_", " ") in text.replace("\\", "")


def test_an_overdue_record_of_somebody_elses_isnt_told_as_ours(watched):
    ended(watched, "failed")
    watched.poll()
    watched.service.record("rollback", OLD, "squadops-cli")
    watched.service.overdue = True
    assert watched.poll(3) == []


def test_a_refused_deploy_is_followed_until_squadops_gives_its_box_back(watched):
    """The review of 2027-01-01: the runtime was away as the box was to be given back, and SquadOps calls that never overdue."""
    record = ended(watched, "refused", "the model isn't loaded")
    watched.service.holds = record
    told = watched.poll(STILL_HELD + 3)
    assert [whom for _, whom, _ in told] == ["lambert", True] and "still holds its box" in told[1][2]
    watched.service.holds = None
    assert watched.poll() == []
    watched.service.calls.clear()
    assert watched.poll(2) == [] and watched.service.calls == []


def test_a_box_given_back_a_moment_after_the_refusal_is_no_news(watched):
    record = ended(watched, "refused", "the model isn't loaded")
    watched.service.holds = record
    assert len(watched.poll(STILL_HELD - 1)) == 1
    watched.service.holds = None
    assert watched.poll(5) == []


def test_half_an_hour_without_an_answer_is_counted_afresh_after_each_answer(watched):
    ended(watched, "running")
    for away in (True, False, True):
        watched.away = away
        assert watched.poll(1 if not away else UNREAD_DEPLOY - 1) == []


# The program around it.

@pytest.fixture
def program(watched, monkeypatch, tmp_path):
    """The watcher's own main(), with Buzz's command line and the clock replaced."""
    config = {"watcher_auth_tag": "tag", "public_keys": {"owner": "the owner's key", "brett": "brett's key"}}
    read_text = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: {"buzz.key": "k", "campaign-broker.json": json.dumps(config)}.get(
        self.name) or read_text(self, *a, **k))
    watched.sent, watched.refuse_reads = [], 0

    def call(request):
        if request["command"] == "tracked":
            return []
        if watched.refuse_reads and request["command"] == "deploy-tracked":
            watched.refuse_reads -= 1
            raise Refused("the broker is away")
        return watched.broker.handle("mother", request)

    def buzz(command, **options):
        if command[1:3] == ["messages", "send"]:
            watched.sent.append((command, options["input"]))
        return SimpleNamespace(returncode=0, stdout=json.dumps({"event_id": "e" * 64, "accepted": True}))
    monkeypatch.setattr(watch, "call", call)
    monkeypatch.setattr(watch, "publication_result", lambda command, out: {})
    monkeypatch.setattr(watch.subprocess, "run", buzz)

    def run(polls):
        left = iter(range(polls - 1))

        def sleep(_):
            if next(left, None) is None:
                raise StopIteration
        monkeypatch.setattr(watch.time, "sleep", sleep)
        monkeypatch.setattr("sys.argv", ["campaign-watch", "--state", str(tmp_path / "watch.sqlite3")])
        with pytest.raises(StopIteration):
            watch.main()
        return watched.sent
    watched.run = run
    return watched


def test_the_program_tells_a_finished_deploy_in_its_thread_and_wakes_brett(program):
    record = ended(program, "waiting_for_verification")
    [(command, text)] = program.run(3)
    assert command[command.index("--channel") + 1] == CHANNEL and command[command.index("--reply-to") + 1] == THREAD
    assert command[command.index("--mention") + 1] == "brett's key" and record in text


def test_the_program_outlives_a_broker_that_is_away(program):
    ended(program, "waiting_for_verification")
    program.refuse_reads = 2
    assert len(program.run(4)) == 1
