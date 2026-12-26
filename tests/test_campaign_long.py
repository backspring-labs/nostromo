"""A Campaign of many rulings still fits in one review request, and Dallas's with it (issue #16).

The records have the shapes and lengths of the crew's real campaigns, read on 2026-12-24. The texts are made up.
"""
import copy
import hashlib
import json
import time

import pytest

from runtime.campaigns.automation import CLOSING_EVIDENCE_BYTES, DALLAS_ROOM, Automation
from runtime.campaigns.core import Broker, Refused, Store, canonical
from runtime.campaigns.history import NO_DECISION
from runtime.campaigns.review import MAX_REQUEST_BYTES, decision_request, validate

CID, NOW = "cmp_test", 1797854400.0  # Noon UTC on 2026-12-21, after every record below.
WORDS = "The proposal stays inside the goal and names its checks. "


def said(length, start=""):
    return (start + WORDS * 40)[:length]


def outcome(verdict):
    return {"verdict": verdict, "verified": [f"check_{i:02d}_holds" for i in range(14)], "unverified": [f"probe_{i}_skipped" for i in range(6)],
            "failed": [], "inert": [], "waived": [], "required_unmet": [], "run_count": 3, "replay": None}


def run(k, number, kind, status="completed", decisions=(), failure=None):
    return {"run_id": f"run_{k:02d}{number}", "cycle_id": f"cyc_{99 - k:02d}", "run_number": number, "status": status, "workload_type": kind,
            "started_at": f"2026-12-20T{k % 24:02d}:0{number}:00Z", "finished_at": f"2026-12-20T{k % 24:02d}:0{number}:30Z", "failure_reason": failure,
            "gate_decisions": list(decisions), "artifact_refs": [f"art_{k:02d}{number}{i:08d}" for i in range(12)], "initiated_by": "api",
            "resolved_config_hash": "c" * 64, "resolved_config_ref": "cfg_0001", "binding_holds": None, "halt": None, "gates": None}


class Long:
    """`done` increments judged, each with a proposal, a plan gate and a build, and then a proposal that
    waits, unless `waiting` is off. Its ids don't sort in the order of the work: the reader sorts them."""

    def __init__(self, done, waiting=True, files=(4000, 4000), closing=()):
        self.state = "awaiting_ruling" if waiting else "completed"
        self.log, self.ledger, self.cycles, self.files, self.closing, self.reads = [], [], {}, {}, closing, 0
        self.row("create", None, "draft"), self.row("start", "draft", "at_proposal")
        for k in range(1, done + 1 + waiting):
            self.increment(k, waits=k > done)
        for i, size in enumerate(files if waiting else ()):
            self.file(f"art_gate{i}", self.gate_cycle, "change_request", size)

    def row(self, operation, prior, following, outcome="applied", reason="", **binding):
        n = len(self.log) + 1
        self.log.append({"entry_id": f"ctl_{n:012d}", "seq": n, "campaign_id": CID, "operation": operation, "prior_state": prior,
                         "next_state": following, "outcome": outcome, "reason": reason, "binding": binding, "actor": "6e712313-dd17",
                         "actor_role": "campaign-supervisor", "target": None, "refusal": None, "launch_id": None,
                         "idempotency_key": "k" * 40, "committed_at": "2026-12-20T10:00:00Z"})
        return self.log[-1]["entry_id"]

    def increment(self, k, waits):
        cid, binding = f"cyc_{99 - k:02d}", {"proposal_id": f"prop_{k:02d}", "version": 1, "content_hash": "a" * 64, "baseline_tree": "b" * 64}
        self.row("mark_launched", "at_proposal", "at_proposal", cycle_id=cid)
        self.row("submit", "at_proposal", "awaiting_ruling", cycle_id=cid, **binding)
        entry = {**binding, "cycle_id": cid, "run_id": f"run_{k:02d}1", "submitted_at": "2026-12-20T10:00:00Z", "ruling": None, "outcome": None,
                 "classification": None, "cycles": []}
        self.ledger.append(entry)
        cycle = {"cycle_id": cid, "project_id": "group_run", "campaign_id": CID, "kind": "increment", "status": "gate_awaiting", "cycle_outcome": None,
                 "applied_defaults": {"workload_sequence": [{"type": "proposal", "gate": "progress_increment_ruling"}]},
                 "execution_overrides": {"campaign_proposal": {"max_revisions": 2}}, "runs": [run(k, 1, "proposal")]}
        self.cycles[cid] = cycle
        if waits:
            self.gate_cycle = cid
            return
        reason = said(1500, f"Ruling {k}. ")
        self.row("rule", "awaiting_ruling", "building", reason=reason, decision="approved", **binding)
        self.row("promote", "building", "building", cycle_id=cid, frozen_criteria=[{"criterion_id": f"C{k}", "statement": said(150)}])
        self.row("decide", "evaluating", "at_proposal", cycle_id=cid, ending="assessed", verdict="accepted", action="propose", guard=None, paused_by=None)
        entry["ruling"] = {"decision": "approved", "actor": "6e712313-dd17", "actor_role": "campaign-supervisor", "at": "2026-12-20T10:02:00Z", "reason": reason}
        cycle.update(status="completed", cycle_outcome=outcome("accepted"), runs=[
            run(k, 1, "proposal", decisions=[{"gate_name": "progress_increment_ruling", "decision": "approved", "decided_by": "agent:x",
                                              "decided_at": "2026-12-20T10:02:00Z", "notes": reason}]),
            run(k, 2, "framing", decisions=[{"gate_name": "progress_plan_review", "decision": "approved", "decided_by": "agent:x",
                                             "decided_at": "2026-12-20T10:09:00Z", "notes": said(900, f"Plan {k}. ")}]),
            run(k, 3, "implementation")])
        for i, size in enumerate(self.closing):
            self.file(f"art_{k:02d}{i}", cid, "test_report", size)

    def file(self, aid, cid, kind, size):
        raw = (WORDS * (size // len(WORDS) + 1))[:size].encode()
        self.files[aid] = ({"artifact_id": aid, "project_id": "group_run", "cycle_id": cid, "run_id": self.cycles[cid]["runs"][0]["run_id"],
                            "artifact_type": kind, "filename": aid + ".md", "size_bytes": size, "content_hash": hashlib.sha256(raw).hexdigest()}, raw)

    def __call__(self, principal, method, path, payload):
        assert method == "GET" or path.endswith("/pause"), path
        parts = path.split("/")[3:]
        self.reads += 1
        if method == "POST":
            self.state = "paused"
            return {"campaign": {"campaign_id": CID, "state": "paused"}}
        if parts[0] == "campaigns":
            whole = {"campaign_id": CID, "project_id": "group_run", "state": self.state, "policy": {"max_proposal_revisions": 2}}
            return whole if len(parts) == 2 else copy.deepcopy({"control-log": self.log, "ledger": self.ledger, "escalations": []}[parts[2]])
        if parts[0] == "artifacts":
            return copy.deepcopy(self.files[parts[1]][0])
        cycle = copy.deepcopy(self.cycles[parts[3]])
        return cycle if len(parts) == 4 else next(r for r in cycle["runs"] if r["run_id"] == parts[5])

    def request(self, principal, method, path, payload, *, page=None, **kwargs):
        parts = path.split("/")[3:]
        if parts[-1] == "download":
            return self.files[parts[1]][1]
        return json.dumps([m for m, _ in self.files.values() if m["cycle_id"] == parts[3]] if page[0] == 0 else []).encode()

    @property
    def gate(self):
        return {"cycle": self.gate_cycle, "run": self.cycles[self.gate_cycle]["runs"][0]["run_id"], "gate": "progress_increment_ruling",
                "opened_at": self.cycles[self.gate_cycle]["runs"][0]["finished_at"]}


@pytest.fixture
def automation(tmp_path, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: NOW)
    for role in ("ripley", "dallas"):
        (tmp_path / role).write_text(said(2200))

    def make(squadops, reviews=0):
        store = Store(":memory:")
        broker = Broker(store, squadops, {"review_personas": {r: str(tmp_path / r) for r in ("ripley", "dallas")}}, None)
        definition = {"definition": {"policy": {"max_proposal_revisions": 2}, "crew": {"automation": {"budget": "b", "not_after": "2027-01-01T00:00:00Z"}}}}
        store.db.execute("INSERT INTO definitions(name,body,sha,inference_mode) VALUES('one',?,'d','shared')", (canonical(definition),))
        store.db.execute("INSERT INTO campaigns VALUES(?,'one','channel','thread','mother')", (CID,))
        store.db.execute("INSERT INTO automation VALUES(?,?,'active',NULL)", (CID, NOW + 9999))
        for n in range(reviews):
            store.db.execute("INSERT INTO review_jobs(id,campaign,role,kind,state,payload,reserved,claimed,usage) VALUES(?,?,?,'decision','submitted','{}',563200,1.0,?)",
                             (f"job_{n:032d}", CID, ("ripley", "dallas")[n % 2], canonical({"input_tokens": 12000, "output_tokens": 1500})))
        return Automation(broker)
    return make


def size(request):
    return len(canonical(request).encode())


# Rulings

@pytest.mark.parametrize("files", [(4000, 4000), (7000, 7000), (11000, 11000)], ids=["8 KB", "14 KB", "22 KB"])
def test_twenty_two_rulings_fit_and_so_does_dallas_after_each(automation, files):
    sizes = []
    for done in range(22):
        squadops = Long(done, files=files)
        auto = automation(squadops, reviews=2 * done)
        packet = auto.packet(CID, squadops.gate)
        sizes.append(size(auto.request("ripley", "decision", packet)))
        # The longest ruling that the crew has given is under 1,600 characters. This one has 3,400.
        ruling = {"decision": "approved", "notes": said(3400), "evidence": packet["references"][:3], "classification_rationale": ""}
        assert validate("decision", ruling, packet["references"], packet) == ruling
        asked = {**packet, "proposed_decision": ruling, "decision_job": "job_" + "0" * 32, "decision_sha256": "d" * 64,
                 "decision_request": decision_request(CID, {"packet": packet, "gate": squadops.gate}, ruling)}
        assert size(auto.request("dallas", "review", asked)) <= MAX_REQUEST_BYTES
    assert max(sizes) <= MAX_REQUEST_BYTES - DALLAS_ROOM


def test_after_the_third_ruling_each_adds_little(automation):
    sizes = {}
    for done in (3, 21):
        squadops = Long(done)
        auto = automation(squadops, reviews=2 * done)
        sizes[done] = size(auto.request("ripley", "decision", auto.packet(CID, squadops.gate)))
    assert sizes[21] - sizes[3] < 18 * 800


def test_the_gates_cycle_is_whole_and_the_last_two_are_told_without_what_stands_twice(automation):
    squadops = Long(4)
    packet = automation(squadops).packet(CID, squadops.gate)
    assert [c["cycle_id"] for c in packet["cycles"]] == ["cyc_96", "cyc_95", "cyc_94"]  # As they were launched.
    assert packet["cycles"][-1] == squadops.cycles["cyc_94"]
    earlier = packet["cycles"][0]
    assert earlier["cycle_outcome"] == outcome("accepted") and earlier["squadops_decision"] == {"ending": "assessed", "verdict": "accepted"}
    assert set(earlier["runs"][0]) == {"run_id", "run_number", "workload_type", "status", "started_at", "finished_at", "failure_reason", "gate_decisions"}
    plan = earlier["runs"][1]["gate_decisions"][0]  # The ledger doesn't hold a plan's ruling, so its first words stay.
    assert plan["decision"] == "approved" and plan["notes"].startswith("Plan 3. ") and len(plan["notes"]) == 200
    assert [e["proposal_id"] for e in packet["ledger"]] == ["prop_03", "prop_04", "prop_05"]


def test_an_older_cycle_is_one_entry_that_can_be_cited(automation):
    squadops = Long(4)
    failed = squadops.cycles["cyc_97"]
    failed["runs"][2].update(status="failed", failure_reason=said(700, "The build stopped. "))
    failed["runs"].append(run(2, 4, "evaluation", status="failed"))
    decide = [r for r in squadops.log if r["operation"] == "decide"][1]
    decide["binding"]["verdict"] = "rejected"
    packet = automation(squadops).packet(CID, squadops.gate)
    assert [c["cycle_id"] for c in packet["older_cycles"]] == ["cyc_98", "cyc_97"]
    told, ruled = packet["older_cycles"][1], [r["entry_id"] for r in squadops.log if r["operation"] == "rule"][1]
    assert {k: told[k] for k in ("kind", "status", "squadops_decision", "decision_entry_id")} == {
        "kind": "increment", "status": "completed", "squadops_decision": {"ending": "assessed", "verdict": "rejected"}, "decision_entry_id": decide["entry_id"]}
    [ruling] = told["rulings"]
    assert (ruling["proposal_id"], ruling["version"], ruling["decision"], ruling["actor_role"], ruling["entry_id"]) == (
        "prop_02", 1, "approved", "campaign-supervisor", ruled)
    assert ruling["reason"].startswith("Ruling 2. ") and len(ruling["reason"]) == 200
    assert told["failed_runs"][0].startswith("implementation: The build stopped. ") and told["failed_runs"][1] == "evaluation: no reason recorded"
    assert "one entry" in packet["evidence_selection"]["older_cycles"].lower()
    answer = {"decision": "approved", "notes": said(100), "evidence": [ruled, decide["entry_id"]], "classification_rationale": ""}
    assert validate("decision", answer, packet["references"], packet) == answer


def test_only_what_the_packet_shows_can_be_cited(automation):
    squadops = Long(6)
    packet = automation(squadops).packet(CID, squadops.gate)
    shown = canonical({k: v for k, v in packet.items() if k != "references"})
    assert len(packet["references"]) == len(set(packet["references"])) and all(i in shown for i in packet["references"])
    assert {r["entry_id"] for r in packet["log"]} <= set(packet["references"])
    launched = next(r for r in squadops.log if r["operation"] == "mark_launched")["entry_id"]
    assert launched not in packet["references"] and launched not in shown


def test_what_went_wrong_long_ago_stays_a_row_of_its_own(automation):
    squadops = Long(1, waiting=False)
    old = {"refused": squadops.row("rule", "building", "building", outcome="refused", reason="stale", cycle_id="cyc_98"),
           "escalated": squadops.row("decide", "evaluating", "escalated", cycle_id="cyc_98", ending="assessed", verdict="rejected"),
           "limit": squadops.row("decide", "building", "paused", cycle_id="cyc_98", paused_by="budget_tokens"),
           "pause": squadops.row("pause", "paused", "paused"), "abort": squadops.row("abort", "paused", "paused", outcome="refused")}
    for k in range(2, 8):
        squadops.increment(k, waits=k == 7)
    packet = automation(squadops).packet(CID, squadops.gate)
    assert "cyc_98" in [c["cycle_id"] for c in packet["older_cycles"]]
    assert set(old.values()) <= {r["entry_id"] for r in packet["log"]}


def test_an_older_cycle_cites_the_rows_that_hold(automation):
    # SquadOps refused a second ruling on it, and decided about it twice. The later decision escalated.
    squadops = Long(1, waiting=False)
    ruled = next(r["entry_id"] for r in squadops.log if r["operation"] == "rule")
    squadops.row("rule", "building", "building", outcome="refused", proposal_id="prop_01", version=1)
    last = squadops.row("decide", "evaluating", "escalated", cycle_id="cyc_98", ending="assessed", verdict="rejected")
    for k in range(2, 6):
        squadops.increment(k, waits=k == 5)
    packet = automation(squadops).packet(CID, squadops.gate)
    told = packet["older_cycles"][0]
    assert (told["rulings"][0]["entry_id"], told["decision_entry_id"]) == (ruled, last)
    assert packet["references"].count(last) == 1  # It is a row of its own too.


def test_a_cancelled_earlier_cycle_doesnt_read_as_accepted(automation):
    squadops = Long(5)
    squadops.log = [r for r in squadops.log if not (r["operation"] == "decide" and r["binding"]["cycle_id"] in {"cyc_98", "cyc_95"})]
    packet = automation(squadops).packet(CID, squadops.gate)
    near = next(c for c in packet["cycles"] if c["cycle_id"] == "cyc_95")
    old = next(c for c in packet["older_cycles"] if c["cycle_id"] == "cyc_98")
    assert near["squadops_decision"] == old["squadops_decision"] == NO_DECISION and "cycle_outcome" not in near
    assert old["decision_entry_id"] is None and None not in packet["references"]


def test_a_retrys_gate_keeps_the_row_of_the_proposal_it_builds(automation):
    # Its proposal was ruled on in a cycle that is by now one of the older ones.
    squadops = Long(6)
    row = next(e for e in squadops.ledger if e["proposal_id"] == "prop_01")
    row["cycles"] = [{"cycle_id": row["cycle_id"], "kind": "increment"}, {"cycle_id": squadops.gate_cycle, "kind": "retry"}]
    packet = automation(squadops).packet(CID, squadops.gate)
    assert row["cycle_id"] in {c["cycle_id"] for c in packet["older_cycles"]}
    assert [e["proposal_id"] for e in packet["ledger"]] == ["prop_01", "prop_05", "prop_06", "prop_07"]
    # The closing analysis has no gate, so nothing is kept for one.
    done = Long(6, waiting=False)
    done.ledger[0]["cycles"] = [{"cycle_id": None}]
    assert "prop_01" not in {e["proposal_id"] for e in automation(done).packet(CID)["ledger"]}


def test_a_short_campaign_has_no_older_cycles(automation):
    for done in range(3):
        squadops = Long(done)
        packet = automation(squadops).packet(CID, squadops.gate)
        assert "older_cycles" not in packet and "older_cycles" not in packet["evidence_selection"]
        assert len(packet["cycles"]) == done + 1 and packet["references"][:len(squadops.log)] == [r["entry_id"] for r in squadops.log]


@pytest.mark.parametrize("files,near", [(8000, 2), (37000, 1), (41000, 0)])
def test_fewer_cycles_are_told_in_full_when_the_gates_files_are_large(automation, files, near):
    squadops = Long(6, files=(files,))
    packet = automation(squadops).packet(CID, squadops.gate)
    assert (len(packet["cycles"]) - 1, len(packet["older_cycles"])) == (near, 6 - near)
    assert len(packet["artifacts"][0]["content"]) == files  # What is ruled on is never cut.


def test_a_gate_too_big_for_both_reviews_is_held_before_any_paid_call(automation):
    # It would fit Ripley's request alone. Dallas's would be refused after her paid ruling.
    squadops = Long(3, files=(47000,))
    auto = automation(squadops)
    packet = auto.packet(CID, squadops.gate)
    assert MAX_REQUEST_BYTES - DALLAS_ROOM < size(auto.request("ripley", "analysis", packet)) < MAX_REQUEST_BYTES
    auto.advance(CID)
    state, reason = auto.db.execute("SELECT state,reason FROM automation").fetchone()
    assert state == "parked" and reason.startswith("evidence_size_hold") and not auto.db.execute("SELECT 1 FROM review_jobs").fetchone()


def test_the_records_are_read_once_however_often_the_packet_is_shortened(automation):
    counts = []
    for files in (8000, 41000):
        squadops = Long(6, files=(files,))
        automation(squadops).packet(CID, squadops.gate)
        counts.append(squadops.reads)
    assert counts[0] == counts[1]


# The closing analysis

def test_a_long_campaigns_closing_analysis_fits(automation):
    for done in (1, 4, 10, 22):
        squadops = Long(done, waiting=False, closing=(1900, 3700, 1500))
        auto = automation(squadops, reviews=2 * done)
        assert size(auto.request("ripley", "analysis", auto.packet(CID))) <= MAX_REQUEST_BYTES


def test_the_latest_cycles_files_come_first_and_the_rest_are_counted(automation):
    squadops = Long(6, waiting=False, closing=(5000, 5000))
    packet = automation(squadops).packet(CID)
    assert [a["artifact_id"] for a in packet["artifacts"]] == ["art_060", "art_061", "art_050", "art_051"]
    assert sum(len(a["content"]) for a in packet["artifacts"]) <= CLOSING_EVIDENCE_BYTES
    assert packet["evidence_selection"]["files_left_out"] == 8 and "art_040" not in packet["references"]
    few = automation(Long(2, waiting=False, closing=(5000, 5000))).packet(CID)
    assert len(few["artifacts"]) == 4 and "files_left_out" not in few["evidence_selection"]


def test_one_large_closing_file_doesnt_push_out_the_others(automation):
    squadops = Long(3, waiting=False, closing=(5000,))
    squadops.file("art_039", "cyc_96", "test_report", CLOSING_EVIDENCE_BYTES + 1)  # The latest cycle's.
    squadops.files = {k: squadops.files[k] for k in ("art_039", "art_030", "art_020", "art_010")}
    packet = automation(squadops).packet(CID)
    assert [a["artifact_id"] for a in packet["artifacts"]] == ["art_030", "art_020", "art_010"]
    assert packet["evidence_selection"]["files_left_out"] == 1


def test_a_closing_file_that_just_fits_is_taken(automation):
    for size_, taken in ((CLOSING_EVIDENCE_BYTES, 1), (CLOSING_EVIDENCE_BYTES + 1, 0)):
        assert len(automation(Long(1, waiting=False, closing=(size_,))).packet(CID)["artifacts"]) == taken


def test_a_closing_file_without_a_size_is_refused_as_before(automation):
    squadops = Long(1, waiting=False, closing=(100,))
    squadops.files["art_010"][0]["size_bytes"] = None
    with pytest.raises(Refused, match="evidence hold: artifact exceeds"):
        automation(squadops).packet(CID)


# The crew's own reviews

def test_the_crews_reviews_are_counted_and_only_the_odd_ones_listed(automation):
    squadops = Long(3)
    auto = automation(squadops, reviews=6)
    auto.db.execute("UPDATE review_jobs SET state='uncertain',failure_diagnostic=? WHERE id=?", (canonical({"stage": "provider_http"}), f"job_{1:032d}"))
    told = auto.packet(CID, squadops.gate)["budget"]
    assert [j["id"] for j in told["jobs"]] == [f"job_{1:032d}"] and told["jobs_in_all"] == 6
    assert told["reported_usage"]["roles"]["ripley"] == {"calls": 3, "without_a_record": 0, "input_tokens": 36000, "output_tokens": 4500}
    assert told["reserved_microusd"] == 6 * 563200 and told["control"]["state"] == "active"
