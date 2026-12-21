#!/usr/bin/env python3
"""Judge a B0 rehearsal run (plan §2.2, conditions 1 and 2).

    verdict.py <turns.jsonl> <run.json> [<wire.jsonl>]

turns.jsonl is the stub agent's log: one record per prompt and per cancel, in order.
wire.jsonl is the link's record of the EVENTs the relay sent the harness (link_proxy.py).
run.json is written by rehearse-b0.sh as the run goes:
    {"baseline": "<id>", "gap": ["<id>", ...],
     "marks": {"baseline": n, "cut": n, "restored": n, "quiet": n},
     "wire_marks": {...}, "dup_marks": {...}}
Each mark is taken when that phase ended:
    baseline  after the baseline mention was answered
    cut       when the link was restored (turns logged while it was down)
    restored  after the gap events were delivered, or the wait for them ran out
    quiet     after a second drop and restore with nothing new sent
`marks` counts records in turns.jsonl, `wire_marks` lines in wire.jsonl, and `dup_marks` the
harness's "dropping duplicate event" log lines.

A prompt is completed unless the harness cancelled it (a cancel for its session before the next
prompt). An event is processed once a completed prompt has carried it.

A duplicate is any prompt, completed or cancelled, that carries an event already processed. Steer
mode cancels a turn when a newer event arrives in its thread and re-sends the old events with the
new; that is legitimate, because the cancelled prompt's events were never processed. But a prompt
for an event already processed is a second dispatch even if it is then cancelled.

Condition 1: every event published while the link was down reaches the agent after the restore,
exactly once: processed once, and in no duplicate.
Condition 2: an event already processed never starts a second turn. No duplicate in the whole run,
and no turn at all after the second, quiet, reconnect. That second half only means something if
the quiet reconnect actually replayed processed events, so it needs positive evidence: the link saw
the relay send the harness at least one already-processed event on a WebSocket connection upgraded
during the quiet reconnect (a frame still arriving on an older connection doesn't count), and the
harness logged at least as many duplicate drops in that window as the link saw such frames. Without
that evidence condition 2 is INCONCLUSIVE, never PASS.

Exit status 0 only if both pass; 1 if either fails; 2 if nothing failed but condition 2 is
inconclusive.
"""
from __future__ import annotations

import json
import sys
from collections import Counter


def load_turns(path: str) -> list[dict]:
    """The stub's log: prompt records and cancel records, in the order they happened."""
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_wire(path: str | None) -> list[dict] | None:
    """The link's EVENT log, or None if there is none to read."""
    if not path:
        return None
    try:
        return load_turns(path)
    except FileNotFoundError:
        return None


def mark_cancelled(records: list[dict]) -> list[dict]:
    """Flag each prompt whose turn the harness cancelled: a cancel for its session arrives before
    the next prompt."""
    out = [dict(r) for r in records]
    for i, r in enumerate(out):
        if "event_ids" not in r:
            continue
        r["cancelled"] = False
        for later in out[i + 1:]:
            if "event_ids" in later:
                break
            if later.get("cancel") == r.get("session"):
                r["cancelled"] = True
                break
    return out


def duplicates(records: list[dict]) -> list[dict]:
    """Every prompt, completed or cancelled, carrying an event a completed prompt carried before it.
    `records` must already be marked by mark_cancelled."""
    processed: set[str] = set()
    found = []
    for n, r in enumerate(records):
        if "event_ids" not in r:
            continue
        again = sorted(set(r["event_ids"]) & processed)
        if again:
            found.append({"record": n, "session": r.get("session"), "events": again,
                          "cancelled": r["cancelled"]})
        if not r["cancelled"]:
            processed.update(r["event_ids"])
    return found


def replay_evidence(records: list[dict], run: dict, wire: list[dict] | None) -> dict:
    """What shows the quiet reconnect replayed events the agent had already processed."""
    processed = {i for r in records[:run["marks"]["restored"]]
                 if "event_ids" in r and not r["cancelled"] for i in r["event_ids"]}
    wm, dm = run.get("wire_marks") or {}, run.get("dup_marks") or {}
    out: dict = {"present": False}
    if wire is None or "restored" not in wm or "quiet" not in wm:
        out["why_not"] = "no wire record of what the relay sent"
        return out
    window = wire[wm["restored"]:wm["quiet"]]
    errors = [w["error"] for w in window if "error" in w]
    # Only a WebSocket the quiet reconnect opened counts: one upgraded inside the window. A frame
    # still arriving on the connection from before the second cut is not a replay by the reconnect.
    new_conns = {w["conn"] for w in window if w.get("ws")}
    frames = [w for w in window if w.get("id") in processed and w.get("conn") in new_conns]
    stale = [w for w in window if w.get("id") in processed and w.get("conn") not in new_conns]
    out["new_connections"] = sorted(new_conns)
    out["replayed_processed"] = sorted({w["id"] for w in frames})
    out["replayed_frames"] = len(frames)
    out["processed_frames_on_older_connections"] = len(stale)
    drops = dm["quiet"] - dm["restored"] if "restored" in dm and "quiet" in dm else None
    out["harness_duplicate_drops"] = drops
    if errors:
        out["why_not"] = f"the link could not follow the stream: {errors[0]}"
    elif not new_conns:
        out["why_not"] = "no WebSocket connection was established during the quiet reconnect"
    elif not frames:
        out["why_not"] = ("the relay sent no already-processed event on the connection the quiet "
                          "reconnect established" + (f" ({len(stale)} arrived on an older connection only)"
                                                     if stale else ""))
    elif drops is None:
        out["why_not"] = "the harness's duplicate drops were not counted"
    elif drops < len(frames):
        out["why_not"] = (f"the link saw {len(frames)} replayed frame(s) of processed events but the "
                          f"harness logged only {drops} duplicate drop(s)")
    else:
        out["present"] = True
    return out


def judge(records: list[dict], run: dict, wire: list[dict] | None = None) -> dict:
    """Marks are line counts of the log, so every slice below is by record, prompts and cancels alike."""
    records = mark_cancelled(records)
    marks = run["marks"]
    prompts = lambda a, b=None: [r for r in records[a:b] if "event_ids" in r]  # noqa: E731
    completed = lambda a, b=None: Counter(  # noqa: E731
        i for r in prompts(a, b) if not r["cancelled"] for i in r["event_ids"])
    counts = completed(0)
    dups = duplicates(records)
    dup_events = {i for d in dups for i in d["events"]}
    steered = sorted({i for r in prompts(0) if r["cancelled"] for i in r["event_ids"]} - dup_events)
    baseline, gap = run["baseline"], run["gap"]

    during_cut = Counter(i for r in prompts(marks["baseline"], marks["cut"]) for i in r["event_ids"])
    after_restore = completed(marks["cut"], marks["restored"])
    missing = [i for i in gap if after_restore[i] == 0]
    leaked = [i for i in gap if during_cut[i] > 0]  # delivered while the link was down: the cut failed
    repeated = sorted(i for i, n in counts.items() if n > 1)
    quiet_turns = prompts(marks["restored"], marks["quiet"])
    late = prompts(marks["quiet"])
    evidence = replay_evidence(records, run, wire)

    baseline_ok = completed(0, marks["baseline"])[baseline] == 1
    c1 = (baseline_ok and not missing and not leaked and all(counts[i] == 1 for i in gap)
          and not dup_events & set(gap))
    c2_clean = baseline_ok and not repeated and not dups and not quiet_turns and not late
    c2_status = "PASS" if c2_clean and evidence["present"] else "INCONCLUSIVE" if c2_clean else "FAIL"
    return {
        "baseline": {"pass": baseline_ok, "event": baseline},
        "condition_1": {
            "pass": c1,
            "status": "PASS" if c1 else "FAIL",
            "sent_during_cut": gap,
            "missing": missing,
            "delivered_while_cut": leaked,
            "dispatched_again": sorted(dup_events & set(gap)),
        },
        "condition_2": {
            "pass": c2_status == "PASS",
            "status": c2_status,
            "completed_more_than_once": {i: counts[i] for i in repeated},
            "prompts_for_processed_events": dups,
            "turns_after_quiet_reconnect": len(quiet_turns),
            "turns_after_the_run": len(late),
            "quiet_replay": evidence,
        },
        "steered": {
            "note": "in a turn the harness cancelled to steer in a newer event, then re-sent with it",
            "events": steered,
            "cancelled_turns": sum(1 for r in prompts(0) if r["cancelled"]),
        },
        "turns": len(prompts(0)),
    }


def main(turns_path: str, run_path: str, wire_path: str | None = None) -> int:
    with open(run_path, encoding="utf-8") as f:
        run = json.load(f)
    v = judge(load_turns(turns_path), run, load_wire(wire_path))
    print(json.dumps(v, indent=2))
    for name in ("condition_1", "condition_2"):
        print(f"{name}: {v[name]['status']}")
    statuses = {v["condition_1"]["status"], v["condition_2"]["status"]}
    return 1 if "FAIL" in statuses else 2 if "INCONCLUSIVE" in statuses else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
