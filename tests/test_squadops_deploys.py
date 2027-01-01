"""The crew's deployments of SquadOps: who may ask for what, what a lost answer does, and who is told how it ended (#128).

`Service` answers as SquadOps's deploy service does (SIP-0119, read at its e24055f9): one record for one key, unless that
was refused; a refusal in its one shape; no verification by the client that asked, nor of what isn't waiting for one.
"""
import io
import json
import re
import sqlite3
import time
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime.campaigns import cli
from runtime.campaigns.auth import API, said
from runtime.campaigns.core import SIGN_IN_AWAY, Broker, Refused, RefusedBySquadOps, Store
from runtime.campaigns.deploys import ASKS, CLIENTS
from runtime.campaigns.watch import UNREAD_DEPLOY, Watcher, mention

NEXT, MAIN_ONLY, OLD = "a" * 40, "b" * 40, "c" * 40
NOSTROMO = "e36650a0bc4f237b899252183f5352821ec7d711"
CHANNEL, THREAD = "d31a788c", "f" * 64


class Service:
    def __init__(self):
        self.calls, self.records, self.keys, self.held = [], {}, {}, {NEXT}
        self.authorized, self.lose, self.overdue = {NEXT, MAIN_ONLY}, None, False

    def on_next(self, revision):
        return revision in self.held

    def refuse(self, status, refusal, message, **details):
        body = {"detail": {"error": {"code": "DEPLOY_REFUSED", "message": message, "details": {"refusal": refusal, **details}}}}
        raise RefusedBySquadOps(status, said(urllib.error.HTTPError("x", status, "", {}, io.BytesIO(json.dumps(body).encode()))))

    def record(self, kind, revision, client, state="running"):
        rid = f"dpl_{len(self.records):012x}"
        self.records[rid] = {
            "record_id": rid, "kind": kind, "revision": revision, "state": state, "refusal": None, "said": "", "found": {},
            "leaves": None, "requested_at": f"2027-01-04T15:{len(self.records):02}:00.000001Z", "requested_by": {"name": "a person", "client": client, "role": "deployer"},
            "steps": [{"step": "deploy", "started_at": "x", "overdue_at": "y", "ended_at": None, "result": None,
                       "facts": {"tail": ["a script's output"]}}], "images": {"runtime": "sha256:1"}, "verification": None}
        return self.records[rid]

    def __call__(self, client, method, path, body):
        self.calls.append((client, method, path, body))
        if self.lose == "before":
            raise Refused(SIGN_IN_AWAY)
        answer = self.answer(client, method, path, body)
        if self.lose == "after":
            raise Refused("SquadOps response unreadable; do not infer success or retry a write")
        return json.loads(json.dumps(answer))

    def answer(self, client, method, path, body):
        if path == "/api/v1/deploys/current":
            # The newest that isn't settled. A refused one never stood for anything.
            return {"act_on": max((k for k, r in self.records.items() if r["state"] not in {"refused", "verified"}), default=None),
                    "recovery_overdue": self.overdue}
        if method == "GET":
            return self.records[path.rsplit("/", 1)[1]]
        if path.endswith("/verifications"):
            record = self.records[path.split("/")[4]]
            if record["requested_by"]["client"] == client:
                self.refuse(403, "verifier_is_deployer", "whoever asked for a record doesn't verify it", record_id=record["record_id"])
            if record["state"] != "waiting_for_verification":
                self.refuse(409, "not_waiting", f"the record is {record['state']}", record_id=record["record_id"])
            record["state"] = "verified"
            record["verification"] = {"result": "matched", "by": {"name": "a person"}, "at": "x",
                                      "readings": [{"reading": "images", "ok": True, "said": "as built"}]}
            return record
        earlier = self.records.get(self.keys.get(body["idempotency_key"]))
        if earlier and earlier["state"] != "refused":  # its History.by_key: a refused one made nothing, so its key is free
            return earlier
        refused = body["action"] == "deploy" and body["revision"] not in self.authorized
        record = self.record(body["action"], body["revision"], client, "refused" if refused else "running")
        self.keys[body["idempotency_key"]] = record["record_id"]
        if refused:
            record["said"] = "no live authorization covers this for this revision"
            self.refuse(409, "not_authorized", record["said"], record_id=record["record_id"])
        return record


@pytest.fixture
def world(tmp_path):
    service, policy = Service(), {"clients": {"deploy": {}, "verify": {}}}

    def verify(event, signer, prefix, expected):
        if not event or (event["signer"], event["prefix"], event["payload"]) != (signer, prefix, expected):
            raise Refused("decision is not an exact signed message")
    return SimpleNamespace(service=service, policy=policy, broker=Broker(Store(tmp_path / "b.sqlite3"), service, policy, verify))


def ask(world, caller, command, rid="ask-1", signer=None, signed=None, tags=None, **args):
    request = {"command": command, "args": args, "request_id": rid}
    event = {"signer": signer or caller, "prefix": "squadops-deploy", "payload": signed or dict(request), "id": "9" * 64,
             "tags": tags or [["h", CHANNEL], ["e", THREAD, "", "root"], ["e", "8" * 64, "", "reply"]]}
    return world.broker.handle(caller, {**request, "decision_event": event})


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
        if world.away and request["command"] != "deploy-tracked":
            raise Refused("SquadOps's sign-in server unreadable")
        return world.broker.handle("mother", request)

    def poll(times=1):
        for _ in range(times):  # a new watcher each time, as after a restart
            Watcher(world.db, rpc, lambda item, text, whom: world.posts.append((item["thread"], whom, text)), None).tell_deploy()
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
    told = watched.poll(3)  # both at the first look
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


@pytest.mark.parametrize("tags, thread", [([["h", CHANNEL]], "9" * 64), ([["h", CHANNEL], ["e", THREAD, "", "reply"]], THREAD)])
def test_the_thread_is_the_requests_own(world, tags, thread):
    deploy(world, tags=tags)
    [row] = read(world, "deploy-tracked")
    assert (row["channel"], row["thread"]) == (CHANNEL, thread)
