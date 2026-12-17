#!/usr/bin/env python3
"""Judge a B0 rehearsal run from the stub agent's turn log (plan §2.2, conditions 1 and 2).

    verdict.py <turns.jsonl> <run.json>

run.json is written by rehearse-b0.sh as the run goes:
    {"baseline": "<id>", "gap": ["<id>", ...],
     "marks": {"baseline": n, "cut": n, "restored": n, "quiet": n}}
where each mark is the number of log records (prompts and cancels) when that phase ended:
    baseline  after the baseline mention was answered
    cut       when the link was restored (turns logged while it was down)
    restored  after the gap events were delivered, or the wait for them ran out
    quiet     after a second drop and restore with nothing new sent

Condition 1: every event published while the link was down reaches the agent after the restore,
exactly once. Condition 2: an event already delivered never starts a second turn: across the whole
run no event id is in two completed turns, and the second drop and restore start no turn at all.
A turn the harness cancelled to steer in a newer event doesn't count as a delivery; its events are
counted from the re-dispatch that follows, and reported under "steered".
Exit status 0 only if both pass.
"""
from __future__ import annotations

import json
import sys
from collections import Counter


def load_turns(path: str) -> list[dict]:
    """The stub's log: prompt records and cancel records, in the order they happened."""
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def mark_cancelled(records: list[dict]) -> list[dict]:
    """Flag each prompt whose turn the harness cancelled: a cancel for its session arrives before
    the next prompt. In steer mode that turn's events are re-sent with the newer ones, so they are
    counted from the re-dispatch, not twice."""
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


def judge(records: list[dict], run: dict) -> dict:
    """Marks are line counts of the log, so every slice below is by record, prompts and cancels alike."""
    records = mark_cancelled(records)
    marks = run["marks"]
    prompts = lambda a, b=None: [r for r in records[a:b] if "event_ids" in r]  # noqa: E731
    completed = lambda a, b=None: Counter(  # noqa: E731
        i for r in prompts(a, b) if not r["cancelled"] for i in r["event_ids"])
    counts = completed(0)
    steered = sorted({i for r in prompts(0) if r["cancelled"] for i in r["event_ids"]})
    baseline, gap = run["baseline"], run["gap"]

    during_cut = Counter(i for r in prompts(marks["baseline"], marks["cut"]) for i in r["event_ids"])
    after_restore = completed(marks["cut"], marks["restored"])
    missing = [i for i in gap if after_restore[i] == 0]
    leaked = [i for i in gap if during_cut[i] > 0]  # delivered while the link was down: the cut failed
    repeated = sorted(i for i, n in counts.items() if n > 1)
    quiet_turns = prompts(marks["restored"], marks["quiet"])
    late = prompts(marks["quiet"])

    baseline_ok = completed(0, marks["baseline"])[baseline] == 1
    return {
        "baseline": {"pass": baseline_ok, "event": baseline},
        "condition_1": {
            "pass": baseline_ok and not missing and not leaked and all(counts[i] == 1 for i in gap),
            "sent_during_cut": gap,
            "missing": missing,
            "delivered_while_cut": leaked,
        },
        "condition_2": {
            "pass": baseline_ok and not repeated and not quiet_turns and not late,
            "completed_more_than_once": {i: counts[i] for i in repeated},
            "turns_after_quiet_reconnect": len(quiet_turns),
            "turns_after_the_run": len(late),
        },
        "steered": {
            "note": "in a turn the harness cancelled to steer in a newer event, then re-sent with it",
            "events": steered,
            "cancelled_turns": sum(1 for r in prompts(0) if r["cancelled"]),
        },
        "turns": len(prompts(0)),
    }


def main(turns_path: str, run_path: str) -> int:
    with open(run_path, encoding="utf-8") as f:
        run = json.load(f)
    v = judge(load_turns(turns_path), run)
    print(json.dumps(v, indent=2))
    for name in ("condition_1", "condition_2"):
        print(f"{name}: {'PASS' if v[name]['pass'] else 'FAIL'}")
    return 0 if v["condition_1"]["pass"] and v["condition_2"]["pass"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
