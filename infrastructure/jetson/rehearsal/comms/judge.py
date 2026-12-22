#!/usr/bin/env python3
"""One comms-watch tick in the rehearsal, through comms-watch's OWN code (docs/specs/b0-health-signal.md
§4, step 2). rehearse-comms-watch.sh calls it every couple of seconds.

    judge.py --log <harness log> --rows <relay rows> --state <state.json> --started <epoch>
             --role <hex> --owner <hex> --post-cmd <script> --push-log <file>
             [--bounds U,R,C] [--relay-unreadable] [--now <epoch>] [--ledger <file> --phase <name>]

- The harness log is the harness container's `docker logs`, re-read whole each tick; only the lines
  after the saved cursor (a line number) are fed, as the service feeds journal lines after its cursor.
  Each tracing line starts with its own UTC timestamp, standing in for __REALTIME_TIMESTAMP; lines
  without one (the stub's, Docker's) are skipped.
- The relay rows are the output of the REAL nostromo-relay-mentions against the throwaway Postgres.
  The script reads them before the log, as the service reads the relay before the journals.
  --relay-unreadable passes relay=None for this tick instead: the degraded case.
- The role answers the owner only, as the rehearsal harness is launched.
- tick_state() advances the persisted state (cw.load/cw.save), and deliver() sends the outbox in
  order: post-cmd gets each text on stdin and prints the event id; a push goes to --push-log (ntfy
  is not exercised here).

- --ledger appends one line per tick: the phase, the time, the state, and every post delivered on it with
  its event id, subject, kind and state. checks.py judges the run's posts from it.

Prints one JSON object: the role's state, evidence and incident, the tracker's outstanding mentions,
unused admissions and work, and what was posted this tick.

This file is the rehearsal's ONLY coupling to comms-watch (load_watch, tick, and the summary's
field names). rehearse-comms-watch.sh reads only what it prints.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import importlib.machinery
import importlib.util
import json
import pathlib
import re
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[4]
WATCH = ROOT / "infrastructure" / "spark" / "bin" / "comms-watch"
STAMP = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?)Z\s+(.*)$")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
ROLE = "agent"
INVOCATION = "rehearsal"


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


def journal_after(lines: list[str], cursor, started: float) -> list[tuple[float, str, int]]:
    """(ts, message, cursor) for each tracing line after the cursor (a 1-based line number)."""
    start = int(cursor or 0)
    out = []
    for n, line in enumerate(lines[start:], start + 1):
        parsed = parse_line(line)
        if parsed and parsed[0] >= started:
            out.append((parsed[0], parsed[1], n))
    if len(lines) > start and (not out or out[-1][2] != len(lines)):
        out.append((started, "", len(lines)))  # advance the cursor past untimed lines; feeds nothing
    return out


def tick(cw, state, now, lines, rows, started, role_key, owner, bounds, post, push):
    """Advance comms-watch's state by one tick for the one rehearsal role. Returns (state, summary)."""
    cursor = (((state.get("roles") or {}).get(ROLE) or {}).get("tracker") or {}).get("cursor")
    unit = ({"enabled": True, "active": True, "paused": None}, started, INVOCATION)
    state = cw.tick_state(state, now, {ROLE: role_key}, {ROLE: unit}, {ROLE: journal_after(lines, cursor, started)},
                          rows, {ROLE: role_key}, {ROLE: {owner}}, bounds)
    posted = []

    def _post(text):
        item = next(o for o in state["outbox"] if o["text"] == text)
        posted.append({"id": post(text), "subject": item["subject"], "kind": item["kind"], "state": item["state"],
                       "text": text})

    state["outbox"] = cw.deliver(state["outbox"], _post, push, now)
    rec = state["roles"][ROLE]
    t = rec.get("tracker") or {}
    summary = {
        "state": rec["state"], "evidence": rec["evidence"], "incident": rec.get("incident"),
        "pending": sum(len(p) for p in t.get("pending", {}).values()),
        "credits": sum(len(c) for c in t.get("credits", {}).values()),
        "outstanding": bool(t.get("busy")) or t.get("queue_depth", 0) > 0 or bool(t.get("undispatched")),
        "watch": state["watch"].get("state"), "undelivered": len(state["outbox"]), "posted": posted,
    }
    return state, summary


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    for a in ("--log", "--rows", "--state", "--role", "--owner", "--post-cmd", "--push-log"):
        p.add_argument(a, required=True)
    p.add_argument("--started", type=float, required=True)
    p.add_argument("--bounds", default="45,20,30")
    p.add_argument("--relay-unreadable", action="store_true")
    p.add_argument("--now", type=float)
    p.add_argument("--ledger")
    p.add_argument("--phase", default="")
    args = p.parse_args(argv)
    cw = load_watch()
    u, r, c = (int(x) for x in args.bounds.split(","))
    bounds = {"unreachable": u, "not_receiving": r, "not_consuming": c}
    lines = pathlib.Path(args.log).read_text(errors="replace").splitlines()
    rows = None if args.relay_unreadable else [
        json.loads(x) for x in pathlib.Path(args.rows).read_text().splitlines() if x.strip()]
    state_path = pathlib.Path(args.state)
    state = cw.load(state_path)

    def post(text):
        out = subprocess.run([args.post_cmd], input=text, capture_output=True, text=True, timeout=60)
        if out.returncode:
            raise RuntimeError(f"post failed: {out.stderr.strip()[:200]}")
        return out.stdout.strip()

    def push(text):
        with open(args.push_log, "a", encoding="utf-8") as f:
            f.write(text + "\n")

    # comms-watch logs to stdout (the service's journal). Here stdout is this tick's summary alone, so
    # its log goes to stderr: a "posted: ..." line ahead of the JSON made every posting tick unreadable.
    with contextlib.redirect_stdout(sys.stderr):
        state, summary = tick(cw, state, args.now or time.time(), lines, rows, args.started, args.role,
                              args.owner, bounds, post, push)
        cw.save(state_path, state)
    if args.ledger:
        with open(args.ledger, "a", encoding="utf-8") as f:
            f.write(json.dumps({"phase": args.phase, "now": args.now, "state": summary["state"],
                                "posted": summary["posted"]}) + "\n")
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
