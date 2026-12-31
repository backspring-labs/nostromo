"""`crewctl budget`: the crew's budget ledger, as a role or the owner asks it. It decides nothing.

  crewctl budget                                        the month, the open reservations and what is left
  crewctl budget reserve --class planned --for "Keep the lease through a slow gate" parker=8 dallas=2
                                                        Ripley or the owner. It answers with the reservation's name,
                                                        which the item then carries (`crewctl work open`)
  crewctl budget add NB-4 parker=3 --reason "..."       Ripley or the owner
  crewctl budget release NB-4 --reason "..."            one that no item uses. A closed item's is released with it
  crewctl budget reconcile ripley 2026-12 --billed 21.40
                                                        the owner, from the provider's page, once a month

The same command again is the same request: it is done once, however often it is sent. For a second one that reads
the same, give it another --request-id.
"""
import argparse
import hashlib
import json
import os
import sys

from ..work.client import Failed, call
from .spent import dollars, told


def line(value):
    role, _, usd = value.partition("=")
    try:
        return role, float(usd)
    except ValueError:
        raise argparse.ArgumentTypeError("give the role and the dollars, as in parker=8") from None


def parser():
    p = argparse.ArgumentParser(prog="crewctl budget", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true", help="the answer as JSON")
    sub = p.add_subparsers(dest="command", metavar="command")
    commands = {c: sub.add_parser(c) for c in ("reserve", "add", "release", "reconcile")}
    for command, c in commands.items():
        c.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        c.add_argument("--request-id")
        if command in {"add", "release"}:
            c.add_argument("reservation")
            c.add_argument("--reason", required=True)
        if command in {"reserve", "add"}:
            c.add_argument("lines", nargs="+", type=line, metavar="role=dollars")
    commands["reserve"].add_argument("--class", dest="work_class", required=True)
    commands["reserve"].add_argument("--for", dest="what", required=True)
    commands["reconcile"].add_argument("role")
    commands["reconcile"].add_argument("month")
    commands["reconcile"].add_argument("--billed", type=float, required=True, metavar="DOLLARS")
    return p


def asked(args):
    if args.command == "reconcile":
        return {"role": args.role, "month": args.month, "billed_usd": args.billed}
    out = {"reservation": args.reservation, "reason": args.reason} if args.command != "reserve" else {"what": args.what, "class": args.work_class}
    if args.command != "release":
        out["lines"] = dict(args.lines)
        if len(out["lines"]) != len(args.lines):
            raise Failed("a role is named twice; nothing was asked")
    return out


def main(argv=None, as_json=False):
    args = parser().parse_args(argv)
    as_json = as_json or args.json
    try:
        request = {"command": "budget", "args": {}}
        if args.command:
            request = {"command": args.command, "args": asked(args)}
            same = json.dumps([os.getuid(), request], sort_keys=True)
            request["request_id"] = args.request_id or "b-" + hashlib.sha256(same.encode()).hexdigest()[:40]
        answer = call(request)
    except Failed as error:
        print(json.dumps({"error": str(error)}) if as_json else f"crewctl budget: {error}", file=sys.stdout if as_json else sys.stderr)
        return 1
    if as_json:
        print(json.dumps(answer, indent=2, ensure_ascii=False))
        return 0
    again = "; it was done before" if answer.get("replayed") else ""
    if not args.command:
        print(shown(answer))
    elif args.command == "reconcile":
        apart = answer["billed"] - answer["measured"]
        print(f"{answer['role']} {answer['month']}: billed {dollars(answer['billed'])}, recorded {dollars(answer['measured'])}, "
              + (f"{dollars(abs(apart))} {'more' if apart > 0 else 'less'} than the record" if apart else "the same") + again)
    else:
        print(f"{answer['reservation']}: " + ("released" if args.command == "release" else each(answer["lines"])) + again)
    return 0


PAID_FROM = {"cash": "cash", "claude_credits": "the Claude credits"}


def each(lines):
    return ", ".join(f"{role} {dollars(line)}" for role, line in lines.items())


def shown(b):
    lines = ["Paid by use, since the providers' month began. Estimated from the logs."]
    for role, m in b["roles"].items():
        if "budget" not in m:
            lines.append(f"  {role:<8} UNKNOWN, nothing is admitted: {m['unknown']}")
            continue
        some = f" {dollars(m['from_credits'])} of what is spent came from the Claude credits." if 0 < m["from_credits"] < m["spent"] else ""
        lines.append(f"  {role:<8} room for {dollars(max(m['free'], 0))}: {told(m)}.{some} Turns are paid from {PAID_FROM[m['paid_from']]}"
                     + (f", checks of Campaigns from {PAID_FROM[m['reviews_paid_from']]}" if m["reviews_paid_from"] else ""))
        if m["unknown"]:
            lines.append(f"           NOT CURRENT, nothing is admitted: {m['unknown']}")
    if "budget" in b["credits"]:
        lines.append(f"  the Claude credits together: room for {dollars(max(b['credits']['free'], 0))}: {told(b['credits'])}")
    else:
        lines.append(f"  the Claude credits together: UNKNOWN, nothing is admitted from them: {b['credits']['unknown']}")
    lines.append("open reservations:" if b["reservations"] else "no open reservations")
    for r in b["reservations"]:
        lines.append(f"  {r['reservation']:<6} {r['item'] or 'no item yet':<11} {r['class']:<11} {r['what']}")
        for role, one in r["lines"].items():
            up = "" if one["used"] is None or one["used"] < one["reserved"] else "  USED UP"
            lines.append(f"         {role}: {'unknown' if one['used'] is None else dollars(one['used'])} of {dollars(one['reserved'])}{up}")
    if b["by_class"] or any(b["outside"].values()):
        lines.append("this month by class: " + "; ".join([f"{c} {dollars(v)}" for c, v in sorted(b["by_class"].items())]
                                                       + [f"outside any item {dollars(sum(b['outside'].values()))}"]))
    if b["unreconciled"]:
        lines.append("NOT RECONCILED, nothing discretionary is admitted: " + ", ".join(b["unreconciled"]))
    return "\n".join(lines)
