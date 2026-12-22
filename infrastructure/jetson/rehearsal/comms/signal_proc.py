#!/usr/bin/env python3
"""Stop or continue the rehearsal's stub agent, and nothing else.

    signal_proc.py <STOP|CONT> <script name>

rehearse-comms-watch.sh runs it inside the harness container (`docker exec`), for the not_consuming seed.

The stub is the one process that is Python running that script: argv[0] is a python, argv[1] is the
script. The script's name elsewhere on a command line doesn't count. The harness's own --agent-args
name it, so does the container's init, and so does this helper: a first version matched any of them
(review of #83).

It signals nothing unless it finds exactly one stub and exactly one harness. Then it waits for the
signal to take effect, and checks that the harness wasn't stopped. Prints one JSON object with both
pids and states, or "error"; exits 1 on an error.
"""
from __future__ import annotations

import json
import os
import re
import signal
import sys
import time

HARNESS = "buzz-acp"
PYTHON = re.compile(r"python[0-9.]*")


def processes(proc: str = "/proc") -> dict[int, list[str]]:
    """pid -> argv, for every process whose command line can be read."""
    found = {}
    for name in os.listdir(proc):
        if not name.isdigit():
            continue
        try:
            with open(os.path.join(proc, name, "cmdline"), "rb") as f:
                argv = f.read().decode("utf-8", "replace").rstrip("\0").split("\0")
        except OSError:
            continue
        if argv[0]:
            found[int(name)] = argv
    return found


def is_harness(argv: list[str]) -> bool:
    return os.path.basename(argv[0]) == HARNESS


def is_stub(argv: list[str], script: str) -> bool:
    return (not is_harness(argv) and len(argv) > 1 and bool(PYTHON.fullmatch(os.path.basename(argv[0])))
            and os.path.basename(argv[1]) == script)


def stopped(pid: int, proc: str = "/proc") -> bool:
    with open(os.path.join(proc, str(pid), "stat"), encoding="utf-8", errors="replace") as f:
        return f.read().rpartition(")")[2].split()[0] == "T"


def send(name: str, script: str, proc: str = "/proc", kill=os.kill, wait: float = 2.0) -> dict:
    procs = processes(proc)
    stubs = sorted(p for p, argv in procs.items() if is_stub(argv, script))
    harnesses = sorted(p for p, argv in procs.items() if is_harness(argv))
    out = {"signal": name, "stub": stubs, "harness": harnesses}
    if len(stubs) != 1 or len(harnesses) != 1:
        return {**out, "error": f"expected one stub and one harness, found {len(stubs)} and {len(harnesses)}; "
                                "nothing was signalled"}
    stub, harness = stubs[0], harnesses[0]
    if stopped(harness, proc):
        return {**out, "error": "the harness is stopped; nothing was signalled"}
    if stopped(stub, proc) == (name == "STOP"):
        return {**out, "error": f"the stub was {'already' if name == 'STOP' else 'not'} stopped; nothing was signalled"}
    kill(stub, getattr(signal, "SIG" + name))
    end = time.monotonic() + wait
    while stopped(stub, proc) != (name == "STOP"):
        if time.monotonic() > end:
            return {**out, "error": f"SIG{name} had no effect on the stub"}
        time.sleep(0.02)
    if stopped(harness, proc):
        return {**out, "error": "the harness was stopped too"}
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("STOP", "CONT"):
        print(json.dumps({"error": "usage: signal_proc.py <STOP|CONT> <script name>"}))
        return 2
    out = send(argv[0], argv[1])
    print(json.dumps(out))
    return 1 if "error" in out else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
