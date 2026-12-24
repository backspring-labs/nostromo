"""A closed Campaign's facts for its closing report: every ruling, cycle, criterion, refusal and token
(issue #101, row 4).

Each is copied or counted from a record that SquadOps or the broker holds. Nothing is judged here:
what went wrong, and what the run doesn't show, are Ripley's to say. A part that can't be read is
named as missing, never left out.
"""
import json
import re
import time
from datetime import datetime
from pathlib import Path

from .core import Refused, exact, identifier
from .evidence import Evidence

COMMANDS = {"closing"}
STOPPED = {"completed", "failed", "cancelled"}  # A run that has ended.
# The release this process runs: read when it starts, because a deploy moves the link under it.
RELEASE = Path(__file__).resolve().parents[2].name
# An abort marks the running cycle's runs as cancelled at once, while SquadOps still records the squad's
# last calls and what became of the build: for up to 79 seconds after the 33 aborts it looked at
# (squad-ops #3747). Nothing in the records says when that is over, so they are given this long.
SETTLE_S = 180
HOLDS = {"pause", "resume", "launch_blocked", "launch_unblocked", "abort"}


# What the broker adds under a ruling's own words: the records it cites, and the signed messages behind it.
TAIL = re.compile(r'(?:\s*Evidence: (\[[^\]\n]*\]))?\s*Decision event: \S+(?:\s*Review event: \S+)?\s*$')
OWNERS = re.compile(r"Approved by the owner in Buzz, event ([0-9a-f]{64})")


def moment(iso):
    return datetime.fromisoformat(str(iso).replace("Z", "+00:00"))


def waited(start, end):
    return round((moment(end) - moment(start)).total_seconds())


def ended(log):
    """The control log's row that completed the campaign, or None."""
    return next((r for r in log if r.get("next_state") == "completed" and r.get("prior_state") != "completed"), None)


def settling(log, now):
    """Whether an abort is so recent that the cycle it stopped may still be recording."""
    row = ended(log)
    return bool(row) and row["operation"] == "abort" and now - moment(row["committed_at"]).timestamp() < SETTLE_S


def decided(log):
    """What SquadOps decided about each cycle: its ending and its verdict. A cycle's own record isn't
    used for it: a cancelled one still reads "accepted" there, for the checks of its proposal."""
    return {r["binding"]["cycle_id"]: {k: r["binding"].get(k) for k in ("ending", "verdict")} for r in log
            if r["operation"] == "decide" and r["outcome"] == "applied" and (r.get("binding") or {}).get("cycle_id")
            and r["binding"].get("ending")}


class Closing:
    def __init__(self, broker):
        self.b, self.evidence = broker, Evidence(broker)

    def handle(self, args):
        exact(args, {"campaign"})
        cid = identifier(args["campaign"])
        item = self.b.store.campaign(cid)
        packet = self.b.read("packet", {"campaign": cid})
        campaign, log = packet["campaign"], packet["log"]
        if campaign["state"] != "completed":
            raise Refused("a closing report needs a closed campaign")
        cycles = sorted(self.evidence.handle("progress", {"campaign": cid})["cycles"], key=lambda c: str(c.get("created_at")))
        facts = {"campaign": cid, "definition": self.definition(item, log), "revisions": self.revisions(cycles),
                 "ended": self.ended(log), "proposals": self.proposals(cid, packet["ledger"], log),
                 "cycles": self.cycles(cycles, packet["ledger"], log), "events": events(log),
                 "escalations": len(packet["escalations"]), "crew": crew(packet.get("automation")), "missing": []}
        facts["criteria"] = self.criteria(campaign, facts["cycles"], log, facts["missing"])
        facts["squad"] = self.squad(cid, facts["missing"])
        if settling(log, time.time()) or any(not c["stopped"] for c in facts["cycles"]):
            facts["missing"].append("the last records of a cycle that was stopped")
        return facts

    def definition(self, item, log):
        """The digest that the owner approved, and the one that SquadOps holds in the creation's row."""
        _, sha = self.b.store.definition(item["definition"])
        created = next((r for r in log if r["operation"] == "create"), {})
        return {"name": item["definition"], "approved_sha256": sha,
                "created_with": ((created.get("binding") or {}).get("definition") or {}).get("sha256")}

    def revisions(self, cycles):
        """SquadOps's, as each cycle recorded it, or what is deployed now when none ran. And ours."""
        ran = sorted({f"{c.get('framework_version')} ({c['framework_git_sha']})" for c in cycles if c.get("framework_git_sha")})
        if ran:
            return {"squadops": ran, "from": "its cycles", "operator": RELEASE}
        agents = [a for a in (self.b.api.agents() or []) if isinstance(a, dict)]
        return {"squadops": sorted({str(a["revision"]) for a in agents if a.get("revision")}), "from": "its agents, now",
                "operator": RELEASE}

    def ended(self, log):
        row = ended(log)
        return row and {k: row.get(k) for k in ("seq", "operation", "actor_role", "reason", "committed_at")}

    def answered(self, cid, event):
        """Whether this message is the owner's answer to one of the campaign's cards. The words alone
        don't show it: a reviewer could have written them."""
        return self.b.store.db.execute("SELECT 1 FROM decision_cards WHERE campaign=? AND answer_event=?", (cid, event)).fetchone() is not None

    def proposals(self, cid, ledger, log):
        """Every version in the order of its submission, with its ruling and how long it waited."""
        accepted = {}
        for row in log:
            bound = row.get("binding") or {}
            if row["operation"] == "rule" and row["outcome"] == "applied":
                accepted[bound.get("proposal_id"), bound.get("version")] = bound.get("accepted_gaps") or []
        found, order = [], []
        for entry in sorted(ledger, key=lambda e: str(e["submitted_at"])):
            if entry["proposal_id"] not in order:
                order.append(entry["proposal_id"])
            ruling = entry.get("ruling")
            reason = str((ruling or {}).get("reason") or "")
            tail, said = TAIL.search(reason), OWNERS.findall(reason)
            answer = said[-1] if said and self.answered(cid, said[-1]) else None
            if answer:
                reason = reason.removesuffix(f"Approved by the owner in Buzz, event {answer}.").rstrip()
            found.append({"number": order.index(entry["proposal_id"]) + 1, "proposal": entry["proposal_id"],
                          "version": entry["version"], "cycle": entry["cycle_id"], "submitted_at": entry["submitted_at"],
                          "ruling": ruling and {"decision": ruling.get("decision"), "reason": reason[:tail.start()] if tail else reason,
                                                "by": "owner" if answer else ruling.get("actor_role"), "answer": answer,
                                                "cites": json.loads(tail[1]) if tail and tail[1] else [], "at": ruling.get("at"),
                                                "waited_s": waited(entry["submitted_at"], ruling["at"])},
                          "accepted_gaps": accepted.get((entry["proposal_id"], entry["version"]), [])})
        return found

    def cycles(self, cycles, ledger, log):
        """Every cycle, with the verdict that SquadOps decided on."""
        given = decided(log)
        carried = {c["cycle_id"]: e["proposal_id"] for e in ledger for c in e.get("cycles") or [] if c.get("cycle_id")}
        return [{"number": number, "cycle": c["cycle_id"], "kind": c.get("kind"), "status": c.get("status"),
                 "ending": given.get(c["cycle_id"], {}).get("ending"), "verdict": given.get(c["cycle_id"], {}).get("verdict"),
                 "proposal": carried.get(c["cycle_id"]),
                 "runs": [r["run_id"] for r in sorted(c.get("runs") or [], key=lambda r: (str(r.get("started_at") or ""), r.get("run_number") or 0))],
                 "stopped": all(r.get("status") in STOPPED for r in c.get("runs") or [])}
                for number, c in enumerate(cycles, 1)]

    def criteria(self, campaign, cycles, log, missing):
        """For each cycle whose build was assessed: the change's own criteria and the earlier ones run
        again, from the evaluation of its last run. Only ids and results are copied: the artifact also
        holds the product's source."""
        said = {c["criterion_id"]: c.get("statement") for row in log if row["operation"] == "promote"
                for c in (row.get("binding") or {}).get("frozen_criteria") or []}
        found = []
        for cycle in cycles:
            if cycle["kind"] not in {"increment", "repair", "retry"} or cycle["ending"] != "assessed":
                continue
            entry = {"cycle": cycle["cycle"], "artifact": None}
            found.append(entry)
            try:
                kept = [m for m in self.evidence.listing(f"/api/v1/projects/{identifier(campaign['project_id'])}/cycles/{cycle['cycle']}/artifacts")
                        if m.get("artifact_type") == "increment_evaluation"]
                if not kept:
                    continue
                last = max(kept, key=lambda m: (cycle["runs"].index(m["run_id"]) if m.get("run_id") in cycle["runs"] else -1, str(m.get("created_at"))))
                held = json.loads(self.evidence.content(campaign, last["artifact_id"])["content"])
                entry.update(artifact=last["artifact_id"], verdict=held["verdict"],
                             own=[{"id": c["criterion_id"], "met": c["met"], "why": c.get("reason"), "said": said.get(c["criterion_id"])}
                                  for c in held["discriminations"]],
                             earlier=[{"id": c["criterion_id"], "held": c["held"], "said": said.get(c["criterion_id"])} for c in held["frozen"]])
            except (Refused, ValueError, KeyError, TypeError):
                entry["unreadable"] = True
                missing.append(f"the evaluation of cycle {cycle['number']}")
        return found

    def squad(self, cid, missing):
        try:
            used = self.b.api("read", "GET", f"/api/v1/campaigns/{cid}/model-use", None)
            keys = ("calls", "failed_calls", "prompt_tokens", "completion_tokens", "reasoning_tokens",
                    "unreported_prompt", "unreported_completion")
            return {**{k: used["total"][k] for k in keys}, "runs_without_a_record": sum(len(c.get("runs_without_a_record") or []) for c in used["cycles"])}
        except (Refused, KeyError, TypeError):
            missing.append("what the squad used")
            return None


def event(row):
    """What a control-log row is, when it is more than the campaign going on: a refusal, an escalation,
    a pause or a limit. Otherwise None."""
    if row["outcome"] == "refused":
        return "refused"
    if row.get("next_state") == "escalated" and row.get("prior_state") != "escalated":
        return "escalated"
    if (row.get("binding") or {}).get("paused_by"):
        return "limit"
    return row["operation"] if row["operation"] in HOLDS else None


def events(log):
    """Every refusal, escalation, pause and limit in the control log, each as its row."""
    found = []
    for row in log:
        bound, what = row.get("binding") or {}, event(row)
        if not what:
            continue
        found.append({"what": what, **{k: row.get(k) for k in ("seq", "operation", "actor_role", "reason", "refusal", "committed_at")},
                      **({"limit": bound["paused_by"]} if bound.get("paused_by") else {})})
    return found


def crew(automation):
    """The crew's metered reviews: calls and tokens for each role, and what was reserved for them."""
    if not automation:
        return None
    roles = {}
    for job in automation["jobs"]:
        if not job["reserved"]:
            continue
        role = roles.setdefault(job["role"], {"calls": 0, "without_a_record": 0, "input_tokens": 0, "output_tokens": 0})
        role["calls"] += 1
        used = json.loads(job["usage"]) if job["usage"] else None
        if not used:
            role["without_a_record"] += 1
            continue
        # Dallas's provider counts cached input apart; Ripley's counts it in input_tokens.
        role["input_tokens"] += sum(used.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        role["output_tokens"] += used.get("output_tokens") or 0
    return {"roles": roles, "reserved_microusd": automation["reserved_microusd"]}


# The report's text

WHO = {"campaign-supervisor": "the crew", "campaign-triage": "the crew", "completion": "SquadOps", "launcher": "SquadOps",
       "executor": "SquadOps", "admin": "an administrator", "owner": "the owner"}
WHAT = {"refused": "refused", "escalated": "escalated", "limit": "stopped at a limit", "pause": "paused", "resume": "resumed",
        "launch_blocked": "a launch was held back", "launch_unblocked": "the launch went ahead", "abort": "aborted"}
REASON = 2000  # characters: the longest of the thirteen rulings read on 2026-12-24 had 1,557


def text(value, most=REASON):
    """Someone else's words, on one line, as they were written."""
    from .drafting import shown
    line = " ".join(str(value or "").split())
    return shown(line if len(line) <= most else line[:most - 1].rstrip() + "…")


def span(seconds):
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min {seconds} s"


def words(value):
    return str(value or "").replace("_", " ")


def rulings(facts, most=REASON):
    from .watch import when
    if not facts["proposals"]:
        return ["No proposal was submitted."]
    lines = []
    for number, p in enumerate(facts["proposals"], 1):
        name = f"{number}. **Proposal {p['number']}, version {p['version']}: "
        ruling = p["ruling"]
        if not ruling:
            lines.append(f"{name}never ruled on.** Submitted at {when(p['submitted_at'])}.")
            continue
        line = (f"{name}{text(words(ruling['decision']))}**, by {WHO.get(ruling['by'], words(ruling['by']))}, {span(ruling['waited_s'])} after it was "
                f"submitted at {when(p['submitted_at'])}. {text(ruling['reason'], most) or 'No reason was given.'}")
        if p["accepted_gaps"]:
            line += f" **Accepted without proof:** {', '.join(text(g) for g in p['accepted_gaps'])}."
        lines.append(line)
    return lines


def cycle_lines(facts):
    if not facts["cycles"]:
        return ["No cycle was launched."]
    number = {p["proposal"]: p["number"] for p in facts["proposals"]}
    lines = []
    for c in facts["cycles"]:
        ending = words(c["ending"]) if c["ending"] else words(c["status"]) if c["stopped"] else "still stopping"
        verdict = f"verdict: {words(c['verdict'])}" if c["verdict"] else "no verdict"
        carried = f", for proposal {number[c['proposal']]}" if c["proposal"] in number else ""
        lines.append(f"{c['number']}. {words(c['kind']).capitalize()}{carried}: {ending}; {verdict}.")
    return lines


def criteria_lines(facts):
    number = {c["cycle"]: c["number"] for c in facts["cycles"]}
    lines, told = [], set()

    def said(c):
        """A criterion's own words, the first time the report names it."""
        first = c["said"] and c["id"] not in told
        told.add(c["id"])
        return " " + text(c["said"]) if first else ""
    for entry in facts["criteria"]:
        where = f"**Cycle {number[entry['cycle']]}**"
        if entry.get("unreadable"):
            lines.append(f"{where}: its evaluation couldn't be read.")
        elif not entry["artifact"]:
            lines.append(f"{where}: no evaluation was stored, so no criterion has a result.")
        else:
            lines += [f"{where}, {words(entry['verdict'])}:", ""]
            lines += [f"- {text(c['id'])}: {'met' if c['met'] else 'NOT met (' + text(words(c['why'])) + ')'}.{said(c)}" for c in entry["own"]]
            lines += [f"- {text(c['id'])}, from before: {text(words(c['held']))}.{said(c)}" for c in entry["earlier"]]
        lines.append("")
    return lines[:-1] or ["No build was assessed."]


def event_lines(facts, most=REASON):
    from .watch import when
    lines = []
    for e in facts["events"]:
        what = WHAT[e["what"]] + (f" ({text(words(e['limit']))})" if e.get("limit") else "")
        if e["what"] == "refused":
            what = f"{words(e['operation'])} refused ({text(words(e['refusal']))})"
        lines.append(f"- {when(e['committed_at'])}, {WHO.get(e['actor_role'], words(e['actor_role']))}: {what}. {text(e['reason'], most)} (row {e['seq']})")
    if facts["escalations"]:
        lines.append(f"- The squad's plan review escalated {facts['escalations']} time{'s' * (facts['escalations'] != 1)}.")
    return lines or ["None."]


def used_lines(facts):
    squad, crew_used = facts["squad"], facts["crew"]
    if squad:
        lines = [f"- **The squad:** {squad['calls']:,} model calls ({squad['failed_calls']:,} failed), {squad['prompt_tokens']:,} tokens in, "
                 f"{squad['completion_tokens']:,} out."]
        if squad["unreported_prompt"] or squad["unreported_completion"] or squad["runs_without_a_record"]:
            lines[0] += " At least: some calls or runs left no record."
    else:
        lines = ["- **The squad:** couldn't be read."]
    for role, r in sorted((crew_used or {}).get("roles", {}).items(), reverse=True):
        lines.append(f"- **{role.title()}:** {r['calls']:,} review call{'s' * (r['calls'] != 1)}, {r['input_tokens']:,} tokens in, {r['output_tokens']:,} out."
                     + (f" {r['without_a_record']:,} left no usage record, so that is a lower bound." if r["without_a_record"] else ""))
    if crew_used and crew_used["roles"]:
        lines.append(f"- **Reserved for those reviews:** ${crew_used['reserved_microusd'] / 1e6:.2f}. A reservation is the most they could cost, not the bill.")
    else:
        lines.append("- **The crew:** no metered review was made.")
    return lines + ["- What Mother and Brett used on the local model isn't recorded for each campaign."]


def record_lines(facts):
    """The ids, for whoever checks the report against the registry."""
    definition, revisions, ended = facts["definition"], facts["revisions"], facts["ended"] or {}
    same = "the same" if definition["created_with"] == definition["approved_sha256"] else f"NOT the same: `{definition['created_with']}`"
    lines = [f"- Campaign `{facts['campaign']}`",
             f"- Definition `{definition['name']}`: `{definition['approved_sha256']}` as the owner approved it; in SquadOps's creation row, {same}",
             f"- SquadOps {', '.join(revisions['squadops']) or 'unknown'}, from {revisions['from']}. Nostromo `{revisions['operator']}`, when this was written",
             f"- Closed by row {ended.get('seq')} of the control log ({ended.get('operation')})"]
    lines += [f"- Proposal {p['number']}, version {p['version']}: `{p['proposal']}`, cycle `{p['cycle']}`"
              + (f"; its ruling cites {', '.join(f'`{c}`' for c in p['ruling']['cites'])}" if p["ruling"] and p["ruling"]["cites"] else "")
              + (f"; the owner's answer is the Buzz message `{p['ruling']['answer']}`" if p["ruling"] and p["ruling"]["answer"] else "")
              for p in facts["proposals"]]
    evaluated = {e["cycle"]: e["artifact"] for e in facts["criteria"] if e["artifact"]}
    return lines + [f"- Cycle {c['number']}: `{c['cycle']}`" + (f", evaluation `{evaluated[c['cycle']]}`" if c["cycle"] in evaluated else "")
                    for c in facts["cycles"]]


def sections(facts, most=REASON):
    parts = [("Proposals and rulings", rulings(facts, most)), ("Cycles", cycle_lines(facts)),
             ("Each build's criteria", criteria_lines(facts)),
             ("Refusals, escalations, pauses and limits", event_lines(facts, most)), ("What it used", used_lines(facts)),
             ("The record, for whoever checks this", record_lines(facts))]
    lines = [line for title, body in parts for line in ["", f"## {title}", "", *body]]
    if facts["missing"]:
        lines += ["", f"**Not in this report yet:** {'; '.join(facts['missing'])}."]
    return lines
