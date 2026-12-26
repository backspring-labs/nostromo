"""The closing report's facts and text: every ruling, cycle, criterion, refusal and token (#101, row 4).

The records have the shapes of the crew's real campaigns, as SquadOps served them on 2026-12-24, and
of the examples of model-use and of an increment evaluation taken from its deploy. The texts are made up.
"""
import copy
import hashlib
import json
import sqlite3
import time
from datetime import datetime, timezone

import pytest

from runtime.campaigns import closing
from runtime.campaigns.core import Broker, Refused, Store
from runtime.campaigns.review import PARTS_REFUSAL, body, refusal_code, render, schema, validate
from runtime.campaigns.watch import MOST_BYTES, Watcher, report

CID, OWNERS_ANSWER = "cmp_test", "7" * 64
# What the broker answers for a closed campaign where nothing happened, for the watcher's other tests.
NOTHING = {"campaign": CID, "definition": {"name": "one", "approved_sha256": "d", "created_with": "d"},
           "revisions": {"squadops": [], "from": "its cycles", "operator": "r"}, "ended": None, "proposals": [], "cycles": [],
           "events": [], "escalations": {}, "crew": None, "squad": None, "criteria": [], "missing": []}
CREW, SQUADOPS = "campaign-supervisor", "completion"


def row(seq, operation, prior, following, at, role=SQUADOPS, reason="", outcome="applied", refusal=None, **binding):
    return {"entry_id": f"ctl_{seq}", "seq": seq, "operation": operation, "prior_state": prior, "next_state": following,
            "committed_at": f"2026-12-24T{at}Z", "actor_role": role, "reason": reason, "outcome": outcome, "refusal": refusal,
            "binding": binding, "idempotency_key": f"k{seq}", "target": None}


def ruling(decision, at, reason, role=CREW):
    return {"decision": decision, "at": f"2026-12-24T{at}+00:00", "reason": reason, "actor": "u", "actor_role": role}


def version(proposal, number, cycle, at, ruled=None, cycles=()):
    return {"proposal_id": proposal, "version": number, "cycle_id": cycle, "run_id": "run_" + cycle, "content_hash": "h",
            "baseline_tree": "t", "submitted_at": f"2026-12-24T{at}+00:00", "ruling": ruled, "cycles": list(cycles)}


def cycle(cid, kind, status, at, runs, verdict="accepted"):
    return {"cycle_id": cid, "campaign_id": CID, "project_id": "group_run", "kind": kind, "status": status,
            "created_at": f"2026-12-24T{at}Z", "framework_version": "2.11.0", "framework_git_sha": "c3ba6eae",
            "cycle_outcome": {"verdict": verdict},
            "runs": [{"run_id": r, "status": s, "run_number": n, "started_at": f"2026-12-24T{at}Z", "gate_decisions": []} for n, (r, s) in enumerate(runs, 1)]}


def usage(**changed):
    total = {"calls": 27, "failed_calls": 1, "prompt_tokens": 271219, "completion_tokens": 122393, "reasoning_tokens": 77895,
             "duration_ms": 1.0, "unreported_prompt": 0, "unreported_completion": 0, "unreported_reasoning": 0, "ended_at_budget": 0,
             "wrote_nothing": 0, **changed}
    return {"campaign_id": CID, "total": total, "by_task_type": {}, "cycles": [{"cycle_id": "cyc_1", "runs_without_a_record": []}]}


TAIL = '\nEvidence: ["art_1","ctl_2"]\n\nDecision event: ' + "a" * 64 + "\nReview event: " + "b" * 64


class SquadOps:
    """A campaign of three cycles: a proposal returned once and then approved by the owner with a gap,
    whose build was accepted; one whose build was rejected; and one that an abort cancelled."""

    def __init__(self):
        self.campaign = {"campaign_id": CID, "project_id": "group_run", "state": "completed", "outcome": "aborted",
                         "created_at": "2026-12-24T14:00:00Z", "updated_at": "2026-12-24T18:00:00Z",
                         "objective": {"statement": "One small thing", "target_accepted_increments": 2}, "policy": {}}
        self.log = [
            row(1, "create", None, "draft", "14:00:00", CREW, definition={"path": "buzz-approved:one", "sha256": "d" * 64}),
            row(2, "start", "draft", "at_proposal", "14:00:10", CREW),
            row(3, "mark_launched", "at_proposal", "at_proposal", "14:00:20", "launcher", cycle_id="cyc_1"),
            row(4, "pause", "awaiting_ruling", "paused", "14:20:00", CREW, "A planned pause."),
            row(5, "resume", "paused", "awaiting_ruling", "14:25:00", CREW, "The planned pause is over."),
            row(6, "rule", "awaiting_ruling", "at_proposal", "14:12:31", CREW, proposal_id="prop_a", version=1, decision="returned_for_revision"),
            row(7, "rule", "awaiting_ruling", "building", "15:04:00", CREW, proposal_id="prop_a", version=2, decision="approved", accepted_gaps=["G2", "G1"]),
            row(8, "promote", "building", "building", "15:30:00", cycle_id="cyc_1", frozen_criteria=[{"criterion_id": "T1", "statement": "A list is *kept* in order"},
                                                                                              {"criterion_id": "T2", "statement": "A list can be read"}]),
            row(9, "decide", "building", "evaluating", "15:30:01", cycle_id="cyc_1"),
            row(10, "decide", "evaluating", "at_proposal", "15:30:02", cycle_id="cyc_1", ending="assessed", verdict="accepted", row=7, paused_by=None),
            row(11, "mark_launched", "at_proposal", "at_proposal", "15:30:10", "launcher", cycle_id="cyc_2"),
            row(12, "decide", "evaluating", "escalated", "16:30:00", SQUADOPS, "cycle cyc_2 ended; §10 row 9", cycle_id="cyc_2", ending="assessed", verdict="rejected", paused_by=None),
            row(13, "resume", "escalated", "escalated", "16:31:00", CREW, "Try it again.", "refused", "resume_not_delegated", delegated=False),
            row(14, "resume", "escalated", "at_proposal", "16:40:00", "admin", "Go on."),
            row(15, "decide", "at_proposal", "paused", "16:50:00", SQUADOPS, "the budget", paused_by="budget_tokens"),
            row(16, "mark_launched", "at_proposal", "at_proposal", "16:55:00", "launcher", cycle_id="cyc_3"),
            row(17, "abort", "paused", "completed", "18:00:00", CREW, "The owner stopped it."),
            row(18, "review_pushed", "completed", "completed", "18:30:00", "admin", "pushed"),
        ]
        self.ledger = [
            version("prop_b", 1, "cyc_2", "15:40:00", ruling("approved", "15:41:00", "Go." + TAIL),
                    [{"cycle_id": "cyc_2", "kind": "increment", "ending": "assessed", "verdict": "rejected"}]),
            version("prop_a", 1, "cyc_1", "14:10:00", ruling("returned_for_revision", "14:12:31", "Name the order. It's missing." + TAIL)),
            version("prop_a", 2, "cyc_1", "14:16:00", ruling("approved", "15:04:00", f"Better.\n\nApproved by the owner in Buzz, event {OWNERS_ANSWER}."),
                    [{"cycle_id": "cyc_1", "kind": "increment", "ending": "assessed", "verdict": "accepted"}]),
            version("prop_c", 1, "cyc_3", "17:00:00", None, [{"cycle_id": "cyc_3", "kind": "increment", "ending": None, "verdict": None}]),
        ]
        self.cycles = {"cyc_3": cycle("cyc_3", "increment", "cancelled", "16:55:00", [("run_5", "completed")]),
                       "cyc_1": cycle("cyc_1", "increment", "completed", "14:00:20", [("run_1", "cancelled"), ("run_2", "completed")]),
                       "cyc_2": cycle("cyc_2", "increment", "failed", "15:30:10", [("run_3", "completed"), ("run_4", "failed")])}
        self.contents, self.artifacts = {}, {}
        self.evaluate("cyc_1", "art_e1", "run_1", verdict="blocked_unverified")
        self.evaluate("cyc_1", "art_e2", "run_2", own=[("T2", True), ("T3", True)], earlier=[("T1", "held")])
        self.evaluate("cyc_2", "art_e3", "run_4", verdict="rejected", own=[("T4", False)], earlier=[("T1", "broken"), ("T2", "held")])
        self.escalations, self.use, self.asked = [], usage(), []

    def evaluate(self, cid, aid, run, verdict="accepted", own=(), earlier=(), **more):
        content = json.dumps({"verdict": verdict, "discriminations": [{"criterion_id": c, "met": met, "reason": "discriminates" if met else "never_fails"} for c, met in own],
                              "frozen": [{"criterion_id": c, "held": held} for c, held in earlier],
                              "new_bundles": {"T2": {"files": {"a.py": "PRODUCT SOURCE"}}}, **more})
        self.keep(cid, aid, run, content)

    def keep(self, cid, aid, run, content):
        self.contents[aid] = content.encode()
        self.artifacts[aid] = {"artifact_id": aid, "artifact_type": "increment_evaluation", "filename": "increment_evaluation.json", "run_id": run,
                               "cycle_id": cid, "project_id": "group_run", "created_at": "2026-12-24T15:00:00Z", "size_bytes": len(content.encode()),
                               "content_hash": hashlib.sha256(content.encode()).hexdigest()}

    def agents(self):
        return [{"agent_id": "one", "revision": "5e7b0a4ae"}, {"agent_id": "two", "revision": "5e7b0a4ae"}]

    def __call__(self, principal, method, path, body, *, query=None):
        assert (principal, method, body) == ("read", "GET", None), "a report only reads"
        self.asked.append(path)
        parts = path.removeprefix("/api/v1/").split("/")
        if parts[0] == "campaigns":
            if parts[2:] == ["model-use"] and isinstance(self.use, Exception):
                raise self.use
            return copy.deepcopy({(): self.campaign, ("control-log",): self.log, ("ledger",): self.ledger, ("escalations",): self.escalations,
                                  ("model-use",): self.use}[tuple(parts[2:])])
        if parts[0] == "artifacts":
            return self.artifacts[parts[1]]
        found = self.cycles[parts[3]]
        return found if len(parts) == 4 else next(r for r in found["runs"] if r["run_id"] == parts[5]) | {"cycle_id": parts[3]}

    def request(self, principal, method, path, body, *, limit=None, page=None):
        parts = path.removeprefix("/api/v1/").split("/")
        if parts[-1] == "download":
            return self.contents[parts[1]]
        return json.dumps([{"artifact_id": "art_other", "artifact_type": "source", "run_id": "run_2"}]
                          + [a for a in self.artifacts.values() if a["cycle_id"] == parts[3]]).encode()


JOBS = [("ripley", 400000, {"input_tokens": 9000, "input_tokens_details": {"cached_tokens": 1000}, "output_tokens": 300}),
        ("dallas", 300000, {"input_tokens": 100, "cache_creation_input_tokens": 20, "cache_read_input_tokens": 3, "output_tokens": 40}),
        ("ripley", 100000, None), ("dallas", 0, None)]


def world(jobs=JOBS):
    squadops = SquadOps()
    broker = Broker(Store(":memory:"), squadops, {}, None)
    execute = broker.store.db.execute
    execute("INSERT INTO definitions(name,body,sha,inference_mode) VALUES('one',?,?,'shared')", (json.dumps({"definition": {"crew": {}}}), "d" * 64))
    execute("INSERT INTO campaigns VALUES(?,'one','channel','thread','mother')", (CID,))
    execute("INSERT INTO decision_cards(id,campaign,thread,state,body,created,answer_event) VALUES('c1',?,'thread','approved',?,0,?)",
            (CID, json.dumps({"gate": {"cycle": "cyc_1", "run": "run_cyc_1"}}), OWNERS_ANSWER))
    if jobs:
        execute("INSERT INTO automation VALUES(?,?,'closed',NULL)", (CID, 1.0))
        for n, (role, reserved, used) in enumerate(jobs):
            execute("INSERT INTO review_jobs(id,campaign,role,kind,state,payload,reserved,usage) VALUES(?,?,?,'review','done','{}',?,?)",
                    (f"job_{n}", CID, role, reserved, used and json.dumps(used)))
    broker.store.db.commit()
    return broker, squadops


@pytest.fixture(autouse=True)
def no_budget(monkeypatch):
    from runtime.campaigns.automation import Automation
    monkeypatch.setattr(Automation, "spec", lambda self, cid: None)


def facts(broker, caller="watcher"):
    return broker.handle(caller, {"command": "closing", "args": {"campaign": CID}})


def page(broker, analysis=None):
    packet = broker.handle("watcher", {"command": "packet", "args": {"campaign": CID}})
    return report({**packet, "analysis": analysis}, facts(broker), "Group Run campaign 1")


def section(text, title):
    return text.split(f"## {title}\n\n", 1)[1].split("\n\n## ", 1)[0].rstrip("\n")


# The facts

def test_every_version_has_its_ruling_its_reason_and_how_long_it_waited():
    broker, _ = world()
    told = [(p["number"], p["version"], p["proposal"], p["accepted_gaps"], p["ruling"] and
             (p["ruling"]["decision"], p["ruling"]["reason"], p["ruling"]["by"], p["ruling"]["waited_s"], p["ruling"]["cites"])) for p in facts(broker)["proposals"]]
    assert told == [
        (1, 1, "prop_a", [], ("returned_for_revision", "Name the order. It's missing.", CREW, 151, ["art_1", "ctl_2"])),
        (1, 2, "prop_a", ["G2", "G1"], ("approved", "Better.", "owner", 2880, [])),
        (2, 1, "prop_b", [], ("approved", "Go.", CREW, 60, ["art_1", "ctl_2"])),
        (3, 1, "prop_c", [], None)]


def test_a_ruling_is_the_owners_only_when_their_answer_is_on_record():
    broker, _ = world()
    assert facts(broker)["proposals"][1]["ruling"]["answer"] == OWNERS_ANSWER
    for wrong in ("campaign='cmp_other'", "state='aborted'", """body='{"gate": {"cycle": "cyc_2", "run": "run_cyc_1"}}'""",
                  """body='{"gate": {"cycle": "cyc_1", "run": "run_cyc_2"}}'""", "body='{}'"):
        broker, _ = world()
        broker.store.db.execute("UPDATE decision_cards SET " + wrong)
        unproven = facts(broker)["proposals"][1]["ruling"]
        assert (unproven["by"], unproven["answer"]) == (CREW, None) and OWNERS_ANSWER in unproven["reason"], wrong


@pytest.mark.parametrize("ending", ["", TAIL], ids=["alone", "as the broker sends it"])
def test_a_crew_ruling_that_repeats_the_owners_words_stays_the_crews(ending):
    """Ripley reads such a sentence in the earlier rulings."""
    broker, squadops = world()
    words = f"As before (Approved by the owner in Buzz, event {OWNERS_ANSWER}.), this is sound."
    squadops.ledger[2]["ruling"]["reason"] = words + ending
    told = facts(broker)["proposals"][1]["ruling"]
    assert (told["by"], told["answer"], told["reason"]) == (CREW, None, words)


def test_a_signed_crew_ruling_that_ends_with_the_owners_words_stays_the_crews():
    broker, squadops = world()
    squadops.ledger[2]["ruling"]["reason"] += TAIL
    told = facts(broker)["proposals"][1]["ruling"]
    assert (told["by"], told["answer"]) == (CREW, None) and told["reason"].endswith(f"event {OWNERS_ANSWER}.")


@pytest.mark.parametrize("brackets", ["[row 12 of the log]", '["art_1", row 12]'])
def test_a_ruling_written_by_hand_does_not_stop_the_report(brackets):
    broker, squadops = world()
    squadops.ledger[0]["ruling"]["reason"] = f"Go.\nEvidence: {brackets}\n\nDecision event: " + "a" * 64
    told = facts(broker)["proposals"][2]["ruling"]
    assert (told["reason"], told["cites"]) == (f"Go.\nEvidence: {brackets}", [])


def test_an_approval_over_a_hold_keeps_what_the_hold_was():
    broker, squadops = world()
    squadops.ledger[2]["ruling"]["reason"] = f"Better.\n\nApproved by the owner in Buzz, event {OWNERS_ANSWER}, over a crew hold: no time left."
    told = facts(broker)["proposals"][1]["ruling"]
    assert told["by"] == "owner" and told["reason"].endswith("over a crew hold: no time left.")


def test_a_refused_ruling_accepts_no_gap():
    broker, squadops = world()
    squadops.log.append({**squadops.log[6], "seq": 19, "outcome": "refused", "refusal": "stale_binding",
                         "binding": {**squadops.log[6]["binding"], "accepted_gaps": ["G9"]}})
    assert facts(broker)["proposals"][1]["accepted_gaps"] == ["G2", "G1"]


def test_every_cycle_has_its_ending_and_the_verdict_that_was_decided():
    broker, _ = world()
    assert [(c["number"], c["cycle"], c["kind"], c["ending"], c["verdict"], c["status"], c["stopped"]) for c in facts(broker)["cycles"]] == [
        (1, "cyc_1", "increment", "assessed", "accepted", "completed", True),
        (2, "cyc_2", "increment", "assessed", "rejected", "failed", True),
        # Its own record says "accepted", for the checks of its proposal.
        (3, "cyc_3", "increment", None, None, "cancelled", True)]


def test_the_cycles_are_numbered_in_the_order_they_began():
    broker, squadops = world()
    squadops.cycles["cyc_3"]["created_at"] = "2026-12-24T14:00:00Z"
    assert [c["cycle"] for c in facts(broker)["cycles"]] == ["cyc_3", "cyc_1", "cyc_2"]


def test_a_cycle_whose_kind_squadops_does_not_say_is_a_cycle():
    broker, squadops = world()
    squadops.cycles["cyc_1"]["kind"] = None
    assert section(page(broker), "Cycles").splitlines()[0].startswith("1. Cycle, for proposal 1: ")


def test_only_an_applied_decision_about_the_ending_gives_a_verdict():
    broker, squadops = world()
    squadops.log += [row(19, "decide", "evaluating", "evaluating", "17:50:00", outcome="refused", refusal="stale_state", cycle_id="cyc_3", ending="assessed", verdict="accepted"),
                     row(20, "decide", "building", "evaluating", "17:51:00", cycle_id="cyc_2")]
    assert [(c["ending"], c["verdict"]) for c in facts(broker)["cycles"]] == [("assessed", "accepted"), ("assessed", "rejected"), (None, None)]


def test_each_builds_criteria_come_from_its_last_runs_evaluation():
    broker, _ = world()
    one, two = facts(broker)["criteria"]
    assert (one["cycle"], one["artifact"], one["verdict"]) == ("cyc_1", "art_e2", "accepted")
    assert [(c["id"], c["met"]) for c in one["own"]] == [("T2", True), ("T3", True)]
    assert one["earlier"] == [{"id": "T1", "held": "held", "said": "A list is *kept* in order"}]
    assert [(c["id"], c["met"], c["why"]) for c in two["own"]] == [("T4", False, "never_fails")]
    assert "PRODUCT SOURCE" not in json.dumps(facts(broker))


@pytest.mark.parametrize("ending", ["proposal_failed", "abandoned"])
def test_a_cycle_that_was_decided_without_a_build_has_no_criteria(ending):
    broker, squadops = world()
    next(r for r in squadops.log if r["seq"] == 12)["binding"].update(ending=ending, verdict=None)
    assert [c["cycle"] for c in facts(broker)["criteria"]] == ["cyc_1"]


def test_an_earlier_runs_evaluation_is_not_the_builds():
    """SquadOps judges a build by its last run. That one left none here."""
    broker, squadops = world()
    squadops.artifacts.pop("art_e2")
    told = facts(broker)
    assert told["criteria"][0]["artifact"] is None and told["missing"] == []
    assert "**Cycle 1**: no evaluation was stored, so no criterion has a result." in page(broker)


def test_the_latest_evaluation_of_the_last_run_is_taken():
    broker, squadops = world()
    squadops.evaluate("cyc_1", "art_a", "run_2", verdict="rejected")
    squadops.artifacts["art_a"]["created_at"] = "2026-12-24T15:01:00Z"
    assert facts(broker)["criteria"][0]["artifact"] == "art_a"


def test_a_build_that_squadops_evaluated_and_never_decided_on_is_reported():
    """One that ended while the campaign was held, before an abort."""
    broker, squadops = world()
    squadops.evaluate("cyc_3", "art_e4", "run_5", own=[("T5", True)])
    told = facts(broker)["criteria"][-1]
    assert (told["cycle"], told["artifact"], told["decided"], told["verdict"]) == ("cyc_3", "art_e4", None, "accepted")
    assert "**Cycle 3**, which SquadOps never decided on. Its evaluation says accepted:\n\n- T5: met." in page(broker)
    # One that can't be read is named too, and a cycle that never built has none.
    squadops.contents["art_e4"] = b"other bytes"
    assert facts(broker)["missing"] == ["the evaluation of cycle 3"]


def test_an_evaluation_that_differs_from_what_was_decided_says_both():
    """SquadOps can decide "rejected" on the cycle's own checks, over an evaluation that accepts."""
    broker, squadops = world()
    next(r for r in squadops.log if r["seq"] == 10)["binding"]["verdict"] = "rejected"
    assert "**Cycle 1**, rejected, though its evaluation says accepted:" in page(broker)


def test_a_limit_that_ended_the_campaign_is_named_and_listed():
    broker, squadops = world()
    squadops.log = squadops.log[:-2] + [
        row(17, "ruling_overdue", "awaiting_ruling", "awaiting_ruling", "17:30:00", "sweep", "its ruling bound has passed", bound_s=1800),
        row(18, "decide", "evaluating", "completed", "18:00:00", SQUADOPS, "cycle cyc_3 ended; §10 row 4", cycle_id="cyc_3", cause="total_cycles")]
    squadops.log[-1]["binding"]["outcome"] = "exhausted"
    text = page(broker)
    assert "**Why it ended:** cycle cyc\\_3 ended; §10 row 4 (total cycles).\n" in text
    assert section(text, "Refusals, escalations, pauses and limits").endswith(
        "- 12:30 pm ET, Dec 24, SquadOps: a ruling was overdue. its ruling bound has passed (row 17)\n"
        "- 1:00 pm ET, Dec 24, SquadOps: stopped at a limit (total cycles). cycle cyc\\_3 ended; §10 row 4 (row 18)")
    # A campaign that reached its goal reached no limit.
    squadops.log[-1]["binding"].update(outcome="objective_met", cause="objective_met")
    assert facts(broker)["events"][-1]["what"] == "overdue"


def test_the_log_gives_every_refusal_escalation_pause_and_limit():
    broker, _ = world()
    assert [(e["seq"], e["what"]) for e in facts(broker)["events"]] == [
        (4, "pause"), (5, "resume"), (12, "escalated"), (13, "refused"), (14, "resume"), (15, "limit"), (17, "abort")]


def test_what_it_used_is_kept_apart_for_the_squad_and_the_crew():
    broker, _ = world()
    told = facts(broker)
    assert told["squad"]["calls"] == 27 and told["squad"]["prompt_tokens"] == 271219 and told["squad"]["runs_without_a_record"] == 0
    assert told["crew"] == {"reserved_microusd": 800000, "roles": {
        "ripley": {"calls": 2, "without_a_record": 1, "input_tokens": 9000, "output_tokens": 300},
        "dallas": {"calls": 1, "without_a_record": 0, "input_tokens": 123, "output_tokens": 40}}}


def test_the_ids_and_revisions_are_the_records_own():
    broker, squadops = world()
    told = facts(broker)
    assert told["definition"] == {"name": "one", "approved_sha256": "d" * 64, "created_with": "d" * 64}
    assert told["revisions"] == {"squadops": ["2.11.0 (c3ba6eae)"], "from": "its cycles", "operator": closing.RELEASE}
    assert (told["ended"]["seq"], told["ended"]["operation"], told["ended"]["reason"]) == (17, "abort", "The owner stopped it.")
    # With no cycle, what is deployed now is all there is to say.
    squadops.cycles, squadops.ledger = {}, []
    squadops.log = [r for r in squadops.log if "cycle_id" not in r["binding"]]
    assert facts(broker)["revisions"] == {"squadops": ["5e7b0a4ae"], "from": "its agents, now", "operator": closing.RELEASE}


@pytest.mark.parametrize("state", ["draft", "building", "paused", "escalated"])
def test_an_open_campaign_has_no_closing_report(state):
    broker, squadops = world()
    squadops.campaign["state"] = state
    with pytest.raises(Refused, match="closed campaign"):
        facts(broker)


def test_any_role_reads_it_and_it_takes_only_a_registered_campaign():
    broker, _ = world()
    assert facts(broker, "brett") == facts(broker, "owner")
    with pytest.raises(Refused, match="not registered"):
        broker.handle("owner", {"command": "closing", "args": {"campaign": "cmp_other"}})
    with pytest.raises(Refused, match="unexpected: cycle"):
        broker.handle("owner", {"command": "closing", "args": {"campaign": CID, "cycle": "cyc_1"}})


# A part that is missing is named

@pytest.mark.parametrize("break_it", [
    lambda s: s.keep("cyc_1", "art_e2", "run_2", "not json"),
    lambda s: s.keep("cyc_1", "art_e2", "run_2", '{"verdict": "accepted"}'),
    lambda s: s.artifacts["art_e2"].update(content_hash="0" * 64),
    lambda s: s.artifacts["art_e2"].update(size_bytes=10**7),
], ids=["not-json", "another-shape", "other-bytes", "too-large"])
def test_an_evaluation_that_cannot_be_read_is_named_and_the_rest_stays(break_it):
    broker, squadops = world()
    break_it(squadops)
    told = facts(broker)
    assert told["missing"] == ["the evaluation of cycle 1"] and told["criteria"][1]["verdict"] == "rejected"
    text = page(broker)
    assert "**Cycle 1**: its evaluation couldn't be read." in text
    assert text.endswith("**Not in this report yet:** the evaluation of cycle 1.\n")


def test_a_build_with_no_evaluation_says_so_and_is_not_missing():
    broker, squadops = world()
    squadops.artifacts.pop("art_e3")
    assert facts(broker)["missing"] == []
    assert "**Cycle 2**: no evaluation was stored, so no criterion has a result." in page(broker)


def test_an_older_evaluation_lacks_only_what_the_report_does_not_use():
    broker, squadops = world()
    squadops.evaluate("cyc_1", "art_e2", "run_2", own=[("T2", True)])  # No evaluated_on, runs, renderings or preserved.
    assert facts(broker)["missing"] == []


@pytest.mark.parametrize("use", [Refused("SquadOps refused the operation (HTTP 404)"), {"total": {}}, None], ids=["refused", "another-shape", "nothing"])
def test_usage_that_cannot_be_read_is_named(use):
    broker, squadops = world()
    squadops.use = use
    assert facts(broker)["missing"] == ["what the squad used"]
    assert "**The squad:** couldn't be read." in page(broker)


@pytest.mark.parametrize("status", ["running", "queued", "paused"])
def test_a_cycle_that_is_still_stopping_leaves_the_numbers_open(status):
    broker, squadops = world()
    squadops.cycles["cyc_3"]["runs"].append({"run_id": "run_6", "status": status, "run_number": 2, "gate_decisions": []})
    assert facts(broker)["missing"] == ["the last records of a cycle that was stopped"]
    assert "3. Increment, for proposal 3: still stopping; no verdict." in page(broker)


@pytest.mark.parametrize("after,open_", [(0, True), (179, True), (180, False)])
def test_an_abort_leaves_the_last_records_open_for_three_minutes(monkeypatch, after, open_):
    # Its runs read "cancelled" at once, while SquadOps still records what the squad used.
    broker, squadops = world()
    monkeypatch.setattr(time, "time", lambda: datetime(2026, 12, 24, 18, tzinfo=timezone.utc).timestamp() + after)
    assert facts(broker)["missing"] == (["the last records of a cycle that was stopped"] if open_ else [])
    next(r for r in squadops.log if r["operation"] == "abort")["operation"] = "complete"
    assert facts(broker)["missing"] == []


@pytest.mark.parametrize("finished,now,open_", [(0, 180, False), (240, 240, True), (240, 419, True), (240, 420, False), (500, 600, False)])
def test_the_three_minutes_count_from_the_last_runs_end(finished, now, open_):
    """SquadOps writes the abort's row first, and can go away before it has stopped the runs."""
    broker, squadops = world()
    end = datetime(2026, 12, 24, 18, tzinfo=timezone.utc).timestamp()
    runs = [{"runs": [{"status": "completed", "finished_at": "2026-12-24T17:00:00Z"},
                      {"status": "cancelled", "finished_at": datetime.fromtimestamp(end + finished, timezone.utc).isoformat()}]}]
    assert closing.settling(squadops.log, runs, end + now) is open_
    # A run that hasn't stopped is waited for, for ten minutes in all.
    runs[0]["runs"][1] = {"status": "running", "finished_at": None}
    assert closing.settling(squadops.log, runs, end + 599) and not closing.settling(squadops.log, runs, end + 600)


# The text

def test_the_report_says_each_part_in_plain_words():
    broker, _ = world()
    text = page(broker)
    assert "**Outcome:** it was aborted.\n" in text and "**Why it ended:** The owner stopped it.\n" in text
    assert section(text, "Proposals and rulings") == (
        "1. **Proposal 1, version 1: returned for revision**, by the crew, 2 min 31 s after it was submitted at 9:10 am ET, Dec 24. Name the order. It's missing.\n"
        "2. **Proposal 1, version 2: approved**, by the owner, 48 min 0 s after it was submitted at 9:16 am ET, Dec 24. Better."
        " **Accepted without proof:** G2, G1.\n"
        "3. **Proposal 2, version 1: approved**, by the crew, 1 min 0 s after it was submitted at 10:40 am ET, Dec 24. Go.\n"
        "4. **Proposal 3, version 1: never ruled on.** Submitted at 12:00 pm ET, Dec 24.")
    assert section(text, "Cycles") == (
        "1. Increment, for proposal 1: assessed; verdict: accepted.\n"
        "2. Increment, for proposal 2: assessed; verdict: rejected.\n"
        "3. Increment, for proposal 3: cancelled; no verdict.")
    assert section(text, "Each build's criteria") == (
        "**Cycle 1**, accepted:\n\n- T2: met. A list can be read\n- T3: met.\n- T1, from before: held. A list is \\*kept\\* in order\n\n"
        "**Cycle 2**, rejected:\n\n- T4: NOT met (never fails).\n- T1, from before: broken.\n- T2, from before: held.")
    assert section(text, "Refusals, escalations, pauses and limits") == (
        "- 9:20 am ET, Dec 24, the crew: paused. A planned pause. (row 4)\n"
        "- 9:25 am ET, Dec 24, the crew: resumed. The planned pause is over. (row 5)\n"
        "- 11:30 am ET, Dec 24, SquadOps: escalated. cycle cyc\\_2 ended; §10 row 9 (row 12)\n"
        "- 11:31 am ET, Dec 24, the crew: resume refused (resume not delegated). Try it again. (row 13)\n"
        "- 11:40 am ET, Dec 24, an administrator: resumed. Go on. (row 14)\n"
        "- 11:50 am ET, Dec 24, SquadOps: stopped at a limit (budget tokens). the budget (row 15)\n"
        "- 1:00 pm ET, Dec 24, the crew: aborted. The owner stopped it. (row 17)")
    assert section(text, "What it used") == (
        "- **The squad:** 27 model calls (1 failed), 271,219 tokens in, 122,393 out.\n"
        "- **Ripley:** 2 review calls, 9,000 tokens in, 300 out. 1 left no usage record, so that is a lower bound.\n"
        "- **Dallas:** 1 review call, 123 tokens in, 40 out.\n"
        "- **Reserved for those reviews:** $0.80. A reservation is the most they could cost, not the bill.\n"
        "- What Mother and Brett used on the local model isn't recorded for each campaign.")
    record = section(text, "The record, for whoever checks this")
    assert "Campaign `cmp_test`" in record and "`" + "d" * 64 + "` as the owner approved it; in SquadOps's creation row, the same" in record
    assert "SquadOps 2.11.0 (c3ba6eae), from its cycles." in record and "Closed by row 17 of the control log (abort)" in record
    assert "- Proposal 1, version 1: `prop_a`, cycle `cyc_1`; its ruling cites `art_1`, `ctl_2`\n" in record
    assert f"- Proposal 1, version 2: `prop_a`, cycle `cyc_1`; the owner's answer is the Buzz message `{OWNERS_ANSWER}`\n" in record
    assert "- Cycle 1: `cyc_1`, evaluation `art_e2`\n" in record and record.endswith("- Cycle 3: `cyc_3`")
    # The ids stay in the record at the end.
    assert "cmp_" not in text.split("## The record")[0] and "prop_" not in text.split("## The record")[0]


def test_a_definition_that_differs_in_squadops_is_said():
    broker, squadops = world()
    squadops.log[0]["binding"]["definition"]["sha256"] = "e" * 64
    assert f"NOT the same: `{'e' * 64}`" in page(broker)


@pytest.mark.parametrize("change", [{"unreported_prompt": 1}, {"unreported_completion": 2}])
def test_a_sum_with_unreported_calls_is_a_lower_bound(change):
    broker, squadops = world()
    squadops.use = usage(**change)
    assert "At least: some calls or runs left no record." in page(broker)


def test_a_sum_with_a_run_that_left_no_record_is_a_lower_bound():
    broker, squadops = world()
    squadops.use["cycles"][0]["runs_without_a_record"] = ["run_3"]
    assert "At least: some calls or runs left no record." in page(broker)


def test_a_campaign_where_nothing_happened_says_so():
    broker, squadops = world(jobs=())
    squadops.cycles, squadops.ledger = {}, []
    squadops.log = [r for r in squadops.log if r["operation"] in {"create", "start"}] + [row(3, "decide", "at_proposal", "completed", "15:00:00", reason="a limit")]
    text = page(broker)
    for title, line in (("Proposals and rulings", "No proposal was submitted."), ("Cycles", "No cycle was launched."),
                        ("Each build's criteria", "No build was assessed."), ("Refusals, escalations, pauses and limits", "None.")):
        assert section(text, title) == line
    assert "- **The crew:** no metered review was made." in text


def test_the_plan_reviews_escalations_are_counted():
    broker, squadops = world()
    squadops.escalations = [{"id": "e1"}, {"id": "e2", "kind": "plan_review"}, {"id": "e3", "kind": "binding_hold"}, {"id": "e4", "kind": "a_new_one"}]
    text = page(broker)
    assert "- The squad's plan review escalated 2 times." in text
    assert "- A cycle was held because its instructions couldn't be bound, 1 time." in text
    assert "- The squad escalated (a new one) 1 time." in text


def test_a_report_too_long_for_the_relay_gives_shorter_reasons():
    broker, squadops = world()
    squadops.ledger = [version("prop_a", n, "cyc_1", "14:10:00", ruling("returned_for_revision", "14:12:00", "word " * 400)) for n in range(1, 41)]
    text = page(broker)
    assert len(text.encode()) < MOST_BYTES and text.count("returned for revision") == 40 and "…" in text


# Ripley's two parts

RESULT = {"notes": "One of two increments was accepted.", "evidence": ["ctl_1"],
          "went_wrong": [{"what": "The second build failed @T4.", "recommendation": "Fix the\ncheck first.", "evidence": ["ctl_12", "art_9"]}],
          "not_shown": ["Whether it holds with two users."]}
ALLOWED = ["ctl_1", "ctl_12", "art_9"]


def test_the_analysis_asks_for_both_parts_and_only_the_analysis_does():
    asked = body("ripley", "analysis", {"references": ALLOWED}, "persona")
    shape = asked["text"]["format"]["schema"]
    assert set(shape["required"]) == {"notes", "evidence", "went_wrong", "not_shown"} and shape["additionalProperties"] is False
    problem = shape["properties"]["went_wrong"]["items"]
    assert problem["required"] == ["what", "recommendation", "evidence"] and problem["additionalProperties"] is False
    assert "In went_wrong, list" in asked["instructions"]
    # What the broker would refuse a paid analysis for is said beforehand.
    assert "at most 20 items in each list, and at most 2,000 characters in each text" in asked["instructions"]
    for kind in ("decision", "review"):
        assert "went_wrong" not in json.dumps(schema(kind, {}))
        assert "went_wrong" not in json.dumps(body("ripley", kind, {"references": ALLOWED}, "persona"))


def test_an_analysis_with_both_parts_is_taken_and_one_asked_for_before_them_too():
    assert validate("analysis", RESULT, ALLOWED) == RESULT
    empty = {**RESULT, "went_wrong": [], "not_shown": []}
    assert validate("analysis", empty, ALLOWED) == empty
    before = {k: RESULT[k] for k in ("notes", "evidence")}
    assert validate("analysis", before, ALLOWED) == before


@pytest.mark.parametrize("change,refusal", [
    ({"went_wrong": None}, PARTS_REFUSAL), ({"not_shown": "all of it"}, PARTS_REFUSAL), ({"not_shown": [" "]}, PARTS_REFUSAL),
    ({"not_shown": ["x"] * 21}, PARTS_REFUSAL), ({"not_shown": ["x" * 2001]}, PARTS_REFUSAL),
    ({"went_wrong": RESULT["went_wrong"] * 21}, PARTS_REFUSAL),
    ({"went_wrong": [{**RESULT["went_wrong"][0], "what": ""}]}, PARTS_REFUSAL),
    ({"went_wrong": [{**RESULT["went_wrong"][0], "recommendation": 3}]}, PARTS_REFUSAL),
    ({"went_wrong": [{**RESULT["went_wrong"][0], "evidence": []}]}, "review must cite packet evidence references"),
    ({"went_wrong": [{**RESULT["went_wrong"][0], "evidence": ["ctl_99"]}]}, "review must cite packet evidence references"),
])
def test_a_part_that_breaks_its_bounds_is_refused_with_a_code(change, refusal):
    with pytest.raises(Refused) as refused:
        validate("analysis", {**RESULT, **change}, ALLOWED)
    assert str(refused.value) == refusal and refusal_code(refused.value) != "review_refused"


def test_one_part_without_the_other_is_refused():
    for part in ("went_wrong", "not_shown"):
        with pytest.raises(Refused, match="missing: " + part):
            validate("analysis", {k: v for k, v in RESULT.items() if k != part}, ALLOWED)


def test_her_signed_message_says_both_parts_and_mentions_nobody():
    said = render({"role": "ripley", "kind": "analysis", "payload": {"gate": None}}, RESULT)
    assert said.endswith("What went wrong, and what I recommend:\n- The second build failed \uff20T4. Recommended: Fix the check first.\n\n"
                         "What this run doesn't show:\n- Whether it holds with two users.")
    assert "@" not in said
    before = render({"role": "ripley", "kind": "analysis", "payload": {"gate": None}}, {k: RESULT[k] for k in ("notes", "evidence")})
    assert "What" not in before


def test_the_report_gives_each_problem_with_the_records_it_was_read_from():
    broker, _ = world()
    text = page(broker, {"analysis": RESULT["notes"], **{k: RESULT[k] for k in ("evidence", "went_wrong", "not_shown")}})
    analysis = section(text, "Ripley's closing analysis")
    assert analysis == ("One of two increments was accepted.\n\n### What went wrong, and what she recommends\n\n"
                        "1. The second build failed @T4. **Recommended:** Fix the check first. (read from row 12, `art_9`)\n\n"
                        "### What this run doesn't show\n\n- Whether it holds with two users.")
    empty = section(page(broker, {"analysis": "Done.", "evidence": [], "went_wrong": [], "not_shown": []}), "Ripley's closing analysis")
    assert empty.count("She names nothing.") == 2
    assert section(page(broker, {"analysis": "Done.", "evidence": []}), "Ripley's closing analysis") == "Done."


# The watcher

class Watched:
    def __init__(self, monkeypatch):
        self.broker, self.squadops = world()
        self.db, self.pages, self.posts, self.fail = sqlite3.connect(":memory:"), [], [], False
        monkeypatch.setattr(Watcher, "now", staticmethod(lambda: self.at))
        self.at = "2026-12-24T18:05:00+00:00"
        self.asked = []

        def rpc(request):
            self.asked.append(request["command"])
            return self.broker.handle("watcher", request)

        def publish(cid, text, label):
            if self.fail:
                raise RuntimeError("Buzz publication failed")
            self.pages.append(text)
            return "30023:key:closing-" + cid
        self.poll = Watcher(self.db, rpc, lambda item, text, yours: self.posts.append(text), publish).poll


def test_a_complete_report_is_published_once(monkeypatch):
    watched = Watched(monkeypatch)
    for _ in range(3):
        watched.poll()
    assert len(watched.pages) == len(watched.posts) == 1 and watched.asked.count("closing") == 1
    assert watched.posts[0].endswith("The closing record is in this channel's notes.")


def test_a_report_that_lacks_a_part_is_completed_when_the_part_is_there(monkeypatch):
    watched = Watched(monkeypatch)
    stopping = {"run_id": "run_6", "status": "running", "run_number": 2, "gate_decisions": []}
    watched.squadops.cycles["cyc_3"]["runs"].append(stopping)
    for _ in range(3):
        watched.poll()
    assert len(watched.pages) == 1 and "still stopping" in watched.pages[0]  # Nothing new, so nothing published.
    watched.squadops.use = usage(calls=30)
    watched.poll()
    assert len(watched.pages) == 2 and "30 model calls" in watched.pages[1]
    stopping["status"] = "cancelled"
    for _ in range(3):
        watched.poll()
    assert len(watched.pages) == 3 and "Not in this report yet" not in watched.pages[2]
    assert len(watched.posts) == 1 and watched.asked.count("closing") == 5


def test_a_part_that_never_comes_is_looked_for_for_a_day(monkeypatch):
    watched = Watched(monkeypatch)
    watched.squadops.use = Refused("SquadOps refused the operation (HTTP 404)")
    watched.poll()
    watched.at = "2026-12-25T17:59:00+00:00"
    watched.poll()
    watched.at = "2026-12-25T18:01:00+00:00"
    watched.poll(), watched.poll(), watched.poll()
    assert watched.asked.count("closing") == 3 and len(watched.pages) == 1


def test_a_report_that_could_not_be_published_is_tried_again(monkeypatch):
    watched = Watched(monkeypatch)
    watched.fail = True
    watched.poll()
    assert watched.posts == []
    watched.fail = False
    watched.poll()
    assert len(watched.pages) == len(watched.posts) == 1


def test_a_closed_campaign_whose_report_cannot_be_put_together_is_told_as_closed(monkeypatch):
    """Not as one whose state couldn't be read."""
    watched = Watched(monkeypatch)
    watched.fail = True
    for _ in range(5):
        watched.poll()
    assert len(watched.posts) == 1 and "closed. It was aborted." in watched.posts[0] and "couldn't read" not in watched.posts[0]
    assert watched.posts[0].endswith("I couldn't put its closing record together three times in a row, so it isn't in this channel's notes yet. I keep trying.")
    watched.fail = False
    watched.poll(), watched.poll()
    assert len(watched.pages) == len(watched.posts) == 1  # The record comes later, and the post isn't repeated.
