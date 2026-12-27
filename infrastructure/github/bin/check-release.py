#!/usr/bin/env python3
"""The two checks of a release (docs/specs/nostromo-release-roadmap.md, "Mechanics"). They change nothing.

  check-release.py pending           on every pull request and on main: the version markers agree, and a version
                                     that has no tag yet has its changelog section, with an evidence index
  check-release.py completed vX.Y.Z  on the tag, once the owner has pushed it: the markers equal the tag, no row of
                                     the evidence index is open, and the commit is on main

`completed` can't stop a tag that exists. It reports a wrong one, and the owner decides.
"""
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIRST = "0.1.0"  # before there is any release tag, the markers read this


class Wrong(Exception):
    pass


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=120)


def number(version):
    if not re.fullmatch(r"(0|[1-9]\d*)(\.(0|[1-9]\d*)){2}", version):
        raise Wrong(f"{version!r} isn't a version like 0.1.0")
    return tuple(int(part) for part in version.split("."))


def marked(root):
    """The one version that both markers name."""
    found = {"pyproject.toml": tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"],
             ".plugin/plugin.json": json.loads((root / ".plugin/plugin.json").read_text())["version"]}
    if len(set(found.values())) != 1:
        raise Wrong("the version markers differ: " + ", ".join(f"{name} says {v}" for name, v in found.items()))
    number(version := found["pyproject.toml"])
    return version


def newest_tag(root):
    """Asked of origin, because CI's checkout has no tags."""
    listed = git(root, "ls-remote", "--tags", "origin", "v*")
    if listed.returncode:
        raise Wrong("origin's tags can't be read")
    tags = re.findall(r"refs/tags/v(\d+\.\d+\.\d+)$", listed.stdout, re.M)
    return max(tags, key=number, default=None)


def evidence(root, version):
    """The rows of the evidence index in the version's section of the changelog."""
    path = root / "CHANGELOG.md"
    text = path.read_text() if path.is_file() else ""
    section = re.search(rf"^## {re.escape(version)}(?: [^\n]*)?$\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not section:
        raise Wrong(f"CHANGELOG.md has no section for {version}")
    index = re.search(r"^### Evidence$\n(.*?)(?=^#|\Z)", section[1], re.M | re.S)
    rows = [line for line in (index[1] if index else "").splitlines() if line.startswith("|")][2:]
    if not rows:
        raise Wrong(f"CHANGELOG.md's section for {version} has no evidence index")
    return rows


def pending(root):
    version, newest = marked(root), newest_tag(root)
    if newest is None and version != FIRST:
        raise Wrong(f"there is no release yet, so the markers read {FIRST}, not {version}")
    if newest and number(version) < number(newest):
        raise Wrong(f"the markers say {version}, and v{newest} is released")
    if version == newest:
        return f"{version} is released, and nothing newer is marked"
    rows = evidence(root, version)
    waiting = sum("**Open" in row for row in rows)
    return f"{version} is pending: {len(rows)} rows of evidence, {waiting} of them open"


def completed(root, tag):
    version = marked(root)
    if tag != f"v{version}":
        raise Wrong(f"the tag is {tag}, and the markers say {version}")
    waiting = [row for row in evidence(root, version) if "**Open" in row]
    if waiting:
        raise Wrong(f"{len(waiting)} row(s) of the evidence index are open: " + "; ".join(row.split("|")[1].strip() for row in waiting))
    if git(root, "merge-base", "--is-ancestor", "HEAD", "origin/main").returncode:
        raise Wrong("the tagged commit isn't on main")
    return f"{tag} is complete"


def main(argv):
    try:
        if argv == ["pending"]:
            print(pending(ROOT))
        elif len(argv) == 2 and argv[0] == "completed":
            print(completed(ROOT, argv[1]))
        else:
            sys.exit(__doc__)
    except Wrong as wrong:
        sys.exit(f"check-release: {wrong}")


if __name__ == "__main__":
    main(sys.argv[1:])
