#!/usr/bin/env python3
"""What the comms-watch rehearsal must have posted, and nothing else.

judge.py appends every tick to a ledger: the phase it ran in, and each post delivered on it, with its
event id, subject, kind and state. rehearse-comms-watch.sh sets the phase; each seed is one phase, from
the seed to the next phase.

    checks.py phase --ledger F --phase P [--want STATE] --channel F --poster HEX
        With --want: exactly one failure in that state, then exactly one recovery from it. Without it:
        no post at all.
    checks.py run --ledger F --expect P[=STATE]... --channel F --poster HEX --limit N
        The whole run: every phase as above, no phase unaccounted for, and the poster's messages in the
        channel are exactly the ledger's ids.
    checks.py pings --log F --since MS
        How many relay pings the harness logged since then (epoch ms).

`phase` and `run` also require every id to be distinct and in the channel, from the poster. They print
{"ids", "problems"} and exit 1 if there is any problem.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from judge import ROLE, parse_line  # noqa: E402


def load_ledger(path) -> list[dict]:
    return [json.loads(line) for line in pathlib.Path(path).read_text().splitlines() if line.strip()]


def messages(path) -> list[tuple[str, str]]:
    """(event id, author) for each message `buzz messages get` returned."""
    data = json.loads(pathlib.Path(path).read_text())
    rows = data if isinstance(data, list) else data.get("messages") or data.get("events") or []
    return [(r.get("event_id") or r.get("id"), r.get("pubkey") or r.get("author")) for r in rows]


def expected(want: str | None) -> list[tuple[str, str, str]]:
    return [(ROLE, "failure", want), (ROLE, "recovery", want)] if want else []


def phase_posts(ledger: list[dict], phase: str) -> list[dict]:
    return [post for tick in ledger if tick["phase"] == phase for post in tick["posted"]]


def check_phase(ledger: list[dict], phase: str, want: str | None, channel: list[tuple[str, str]],
                poster: str) -> tuple[list[str], list[str]]:
    """(ids, problems) for one phase."""
    if not any(tick["phase"] == phase for tick in ledger):
        return [], [f"{phase}: no tick ran in it"]
    posts, problems = phase_posts(ledger, phase), []
    got = [(p["subject"], p["kind"], p["state"]) for p in posts]
    if got != expected(want):
        problems.append(f"{phase}: posted {[' '.join(g) for g in got] or 'nothing'}, "
                        f"expected {[' '.join(e) for e in expected(want)] or 'nothing'}")
    ids = [p["id"] for p in posts]
    problems += [f"{phase}: event {i} was returned for more than one post" for i in sorted(set(ids)) if ids.count(i) > 1]
    authors = dict(channel)
    for i in dict.fromkeys(ids):
        if i not in authors:
            problems.append(f"{phase}: event {i} isn't in the channel")
        elif authors[i] != poster:
            problems.append(f"{phase}: event {i} is from another author")
    return ids, problems


def check_run(ledger: list[dict], expect: dict[str, str | None], channel: list[tuple[str, str]], poster: str,
              limit: int) -> tuple[list[str], list[str]]:
    ids, problems = [], []
    for phase, want in expect.items():
        phase_ids, found = check_phase(ledger, phase, want, channel, poster)
        ids += phase_ids
        problems += found
    problems += [f"{p}: ticks ran in a phase nothing was expected of" for p in
                 dict.fromkeys(t["phase"] for t in ledger) if p not in expect]
    if len(set(ids)) != len(ids):
        problems.append("the same event id was returned in more than one place")
    if len(channel) >= limit:
        problems.append(f"the channel read reached its limit of {limit}, so it may be incomplete")
    extra = [i for i, author in channel if author == poster and i not in ids]
    problems += [f"event {i} is in the channel from the poster, but no tick recorded posting it" for i in extra]
    return ids, problems


def pings(log, since_ms: int) -> int:
    seen = (parse_line(line) for line in pathlib.Path(log).read_text(errors="replace").splitlines())
    return sum(1 for p in seen if p and p[0] * 1000 >= since_ms and "sent ping to relay" in p[1])


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="what", required=True)
    phase, run = sub.add_parser("phase"), sub.add_parser("run")
    for s in (phase, run):
        for a in ("--ledger", "--channel", "--poster"):
            s.add_argument(a, required=True)
    phase.add_argument("--phase", required=True)
    phase.add_argument("--want")
    run.add_argument("--expect", action="append", required=True)
    run.add_argument("--limit", type=int, required=True)
    ping = sub.add_parser("pings")
    ping.add_argument("--log", required=True)
    ping.add_argument("--since", type=int, required=True)
    a = p.parse_args(argv)
    if a.what == "pings":
        print(pings(a.log, a.since))
        return 0
    ledger, channel = load_ledger(a.ledger), messages(a.channel)
    if a.what == "phase":
        ids, problems = check_phase(ledger, a.phase, a.want, channel, a.poster)
    else:
        expect = {name: want or None for name, _, want in (e.partition("=") for e in a.expect)}
        ids, problems = check_run(ledger, expect, channel, a.poster, a.limit)
    print(json.dumps({"ids": ids, "problems": problems}))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
