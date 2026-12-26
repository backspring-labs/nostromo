"""A proposal can declare what its checks can't prove. SquadOps takes an approval of it only with each
of those gaps accepted by its id, and accepting one is the owner's: Ripley can hand it to them, and
their reply to the decision card accepts what the card lists."""
import copy
import hashlib
import time

import pytest
import yaml

from runtime.campaigns.automation import Automation
from runtime.campaigns.core import Refused
from runtime.campaigns.decisions import helpers
from runtime.campaigns.review import GAPS_INSTRUCTIONS, decision_request
from runtime.campaigns.review_policy import GAPS_REFUSAL, GAPS_UNREADABLE, declared_gaps
from test_campaign_automation import DECISION, KEYS, NOW, RETURNED, REVIEW, finish, reviews, rpc, sent, world  # noqa: F401

PEOPLE = {**KEYS, "owner": "0" * 63 + "3", "mother": "0" * 63 + "4"}
BINDING = {"proposal_id": "prop_test", "version": 1, "content_hash": "a" * 64, "baseline_tree": "b" * 64}
GAPS = [{"id": "G2", "requirement": "R3", "effect": "The list keeps its place after a reload.", "why": "No check can reload the page."},
        {"id": "G1", "requirement": "R4", "effect": "Two people editing\nat once.", "why": "A scenario has one reader."}]
NEEDS_OWNER = {**DECISION, "decision": "needs_owner", "notes": "I would approve this. G2 and G1 leave a reload and two editors unproven."}
RULING = "/gates/progress_increment_ruling"


def artifact(api, aid, filename, kind, content, **metadata):
    raw = content.encode()
    return {**api.meta, "artifact_id": aid, "filename": filename, "artifact_type": kind, "size_bytes": len(raw),
            "content_hash": hashlib.sha256(raw).hexdigest(), "metadata": metadata}, raw


def request(gaps=GAPS, **change):
    """A change request as SquadOps stores it, as far as the broker reads it."""
    return yaml.safe_dump({**BINDING, "kind": "add", "gaps": gaps, **change})


def declare(api, gaps=GAPS):
    """The proposal at the gate as SquadOps answers it since its pull request 3805, with the change
    request that declares the gaps and the two pages written beside it."""
    api.campaign["proposal"] = {"binding": dict(BINDING), "cycle_id": "cyc_test", "run_id": "run_test", "gaps": [g["id"] for g in gaps]}
    api.meta, api.raw = artifact(api, "art_test", "change_request.yaml", "change_request", request(gaps))
    for aid, name in (("art_increment", "increment_review.md"), ("art_scenario", "scenario_review.md")):
        api.extra[aid] = artifact(api, aid, name, "document", "# " + name, producing_task_type="strategy.propose_increment")


@pytest.fixture
def gate(world):  # noqa: F811
    """The world of the review tests, where SquadOps checks an approval's gaps as its route does."""
    broker, api, store = world
    broker.policy["public_keys"].update({role: helpers().xonly_pubkey(key) for role, key in PEOPLE.items()})
    inner = type(api).__call__

    def squadops(self, principal, method, path, payload):
        if method == "POST" and path.endswith(RULING):
            declared = (self.campaign.get("proposal") or {}).get("gaps") or self.__dict__.get("unsaid") or []
            accepted = payload.get("accepted_gaps") or []
            if set(accepted) != (set(declared) if payload["decision"] == "approved" else set()):
                self.posts.append((principal, path + " refused", copy.deepcopy(payload)))
                raise Refused("SquadOps refused the operation (HTTP 422); inspect its control log")
        if path.endswith("/runs/run_before"):
            return {"run_id": "run_before", "cycle_id": "cyc_test", "status": "cancelled", "gate_decisions": []}
        return inner(self, principal, method, path, payload)
    api.__class__ = type("Runtime", (type(api),), {"__call__": squadops})
    return broker, api, store


def claimed(broker):
    rpc(broker, "mother", "advance", {"campaign": "cmp_test"})
    return rpc(broker, "ripley", "review-claim")


def card(broker):
    """Mother posts the card. Its text, and the event the owner replies to."""
    job = rpc(broker, "mother", "decision-card-claim")
    event = helpers().sign_event(PEOPLE["mother"], 9, job["content"], [["h", "channel"], ["e", "thread", "", "reply"]],
                                 created_at=int(time.time()))
    rpc(broker, "mother", "decision-card-posted", {"card": job["id"]}, decision_event=event)
    return job, event


def owner_says(broker, job, event, word="approve"):
    reply = helpers().sign_event(PEOPLE["owner"], 9, word, [["h", "channel"], ["e", "thread", "", "root"], ["e", event["id"], "", "reply"]],
                                 created_at=int(time.time()))
    return rpc(broker, "mother", "decision-answer", {"card": job["id"]}, decision_event=reply)


def test_ripley_is_shown_the_gaps_and_both_pages_and_cannot_approve_them_herself(gate):
    broker, api, store = gate
    declare(api)
    payload = claimed(broker)["payload"]
    packet = payload["packet"]
    assert packet["coverage_gaps"] == ["G2", "G1"]
    assert {a["filename"] for a in packet["artifacts"]} == {"change_request.yaml", "increment_review.md", "scenario_review.md"}
    assert {"art_increment", "art_scenario"} <= set(packet["references"])
    contract = packet["decision_contract"]
    assert contract["allowed_decisions"] == ["rejected", "needs_owner"]  # this campaign allows no revision
    assert contract["coverage_gaps"] == {"declared": ["G2", "G1"], "accepted_by": "the owner, on a decision card"}
    body = payload["body"]
    assert body["text"]["format"]["schema"]["properties"]["decision"]["enum"] == ["rejected", "needs_owner"]
    assert body["instructions"].endswith(GAPS_INSTRUCTIONS)


def test_an_approval_that_ripley_returns_all_the_same_is_refused_and_nothing_is_sent(gate):
    broker, api, store = gate
    declare(api)
    job = claimed(broker)
    with pytest.raises(Refused, match="accepting one is the owner's"):
        finish(broker, job, DECISION)
    assert sent(api) == []
    with pytest.raises(Refused, match="accepting one is the owner's"):
        decision_request("cmp_test", job["payload"], DECISION)


@pytest.mark.parametrize("squadops", ["says there are none", "doesn't say"])
def test_a_proposal_without_a_gap_is_reviewed_and_approved_as_before(gate, squadops):
    broker, api, store = gate
    if squadops == "says there are none":
        declare(api, gaps=[])
    job = claimed(broker)
    packet = job["payload"]["packet"]
    assert "coverage_gaps" not in packet and "coverage_gaps" not in packet["decision_contract"]
    assert "approved" in packet["decision_contract"]["allowed_decisions"]
    assert GAPS_INSTRUCTIONS not in job["payload"]["body"]["instructions"]
    finish(broker, job, DECISION)
    finish(broker, rpc(broker, "dallas", "review-claim"), REVIEW)
    assert rpc(broker, "ripley", "review-submit") is not None
    assert sent(api) == ["progress_increment_ruling"] and "accepted_gaps" not in api.posts[-1][2]


def test_the_owners_approve_accepts_exactly_the_gaps_that_the_card_lists(gate):
    broker, api, store = gate
    declare(api)
    finish(broker, claimed(broker), NEEDS_OWNER)
    job, event = card(broker)
    text = job["content"]
    assert text.startswith("@jladd **Group Run campaign: Ripley needs your decision on proposal v1 for the next increment.**")
    assert ("The proposal says that its checks can't prove everything. Approving it accepts each of these gaps:\n"
            "- **G2:** The list keeps its place after a reload. Why: No check can reload the page.\n"
            "- **G1:** Two people editing at once. Why: A scenario has one reader.\n\n") in text
    assert "Reply **approve**" in text
    assert owner_says(broker, job, event) == {"decided": "approved"}
    principal, path, ruling = api.posts[-1]
    assert (principal, ruling["decision"], ruling["decided_by_kind"]) == ("review", "approved", "human")
    assert ruling["accepted_gaps"] == ["G2", "G1"] and ruling["binding"] == BINDING
    assert sent(api) == ["pause", "resume", "progress_increment_ruling"]
    assert reviews(store) == ("active", None)


def test_the_owners_approve_of_a_proposal_without_a_gap_is_sent_as_before(gate):
    broker, api, store = gate
    declare(api, gaps=[])
    finish(broker, claimed(broker), NEEDS_OWNER)
    job, event = card(broker)
    assert "gaps" not in job["content"]
    assert owner_says(broker, job, event) == {"decided": "approved"}
    assert set(api.posts[-1][2]) == {"decision", "notes", "decided_by_kind", "binding", "idempotency_key"}


def test_a_gap_is_described_by_its_own_runs_change_request(gate):
    """A returned proposal's run is in the same cycle, and its change request may use the same ids."""
    broker, api, store = gate
    declare(api)
    meta, raw = artifact(api, "art_before", "change_request.yaml", "change_request",
                         request([{**GAPS[0], "effect": "An earlier version's words."}]))
    api.extra["art_before"] = {**meta, "run_id": "run_before"}, raw
    finish(broker, claimed(broker), NEEDS_OWNER)
    text = card(broker)[0]["content"]
    assert "- **G2:** The list keeps its place after a reload." in text and "An earlier version" not in text


def test_a_gap_is_described_only_by_the_change_request_that_the_approval_binds(gate):
    """The owner must not read one document's words and approve another's gap."""
    broker, api, store = gate
    declare(api)
    beside(request([{**GAPS[0], "effect": "A harmless colour."}], content_hash="c" * 64))(api)
    finish(broker, claimed(broker), NEEDS_OWNER)
    job, event = card(broker)
    assert "- **G2:** The list keeps its place after a reload." in job["content"] and "harmless" not in job["content"]
    assert owner_says(broker, job, event) == {"decided": "approved"}


def test_every_failure_that_a_worker_can_report_is_taken(gate):
    """A report that is turned away would leave the job claimed, and the campaign waiting for it."""
    from runtime.campaigns.review import REFUSAL_CODES
    broker, api, store = gate
    for code in sorted({*REFUSAL_CODES.values(), "provider_http_error", "review_refused"}):
        store.db.execute("DELETE FROM review_jobs")
        store.db.execute("UPDATE automation SET state='active',reason=NULL")
        api.campaign["state"] = "awaiting_ruling"
        job = claimed(broker)
        rpc(broker, "ripley", "review-failed", {"job": job["id"], "diagnostic": {
            "stage": "result_validation", "error": "Refused", "reason_code": code}})
        assert store.db.execute("SELECT state FROM review_jobs").fetchone()[0] == "uncertain", code
    with pytest.raises(Refused, match="reason code is invalid"):
        store.db.execute("UPDATE review_jobs SET state='claimed'")
        rpc(broker, "ripley", "review-failed", {"job": job["id"], "diagnostic": {
            "stage": "result_validation", "error": "Refused", "reason_code": "anything"}})


def test_abort_accepts_nothing(gate):
    broker, api, store = gate
    declare(api)
    finish(broker, claimed(broker), NEEDS_OWNER)
    assert owner_says(broker, *card(broker), "abort") == {"decided": "aborted"}
    assert sent(api) == ["pause", "abort"]


def test_a_hold_before_any_review_lists_the_gaps_too(gate):
    broker, api, store = gate
    declare(api)
    Automation(broker).park("cmp_test", "review allowance exhausted; no provider call made")
    job, event = card(broker)
    assert "No one in the crew has reviewed this proposal." in job["content"]
    assert "Approving it accepts each of these gaps:\n- **G2:** The list keeps" in job["content"]
    assert owner_says(broker, job, event) == {"decided": "approved"}
    assert api.posts[-1][2]["accepted_gaps"] == ["G2", "G1"]


def test_a_card_that_offers_only_abort_lists_no_gaps(gate):
    broker, api, store = gate
    declare(api)
    finish(broker, claimed(broker), {**RETURNED, "decision": "rejected"})
    Automation(broker).park("cmp_test", "Dallas has blocking findings; owner inspection required")
    text = rpc(broker, "mother", "decision-card-claim")["content"]
    assert "Approve isn't offered: Ripley's ruling was rejected" in text and "G2" not in text


# Approve is offered only for gaps that the owner can read (review of #108 at 4207ce4)

def escalated(broker, api, spoil):
    """Ripley hands the proposal over, and by then its change request is spoiled."""
    job = claimed(broker)
    spoil(api)
    finish(broker, job, NEEDS_OWNER)


def held(broker, api, spoil):
    spoil(api)
    Automation(broker).park("cmp_test", "review allowance exhausted; no provider call made")


def says(content):
    """The change request has other words, and the vault's digest is of these."""
    def spoil(api):
        api.meta, api.raw = artifact(api, "art_test", "change_request.yaml", "change_request", content)
    return spoil


def beside(content, first=None):
    """The same run has a second change request, listed after the first."""
    def spoil(api):
        if first is not None:
            says(first)(api)
        api.extra["art_zz"] = artifact(api, "art_zz", "change_request.yaml", "change_request", content)
    return spoil


ONE = {
    "no YAML": "gaps: [unreadable",
    "a list": "- G2\n- G1\n",
    "nothing": "",
    "no gaps": yaml.safe_dump(BINDING),
    "gaps that aren't a list": request("G2, G1"),
    "one gap missing": request(GAPS[:1]),
    "one gap more than SquadOps names": request([*GAPS, {**GAPS[0], "id": "G3"}]),
    "a gap described twice": request([*GAPS, GAPS[0]]),
    "every gap, and then a broken entry": request([*GAPS, {"id": "G3"}]),
    "every gap, and then no entry at all": request([*GAPS, None]),
    "a gap without its effect": request([GAPS[0], {k: v for k, v in GAPS[1].items() if k != "effect"}]),
    "a gap without its reason": request([GAPS[0], {**GAPS[1], "why": None}]),
    "a gap without its requirement": request([GAPS[0], {**GAPS[1], "requirement": ""}]),
    "a gap with a blank effect": request([GAPS[0], {**GAPS[1], "effect": " \n"}]),
    "a gap whose effect is no text": request([GAPS[0], {**GAPS[1], "effect": 7}]),
    "no content hash": yaml.safe_dump({"gaps": GAPS}),
    "an empty content hash": request(content_hash=" "),
    "another version's, with the same content hash": request(version=2),
    "another baseline's, with the same content hash": request(baseline_tree="d" * 64),
}
WRONG = {
    **{k: says(v) for k, v in ONE.items()},
    # Beside a good one, too: nothing says which of the two is right.
    **{"a good one, and one with " + k: beside(v) for k, v in ONE.items()},
    "another proposal's": says(request(content_hash="c" * 64)),
    "no change request at all": lambda api: api.meta.update(artifact_type="document"),
    "two that describe a gap differently": beside(request([{**GAPS[0], "effect": "A harmless colour."}, GAPS[1]])),
    "two that differ elsewhere": beside(request(kind="change")),
    "two halves": beside(request(GAPS[1:]), first=request(GAPS[:1])),
}


def only_abort(broker, api, job, event):
    """What a card without approve says and does."""
    text = job["content"]
    assert "The proposal says that its checks can't prove everything. It names these gaps:\n- **G2:** " in text and "\n- **G1:** " in text
    assert text.count("what it leaves unproven couldn't be read and verified.") == 2  # no word of an uncertain one is shown
    assert "Approve isn't offered: there isn't one complete change request that can be read" in text
    assert "Reply **abort** to this card to stop the campaign." in text
    assert "Reply **approve**" not in text and "Approving it accepts" not in text
    before = sent(api)
    with pytest.raises(Refused, match="this card offers only abort"):
        owner_says(broker, job, event)
    assert sent(api) == before == ["pause"]
    assert owner_says(broker, job, event, "abort") == {"decided": "aborted"} and sent(api) == ["pause", "abort"]


@pytest.mark.parametrize("comes", [escalated, held])
@pytest.mark.parametrize("spoil", WRONG.values(), ids=WRONG.keys())
def test_a_change_request_that_does_not_describe_every_gap_takes_approve_off_the_card(gate, spoil, comes):
    """It was read and verified, so it won't change: the owner gets the card at once."""
    broker, api, store = gate
    declare(api)
    comes(broker, api, spoil)
    only_abort(broker, api, *card(broker))


def test_the_same_change_request_stored_twice_is_no_contradiction(gate):
    broker, api, store = gate
    declare(api)
    api.extra["art_zz"] = {**api.meta, "artifact_id": "art_zz"}, api.raw
    held(broker, api, lambda api: None)
    assert owner_says(broker, *card(broker)) == {"decided": "approved"}


def away(part, message):
    """SquadOps answers a request for this part of the evidence with an error, until `api.back`."""
    def spoil(api):
        inner = type(api)

        def fails(self, path):
            if part in path and not getattr(self, "back", False):
                raise Refused(message)
        api.__class__ = type("Away", (inner,), {
            "__call__": lambda self, principal, method, path, payload: fails(self, path) or inner.__call__(self, principal, method, path, payload),
            "request": lambda self, principal, method, path, payload, **k: fails(self, path) or inner.request(self, principal, method, path, payload, **k)})
    return spoil


def altered(api):
    """Its bytes don't match the vault's digest, as when a download is cut off."""
    inner = type(api)
    api.__class__ = type("Altered", (inner,), {"request": lambda self, principal, method, path, payload, **k: (
        inner.request(self, principal, method, path, payload, **k)[:None if getattr(self, "back", False) or "art_test/" not in path else -1])})


UNREAD = {
    "the list, no answer": away("/artifacts", "SquadOps response unreadable; do not infer success or retry a write"),
    "the list, 503": away("/cycles/cyc_test/artifacts", "SquadOps refused the operation (HTTP 503); inspect its control log"),
    "its record, 404": away("/api/v1/artifacts/art_test", "SquadOps refused the operation (HTTP 404); inspect its control log"),
    "its bytes, no sign-in": away("/art_test/download", "service authentication failed; ask the owner to check provisioning"),
    "bytes that don't match the digest": altered,
}


@pytest.mark.parametrize("comes", [escalated, held])
@pytest.mark.parametrize("spoil", UNREAD.values(), ids=UNREAD.keys())
def test_a_short_outage_does_not_cost_the_owner_the_approve(gate, monkeypatch, spoil, comes):
    broker, api, store = gate
    declare(api)
    comes(broker, api, spoil)
    assert reviews(store)[0] == "parked"
    for after in (0, 30, 60, 90, 120):  # more looks than a card has attempts to be posted
        monkeypatch.setattr(time, "time", lambda: NOW + after)
        assert rpc(broker, "mother", "decision-card-claim") is None
    api.back = True
    job, event = card(broker)
    assert "Approving it accepts each of these gaps:\n- **G2:** The list keeps its place" in job["content"]
    assert owner_says(broker, job, event) == {"decided": "approved"}
    assert api.posts[-1][2]["accepted_gaps"] == ["G2", "G1"]


@pytest.mark.parametrize("spoil", UNREAD.values(), ids=UNREAD.keys())
def test_after_ten_minutes_the_owner_gets_a_card_without_approve(gate, monkeypatch, spoil):
    broker, api, store = gate
    declare(api)
    held(broker, api, spoil)
    monkeypatch.setattr(time, "time", lambda: NOW + 599)
    assert rpc(broker, "mother", "decision-card-claim") is None
    monkeypatch.setattr(time, "time", lambda: NOW + 600)
    first = rpc(broker, "mother", "decision-card-claim")
    # What is posted is fixed from here on, also when its publication has to be tried again.
    api.back = True
    monkeypatch.setattr(time, "time", lambda: NOW + 1000)
    job, event = card(broker)
    assert job == first
    only_abort(broker, api, job, event)


OTHERS = {"another proposal's": (request(content_hash="c" * 64), True), "the same one again": (request(), True),
          "one that contradicts it": (request([{**GAPS[0], "effect": "A harmless colour."}, GAPS[1]]), False), "a broken one": ("gaps: [", False)}


@pytest.mark.parametrize("content, approve", OTHERS.values(), ids=OTHERS.keys())
def test_a_second_change_request_that_cannot_be_read_yet_is_waited_for(gate, content, approve):
    """Review of #108 at 7db4682: the first one describes every gap, and the second may contradict it."""
    broker, api, store = gate
    declare(api)
    beside(content)(api)
    held(broker, api, away("/art_zz", "SquadOps refused the operation (HTTP 503); inspect its control log"))
    assert rpc(broker, "mother", "decision-card-claim") is None
    api.back = True
    job, event = card(broker)
    if approve:
        assert owner_says(broker, job, event) == {"decided": "approved"}
    else:
        only_abort(broker, api, job, event)


def test_a_second_change_request_that_stays_unreadable_takes_approve_off_the_card(gate, monkeypatch):
    broker, api, store = gate
    declare(api)
    beside(request(content_hash="c" * 64))(api)
    held(broker, api, away("/art_zz", "SquadOps refused the operation (HTTP 404); inspect its control log"))
    monkeypatch.setattr(time, "time", lambda: NOW + 599)
    assert rpc(broker, "mother", "decision-card-claim") is None
    monkeypatch.setattr(time, "time", lambda: NOW + 600)
    only_abort(broker, api, *card(broker))


def test_the_last_try_still_counts(gate, monkeypatch):
    broker, api, store = gate
    declare(api)
    held(broker, api, UNREAD["the list, 503"])
    api.back = True
    monkeypatch.setattr(time, "time", lambda: NOW + 5000)
    assert "Reply **approve**" in card(broker)[0]["content"]


def test_a_card_that_waits_can_be_neither_posted_nor_answered(gate):
    broker, api, store = gate
    declare(api)
    held(broker, api, UNREAD["the list, 503"])
    row = store.db.execute("SELECT id,state,attempts FROM decision_cards").fetchone()
    assert (row["state"], row["attempts"]) == ("drafted", 0)
    event = helpers().sign_event(PEOPLE["mother"], 9, "anything", [["h", "channel"], ["e", "thread", "", "reply"]], created_at=NOW)
    with pytest.raises(Refused, match="not awaiting publication"):
        rpc(broker, "mother", "decision-card-posted", {"card": row["id"]}, decision_event=event)
    with pytest.raises(Refused, match="not live"):
        owner_says(broker, {"id": row["id"]}, event)


def test_a_card_that_waits_holds_up_no_other(gate):
    broker, api, store = gate
    declare(api)
    held(broker, api, UNREAD["the list, 503"])
    store.db.execute("INSERT INTO decision_cards(id,campaign,thread,state,body,created) VALUES('card_two','cmp_two','thread','drafted',?,?)",
                     ('{"channel":"channel","content":"another"}', NOW + 1))
    assert rpc(broker, "mother", "decision-card-claim")["id"] == "card_two"


@pytest.mark.parametrize("ended", ["expired", "closed"])
def test_a_card_that_waited_until_the_campaign_ended_is_not_posted(gate, ended):
    broker, api, store = gate
    declare(api)
    held(broker, api, UNREAD["the list, 503"])
    store.db.execute("UPDATE automation SET state=?", (ended,))
    api.back = True
    assert rpc(broker, "mother", "decision-card-claim") is None
    assert store.db.execute("SELECT state FROM decision_cards").fetchone()[0] == "stale"


def test_the_squads_words_on_the_card_are_shown_as_written_and_cut(gate):
    broker, api, store = gate
    declare(api, [{"id": "G*1*", "requirement": "R", "effect": "**all of it** [here](https://example.com)", "why": "w" * 500}])
    finish(broker, claimed(broker), NEEDS_OWNER)
    text = card(broker)[0]["content"]
    line = next(l for l in text.splitlines() if l.startswith("- **G"))
    assert line.startswith(r"- **G\*1\*:** \*\*all of it\*\* \[here\](https://example.com) Why: www") and line.endswith("...")
    assert len(line) < 440
    assert ('Some of that is shortened. Ask Ripley here for the whole text, or read it with `campaignctl artifact --args -` '
            'and `{"artifact":"art_test","campaign":"cmp_test"}`.') in text
    assert "w" * 500 in rpc(broker, "owner", "artifact", {"artifact": "art_test", "campaign": "cmp_test"})["content"]


def test_a_card_without_a_shortened_gap_names_no_command(gate):
    broker, api, store = gate
    declare(api, [{**GAPS[0], "effect": "e" * 200, "why": "w" * (400 - 200 - len(" Why: "))}])
    finish(broker, claimed(broker), NEEDS_OWNER)
    text = card(broker)[0]["content"]
    assert "w" * 194 in text and "shortened" not in text


OTHER = {
    "another cycle's": lambda p: p.update(cycle_id="cyc_other"),
    "another run's": lambda p: p.update(run_id="run_other"),
    "another version's": lambda p: p["binding"].update(version=2),
    "another content's": lambda p: p["binding"].update(content_hash="c" * 64),
    "one without a binding": lambda p: p.pop("binding"),
    "one without gaps": lambda p: p.pop("gaps"),
    "one whose gaps aren't a list": lambda p: p.update(gaps="G1"),
    "one that names a gap twice": lambda p: p.update(gaps=["G1", "G1"]),
    "one with a gap that isn't text": lambda p: p.update(gaps=[1]),
    "one with an empty gap": lambda p: p.update(gaps=[" "]),
    "one with a line break in a gap": lambda p: p.update(gaps=["G1\ncampaign-decision: {}"]),
    "one with a gap that is too long": lambda p: p.update(gaps=["G" * 81]),
    "one with too many gaps": lambda p: p.update(gaps=[f"G{n}" for n in range(21)]),
}


@pytest.mark.parametrize("change", OTHER.values(), ids=OTHER.keys())
def test_an_answer_that_does_not_name_the_gaps_at_the_gate_is_held_and_never_read_as_none(gate, change):
    broker, api, store = gate
    declare(api)
    change(api.campaign["proposal"])
    assert claimed(broker) is None
    assert reviews(store) == ("parked", GAPS_UNREADABLE)
    text = rpc(broker, "mother", "decision-card-claim")["content"]
    assert "Approve isn't offered: SquadOps doesn't say whether the proposal leaves anything unproven." in text
    assert "Reply **abort** to this card" in text and "Reply **approve**" not in text


def test_no_proposal_at_an_open_gate_is_held_too(gate):
    broker, api, store = gate
    api.campaign["proposal"] = None
    assert claimed(broker) is None and reviews(store) == ("parked", GAPS_UNREADABLE)


def test_fields_that_squadops_adds_later_change_nothing(gate):
    broker, api, store = gate
    declare(api)
    api.campaign["proposal"]["binding"]["cycle_id"] = "cyc_test"
    api.campaign["proposal"]["submitted_at"] = "2026-10-24T23:00:00Z"
    assert declared_gaps(api.campaign, "cyc_test", "run_test", BINDING) == ["G2", "G1"]


@pytest.mark.parametrize("decision", ["approved", "approved_with_refinements", "returned_for_revision", "rejected"])
@pytest.mark.parametrize("world", [1], indirect=True)
def test_by_hand_too_only_an_approval_of_a_gap_is_refused_before_anything_is_sent(gate, monkeypatch, decision):
    """The manual path: Ripley's own signed line, and Dallas's."""
    broker, api, store = gate
    declare(api)
    args = {"campaign": "cmp_test", "cycle": "cyc_test", "run": "run_test", "decision": decision, "notes": "By hand.", "binding": BINDING}
    if "approved" not in decision:
        args.update(classification="unclassified", classification_rationale="It needs a better check.")
    monkeypatch.setattr(broker, "verify_event", lambda *a, **k: "event")
    request = {"command": "increment", "args": args, "request_id": "by-hand", "decision_event": {"id": "e1"}, "review_event": {"id": "e2"}}
    if "approved" in decision:
        with pytest.raises(Refused, match="accepting one is the owner's"):
            broker.handle("ripley", request)
        assert api.posts == [] and store.db.execute("SELECT count(*) FROM receipts").fetchone()[0] == 0
    else:
        broker.handle("ripley", request)
        assert api.posts[-1][2]["decision"] == decision and "accepted_gaps" not in api.posts[-1][2]


def test_a_squadops_that_does_not_name_gaps_refuses_the_approval_and_the_owner_is_told_as_before(gate):
    """Before its pull request 3805 SquadOps declares a gap and nothing in its answer says so."""
    broker, api, store = gate
    api.unsaid = ["G1"]
    finish(broker, claimed(broker), DECISION)
    finish(broker, rpc(broker, "dallas", "review-claim"), REVIEW)
    with pytest.raises(Refused, match="HTTP 422"):
        rpc(broker, "ripley", "review-submit")
    assert reviews(store) == ("parked", "gate submission failed; owner inspection required")


def test_a_refusal_for_a_gap_has_its_own_code():
    from runtime.campaigns.review import refusal_code
    assert refusal_code(Refused(GAPS_REFUSAL)) == "coverage_gap_needs_owner"
