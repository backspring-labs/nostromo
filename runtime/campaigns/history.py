"""What a review is told of a Campaign's earlier work, so that a long one still fits in one request
(issue #16).

The cycle at the gate is told as it is, and the last two before it without what stands twice.
Each cycle before those is one entry: its rulings, what SquadOps decided about it, what failed, and
the ids that a review may cite for it. A refusal, an escalation, a pause and a limit stay a row of
their own, however old. Nothing here is judged, and the records themselves stay whole in SquadOps.
"""
from .closing import crew, decided, event

NEAR = (2, 1, 0)  # How many earlier cycles are told in full: the first of these that fits.
EXCERPT = 200
NO_DECISION = "none: SquadOps recorded no decision on this cycle"


def excerpt(text, most=EXCERPT):
    text = str(text or "")
    return text if len(text) <= most else text[:most - 3] + "..."


def cycle_of(row, versions):
    """The cycle that a control-log row is about, or None. A ruling's row names only the proposal."""
    bound = row.get("binding") or {}
    return bound.get("cycle_id") or versions.get((bound.get("proposal_id"), bound.get("version")))


def in_order(cycles, log):
    """The cycles as they were launched. The evidence reader gives them by id."""
    seen = [(r.get("binding") or {}).get("cycle_id") for r in log]
    return sorted(cycles, key=lambda c: seen.index(c["cycle_id"]) if c["cycle_id"] in seen else len(seen))


def outline(cycle, given):
    """An earlier cycle without its digests, its lists of files, and its rulings' full words, which the
    ledger holds. What SquadOps decided about it is given beside its own outcome, or instead of it:
    without a decision, that is only its proposal's, and it reads like the build's."""
    cid = cycle["cycle_id"]
    runs = [{**{k: r.get(k) for k in ("run_id", "run_number", "workload_type", "status", "started_at", "finished_at", "failure_reason")},
             "gate_decisions": [{**{k: g.get(k) for k in ("gate_name", "decision", "decided_by", "decided_at")}, "notes": excerpt(g.get("notes"))}
                                for g in r.get("gate_decisions") or []]} for r in cycle.get("runs") or []]
    return {**{k: cycle.get(k) for k in ("cycle_id", "kind", "status")}, "runs": runs, "squadops_decision": given.get(cid, NO_DECISION),
            **({"cycle_outcome": cycle.get("cycle_outcome")} if cid in given else {})}


def entry(cycle, ledger, log, given, versions):
    """One older cycle in a few lines, with the control-log rows that say so."""
    cid = cycle["cycle_id"]
    rows = [r for r in log if cycle_of(r, versions) == cid and r.get("outcome") == "applied"]
    ruled = {(r["binding"].get("proposal_id"), r["binding"].get("version")): r["entry_id"] for r in rows if r["operation"] == "rule"}
    return {"cycle_id": cid, "kind": cycle.get("kind"), "status": cycle.get("status"),
            "rulings": [{"proposal_id": e["proposal_id"], "version": e["version"], "decision": e["ruling"].get("decision"),
                         "actor_role": e["ruling"].get("actor_role"), "reason": excerpt(e["ruling"].get("reason")),
                         "entry_id": ruled.get((e["proposal_id"], e["version"]))}
                        for e in ledger if e.get("cycle_id") == cid and isinstance(e.get("ruling"), dict)],
            "squadops_decision": given.get(cid, NO_DECISION),
            "decision_entry_id": next((r["entry_id"] for r in reversed(rows) if r["operation"] == "decide"), None),
            "failed_runs": [f"{r.get('workload_type')}: {excerpt(r.get('failure_reason')) or 'no reason recorded'}"
                            for r in cycle.get("runs") or [] if r.get("status") == "failed"]}


def split(cycles, ledger, log, gate, near):
    """The packet's parts about the campaign so far, with the last `near` earlier cycles told in full and
    one entry for each cycle before those, and the ids of the control log that a review may cite."""
    versions = {(e.get("proposal_id"), e.get("version")): e.get("cycle_id") for e in ledger}
    cycles, given, here = in_order(cycles, log), decided(log), (gate or {}).get("cycle")
    earlier = [c for c in cycles if c["cycle_id"] != here]
    old = earlier[:-near] if near else earlier
    ids = {c["cycle_id"] for c in old}
    older = [entry(c, ledger, log, given, versions) for c in old]
    rows = [r for r in log if cycle_of(r, versions) not in ids or event(r)]
    cited = [r["entry_id"] for r in rows] + [i for c in older for i in (*(r["entry_id"] for r in c["rulings"]), c["decision_entry_id"]) if i]
    return {"cycles": [c if c["cycle_id"] == here else outline(c, given) for c in cycles if c["cycle_id"] not in ids],
            # A retry builds an earlier cycle's proposal, whose row lists it. That row is the gate's too.
            "ledger": [e for e in ledger if e.get("cycle_id") not in ids or here and here in {c.get("cycle_id") for c in e.get("cycles") or []}],
            "log": rows, "references": list(dict.fromkeys(cited)),
            # Named only when there are any, so a short campaign's packet has no more parts than before.
            **({"older_cycles": older} if older else {})}


def reviews(status):
    """The crew's reviews so far: what they used, by role, and only the jobs that didn't end as they should."""
    odd = [j for j in status["jobs"] if j.get("failure_diagnostic") or j.get("recovery") or j.get("state") in {"uncertain", "claimed"}]
    return {**status, "jobs": odd, "jobs_in_all": len(status["jobs"]), "reported_usage": crew(status)}
