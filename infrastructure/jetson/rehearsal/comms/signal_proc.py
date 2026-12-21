#!/usr/bin/env python3
"""Send a signal to every process whose command line contains a needle, never to itself.

    signal_proc.py <STOP|CONT|...> <needle> [<proc dir>]

The comms-watch rehearsal runs it inside the harness container (`docker exec`) to stop and continue
the stub agent (the not_consuming seed). Prints how many processes it signalled.

It must skip its own pid and its parent's: the needle is on its own command line. A first version
inlined in `python3 -c` matched itself and stopped itself, and the rehearsal hung (2026-12-20).
"""
from __future__ import annotations

import os
import signal
import sys


def targets(needle: bytes, proc: str = "/proc", skip: set[int] | None = None) -> list[int]:
    skip = skip if skip is not None else {os.getpid(), os.getppid()}
    found = []
    for name in os.listdir(proc):
        if not name.isdigit() or int(name) in skip:
            continue
        try:
            with open(os.path.join(proc, name, "cmdline"), "rb") as f:
                if needle in f.read():
                    found.append(int(name))
        except OSError:
            continue
    return sorted(found)


def main(argv: list[str]) -> int:
    sig = getattr(signal, "SIG" + argv[0])
    pids = targets(argv[1].encode(), argv[2] if len(argv) > 2 else "/proc")
    for pid in pids:
        os.kill(pid, sig)
    print(len(pids))
    return 0 if pids else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
