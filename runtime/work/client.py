"""`crewctl work`: what a role or the owner asks of the work record. It holds no credential and decides nothing.

  crewctl work list [--holder ROLE] [--state STATE]
  crewctl work show NW-3
  crewctl work open ITEM.json                          every field, as in docs/runbooks/work-record.md
  crewctl work move NW-3 --at FINDING:1 INVESTIGATING  [--reason "..."]
  crewctl work link NW-3 --at VERIFYING:6 evidence https://...
                                                       or pull_request 3712, campaign ID, review https://...
  crewctl work assign NW-3 --at FINDING:1 ash --reason "..."
  crewctl work amend NW-3 --at FINDING:1 CHANGE.json --reason "..."
  crewctl work restore NW-3 --at FINDING:1 --edit 4f2a9c1b07 --reason "..."
                                                       the owner, after an edit outside the record

--at is the state and the revision that you last read. If the item has moved since, the request is refused.
--edit is the outside edit that you have read, by the name that `show` gives it. No other one is written over.
The same command again is the same request: it is done once, however often it is sent.
"""
import argparse
import hashlib
import json
import os
import socket
import sys
from pathlib import Path

SOCKET = "/run/nostromo-work/work.sock"
WAITS = 75  # EX_TEMPFAIL: it is in the journal, and GitHub doesn't have it yet


class Failed(Exception):
    pass


def call(request, path=None):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(300)  # as long as GitHub may take for every step of one change
        try:
            sock.connect(path or os.environ.get("NOSTROMO_WORK_SOCKET", SOCKET))
        except OSError as error:
            raise Failed(f"the work record isn't reachable ({error.strerror}); nothing was asked") from None
        try:
            try:
                sock.sendall(json.dumps(request).encode() + b"\n")
            except (BrokenPipeError, ConnectionResetError):
                pass  # the service refused this caller and hung up before reading: its answer is still there
            with sock.makefile("rb") as stream:
                answer = json.loads(stream.readline())
        except (OSError, ValueError):
            raise Failed("no answer. Send the same command again: it is done only once") from None
    if not answer["ok"]:
        raise Failed(answer["error"])
    return answer["result"]


def at(value):
    state, _, revision = value.partition(":")
    if not state or not revision.isdecimal():
        raise argparse.ArgumentTypeError("give the state and the revision you last read, as in IMPLEMENTING:4")
    return state, int(revision)


def content(path):
    try:
        found = json.loads(sys.stdin.read() if path == "-" else Path(path).read_text())
    except (OSError, ValueError) as error:
        raise Failed(f"{path} can't be read as JSON ({type(error).__name__})") from None
    if not isinstance(found, dict):
        raise Failed(f"{path} isn't a JSON object")
    return found


def parser():
    p = argparse.ArgumentParser(prog="crewctl work", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true", help="the answer as JSON")
    sub = p.add_subparsers(dest="command", required=True, metavar="command")
    commands = {c: sub.add_parser(c) for c in ("list", "show", "open", "move", "link", "assign", "amend", "restore")}
    for command, c in commands.items():
        c.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        if command not in {"list", "open"}:
            c.add_argument("item")
        if command in {"move", "link", "assign", "amend", "restore"}:
            c.add_argument("--at", type=at, required=True, metavar="STATE:REVISION")
        if command not in {"list", "show"}:
            c.add_argument("--request-id", help="only to ask again for something that GitHub had refused")
        if command in {"move", "assign", "amend", "restore"}:
            c.add_argument("--reason", required=command != "move")
    commands["list"].add_argument("--holder")
    commands["list"].add_argument("--state")
    commands["open"].add_argument("file")
    commands["move"].add_argument("to")
    commands["link"].add_argument("kind")
    commands["link"].add_argument("to")
    commands["assign"].add_argument("holder")
    commands["amend"].add_argument("file")
    commands["restore"].add_argument("--edit", required=True, metavar="NAME", help="the outside edit that `show` names")
    return p


def asked(args):
    """The request's arguments, as the service takes them."""
    given = vars(args)
    if args.command == "open":
        return content(args.file)
    out = {k: given[k] for k in ("item", "holder", "state", "kind", "to", "edit", "reason") if given.get(k) is not None}
    if "at" in given:
        out["state"], out["revision"] = args.at
    if args.command == "amend":
        out["change"] = content(args.file)
    if out.get("kind") == "pull_request" and out["to"].isdecimal():
        out["to"] = int(out["to"])
    return out


def main(argv=None, as_json=False):
    args = parser().parse_args(argv)
    as_json = as_json or args.json
    try:
        request = {"command": args.command, "args": asked(args)}
        if args.command not in {"list", "show"}:
            # Named by what it asks and by nothing else, so that asking twice is one request.
            same = json.dumps([os.getuid(), request], sort_keys=True)
            request["request_id"] = args.request_id or "w-" + hashlib.sha256(same.encode()).hexdigest()[:40]
        answer = call(request)
    except Failed as error:
        print(json.dumps({"error": str(error)}) if as_json else f"crewctl work: {error}", file=sys.stdout if as_json else sys.stderr)
        return 1
    if as_json:
        print(json.dumps(answer, indent=2, ensure_ascii=False))
    elif args.command == "list":
        for i in answer:
            print(f"{i['item']:<7} {'#' + str(i['issue']) if i['issue'] else 'none':<6} {i['state']}:{i['revision']:<4} {i['holder']:<8} {i['title']}" + warned(i))
        if not answer:
            print("no such items" if args.holder or args.state else "no open items")
    elif args.command == "show":
        print(shown(answer))
    elif answer["confirmed"]:
        print(f"{answer['item']} (issue {answer['issue']}): {answer['state']}:{answer['revision']}, held by {answer['holder']}"
              + ("; it was done before" if answer["replayed"] else "") + warned(answer))
    else:
        print(f"NOT CONFIRMED: {answer['item']} isn't at {answer['state']}:{answer['revision']} yet. {answer['waiting']}")
    return 0 if args.command in {"list", "show"} or answer["confirmed"] else WAITS


def warned(item):
    """What stands between the item and its issue: of one in a list, or in the answer to a change."""
    said = f"\n        CHANGED OUTSIDE ({item['blocked_by_an_edit']}), waits for the owner" if item["blocked_by_an_edit"] else ""
    if not item["confirmed"]:
        said += "\n        NOT CONFIRMED on GitHub yet: " + item["waiting"]
    if item.get("history_missing"):
        said += "\n        A LINE IS MISSING in the issue's history. It is tried again every ten minutes"
    return said


def shown(item):
    lines = [f"{item['id']} (issue {item['issue']}): {item['title']}", f"at {item['state']}:{item['revision']}, held by {item['holder']}" + warned(item)]
    for key, value in item.items():
        if key in {"id", "issue", "title", "state", "revision", "holder", "request", "next", "confirmed", "waiting", "blocked_by_an_edit",
                   "history_missing", "edit", "edited"}:
            continue
        if key == "links":
            value = [f"{link['kind']} {link['to']} (by {link['by']}" + (", from before the last change)" if link.get("earlier") else ")") for link in value]
        elif key in {"held_by", "reviewers"}:
            value = ", ".join(value)
        lines += [f"{key}:"] + [f"  - {one}" for one in value] if isinstance(value, list) else [f"{key}: {value}"]
    if "edited" in item:
        lines += [f"the edit {item['edit']} (- the record, + the issue now):"] + ["  " + line for line in item["edited"]]
        lines += ["to put the record back over exactly that:",
                  f"  crewctl work restore {item['id']} --at {item['state']}:{item['revision']} --edit {item['edit']} --reason \"...\""]
    return "\n".join(lines + ["next:"] + [f"  - {to}, by its {' or '.join(by)}" for to, by in item["next"].items()])
