#!/usr/bin/env python3
"""The owner-link rehearsal's results, as one configuration-by-measurement table.

    matrix.py <results.jsonl> [<results.jsonl> ...]  > matrix.md

Each file is the `results.jsonl` one configuration's run wrote (rehearse-owner-link.sh --keep).
A later file's value for the same (configuration, measure) replaces an earlier one, so a run that
re-measured some sections (OL_ONLY) can be laid over a full run. Rows keep the order in which
measures first appear; columns are C1–C6. A missing cell is "—".
"""
from __future__ import annotations

import json
import sys

CONFIGS = ["C1", "C2", "C3", "C4", "C5", "C6"]


def merge(paths: list[str]) -> tuple[list[str], dict[tuple[str, str], dict]]:
    order: list[str] = []
    cells: dict[tuple[str, str], dict] = {}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                m = r["measure"]
                if m not in order:
                    order.append(m)
                cells[(r["config"], m)] = r
    return order, cells


def table(order: list[str], cells: dict[tuple[str, str], dict]) -> str:
    out = ["| measure | " + " | ".join(CONFIGS) + " |", "|---|" + "---|" * len(CONFIGS)]
    for m in order:
        row = [cells[(c, m)]["value"] if (c, m) in cells else "—" for c in CONFIGS]
        out.append(f"| `{m}` | " + " | ".join(v.replace("|", "/") for v in row) + " |")
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    order, cells = merge(argv)
    sys.stdout.write(table(order, cells))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
