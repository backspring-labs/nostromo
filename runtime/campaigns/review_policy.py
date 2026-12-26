"""Decision availability from immutable approval and the current SquadOps cycle record."""
from .core import Refused

DECISIONS = ["approved", "rejected", "returned_for_revision", "needs_owner"]
POLICY_REFUSAL = "proposal revision is unavailable under the approved campaign policy"
GAPS_REFUSAL = "the proposal declares a coverage gap, and accepting one is the owner's, on a decision card"
GAPS_UNREADABLE = "SquadOps's answer doesn't say which coverage gaps the proposal at the gate declares"
MAX_GAPS = 20
BINDING = ("proposal_id", "version", "content_hash", "baseline_tree")


def declared_gaps(campaign, cycle, run, binding):
    """The coverage gaps that the proposal at an increment gate declares, by id, in its own order:
    what it says its checks can't prove. SquadOps takes an approval only with each of them accepted.

    ``campaign`` is SquadOps's answer for the campaign, whose ``proposal`` names them since its pull
    request 3805. An older SquadOps leaves the key out, and nothing is said: None. An answer for any
    other proposal than the one at the gate is refused, never read as "no gaps"."""
    if "proposal" not in campaign:
        return None
    proposal = campaign["proposal"] if isinstance(campaign["proposal"], dict) else {}
    shown = proposal.get("binding") if isinstance(proposal.get("binding"), dict) else {}
    at_gate = (proposal.get("cycle_id"), proposal.get("run_id"), {k: shown.get(k) for k in BINDING}) == (cycle, run, binding)
    gaps = proposal.get("gaps")
    readable = (isinstance(gaps, list) and len(gaps) <= MAX_GAPS
                and all(isinstance(g, str) and g.isprintable() and 0 < len(g.strip()) and len(g) <= 80 for g in gaps)
                and len(set(gaps)) == len(gaps))
    if not at_gate or not readable:
        raise Refused(GAPS_UNREADABLE)
    return gaps


def proposal_revisions(campaign, cycle, approved_policy):
    def bound(value):
        return value if type(value) is int and value >= 0 else None

    # SquadOps resolves config with a shallow merge: overrides replace defaults.
    def mapping(value):
        return value if isinstance(value, dict) else {}

    config = {**mapping(cycle.get("applied_defaults")), **mapping(cycle.get("execution_overrides"))}
    block = config.get("campaign_proposal")
    limits = {
        "approved": bound(mapping(approved_policy).get("max_proposal_revisions")),
        "campaign": bound(mapping(campaign.get("policy")).get("max_proposal_revisions")),
        "cycle": bound(block.get("max_revisions")) if isinstance(block, dict) else None,
    }
    runs = cycle.get("runs")
    history_known = isinstance(runs, list) and bool(runs) and all(
        isinstance(run, dict) and run.get("workload_type") and run.get("status") for run in runs)
    # Match SquadOps' restart-stable count: cancelled proposal runs are superseded versions.
    used = sum(run["workload_type"] == "proposal" and run["status"] == "cancelled"
               for run in runs) if history_known else None
    remaining = None
    if None in limits.values():
        reason = "revision_policy_missing"
    elif len(set(limits.values())) != 1:
        reason = "revision_policy_mismatch"
    elif used is None:
        reason = "revision_history_missing"
    else:
        remaining = max(0, limits["approved"] - used)
        reason = "revision_available" if remaining else "revision_allowance_exhausted"
    return {"available": reason == "revision_available", "reason": reason,
            "limits": limits, "used": used, "remaining": remaining}


def decision_contract(packet):
    gate = packet.get("gate", {})
    allowed = list(DECISIONS)
    contract = {"allowed_decisions": allowed}
    if gate.get("gate") == "progress_increment_ruling":
        cycles = [c for c in packet.get("cycles", []) if c.get("cycle_id") == gate.get("cycle")]
        revision = proposal_revisions(packet.get("campaign", {}), cycles[0] if len(cycles) == 1 else {},
                                      packet.get("approved_policy", {}))
        contract["proposal_revisions"] = revision
        if not revision["available"]:
            allowed.remove("returned_for_revision")
        if packet.get("coverage_gaps"):
            allowed.remove("approved")
            contract["coverage_gaps"] = {"declared": packet["coverage_gaps"], "accepted_by": "the owner, on a decision card"}
    return contract


def validate_decision(packet, result):
    if result.get("decision") not in decision_contract(packet)["allowed_decisions"]:
        raise Refused(GAPS_REFUSAL if result.get("decision") == "approved" else POLICY_REFUSAL)
