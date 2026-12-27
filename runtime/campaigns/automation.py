"""Durable bounded review queue. Mother routes; Ripley judges; Dallas challenges."""
import http.client
import json
import sys
import sqlite3
import re
import time
from pathlib import Path

from .closing import UNSETTLED_S, aborted, settling
from .core import Refused, canonical, digest, exact, identifier
from .evidence import Evidence
from .history import NEAR, in_order, reviews, split
from .review import REFUSAL_CODES, body, price_basis, render, reservation_microusd, timestamp, validate, decision_request
from .review_policy import BINDING, POLICY_REFUSAL, decision_contract, declared_gaps, validate_decision
from .share import Share, Unknown

COMMANDS = {"approve-budget", "automation", "advance", "review-claim", "review-result", "review-failed",
            "review-submit", "review-recovery-authorize", "review-recovery-claim", "review-recovery-result",
            "review-recovery-failed", "review-recovery-pending"}

GATE_TYPES = {"interface_manifest", "verification_contract", "control_implementation_plan", "merge_decisions",
              "change_request", "definition_of_done", "test_report", "accepted_tree"}
# Evidence each gate review receives is an explicit contract over evidence keys (evidence_key below).
# A planning run holds several `document` artifacts and only the consolidated plan belongs in a
# plan-gate packet: on the 2026-10-26 plan gate all six documents came to 83 KB against a 64 KB
# request, and the plan itself to 7 KB. SquadOps's planning sequence always ends in
# governance.merge_plan (implementation_plan.yaml, the canonical plan) and governance.review_plan
# (planning_artifact.md, its narrative), so a plan gate missing either holds.
PLANNING_ARTIFACT = "document:governance.review_plan"
# The two pages that SquadOps writes for whoever rules on an increment: increment_review.md, with the
# main outcome and each declared coverage gap, and scenario_review.md, with what each scenario
# observes beside what it claims. Neither is required: a proposal with nothing to say in one has none.
REVIEW_PAGES = "document:strategy.propose_increment"
GATE_EVIDENCE = {
    "progress_plan_review": {"included": GATE_TYPES | {PLANNING_ARTIFACT},
                             "required": {PLANNING_ARTIFACT, "control_implementation_plan"}},
    "progress_increment_ruling": {"included": GATE_TYPES | {REVIEW_PAGES}, "required": set()},
}
CLOSING_EVIDENCE_TYPES = {"definition_of_done", "test_report", "accepted_tree"}
# Those files of every cycle go to the closing analysis, the latest cycle's first, as long as they fit
# in this much. One that doesn't is left out, and those after it aren't. Three cycles of the crew's real campaigns came to 13 KB at most.
CLOSING_EVIDENCE_BYTES = 24576
# What Ripley's request leaves free. Dallas's holds the same records and the ruling, twice, so without
# it a paid ruling could end at a request too big to be reviewed (#16). It takes notes of up to about
# 3,500 characters. The longest real ruling so far had 1,557.
DALLAS_ROOM = 8192


def artifact_metadata(meta):
    """SquadOps's free-form metadata, or nothing when it is absent or not an object."""
    value = meta.get("metadata")
    return value if isinstance(value, dict) else {}


def evidence_key(meta):
    """An artifact's type; for the generic `document` type, also the SquadOps task that produced it.
    A failed emission (SquadOps banks those with emission_status "failed") is never evidence."""
    if artifact_metadata(meta).get("emission_status") == "failed":
        return None
    kind = meta.get("artifact_type")
    if kind == "document":
        return "document:" + str(artifact_metadata(meta).get("producing_task_type"))
    return kind


LOG_FULL_RECENT = 4
LOG_REASON_CHARS = 200


def bounded_log(log, gate):
    """The control log, complete but bounded. Every entry stays, so every entry ID stays citable. The
    gate's own cycle and the latest few entries are kept whole; older entries keep their identity,
    time, operation and states, with the reason cut to an excerpt. On 2026-11-01 the full log (25
    entries, 23 KB, every earlier ruling's notes repeated) pushed the third gate's request past the
    single-call limit and parked campaign 4."""
    cycle = (gate or {}).get("cycle")
    entries = [e for e in log if isinstance(e, dict)]
    recent = {id(e) for e in entries[-LOG_FULL_RECENT:]}

    def whole(entry):
        return id(entry) in recent or (cycle and cycle in canonical(entry))
    out = []
    for entry in entries:
        if whole(entry):
            out.append(entry)
            continue
        reason = str(entry.get("reason") or "")
        # Who acted and how stay (small); only the reason is cut, and bulky bindings dropped.
        out.append({**{k: entry.get(k) for k in ("entry_id", "committed_at", "operation", "prior_state", "next_state",
                                                   "outcome", "actor", "actor_role", "target", "refusal")},
                    "reason": reason if len(reason) <= LOG_REASON_CHARS else reason[:LOG_REASON_CHARS - 3] + "...",
                    "abridged": True})
    return out


def bounded_ledger(ledger, gate):
    """The proposal ledger, every row kept. The gate's own cycle stays whole (its unruled row is the
    binding the ruling needs); earlier rows keep their binding, decision and outcome, with the
    ruling's reason cut to an excerpt. Each earlier ruling repeated its full notes, about 1.5 KB per
    increment."""
    cycle = (gate or {}).get("cycle")
    out = []
    for row in ledger:
        ruling = row.get("ruling") if isinstance(row, dict) else None
        if not isinstance(ruling, dict) or row.get("cycle_id") == cycle:
            out.append(row)
            continue
        reason = str(ruling.get("reason") or "")
        out.append({**row, "ruling": {**{k: ruling.get(k) for k in ("decision", "actor_role", "at")},
                                      "reason": reason if len(reason) <= LOG_REASON_CHARS
                                      else reason[:LOG_REASON_CHARS - 3] + "...", "abridged": True}})
    return out


def squadops_away(error):
    """SquadOps couldn't be reached, or said that it wasn't ready, as while it or its sign-in server
    restarts. Nothing was learned about the campaign, so a read is asked again and holds nothing up.
    Any other answer it gives, a 500 too, is one for the owner. A write is never sent again for this."""
    return (isinstance(error, http.client.HTTPException) or isinstance(error, Refused)
            and re.search(r"SquadOps(?:'s sign-in server)? (?:response )?unreadable|\(HTTP 50[234]\)", str(error)) is not None)


# How long one step of a campaign may go on failing because SquadOps is away. A restart takes a minute
# or two. SquadOps's own bound on a ruling only writes a row in its log and holds nothing, so without
# this a route that never answers would keep the campaign at its gate, unseen, until its cutoff.
AWAY_S = 600
AWAY_HOLD = "SquadOps hasn't answered one of the crew's reads for ten minutes"


CLOSING_GRACE_S = 1800
# A guard against a mistyped approval, not the spending boundary: that is each provider console's hard
# limit. Raised from the first pilots' $10 / 20 calls on 2026-10-30.
MAX_ALLOWANCE_MICROUSD = 25000000


def in_closing_grace(control):
    """A campaign its cutoff stopped, inside the closing analysis's grace."""
    return bool(control) and control["state"] == "expired" and control["reason"] == "deadline reached"


# How long a pause Mother made herself is hers to lift: as long as one review call may take. The broker
# refuses her resume from that moment, whether or not a timer has looked.
OWN_PAUSE_S = 900
OWN_PAUSE_LEFT = "Mother paused it and did not resume it within fifteen minutes"
# Where the reviews run, advance() sets the campaign aside at its first look at or after that bound,
# and the owner reads its reason. The watcher waits this much longer, so that the owner isn't called a
# moment before the reason is there. If the timer behind advance() is down, it calls at the end of it.
OWN_PAUSE_SLACK_S = 120


def made_by_mother(broker, row):
    """Whether a request of Mother's own made this row of the control log: the row carries the
    request's ID, and SquadOps's answer to it, which the broker keeps in the receipt, names this very
    row. A request whose answer was lost has none, and a pause the reviews made themselves
    (``auto-``) is not hers."""
    key = row.get("idempotency_key")
    if not isinstance(key, str) or key.startswith("auto-"):
        return False
    receipt = broker.store.db.execute("SELECT caller,result FROM receipts WHERE id=?", (key,)).fetchone()
    if not receipt or receipt["caller"] != "mother":
        return False
    try:
        answered = json.loads(receipt["result"])["entry"]["entry_id"]
    except (TypeError, ValueError, KeyError):
        return False
    return isinstance(answered, str) and answered == row.get("entry_id")


def mothers_pause(broker, log):
    """When Mother's own pause began, if it alone holds the campaign; otherwise None.

    Read as SquadOps reads it, from the row that moved the campaign into ``paused``, and it is hers
    when her own ``pause`` request made that row. These stay the owner's to lift:
    - the owner's pause, a limit's, a pause the reviews made, and one whose answer was lost;
    - a pause of a campaign that had escalated, which was waiting for the owner already;
    - a pause that anyone else made on top of hers. SquadOps records that one from ``paused`` to
      ``paused`` and would still take Mother's resume (measured on 2026-12-24), so the broker reads
      every pause since hers began.
    """
    applied = [e for e in log if isinstance(e, dict) and e.get("outcome") == "applied"]
    began = next((n for n in reversed(range(len(applied))) if applied[n].get("next_state") == "paused"
                  and applied[n].get("prior_state") != "paused"), None)
    if began is None or applied[began].get("prior_state") == "escalated":
        return None
    pauses = [applied[began]] + [e for e in applied[began + 1:] if e.get("operation") == "pause"]
    if not all(made_by_mother(broker, e) for e in pauses):
        return None
    try:
        return timestamp(applied[began].get("committed_at"))
    except Refused:
        return None


def own_pause(broker, cid, log, slack=0):
    """Whether Mother's own pause holds a paused campaign and is still hers to lift: inside its
    bound, and with the reviews, where they run, neither set aside nor stopped. The watcher asks with
    a slack where the reviews run, and calls the owner when this stops holding. Her resume has none."""
    since = mothers_pause(broker, log)
    control = broker.store.db.execute("SELECT state FROM automation WHERE campaign=?", (cid,)).fetchone()
    return (since is not None and (control is None or control[0] == "active")
            and time.time() - since < OWN_PAUSE_S + (slack if control else 0))


# claim_job()'s answer for a job that waits for Mother's own pause to end.
WAITS = object()


# The park reason a decision card answers; only this hold is lifted by the owner's approve.
CARD_HOLD = "Ripley needs your decision; answer her decision card in this thread"
# Holds that get no card: SquadOps' own pause or escalation (the owner's defaults keep cards to the
# crew's holds), and Ripley's escalation, which makes its own card first.
OWN_HOLDS = {"runtime requires an owner decision", CARD_HOLD}


class Automation:
    def __init__(self, broker, now=None):
        self.b, self.db = broker, broker.store.db
        self.now = time.time() if now is None else now

    def spec(self, cid):
        item = self.b.store.campaign(cid)
        approved, _ = self.b.store.definition(item["definition"])
        return approved["definition"].get("crew", {}).get("automation")

    def budget(self, name):
        row = self.db.execute("SELECT body FROM review_budgets WHERE name=?", (identifier(name),)).fetchone()
        if not row:
            raise Refused("review budget is not owner-approved")
        return json.loads(row[0])

    def validate_allowance(self, args):
        """An allowance's own bounds, as approve-budget and the draft step both apply them."""
        exact(args, {"name", "cap_microusd", "max_dispatches", "expires_at"})
        identifier(args["name"])
        if type(args["cap_microusd"]) is not int or not 0 < args["cap_microusd"] <= MAX_ALLOWANCE_MICROUSD:
            raise Refused("a review allowance must be at most twenty-five dollars")
        if type(args["max_dispatches"]) is not int or not 1 <= args["max_dispatches"] <= 60:
            raise Refused("a review allowance needs at most sixty calls")
        if not self.now < timestamp(args["expires_at"]):
            raise Refused("review allowance must expire in the future")

    def validate_spec(self, spec, crew, budget=None):
        """budget: a proposed allowance not yet approved (the draft step); otherwise the stored one."""
        exact(spec, {"budget", "not_after"})
        budget = budget if budget is not None else self.budget(spec["budget"])
        if not self.now < timestamp(spec["not_after"]) <= timestamp(budget["expires_at"]):
            raise Refused("automation needs a future cutoff within the approved budget")
        if type(crew.get("paid_dispatches")) is not int or not 1 <= crew["paid_dispatches"] <= budget["max_dispatches"]:
            raise Refused("automation needs an explicit bounded paid dispatch count")
        if crew.get("require_dallas", True) is not True:
            raise Refused("automated judgments require independent Dallas review")
        if not self.b.policy.get("automation_enabled"):
            raise Refused("bounded review workers are not installed")

    def status(self, cid):
        self.b.store.campaign(cid)
        row = self.db.execute("SELECT * FROM automation WHERE campaign=?", (cid,)).fetchone()
        jobs = [dict(j) for j in self.db.execute(
            "SELECT id,role,kind,state,reserved,claimed,usage,failure_diagnostic FROM review_jobs WHERE campaign=? ORDER BY rowid", (cid,))]
        for job in jobs:
            recovery = self.db.execute("SELECT state,failure,event_id FROM review_recoveries WHERE job=?", (job["id"],)).fetchone()
            job["recovery"] = dict(recovery) if recovery else None
        for job in jobs:
            if job["failure_diagnostic"]:
                job["failure_diagnostic"] = json.loads(job["failure_diagnostic"])
        spec = self.spec(cid)
        total = self.spent(spec["budget"])[0] if spec else 0
        return {"control": dict(row) if row else None, "jobs": jobs,
                "reserved_microusd": sum(j["reserved"] for j in jobs), "shared_budget_reserved_microusd": total,
                "accounting": "Conservative retained reservations, not a provider bill. Ambiguous calls are never refunded or retried."}

    def spent(self, budget):
        total, count = 0, 0
        for j in self.db.execute("SELECT campaign,reserved FROM review_jobs WHERE reserved>0"):
            if self.spec(j["campaign"])["budget"] == budget:
                total += j["reserved"]
                count += 1
        return total, count

    def arm(self, cid):
        spec = self.spec(cid)
        if spec:
            crew = self.b.store.definition(self.b.store.campaign(cid)["definition"])[0]["definition"]["crew"]
            self.validate_spec(spec, crew)
            Share(self.db, self.now).admits(crew["paid_dispatches"])
            policy = self.b.store.definition(self.b.store.campaign(cid)["definition"])[0]["definition"]["policy"]
            deadline = min(self.now + policy["max_elapsed_s"], timestamp(spec["not_after"]))
            self.db.execute("INSERT OR IGNORE INTO automation VALUES(?,?,?,NULL)", (cid, deadline, "active"))
            self.b.store.save()

    def park(self, cid, reason):
        control = self.db.execute("SELECT state FROM automation WHERE campaign=?", (cid,)).fetchone()
        if control and control["state"] in {"expired", "closed"}:
            # A campaign its cutoff (or the owner) stopped is never "paused for you": a failed
            # closing analysis only marks its job (review of #50).
            self.db.execute("UPDATE review_jobs SET state='cancelled' WHERE campaign=? AND state='queued'", (cid,))
            self.b.store.save()
            return {"state": control["state"]}
        self.db.execute("UPDATE automation SET state='parked',reason=? WHERE campaign=?", (reason, cid))
        self.db.execute("UPDATE review_jobs SET state='cancelled' WHERE campaign=? AND state='queued'", (cid,))
        self.b.store.save()
        result = self.stop(cid, "pause", reason)
        if reason not in OWN_HOLDS:
            # A crew hold at an open gate is the owner's decision: give them a card to answer.
            try:
                from .decision_cards import DecisionCards
                DecisionCards(self.b, now=self.now).for_hold(cid, reason)
            except Exception as error:
                # The hold stands and the watcher still tells the owner; say why there's no card.
                print(f"campaign automation: no decision card for {cid}: {type(error).__name__}", file=sys.stderr)
        return result

    def stop(self, cid, command, reason):
        # The stable receipt survives restarts and lost responses. Never invent a new write ID.
        # One stable receipt per stop and park episode. An owner's answer to a decision card resumes
        # the runtime, so each card applied starts a new episode; otherwise every later park would
        # find the old receipt and send no pause (review of decision cards, 2026-11-01).
        episode = self.db.execute("SELECT count(*) FROM decision_cards WHERE campaign=? AND state IN ('approved','failed')",
                                  (cid,)).fetchone()[0]
        rid = "auto-" + digest({"campaign": cid, "command": command, **({"episode": episode} if episode else {})})[:32]
        old = self.db.execute("SELECT state,result FROM receipts WHERE id=?", (rid,)).fetchone()
        if old and old["state"] == "pending":
            log = self.b.read("log", {"campaign": cid})
            applied = next((r for r in log if r.get("idempotency_key") == rid and r.get("outcome") == "applied"), None)
            if applied:
                if command == "abort":
                    # The abort row commits before the route cancels active cycles. A lost
                    # response after that row is NOT proof of cancellation. Replay only this
                    # already-applied abort's exact idempotency key to finish cancellation.
                    progress = Evidence(self.b).handle("progress", {"campaign": cid})
                    terminal = {"completed", "failed", "cancelled"}
                    if any(c.get("status") not in terminal for c in progress["cycles"]):
                        result = self.b.api("control", "POST", f"/api/v1/campaigns/{cid}/abort", {
                            "reason": "Bounded campaign automation deadline reached", "idempotency_key": rid})
                        self.db.execute("UPDATE receipts SET state='done',result=? WHERE id=?", (canonical(result), rid))
                        self.b.store.save()
                        return result
                self.db.execute("UPDATE receipts SET state='done',result=? WHERE id=?", (canonical(applied), rid))
                self.b.store.save()
                return applied
            raise Refused("automatic stop outcome unresolved; owner inspection required")
        current = self.b.read("status", {"campaign": cid})
        if current["state"] == "completed" or command == "pause" and current["state"] in {"paused", "escalated", "launch_blocked"}:
            return {"state": current["state"]}
        # A deadline stop is authorized in every nonterminal state. Do not bind it to a
        # transient state snapshot that can change between this read and the write.
        reason = "Bounded campaign automation " + ("deadline reached" if command == "abort" else "requires owner inspection")
        args = {"campaign": cid, "reason": reason}
        fingerprint = digest({"caller": "mother", "command": command, "args": args})
        if old:
            return json.loads(old["result"])
        self.db.execute("INSERT INTO receipts VALUES(?,?,?,?,?,?)", (rid, "mother", fingerprint, "pending", None, self.now))
        self.b.store.save()
        result = self.b.api("control", "POST", f"/api/v1/campaigns/{cid}/{command}", {"reason": reason, "idempotency_key": rid})
        self.db.execute("UPDATE receipts SET state='done',result=? WHERE id=?", (canonical(result), rid))
        self.b.store.save()
        return result

    def waits(self, cid, step, error):
        """Whether a step that failed is simply tried again: SquadOps was away, and not for too long."""
        return squadops_away(error) and self.not_for_long(cid, step)

    def not_for_long(self, cid, step):
        """Whether the step has been waiting for less than AWAY_S. Its first time starts the clock."""
        self.db.execute("INSERT OR IGNORE INTO away VALUES(?,?,?)", (cid, step, self.now))
        self.b.store.save()
        since = self.db.execute("SELECT since FROM away WHERE campaign=? AND step=?", (cid, step)).fetchone()[0]
        if self.now - since < AWAY_S:
            return True
        self.answered(cid, step)  # The owner is told now. After their answer the time starts anew.
        return False

    def answered(self, cid, step="%"):
        """The step got its answers (or every step did), so the next time that SquadOps is away is a new one."""
        if self.db.execute("DELETE FROM away WHERE campaign=? AND step LIKE ?", (cid, step)).rowcount:
            self.b.store.save()

    def job_id(self, cid, kind, gate=None, parent=None):
        return "job_" + digest({"campaign": cid, "kind": kind, "gate": gate, "parent": parent})[:32]

    def asked(self, jid):
        return self.db.execute("SELECT 1 FROM review_jobs WHERE id=?", (jid,)).fetchone() is not None

    def queue(self, cid, role, kind, packet, gate=None, parent=None):
        jid = self.job_id(cid, kind, gate, parent)
        if self.asked(jid):
            return jid
        payload = {"packet": packet, "gate": gate, "parent": parent, "body": self.request(role, kind, packet)}
        item = self.b.store.campaign(cid)
        payload["destination"] = {"channel": item["channel"], "thread": item["thread"]}
        self.db.execute("INSERT INTO review_jobs(id,campaign,role,kind,state,payload) VALUES(?,?,?,?,?,?)",
                        (jid, cid, role, kind, "queued", canonical(payload)))
        self.b.store.save()
        return jid

    def packet(self, cid, gate=None):
        p = self.b.read("packet", {"campaign": cid})
        # The control log and ledger are authoritative. Artifact excerpts are never passed
        # off as full records: selected authoritative documents are included in full.
        packet = {k: p[k] for k in ("campaign", "escalations")}
        approved, _ = self.b.store.definition(self.b.store.campaign(cid)["definition"])
        packet["approved_policy"] = approved["definition"]["policy"]
        packet["budget"] = reviews(self.status(cid))
        evidence = Evidence(self.b)
        progress = evidence.handle("progress", {"campaign": cid})
        packet["artifacts"] = []
        if gate is None:
            selected = CLOSING_EVIDENCE_TYPES
            required = set()
        else:
            contract = GATE_EVIDENCE.get(gate.get("gate"))
            if contract is None:
                raise Refused("uncommissioned gate; no evidence contract")
            selected = contract["included"]
            required = contract["required"]
        present = set()
        # A gate's evidence is its own run's; listing other cycles only adds reads that can fail.
        cycles = [c for c in progress["cycles"] if c["cycle_id"] == gate["cycle"]] if gate else in_order(progress["cycles"], p["log"])[::-1]
        room, left_out = CLOSING_EVIDENCE_BYTES, 0
        for cycle in cycles:
            for meta in evidence.listing(f"/api/v1/projects/{identifier(p['campaign']['project_id'])}/cycles/{cycle['cycle_id']}/artifacts"):
                if gate and meta.get("run_id") != gate["run"]:
                    continue
                key = evidence_key(meta)
                if key in selected:
                    if gate is None:
                        # A size that isn't a number is content()'s to refuse.
                        needs = meta["size_bytes"] if type(meta.get("size_bytes")) is int else 0
                        if needs > room:
                            left_out += 1
                            continue
                        room -= needs
                    try:
                        full = evidence.content(p["campaign"], meta["artifact_id"])
                    except Refused as error:
                        raise Refused(f"evidence hold: {error}") from None
                    packet["artifacts"].append({"artifact_id": meta["artifact_id"], "filename": meta["filename"],
                                                 "sha256": full["sha256"], "content": full["content"], "complete": True})
                    present.add(key)
        missing = required - present
        if missing:
            raise Refused(f"required evidence missing for {gate['gate']}: {', '.join(sorted(missing))}")
        packet["evidence_selection"] = {"included_types": sorted(selected), "required_types": sorted(required),
            "source_files_included": False, "note": "A proposal ruling authorizes work, not acceptance of implemented code. Full source is available through campaignctl artifact. Hold if needed evidence is absent."}
        if left_out:
            packet["evidence_selection"]["files_left_out"] = left_out
        if gate:
            packet["gate"] = gate
            if gate["gate"] == "progress_increment_ruling":
                rows = [r for r in p["ledger"] if r.get("cycle_id") == gate["cycle"]
                        and r.get("run_id") == gate["run"] and not r.get("ruling")]
                gaps = len(rows) == 1 and declared_gaps(p["campaign"], gate["cycle"], gate["run"],
                                                        {k: rows[0].get(k) for k in BINDING})
                if gaps:
                    # Named only when there are any, so every other packet stays as it was.
                    packet["coverage_gaps"] = gaps
        # As much of the earlier cycles as fits, told in full: the last two, the last, or none.
        for near in NEAR:
            told = {**packet, **split(progress["cycles"], p["ledger"], p["log"], gate, near)}
            told["references"] += [a["artifact_id"] for a in packet["artifacts"]]
            told["ledger"], told["log"] = bounded_ledger(told["ledger"], gate), bounded_log(told["log"], gate)
            if "older_cycles" in told:
                told["evidence_selection"] = {**packet["evidence_selection"], "older_cycles": "One entry for each cycle before "
                                              "those in cycles. Their full records are in SquadOps, and not in this packet."}
            if gate:
                told["decision_contract"] = decision_contract(told)
            if near == NEAR[-1] or self.fits("decision" if gate else "analysis", told):
                return told

    def request(self, role, kind, packet):
        persona = Path(self.b.policy["review_personas"][role]).read_text()
        return body(role, kind, packet, persona, spare=DALLAS_ROOM if kind == "decision" else 0)

    def fits(self, kind, packet):
        try:
            return bool(self.request("ripley", kind, packet))
        except Refused:
            return False

    def analysis(self, cid, log):
        """Ask Ripley for the closing analysis, once, when the records have settled after an abort."""
        if self.db.execute("SELECT 1 FROM review_jobs WHERE campaign=? AND kind='analysis'", (cid,)).fetchone():
            return
        since = aborted(log)
        if since is None or self.now - since >= UNSETTLED_S or not settling(
                log, Evidence(self.b).handle("progress", {"campaign": cid})["cycles"], self.now):
            self.queue(cid, "ripley", "analysis", self.packet(cid))

    def current_decision_packet(self, cid, gate):
        campaign = self.b.read("status", {"campaign": cid})
        cycle, _ = Evidence(self.b).cycle(campaign, gate["cycle"])
        approved, _ = self.b.store.definition(self.b.store.campaign(cid)["definition"])
        return {"campaign": campaign, "approved_policy": approved["definition"]["policy"],
                "gate": gate, "cycles": [cycle]}

    def policy_hold(self, cid, jid, reason):
        diagnostic = {"stage": "result_validation", "error": "Refused", "reason_code": "decision_policy_forbidden"}
        self.db.execute("UPDATE review_jobs SET failure_diagnostic=? WHERE id=?", (canonical(diagnostic), jid))
        self.b.store.save()
        self.park(cid, reason)

    def advance(self, cid):
        spec = self.spec(cid)
        if not spec:
            return {"automatic_reviews": "disabled"}
        control = self.db.execute("SELECT * FROM automation WHERE campaign=?", (cid,)).fetchone()
        if not control:
            return {"automatic_reviews": "not started"}
        if control["state"] == "closed":
            return self.status(cid)
        if self.now >= control["deadline"]:
            self.db.execute("UPDATE review_jobs SET state='cancelled' WHERE campaign=? AND state='queued' AND kind!='analysis'",
                            (cid,))
            self.db.execute("UPDATE automation SET state='expired',reason='deadline reached' WHERE campaign=?", (cid,))
            self.b.store.save()
            self.stop(cid, "abort", "deadline reached")
            # A review that never came back is over here too, as in an active campaign below.
            self.db.execute("UPDATE review_jobs SET state='uncertain' WHERE campaign=? AND state='claimed' AND claimed<?",
                            (cid, self.now - 900))
            self.b.store.save()
            # A campaign stopped by its cutoff still gets Ripley's closing analysis: one call, within
            # the closing grace, inside the approved allowance (which runs an hour past the cutoff).
            # Owner's call by delegation, 2026-11-02 (#40); campaign 4 closed with none.
            if self.now + 900 <= control["deadline"] + CLOSING_GRACE_S:
                try:
                    p = self.b.read("packet", {"campaign": cid})
                    if p["campaign"]["state"] == "completed" and not p.get("analysis"):
                        self.analysis(cid, p["log"])
                except Exception as error:
                    print(f"campaign automation: no closing analysis for {cid}: {type(error).__name__}", file=sys.stderr)
            return self.status(cid)
        if control["state"] == "parked":
            self.stop(cid, "pause", control["reason"])
            return self.status(cid)
        if control["state"] != "active":
            return self.status(cid)
        stale = self.db.execute("SELECT id FROM review_jobs WHERE campaign=? AND state='claimed' AND claimed<?",
                                (cid, self.now - 900)).fetchone()
        if stale:
            self.db.execute("UPDATE review_jobs SET state='uncertain' WHERE id=?", (stale[0],))
            self.park(cid, "review worker timed out; reservation retained")
            return self.status(cid)
        try:
            p = self.b.read("packet", {"campaign": cid})
        except Exception:
            # All of SquadOps is away. The watcher tells the owner of that, and no single step counts it.
            self.answered(cid)
            raise
        state = p["campaign"]["state"]
        try:
            if state == "completed":
                # One closing interpretation per campaign. No model retry on failure.
                if p.get("analysis"):
                    self.db.execute("UPDATE automation SET state='closed' WHERE campaign=?", (cid,))
                    self.b.store.save()
                else:
                    self.analysis(cid, p["log"])
            elif state == "launch_blocked":
                # Transient: SquadOps retries a refused launch on its own (launch_blocked_interval_s,
                # up to launch_blocked_attempts) and escalates if it never launches. Wait; on
                # 2026-11-01 parking here paused a campaign that had already unblocked.
                pass
            elif state in {"paused", "escalated"}:
                since = mothers_pause(self.b, p["log"]) if state == "paused" else None
                if since is None:
                    self.park(cid, "runtime requires an owner decision")
                elif self.now - since >= OWN_PAUSE_S:
                    self.park(cid, OWN_PAUSE_LEFT)
                # Otherwise Mother's own pause holds it, and the reviews wait for her resume.
            else:
                gates = Evidence(self.b).handle("progress", {"campaign": cid})["gates"]
                if len(gates) > 1:
                    raise Refused("more than one waiting gate; owner inspection required")
                for gate in gates:
                    if gate["gate"] not in {"progress_plan_review", "progress_increment_ruling"}:
                        raise Refused("uncommissioned gate")
                    # Give SquadOps its no-open-questions automatic approval interval first.
                    if self.now - timestamp(gate["opened_at"]) < 30:
                        continue
                    # Its records are read once. Read again while a paid review is out, one that
                    # couldn't be read would hold the campaign and waste the call (#16).
                    if not self.asked(self.job_id(cid, "decision", gate)):
                        self.queue(cid, "ripley", "decision", self.packet(cid, gate), gate)
            self.answered(cid, "look")
        except (Refused, http.client.HTTPException) as e:
            if self.waits(cid, "look", e):
                raise  # As when the first read above fails: the next poll reads it all again.
            self.park(cid, AWAY_HOLD if squadops_away(e) else str(e))
        return self.status(cid)

    def claim(self, role):
        if role not in {"ripley", "dallas"}:
            raise Refused("only a review role can claim its jobs")
        # The role's queued jobs in order. One that waits for Mother's own pause to end is passed
        # over, so that her pause of one campaign doesn't hold up another's reviews.
        for row in self.db.execute("SELECT * FROM review_jobs WHERE role=? AND state='queued' ORDER BY rowid", (role,)).fetchall():
            job = self.claim_job(role, row)
            if job is not WAITS:
                return job
        return None

    def claim_job(self, role, row):
        cid, spec = row["campaign"], self.spec(row["campaign"])
        control = self.db.execute("SELECT * FROM automation WHERE campaign=?", (cid,)).fetchone()
        if row["kind"] == "analysis" and in_closing_grace(control):
            if self.now + 900 > control["deadline"] + CLOSING_GRACE_S:
                self.db.execute("UPDATE review_jobs SET state='cancelled' WHERE id=?", (row["id"],))
                self.b.store.save()
                return None
        elif row["kind"] == "analysis" and control and control["state"] == "active" and self.now + 900 > control["deadline"]:
            return WAITS  # Too close to the cutoff for a whole review. She is asked after it, in the closing grace.
        elif not control or control["state"] != "active" or self.now + 900 > control["deadline"]:
            self.park(cid, "insufficient time for a bounded review")
            return None
        current = self.b.read("status", {"campaign": cid})
        if current["state"] == "launch_blocked":
            return None  # transient; the job waits for the launch
        if current["state"] == "paused" and mothers_pause(self.b, self.b.read("log", {"campaign": cid})) is not None:
            return WAITS  # Mother's own pause; the job waits for her resume
        if current["state"] in {"paused", "escalated", "draft"}:
            self.park(cid, "runtime is held; no new review authorized")
            return None
        if (row["kind"] == "analysis") != (current["state"] == "completed"):
            self.db.execute("UPDATE review_jobs SET state='cancelled' WHERE id=?", (row["id"],))
            self.b.store.save()
            return None
        budget = self.budget(spec["budget"])
        total, count = self.spent(spec["budget"])
        crew = self.b.store.definition(self.b.store.campaign(cid)["definition"])[0]["definition"]["crew"]
        campaign_count = self.db.execute("SELECT count(*) FROM review_jobs WHERE campaign=? AND reserved>0", (cid,)).fetchone()[0]
        # Preserve one complete call for closing analysis until it is claimed.
        # This call reserves for its own request; the closing call kept in hand is not built yet.
        reserve = reservation_microusd(self.now, len(canonical(json.loads(row["payload"])["body"]).encode()))
        closing = 0 if row["kind"] == "analysis" else reservation_microusd(self.now)
        if (self.now >= timestamp(budget["expires_at"])
                or total + reserve + closing > budget["cap_microusd"]
                or count + 1 + bool(closing) > budget["max_dispatches"]
                or campaign_count + 1 + bool(closing) > crew["paid_dispatches"]):
            self.park(cid, "review allowance exhausted; no provider call made")
            return None
        try:
            short = Share(self.db, self.now).short(row["kind"], reserve, closing)
            self.answered(cid, "spend")
        except Unknown as error:
            if self.not_for_long(cid, "spend"):
                return WAITS  # The record is read every five minutes, so one bad reading holds nobody up for long.
            short = f"{error}, so no review was made. `crewctl spend` says why"
        if short:
            self.park(cid, short)
            return None
        payload = json.loads(row["payload"])
        gate = payload["gate"]
        if gate:
            live = Evidence(self.b).handle("progress", {"campaign": cid})["gates"]
            if gate not in live:
                self.db.execute("UPDATE review_jobs SET state='cancelled' WHERE id=?", (row["id"],))
                self.b.store.save()
                return None
            if row["kind"] == "review" and payload["packet"]["proposed_decision"]["decision"] == "returned_for_revision":
                try:
                    validate_decision(self.current_decision_packet(cid, gate), payload["packet"]["proposed_decision"])
                    self.answered(cid, "claim")
                except Exception as error:
                    if self.waits(cid, "claim", error):
                        raise  # The job stays queued, unpaid.
                    self.db.execute("UPDATE review_jobs SET state='cancelled' WHERE id=?", (row["id"],))
                    self.b.store.save()
                    self.policy_hold(cid, row["id"], "proposed revision authority could not be verified; no Dallas call made")
                    return None
        self.db.execute("UPDATE review_jobs SET state='claimed',claimed=?,reserved=? WHERE id=?",
                        (self.now, reserve, row["id"]))
        self.b.store.save()  # Reservation is durable BEFORE any provider access.
        # In the closing grace the cutoff has passed: the job's own window is the grace's end
        # (review of #50: the worker refused a deadline already in the past).
        until = control["deadline"] + CLOSING_GRACE_S if row["kind"] == "analysis" and in_closing_grace(control) \
            else control["deadline"]
        return {"id": row["id"], "campaign": cid, "role": role, "kind": row["kind"],
                "payload": payload, "deadline": min(until, self.now + 840)}

    def result(self, role, args, event):
        exact(args, {"job", "result", "usage"})
        job = self.db.execute("SELECT * FROM review_jobs WHERE id=?", (identifier(args["job"]),)).fetchone()
        if not job or job["role"] != role or job["state"] != "claimed":
            raise Refused("review job is not claimed by this role")
        cid = job["campaign"]
        control = self.db.execute("SELECT * FROM automation WHERE campaign=?", (cid,)).fetchone()
        in_window = (control["state"] == "active" and self.now < control["deadline"]
                     or job["kind"] == "analysis" and in_closing_grace(control)
                     and self.now < control["deadline"] + CLOSING_GRACE_S)
        if not in_window or self.now - job["claimed"] >= 900:
            raise Refused("review arrived after its active authorization window")
        payload = json.loads(job["payload"])
        result = validate(job["kind"], args["result"], payload["packet"]["references"], payload["packet"])
        self.accept_proof(job, payload, result, event)
        self.db.execute("UPDATE review_jobs SET state='done',result=?,usage=? WHERE id=?",
                        (canonical(result), canonical(args["usage"]), job["id"]))
        self.b.store.save()
        if job["kind"] == "analysis":
            # A signed result is the analysis record; the watcher publishes it in Buzz.
            analysis = {"campaign": cid, "analysis": result["notes"], "evidence": result["evidence"], "decision_event": event["id"],
                        **{part: result[part] for part in ("went_wrong", "not_shown") if part in result}}
            self.db.execute("INSERT OR REPLACE INTO analyses VALUES(?,?)", (cid, canonical(analysis)))
            self.db.execute("UPDATE automation SET state='closed' WHERE campaign=?", (cid,))
            self.b.store.save()
        elif job["kind"] == "decision":
            if result["decision"] == "needs_owner":
                from .decision_cards import DecisionCards
                DecisionCards(self.b, now=self.now).create(cid, payload, result)
                self.park(cid, CARD_HOLD)
            else:
                if result["decision"] == "returned_for_revision":
                    try:
                        validate_decision(self.current_decision_packet(cid, payload["gate"]), result)
                    except Exception as error:
                        # With SquadOps away the ruling goes on: the same check stands before
                        # Dallas's call (claim) and before the ruling is sent (gate).
                        if not squadops_away(error):
                            self.policy_hold(cid, job["id"], "proposal revision authority could not be verified; owner inspection required")
                            return {"stored": True, "parked": True}
                packet = {**payload["packet"], "proposed_decision": result,
                          "decision_job": job["id"], "decision_sha256": digest(result),
                          "decision_request": decision_request(cid, payload, result)}
                try:
                    self.queue(cid, "dallas", "review", packet, payload["gate"], job["id"])
                except Refused as e:
                    self.park(cid, str(e))
        elif result["blocking"]:
            self.park(cid, "Dallas has blocking findings; owner inspection required")
        # Successful Dallas review is exposed to Ripley's deterministic submission worker.
        return {"stored": True}

    def accept_proof(self, job, payload, result, event):
        """Render and verify. The signed message must say exactly what this job and result render to,
        be the job role's, sit in the campaign's thread, and be created after the job was claimed. It
        becomes this job's proof and can never prove another: the unique index refuses a reuse."""
        rendered = render({"id": job["id"], "role": job["role"], "kind": job["kind"], "campaign": job["campaign"],
                           "payload": payload}, result)
        destination = payload["destination"]
        eid = self.b.verify_event.rendered(event, job["role"], rendered, destination["channel"],
                                           destination["thread"], job["claimed"])
        try:
            self.db.execute("UPDATE review_jobs SET proof=?,proof_event=? WHERE id=?", (canonical(event), eid, job["id"]))
        except sqlite3.IntegrityError:
            raise Refused("this signed message already proves another review") from None
        return eid

    def authorize_recovery(self, caller, args):
        if caller != "owner":
            raise Refused("only the owner can authorize publication recovery")
        exact(args, {"job"}, {"no_matching_event_verified", "existing_event_id"})
        if set(args) == {"job", "no_matching_event_verified"}:
            if args["no_matching_event_verified"] is not True:
                raise Refused("owner must verify that no matching signed Buzz result is already published")
            event_id = None
        elif set(args) == {"job", "existing_event_id"}:
            event_id = args["existing_event_id"]
            if not isinstance(event_id, str) or not re.fullmatch(r"[0-9a-f]{64}", event_id):
                raise Refused("existing signed result needs its Buzz event ID")
        else:
            raise Refused("choose exactly one recovery mode: verified absence or an existing event ID")
        jid = identifier(args["job"])
        job = self.db.execute("SELECT * FROM review_jobs WHERE id=?", (jid,)).fetchone()
        if not job or job["state"] != "uncertain" or job["reserved"] <= 0 or job["role"] not in {"ripley", "dallas"}:
            raise Refused("job is not an eligible reserved review")
        diagnostic = json.loads(job["failure_diagnostic"] or "{}")
        if diagnostic.get("stage") != "buzz_publication":
            raise Refused("recovery is limited to a failed Buzz publication")
        control = self.db.execute("SELECT * FROM automation WHERE campaign=?", (job["campaign"],)).fetchone()
        recoverable_control = (control and (control["state"] == "parked" and self.now + 180 < control["deadline"]
                               or control["state"] == "expired" and control["reason"] == "deadline reached"))
        if not recoverable_control:
            raise Refused("campaign is not in a recoverable parked window")
        old = self.db.execute("SELECT state,claimed FROM review_recoveries WHERE job=?", (jid,)).fetchone()
        old_event = self.db.execute("SELECT event_id FROM review_recoveries WHERE job=?", (jid,)).fetchone()
        if old_event and old_event["event_id"] and event_id != old_event["event_id"]:
            raise Refused("a Buzz event ID is already recorded; recovery must adopt it without republication")
        if old and (old["state"] in {"queued", "done"}
                    or old["state"] == "claimed" and self.now - old["claimed"] < 900):
            raise Refused("publication recovery is already authorized or completed")
        self.db.execute("INSERT INTO review_recoveries(job,state,authorized,claimed,failure,event_id) VALUES(?, 'queued', ?, NULL, NULL, ?) "
                        "ON CONFLICT(job) DO UPDATE SET state='queued',authorized=excluded.authorized,claimed=NULL,failure=NULL,event_id=excluded.event_id",
                        (jid, self.now, event_id))
        self.b.store.save()
        return {"authorized": True, "job": jid, "provider_calls": 0, "will_publish": event_id is None}

    def claim_recovery(self, role):
        if role not in {"ripley", "dallas"}:
            raise Refused("only the assigned review role can recover its publication")
        row = self.db.execute("SELECT r.job,r.event_id,j.campaign,j.role,j.kind,j.payload FROM review_recoveries r "
                              "JOIN review_jobs j ON j.id=r.job WHERE r.state='queued' AND j.role=? ORDER BY r.authorized LIMIT 1",
                              (role,)).fetchone()
        if not row:
            return None
        control = self.db.execute("SELECT state,deadline,reason FROM automation WHERE campaign=?", (row["campaign"],)).fetchone()
        job_state = self.db.execute("SELECT state FROM review_jobs WHERE id=?", (row["job"],)).fetchone()
        recoverable_control = (control and (control["state"] == "parked" and self.now + 180 < control["deadline"]
                               or control["state"] == "expired" and control["reason"] == "deadline reached"))
        if not recoverable_control or job_state[0] != "uncertain":
            self.db.execute("UPDATE review_recoveries SET state='failed',failure='AuthorizationExpired' WHERE job=?",
                            (row["job"],))
            self.b.store.save()
            return None
        self.db.execute("UPDATE review_recoveries SET state='claimed',claimed=? WHERE job=? AND state='queued'",
                        (self.now, row["job"]))
        self.b.store.save()
        return {"id": row["job"], "campaign": row["campaign"], "role": row["role"], "kind": row["kind"],
                "event_id": row["event_id"],
                "payload": json.loads(row["payload"])}

    def recover_result(self, role, args, event):
        exact(args, {"job", "result", "usage"})
        jid = identifier(args["job"])
        row = self.db.execute("SELECT j.*,c.state AS control_state,c.deadline,c.reason AS control_reason,r.state AS recovery_state "
                              "FROM review_jobs j JOIN automation c ON c.campaign=j.campaign "
                              "JOIN review_recoveries r ON r.job=j.id WHERE j.id=?", (jid,)).fetchone()
        recoverable_control = (row and (row["control_state"] == "parked" and self.now < row["deadline"]
                               or row["control_state"] == "expired" and row["control_reason"] == "deadline reached"))
        if (not row or row["role"] != role or row["state"] != "uncertain" or row["recovery_state"] != "claimed"
                or not recoverable_control):
            raise Refused("publication recovery is not currently authorized for this role")
        if json.loads(row["failure_diagnostic"] or "{}").get("stage") != "buzz_publication":
            raise Refused("job did not fail during Buzz publication")
        payload = json.loads(row["payload"])
        result = validate(row["kind"], args["result"], payload["packet"]["references"], payload["packet"])
        if not isinstance(args["usage"], dict) or len(canonical(args["usage"]).encode()) > 4096:
            raise Refused("saved review usage is invalid")
        self.accept_proof(row, payload, result, event)
        self.db.execute("UPDATE review_jobs SET state='done',result=?,usage=? WHERE id=?",
                        (canonical(result), canonical(args["usage"]), jid))
        self.db.execute("UPDATE review_recoveries SET state='done',failure=NULL WHERE job=?", (jid,))
        self.b.store.save()
        # Keep the campaign parked. Recovery records the saved result but never resumes work,
        # queues another paid review, or submits a SquadOps gate.
        return {"stored": True, "campaign_control_unchanged": True, "provider_calls": 0}

    def record_recovery_event(self, role, args):
        exact(args, {"job", "event_id"})
        jid = identifier(args["job"])
        if not isinstance(args["event_id"], str) or not re.fullmatch(r"[0-9a-f]{64}", args["event_id"]):
            raise Refused("recovery event ID must be hex64")
        row = self.db.execute("SELECT j.role,r.state,r.event_id FROM review_jobs j "
                              "JOIN review_recoveries r ON r.job=j.id WHERE j.id=?", (jid,)).fetchone()
        if not row or row["role"] != role or row["state"] != "claimed":
            raise Refused("recovery event does not belong to this claimed role job")
        if row["event_id"] and row["event_id"] != args["event_id"]:
            raise Refused("recovery already records a different event ID")
        self.db.execute("UPDATE review_recoveries SET event_id=? WHERE job=?", (args["event_id"], jid))
        self.b.store.save()
        return {"stored": True, "provider_calls": 0}

    def submit(self, caller):
        if caller != "ripley":
            raise Refused("gate submission belongs to Ripley")
        for review in self.db.execute("SELECT * FROM review_jobs WHERE kind='review' AND state='done' ORDER BY rowid").fetchall():
            payload = json.loads(review["payload"])
            if json.loads(review["result"])["blocking"]:
                continue
            cid, rid = review["campaign"], payload["packet"]["decision_request"]["request_id"]
            try:
                result = self.submit_one(cid, review, payload)
            except Exception as error:
                # Without a receipt nothing was sent: it failed on a read, or for want of a token. The next
                # run sends it. The other campaigns' rulings and reviews don't wait for this one's.
                if self.db.execute("SELECT 1 FROM receipts WHERE id=?", (rid,)).fetchone() or not squadops_away(error):
                    raise
                if not self.waits(cid, "submit", error):
                    self.park(cid, AWAY_HOLD)
                print(f"campaign automation: the ruling for {cid} isn't sent yet: {error}", file=sys.stderr)
                continue
            self.answered(cid, "submit")
            if result is not None:
                return result
        return None

    def submit_one(self, cid, review, payload):
        """Send one reviewed ruling to its gate. None when it isn't to be sent, now or at all."""
        decision = self.db.execute("SELECT * FROM review_jobs WHERE id=?", (payload["parent"],)).fetchone()
        control = self.db.execute("SELECT * FROM automation WHERE campaign=?", (cid,)).fetchone()
        if control["state"] != "active" or self.now >= control["deadline"]:
            return None
        current = self.b.read("status", {"campaign": cid})
        if current["state"] == "launch_blocked":
            return None  # transient; submit once the launch goes through
        if current["state"] == "paused" and mothers_pause(self.b, self.b.read("log", {"campaign": cid})) is not None:
            return None  # Mother's own pause; the ruling waits for her resume
        if current["state"] in {"paused", "escalated", "completed", "draft"}:
            self.park(cid, "runtime moved out of the gate's active authorization")
            return None
        req = payload["packet"]["decision_request"]
        old = self.db.execute("SELECT state FROM receipts WHERE id=?", (req["request_id"],)).fetchone()
        if old:
            if old[0] == "done":
                self.db.execute("UPDATE review_jobs SET state='submitted' WHERE id=?", (review["id"],))
                self.b.store.save()
                return None
            self.park(cid, "gate submission outcome unresolved; no write retry")
            return None
        if payload["gate"] not in Evidence(self.b).handle("progress", {"campaign": cid})["gates"]:
            self.db.execute("UPDATE review_jobs SET state='cancelled' WHERE id=?", (review["id"],))
            self.b.store.save()
            return None
        try:
            result = self.b.handle("ripley", {**req, "decision_event": json.loads(decision["proof"]),
                                              "review_event": json.loads(review["proof"])})
        except Exception as error:
            if isinstance(error, Refused) and str(error) == POLICY_REFUSAL:
                self.policy_hold(cid, decision["id"], "proposal revision authority changed before gate submission; owner inspection required")
            elif not squadops_away(error) or self.db.execute("SELECT 1 FROM receipts WHERE id=?", (req["request_id"],)).fetchone():
                self.park(cid, "gate submission failed; owner inspection required")
            raise
        self.db.execute("UPDATE review_jobs SET state='submitted' WHERE id=?", (review["id"],))
        self.b.store.save()
        return result

    def handle(self, caller, command, args, request):
        if command == "review-recovery-authorize":
            return self.authorize_recovery(caller, args)
        if command == "review-recovery-claim":
            exact(args, set())
            return self.claim_recovery(caller)
        if command == "review-recovery-result":
            return self.recover_result(caller, args, request.get("decision_event"))
        if command == "review-recovery-pending":
            return self.record_recovery_event(caller, args)
        if command == "review-recovery-failed":
            exact(args, {"job", "error"})
            jid = identifier(args["job"])
            if not isinstance(args["error"], str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,63}", args["error"]):
                raise Refused("recovery failure must contain only an exception class")
            row = self.db.execute("SELECT j.role,r.state FROM review_jobs j JOIN review_recoveries r ON r.job=j.id WHERE j.id=?", (jid,)).fetchone()
            if not row or row["role"] != caller or row["state"] != "claimed":
                raise Refused("recovery failure is not owned by this role")
            self.db.execute("UPDATE review_recoveries SET state='failed',failure=? WHERE job=?", (args["error"], jid))
            self.b.store.save()
            return {"failed": True, "provider_calls": 0}
        if command == "approve-budget":
            if caller != "owner":
                raise Refused("review allowances belong to the owner")
            self.validate_allowance(args)
            old = self.db.execute("SELECT body FROM review_budgets WHERE name=?", (args["name"],)).fetchone()
            if old and old[0] != canonical(args):
                raise Refused("review allowances are immutable")
            self.db.execute("INSERT OR IGNORE INTO review_budgets VALUES(?,?)", (args["name"], canonical(args)))
            self.b.store.save()
            return {"approved": True, "reservation_per_call_microusd": reservation_microusd(self.now),
                    "price_basis": price_basis(self.now) or "current"}
        if command in {"automation", "advance"}:
            exact(args, {"campaign"})
            if command == "advance" and caller != "mother":
                raise Refused("automatic routing belongs to Mother")
            return self.status(args["campaign"]) if command == "automation" else self.advance(args["campaign"])
        if command == "review-claim":
            exact(args, set())
            return self.claim(caller)
        if command == "review-submit":
            exact(args, set())
            return self.submit(caller)
        if command == "review-result":
            return self.result(caller, args, request.get("decision_event"))
        exact(args, {"job"}, {"diagnostic"})
        job = self.db.execute("SELECT * FROM review_jobs WHERE id=?", (identifier(args["job"]),)).fetchone()
        if not job or job["role"] != caller or job["state"] != "claimed":
            raise Refused("review failure is not owned by this caller")
        diagnostic = args.get("diagnostic")
        if diagnostic is not None:
            exact(diagnostic, {"stage", "error"}, {"http_status", "reason_code"})
            stages = {"preflight", "provider_setup", "provider_http", "provider_transport", "provider_response",
                      "provider_request", "result_validation", "recovery_persist", "buzz_publication",
                      "broker_result_submit"}
            if diagnostic["stage"] not in stages:
                raise Refused("review diagnostic stage is not recognized")
            if not isinstance(diagnostic["error"], str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{0,63}", diagnostic["error"]):
                raise Refused("review diagnostic error class is invalid")
            if "http_status" in diagnostic and (diagnostic["stage"] != "provider_http"
                    or type(diagnostic["http_status"]) is not int or not 100 <= diagnostic["http_status"] <= 599):
                raise Refused("review diagnostic HTTP status is invalid")
            # Every code a worker can give, so that no failure report is turned away and leaves its job claimed.
            if "reason_code" in diagnostic and diagnostic["reason_code"] not in {*REFUSAL_CODES.values(), "provider_http_error", "review_refused"}:
                raise Refused("review diagnostic reason code is invalid")
        serialized = canonical(diagnostic) if diagnostic is not None else None
        self.db.execute("UPDATE review_jobs SET state='uncertain',failure_diagnostic=? WHERE id=?",
                        (serialized, job["id"]))
        reason = ("review decision conflicts with proposal revision policy; owner inspection required"
                  if diagnostic and diagnostic.get("reason_code") == "decision_policy_forbidden" else
                  "provider or worker failure; no automatic retry; reservation retained")
        self.park(job["campaign"], reason)
        return {"parked": True}
