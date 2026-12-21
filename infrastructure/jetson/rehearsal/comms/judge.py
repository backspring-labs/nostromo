#!/usr/bin/env python3
"""Judge one role in the comms-watch rehearsal with comms-watch's OWN code (docs/specs/b0-health-signal.md
§4, step 2). rehearse-comms-watch.sh calls it every couple of seconds.

    judge.py --log <harness log> --started <epoch> --role <hex> --owner <hex> --rows <relay rows>
             --state <state.json> [--bounds U,R,C] [--now <epoch>]

- The harness log is the harness container's `docker logs`. Each tracing line starts with its own UTC
  timestamp ("2026-12-21T02:35:25.612786Z DEBUG ..."), which stands in for the journal's
  __REALTIME_TIMESTAMP. Lines without one (the stub's, Docker's) are skipped.
- The relay rows are the output of the REAL infrastructure/jetson/bin/nostromo-relay-mentions, run
  against the throwaway Postgres.
- The role answers the owner only, as the rehearsal harness is launched.
- The state file holds what comms-watch saves per role; step() decides what to post, exactly as the
  service does. The text to post, if any, comes back in "post".

Prints one JSON object: state, evidence, the harness timestamps, the relay's newest, and "post".

This file is the rehearsal's ONLY coupling to comms-watch: load_watch() and judge() call its
Harness, newest_for_role, evaluate and step. rehearse-comms-watch.sh reads only the printed "state",
"evidence" and "post". When comms-watch's evaluator changes (a stateful per-role tracker, per-mention
relay rows), only judge() and its two tests in tests/test_comms_watch_rehearsal.py change.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.machinery
import importlib.util
import json
import pathlib
import re
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[4]
WATCH = ROOT / "infrastructure" / "spark" / "bin" / "comms-watch"
STAMP = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?)Z\s+(.*)$")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def load_watch():
    loader = importlib.machinery.SourceFileLoader("comms_watch", str(WATCH))
    spec = importlib.util.spec_from_loader("comms_watch", loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["comms_watch"] = mod
    loader.exec_module(mod)
    return mod


def parse_line(line: str) -> tuple[float, str] | None:
    """(epoch seconds, the rest) for a tracing line, else None."""
    m = STAMP.match(ANSI.sub("", line).strip())
    if not m:
        return None
    whole, _, frac = m.group(1).partition(".")
    t = dt.datetime.strptime(whole, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()
    return t + (float("0." + frac) if frac else 0.0), m.group(2)


def judge(cw, lines, started, role, owner, rows, previous, now, bounds):
    h = cw.Harness(started=started)
    for line in lines:
        parsed = parse_line(line)
        if parsed and parsed[0] >= started:
            h.feed(*parsed)
    newest = cw.newest_for_role(rows, role, {owner}, started)
    state, evidence = cw.evaluate(h, newest, {"enabled": True, "active": True, "paused": None}, now, bounds)
    keep, text = cw.step(previous, state, evidence, "agent", now)
    record = {"state": state, "evidence": evidence, "at": now, **keep,
              "last_ping": h.last_ping, "last_admitted": h.last_admitted, "last_returned": h.last_returned,
              "relay_newest": newest["received"] if newest else None, "post": text}
    if text:
        record["posted_at"] = now
    return record


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    for a in ("--log", "--role", "--owner", "--rows", "--state"):
        p.add_argument(a, required=True)
    p.add_argument("--started", type=float, required=True)
    p.add_argument("--bounds", default="45,20,30")
    p.add_argument("--now", type=float)
    args = p.parse_args(argv)
    cw = load_watch()
    u, r, c = (int(x) for x in args.bounds.split(","))
    bounds = {"unreachable": u, "not_receiving": r, "not_consuming": c}
    lines = pathlib.Path(args.log).read_text(errors="replace").splitlines()
    rows = [json.loads(x) for x in pathlib.Path(args.rows).read_text().splitlines() if x.strip()]
    state_path = pathlib.Path(args.state)
    previous = json.loads(state_path.read_text()) if state_path.exists() else None
    record = judge(cw, lines, args.started, args.role, args.owner, rows, previous,
                   args.now or time.time(), bounds)
    state_path.write_text(json.dumps(record))
    print(json.dumps(record))
    return 0


if __name__ == "__main__":
    sys.exit(main())
