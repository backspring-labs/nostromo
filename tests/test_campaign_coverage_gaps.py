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


def declare(api, gaps=GAPS):
    """The proposal at the gate as SquadOps answers it since its pull request 3805, with the change
    request that declares the gaps and the two pages written beside it."""
    api.campaign["proposal"] = {"binding": dict(BINDING), "cycle_id": "cyc_test", "run_id": "run_test", "gaps": [g["id"] for g in gaps]}
    api.meta, api.raw = artifact(api, "art_test", "change_request.yaml", "change_request", yaml.safe_dump({"content_hash": BINDING["content_hash"], "gaps": gaps}))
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
                         yaml.safe_dump({"gaps": [{**GAPS[0], "effect": "An earlier version's words."}]}))
    api.extra["art_before"] = {**meta, "run_id": "run_before"}, raw
    finish(broker, claimed(broker), NEEDS_OWNER)
    text = card(broker)[0]["content"]
    assert "- **G2:** The list keeps its place after a reload." in text and "An earlier version" not in text


@pytest.mark.parametrize("other", [{"content_hash": "c" * 64}, {}], ids=["another proposal", "one without a hash"])
def test_a_gap_is_described_only_by_the_change_request_that_the_approval_binds(gate, other):
    """The owner must not read one document's words and approve another's gap."""
    broker, api, store = gate
    declare(api)
    api.extra["art_zz"] = artifact(api, "art_zz", "change_request.yaml", "change_request",
                                   yaml.safe_dump({**other, "gaps": [{**GAPS[0], "effect": "A harmless colour."}]}))
    finish(broker, claimed(broker), NEEDS_OWNER)
    text = card(broker)[0]["content"]
    assert "- **G2:** The list keeps its place after a reload." in text and "harmless" not in text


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


def test_a_gap_whose_description_cannot_be_read_is_still_listed_and_accepted(gate):
    broker, api, store = gate
    declare(api)
    api.raw = b"gaps: [unreadable"  # its bytes no longer match what the vault says of them
    Automation(broker).park("cmp_test", "evidence hold: artifact bytes do not match vault metadata")
    job, event = card(broker)
    assert "- **G2:** its description couldn't be read.\n- **G1:** its description couldn't be read.\n" in job["content"]
    assert owner_says(broker, job, event) == {"decided": "approved"}
    assert api.posts[-1][2]["accepted_gaps"] == ["G2", "G1"]


def test_the_squads_words_on_the_card_are_shown_as_written_and_cut(gate):
    broker, api, store = gate
    declare(api, [{"id": "G*1*", "requirement": "R", "effect": "**all of it** [here](https://example.com)", "why": "w" * 500}])
    finish(broker, claimed(broker), NEEDS_OWNER)
    line = next(l for l in card(broker)[0]["content"].splitlines() if l.startswith("- **G"))
    assert line.startswith(r"- **G\*1\*:** \*\*all of it\*\* \[here\](https://example.com) Why: www") and line.endswith("...")
    assert len(line) < 440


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
