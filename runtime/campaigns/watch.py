"""No-model observer. Publishes transitions and factual closing posts in Buzz, never gate verdicts."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

from .cli import call
from .core import digest


def publication_result(command, stdout):
    # notes set deliberately prints durable references, even with the CLI's global JSON format.
    if command[:2] == ["notes", "set"]:
        fields = dict(line.split(None, 1) for line in stdout.splitlines() if len(line.split(None, 1)) == 2)
        name = command[command.index("--name")+1]
        if (not re.fullmatch(r"[0-9a-f]{64}", fields.get("event_id", "")) or
                fields.get("slug") != name or
                not re.fullmatch(r"30023:[0-9a-f]{64}:"+re.escape(name), fields.get("coordinate", ""))):
            raise RuntimeError("Buzz note publication references unreadable")
        return fields
    result = json.loads(stdout)
    if result.get("accepted") is not True:
        raise RuntimeError("Buzz message was not accepted")
    return result


ET = "America/New_York"
ROOT = Path(__file__).resolve().parents[2]
# Plain words for what a campaign is doing. A state not listed reads as its own name, spaced.
DOING = {
    "at_proposal": "the squad is proposing the next increment",
    "executing": "the squad is building the approved increment",
    "awaiting_ruling": "a proposal is waiting for a ruling",
    "escalated": "it has escalated and is waiting for you",
    "paused": "it is paused",
    "launch_blocked": "it is waiting to launch its next cycle; SquadOps retries on its own",
}
OUTCOMES = {"aborted": "it was aborted", "exhausted": "it reached one of its limits",
            "succeeded": "it reached its target", "success": "it reached its target", "failure": "it failed"}
# launch_blocked is not the owner's move: SquadOps retries it, and escalates if it never launches.
YOURS = {"escalated", "paused"}


def waits_for_owner(packet):
    """Whether the campaign waits for the owner. A pause Mother made herself waits for her, until the
    broker stops calling it hers (automation.OWN_PAUSE_S)."""
    control = (packet.get("automation") or {}).get("control") or {}
    return control.get("state") == "parked" or packet["campaign"]["state"] in YOURS and not packet.get("own_pause")


FINISHED_JOBS = {"done", "submitted", "cancelled", "failed", "uncertain"}
# Bump whenever fingerprint() changes. On the first poll under a new format the watcher adopts the new
# fingerprints silently instead of announcing every campaign: on 2026-11-01, changing the format
# without this re-posted eleven closed campaigns into their threads.
FINGERPRINT_FORMAT = 3


def product(project_id):
    """A product's readable name: its registry entry if there is one, else from its project ID."""
    slug = str(project_id or "").removeprefix("prj-")
    entry = ROOT / "campaigns" / "projects" / (slug + ".yaml")
    try:
        for line in entry.read_text().splitlines():
            if line.startswith("display_name:"):
                return line.split(":", 1)[1].strip().strip("'\"")
    except OSError:
        pass
    return " ".join(part.capitalize() for part in slug.replace("_", "-").split("-") if part) or "This"


def when(iso):
    """A runtime timestamp in ET, for people."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    try:
        moment = datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(ZoneInfo(ET))
    except ValueError:
        return None
    return moment.strftime("%-I:%M %p ET, %b %-d").replace("AM", "am").replace("PM", "pm")


def rows(packet):
    ledger = packet.get("ledger")
    return [row for row in ledger if isinstance(row, dict)] if isinstance(ledger, list) else []


def accepted(packet):
    # SquadOps' outcome is a record ({"verdict": "accepted", ...}); a bare string is the older shape.
    # On 2026-11-01 reading only the string counted an accepted increment as none.
    def verdict(outcome):
        return outcome.get("verdict") if isinstance(outcome, dict) else outcome
    return sum(1 for row in rows(packet) if str(verdict(row.get("outcome")) or "").startswith("accept"))


# The squad's steps inside a cycle, as a person would say them.
STEPS = {"proposal": "proposing", "framing": "planning how to build", "implementation": "building",
         "verification": "verifying", "qa": "testing", "repair": "repairing", "retry": "retrying"}


def items(packet):
    """The objective's increments in order, from the draft's "In order: a; b; c"."""
    statement = str((packet["campaign"].get("objective") or {}).get("statement") or "")
    _, found, tail = statement.rpartition("In order: ")
    return [i.strip().rstrip(".") for i in tail.split(";") if i.strip()] if found else []


def step(packet):
    """The squad's current step: the campaign's most recently started run, as (type, status)."""
    cycles = [c for c in ((packet.get("progress") or {}).get("cycles") or []) if isinstance(c, dict)]
    runs = [r for c in cycles for r in (c.get("runs") or []) if isinstance(r, dict)]
    if not runs:
        return None
    run = max(runs, key=lambda r: (r.get("started_at") or "", r.get("run_number") or 0))
    return run.get("workload_type"), run.get("status")


def doing(packet):
    """What the squad is doing now, naming the increment when the objective lists them."""
    if packet["campaign"]["state"] == "repairing":
        # Campaign 4's repair post read word for word like the build before it.
        names, n = items(packet), accepted(packet)
        subject = names[n] if n < len(names) else "the increment"
        return f"the first build of {subject} didn't pass its checks; the squad is repairing it"
    current = step(packet)
    if not current or current[0] not in STEPS:
        return None
    kind, status = current
    names = items(packet)
    n = accepted(packet)
    if kind == "proposal":
        subject = f"the next increment ({names[n]})" if n < len(names) else "the next increment"
    else:
        subject = names[n] if n < len(names) else "the approved increment"
    if status in {"completed", "succeeded"}:
        return f"the squad finished {STEPS[kind]} {subject}"
    if status in {"failed", "cancelled"}:
        return f"the squad's {kind} run for {subject} {status}"
    return f"the squad is {STEPS[kind]} {subject}"


def progress(packet):
    target = (packet["campaign"].get("objective") or {}).get("target_accepted_increments")
    text = f"{accepted(packet)} of {target} increments accepted" if target else f"{accepted(packet)} increments accepted"
    automation = packet.get("automation")
    if automation:
        used = sum(1 for job in automation.get("jobs") or [] if job.get("reserved"))
        limit = (packet.get("crew_policy") or {}).get("paid_dispatches")
        text += f"; {used} of {limit} reviews used" if limit else f"; {used} reviews used"
    return text + "."


def analysis_to_come(packet, now=None):
    """Whether a closed campaign's closing analysis is still to come. Ripley is asked three minutes
    after an abort, or at the cutoff when the crew's reviews were on hold as it closed."""
    import time
    from .automation import CLOSING_GRACE_S, in_closing_grace
    automation = packet.get("automation") or {}
    control, jobs = automation.get("control") or {}, [j for j in automation.get("jobs") or [] if j.get("kind") == "analysis"]
    if jobs:
        return any(job.get("state") not in FINISHED_JOBS for job in jobs)
    if control.get("state") == "active":
        return True
    now = time.time() if now is None else now
    return (control.get("state") == "parked" or in_closing_grace(control)) and now + 900 <= control["deadline"] + CLOSING_GRACE_S


def next_actor(packet):
    """Whose move it is: the squad, Ripley, Dallas, the owner, or nobody."""
    campaign, automation = packet["campaign"], packet.get("automation") or {}
    control = automation.get("control") or {}
    if campaign["state"] == "completed":
        if packet.get("analysis"):
            return "nobody; it has closed"
        return "Ripley, for the closing analysis" if analysis_to_come(packet) else "nobody; it has closed, with no closing analysis to come"
    if waits_for_owner(packet):
        return "you"
    if campaign["state"] == "paused":
        return "Mother"
    if campaign["state"] == "awaiting_ruling":
        pending = [job for job in automation.get("jobs") or [] if job.get("state") not in FINISHED_JOBS]
        return pending[-1]["role"].title() if pending else "Ripley"
    return "the squad"


def notice(packet, label):
    """One readable post: the campaign and what happened, where it stands, and whose move it is."""
    campaign = packet["campaign"]
    control = (packet.get("automation") or {}).get("control") or {}
    if campaign["state"] == "completed":
        what = "closed. " + OUTCOMES.get(campaign.get("outcome"), f"Its outcome is {campaign.get('outcome')}").capitalize()
    elif control.get("state") == "parked":
        from .decision_cards import plain_hold
        reason = control.get("reason")
        what = "paused for you. " + (plain_hold(reason)[:1].upper() + plain_hold(reason)[1:] if reason
                                     else "It needs a decision").rstrip(".")
    elif campaign["state"] == "paused" and not waits_for_owner(packet):
        what = "Mother has paused it, and resumes it herself"
    else:
        what = (doing(packet) if campaign["state"] not in {"awaiting_ruling", "escalated", "paused", "launch_blocked"}
                else None) or DOING.get(campaign["state"], str(campaign["state"]).replace("_", " "))
    who = next_actor(packet)
    if campaign["state"] != "completed" and running_out(packet):
        from .drafting import et
        deadline = packet["automation"]["control"]["deadline"]
        what += f". It stops at its cutoff, {et(deadline)}, in under half an hour, if it isn't answered"
    return f"{label}: {what}. {progress(packet)} Next: {who}.", who == "you"


WARN_BEFORE_CUTOFF_S = 1800


def running_out(packet, now=None):
    """A held campaign within half an hour of its cutoff: the owner's last chance to answer. On
    2026-11-01 campaign 4 sat held for 1h44m and was stopped by its cutoff with no warning."""
    import time
    control = (packet.get("automation") or {}).get("control") or {}
    deadline = control.get("deadline")
    now = time.time() if now is None else now
    return bool(waits_for_owner(packet) and isinstance(deadline, (int, float)) and 0 < deadline - now <= WARN_BEFORE_CUTOFF_S)


def fingerprint(packet):
    """Only what a person would want a new post for. Review jobs being queued or claimed are not news."""
    campaign, automation = packet["campaign"], packet.get("automation") or {}
    control = automation.get("control") or {}
    return digest({"state": campaign["state"], "outcome": campaign.get("outcome"),
                   "control": [control.get("state"), control.get("reason")], "accepted": accepted(packet),
                   "rulings": sum(1 for row in rows(packet) if row.get("ruling")),
                   "escalations": len(packet.get("escalations") or []), "analysis": bool(packet.get("analysis")),
                   "step": step(packet), "running_out": running_out(packet),
                   # Named only when it holds, so no other campaign's fingerprint changes.
                   **({"own_pause": True} if packet.get("own_pause") else {})})


MOST_BYTES = 60000  # A report over this gives shorter reasons. The relay takes messages of up to 512 KB.


def report(packet, facts, label):
    """The closing record: what happened in plain words, then every ruling, cycle and number."""
    from .closing import sections, text, words
    campaign = packet["campaign"]
    objective = campaign.get("objective") or {}
    started, closed = when(campaign.get("created_at")), when(campaign.get("updated_at"))
    lines = [f"# {label}: closed", "",
             f"**Outcome:** {OUTCOMES.get(campaign.get('outcome'), str(campaign.get('outcome')))}.",
             f"**Goal:** {objective.get('statement') or 'not stated'}."]
    if started and closed:
        lines.append(f"**Ran:** {started} to {closed}.")
    if facts["ended"] and facts["ended"]["reason"]:
        cause = facts["ended"].get("cause")
        lines.append(f"**Why it ended:** {text(facts['ended']['reason']).rstrip('.')}" + (f" ({text(words(cause))})." if cause else "."))
    lines.append(f"**Progress:** {progress(packet)}")
    analysis = packet.get("analysis")
    lines += ["", "## Ripley's closing analysis", "", analysis["analysis"] if analysis else no_analysis(packet)]
    if analysis:
        lines += judged(analysis, packet)
    full = "\n".join(lines + sections(facts)) + "\n"
    return full if len(full.encode()) <= MOST_BYTES else "\n".join(lines + sections(facts, 200)) + "\n"


def no_analysis(packet):
    if not analysis_to_come(packet):
        return "There is none, and none is to come."
    control = (packet.get("automation") or {}).get("control") or {}
    if control.get("state") == "parked":
        from .drafting import et
        return (f"Pending. The crew's reviews were on hold when it closed, so Ripley is asked at its cutoff, {et(control['deadline'])}. "
                "Her analysis will be added here.")
    return "Pending. Ripley's analysis will be added here when it is done."


def judged(analysis, packet):
    """What Ripley says went wrong, each with the records she read it from, and what the run doesn't show."""
    from .closing import text
    rows = {r["entry_id"]: f"row {r['seq']}" for r in packet.get("log") or [] if isinstance(r, dict) and r.get("entry_id")}
    lines = []
    if "went_wrong" in analysis:
        lines += ["", "### What went wrong, and what she recommends", ""]
        lines += [f"{n}. {text(w['what'])} **Recommended:** {text(w['recommendation'])} "
                  f"(read from {', '.join(rows.get(e) or f'`{e}`' for e in w['evidence'])})"
                  for n, w in enumerate(analysis["went_wrong"], 1)] or ["She names nothing."]
    if "not_shown" in analysis:
        lines += ["", "### What this run doesn't show", ""]
        lines += [f"- {text(line)}" for line in analysis["not_shown"]] or ["She names nothing."]
    return lines


def labels(packets):
    """'ShelfNote campaign 2': the product, and the campaign's order among that product's campaigns."""
    by_product = {}
    for cid, packet in packets.items():
        by_product.setdefault(packet["campaign"].get("project_id"), []).append(
            (packet["campaign"].get("created_at") or "", cid))
    names = {}
    for project, rows in by_product.items():
        for number, (_created, cid) in enumerate(sorted(rows), 1):
            names[cid] = f"{product(project)} campaign {number}"
    return names


RECENT_CLOSED = 5
KEEP_OPEN_S = 86400


def canvas(packets, names):
    """The campaigns channel's canvas: every running campaign and the last few closed, at a glance.
    Built only from campaign records, never from model text. The thread is still where things are
    discussed and decided; this is the summary view."""
    from .drafting import et, shown
    running, closed = [], []
    for cid, packet in packets.items():
        campaign = packet["campaign"]
        (closed if campaign["state"] == "completed" else running).append((campaign.get("created_at") or "", cid, packet))
    lines = ["# Campaigns", "", "_Kept current by Mother's campaign controller from the campaign records._", ""]
    lines += ["## Running", ""]
    if not running:
        lines += ["Nothing is running. Ask Mother for a campaign in a new thread here.", ""]
    for _, cid, packet in sorted(running):
        text, yours = notice(packet, names[cid])
        label, _, rest = text.partition(": ")
        control = (packet.get("automation") or {}).get("control") or {}
        cutoff = control.get("deadline")
        # Escaped: the canvas renders Markdown, and goal items are crew-written (review of #48).
        lines.append(f"- **{label}**: {shown(rest)}" + (f" Cutoff {et(cutoff)}." if isinstance(cutoff, (int, float)) else "")
                     + (" **Waiting for you:** reply on the decision card in its thread." if yours else ""))
    lines += ["", "## Recently closed", ""]
    for _, cid, packet in sorted(closed, reverse=True)[:RECENT_CLOSED]:
        campaign = packet["campaign"]
        outcome = OUTCOMES.get(campaign.get("outcome"), str(campaign.get("outcome") or "closed"))
        lines.append(f"- **{names[cid]}**, closed {when(campaign.get('updated_at'))}: {shown(outcome)}. {progress(packet)}")
    if not closed:
        lines.append("None yet.")
    return "\n".join(lines) + "\n"


def mention(whom, keys):
    """The CLI's words to mention somebody: the owner (True) when it is their move, which starts no turn and makes Desktop
    notify them. Of the crew only Brett and Lambert, about a deployment: their model is local, and a paid role's turn would
    cost."""
    return ["--mention", keys[{True: "owner", "brett": "brett", "lambert": "lambert"}[whom]]] if whom else []


UNREAD_DEPLOY = 30  # polls. A deploy restarts SquadOps's sign-in server, so a few minutes unread are usual.
UNANSWERED = 5  # polls in which SquadOps's list was read and doesn't have the request.
STILL_HELD = 3  # polls. SquadOps writes a refusal down first, and gives its box back a moment later.


def told_reason(said):
    """SquadOps's own words, as a sentence to follow another."""
    from .drafting import shown
    said = shown(str(said or ""))[:400].rstrip(". ")
    return f" {said}." if said else ""


def deploy_notice(item, record, current):
    """What to tell about a deployment the crew asked for, as (what it is, text, whom to wake), or None.

    The local roles can't wait for one: their turns end, and nothing else wakes them. Posts here are signed with Mother's
    key, and a harness ignores what its own role posts. So Brett is the one who is woken, and passes a failure on to her.
    """
    from .drafting import shown
    what, state, short = item["action"], record["state"], f"`{item['revision'][:9]}`"
    if state == "verified":
        # Brett had that in his own answer, unless it got lost or somebody else verified it.
        return state, f"**SquadOps {what} verified:** {short}, and everything read of it matched. Next: nobody, it is done.", False
    why = told_reason(record.get("said"))
    if state == "refused":
        # By a check that SquadOps makes after it has answered, such as the one for the models a revision needs.
        told = f"**SquadOps {what} refused:** {short}.{why} Nothing in service changed"
        if what == "rollback":  # Today SquadOps refuses one only in its answer, which Mother reads herself.
            return state, (f"{told}, so what it was to replace still stands. Brett, tell Mother: another one is hers to ask for. "
                           "Next: Brett."), "brett"
        return state, (f"{told}, so there is nothing to roll back. Lambert, read `campaignctl deploy-record`, record "
                       f"`{item['record']}`, and say here what it needs, and from whom. Next: Lambert."), "lambert"
    if state == "interrupted" or state == "failed" and what == "rollback":
        return state, f"@jladd **SquadOps {what} {state}:** {short}.{why} Recovering from that is yours. Next: you.", True
    if current.get("recovery_overdue") and current.get("act_on") == item["record"]:
        # Once for each state: a slow step that the owner heard of says nothing of a failure that nobody acts on later.
        return "overdue:" + state, (f"@jladd **SquadOps {what} overdue:** {short} is {shown(state.replace('_', ' '))}, past the time "
                           "SquadOps gives it. Next: you."), True
    if state == "waiting_for_verification":
        done = "is running" if what == "deploy" else "is back"
        return state, (f"**SquadOps {what} finished:** {short} {done}, not verified yet. Brett, ask for that with `campaignctl "
                       f"deploy-verify`, record `{item['record']}`, and say here what it reads. If it doesn't match, tell Mother. "
                       "Next: Brett."), "brett"
    if state == "not_matched":  # Brett had that in his own answer too, unless it got lost.
        return state, (f"**SquadOps {what} not matched:** {short} was verified, and something doesn't match. Brett, read `campaignctl "
                       f"deploy-record`, record `{item['record']}`, and tell Mother what: a rollback is hers to ask for. Next: Brett."), "brett"
    if state == "failed":
        return state, (f"**SquadOps deploy failed:** {short}.{why} Brett, read `campaignctl deploy-record`, record "
                       f"`{item['record']}`, and tell Mother what failed: a rollback is hers to ask for. Next: Brett."), "brett"
    return None


def unheard_notice(item):
    """A refusal that its role never confirmed reading, as (text, whom to wake)."""
    by, verifies = item["caller"].capitalize(), item["action"] == "verification"
    about = f"`{item['about'] if verifies else item['about'][:9]}`"
    text = (f"**SquadOps {item['action']}, answer not read:** {by} asked for it, for {about}, and the call ended before this could be "
            f"read:{told_reason(item['said'])} " + ("" if verifies else "Nothing began. "))
    if item["caller"] == "mother":
        return text + "Brett, tell Mother: what comes next is hers to ask for. Next: Brett.", "brett"
    return text + f"{by}, go on from there. Next: {by}.", item["caller"]  # Brett or Lambert, whose model is local


class Watcher:
    def __init__(self, db, rpc, publish, publish_report, publish_canvas=None):
        self.db, self.rpc, self.publish, self.publish_report = db, rpc, publish, publish_report
        self.publish_canvas = publish_canvas
        db.execute("CREATE TABLE IF NOT EXISTS watched(id TEXT PRIMARY KEY, fingerprint TEXT, failures INTEGER, report TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS watcher_meta(key TEXT PRIMARY KEY, value TEXT)")
        row = db.execute("SELECT value FROM watcher_meta WHERE key='fingerprint_format'").fetchone()
        has_history = db.execute("SELECT count(*) FROM watched").fetchone()[0] > 0
        # Old history under another format: adopt silently. A fresh watcher announces as before.
        self.adopting = has_history and (row is None or row[0] != str(FINGERPRINT_FORMAT))
        db.commit()

    def poll(self):
        tracked = self.rpc({"command": "tracked", "args": {}})
        packets, unread = {}, {}
        for item in tracked:
            try:
                packets[item["id"]] = self.rpc({"command": "packet", "args": {"campaign": item["id"]}})
                if packets[item["id"]]["campaign"]["state"] != "completed":
                    # The squad's step inside a cycle (framing, building, ...). Optional: a failed read
                    # only means a coarser post.
                    try:
                        packets[item["id"]]["progress"] = self.rpc({"command": "progress", "args": {"campaign": item["id"]}})
                    except Exception:
                        pass
            except Exception as error:
                unread[item["id"]] = error
        names, closed = self.known(tracked, packets)
        for item in tracked:
            cid = item["id"]
            old = self.db.execute("SELECT fingerprint,failures,report FROM watched WHERE id=?", (cid,)).fetchone()
            previous, failures, posted = old if old else (None, 0, None)
            recording = False
            try:
                if cid in unread:
                    raise unread[cid]
                packet = packets[cid]
                campaign = packet["campaign"]
                if campaign["state"] == "awaiting_ruling":
                    self.rpc({"command": "open-window", "args": {"campaign": cid}})
                current = fingerprint(packet)
                if self.adopting:
                    self.db.execute("INSERT OR REPLACE INTO watched VALUES(?,?,?,?)", (cid, current, 0, posted))
                    self.db.commit()
                    continue
                if campaign["state"] == "completed" and (not posted or current != previous or self.unfinished(cid)):
                    recording = True
                    facts = self.rpc({"command": "closing", "args": {"campaign": cid}})
                    page = report(packet, facts, names[cid])
                    if self.unfinished(cid) != digest(page):
                        # Stable NIP-23 name makes a retry update the same post after a crash.
                        posted = self.publish_report(cid, page, names[cid])
                    self.keep_open(cid, campaign, facts, page)
                    recording = False
                if current != previous:
                    text, yours = notice(packet, names[cid])
                    if yours:
                        text = "@jladd " + text
                    if posted and campaign["state"] == "completed":
                        text += " The closing record is in this channel's notes."
                    self.publish(item, text, yours)
                self.db.execute("INSERT OR REPLACE INTO watched VALUES(?,?,?,?)", (cid, current, 0, posted))
            except Exception:
                failures += 1
                if failures == 3 and recording:
                    # It was read, and it has closed. That is told, once, whatever stops its record.
                    self.publish(item, "@jladd " + notice(packet, names[cid])[0] + " I couldn't put its closing record together three "
                                       "times in a row, so it isn't in this channel's notes yet. I keep trying.", True)
                    previous = current
                elif failures == 3 and cid not in closed:
                    self.publish(item, f"@jladd I couldn't read the state of {names[cid]} three times in a row, so nothing is "
                                       "assumed about whether it is still working. Next: you.", True)
                self.db.execute("INSERT OR REPLACE INTO watched VALUES(?,?,?,?)", (cid, previous, failures, posted))
            self.db.commit()
        if self.adopting:
            self.db.execute("INSERT OR REPLACE INTO watcher_meta VALUES('fingerprint_format',?)", (str(FINGERPRINT_FORMAT),))
            self.db.commit()
            self.adopting = False
        self.refresh_canvas(tracked, packets, names)

    def tell_deploy(self):
        """Each thing about a deployment the crew asked for is told once, in the thread of its request.

        Two are followed: the newest that isn't over, and the one that SquadOps says waits for somebody, should that be
        another. What can't be posted is tried again at the next poll, and keeps nothing else from being told.
        """
        failed = []
        for tell in (self.tell_unanswered, self.tell_followed):
            try:
                tell(failed)
            except Exception as error:
                failed.append(error)
        if failed:
            raise failed[0]

    def remembered(self, key, fresh):
        row = self.db.execute("SELECT value FROM watcher_meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else fresh

    def remember(self, key, was):
        self.db.execute("INSERT OR REPLACE INTO watcher_meta VALUES(?,?)", (key, json.dumps(was)))
        self.db.commit()

    def tell_unanswered(self, failed):
        """A request that SquadOps has is followed from here on. About any other, the owner is asked: its role's turn has ended."""
        answer = self.rpc({"command": "deploy-unanswered", "args": {}})
        for item in answer["requests"]:
            key = f"deploy-request:{item['id']}:{item['sent']}"  # sent again, it is waited for again
            was = self.remembered(key, {"told": [], "missing": 0, "unsure": 0, "unread": 0})
            kind = "unread" if not answer["read"] else "unsure" if item["unsure"] else "missing"
            was[kind] += 1
            what, by = f"**SquadOps {item['action']} without an answer:** `{item['revision'][:9]}`", item["by"].capitalize()
            again = f"Sending it again is {by}'s, with the same request id. Next: you."
            try:
                if was[kind] >= (UNREAD_DEPLOY if kind == "unread" else UNANSWERED) and kind not in was["told"]:
                    self.publish(item, f"@jladd {what}. " + (
                        f"For {UNREAD_DEPLOY} minutes I couldn't read whether {by}'s request arrived, so nothing is assumed. Next: you."
                        if kind == "unread" else
                        f"SquadOps has `{item['unsure']}`, and I can't tell whether {by}'s request made it or another one did. I follow "
                        f"it if it began, and assume nothing about this request. {again}" if kind == "unsure" else
                        f"{by} sent it {item['attempts']} times. SquadOps refused {item['refused']}:{told_reason(item['said'])} The rest isn't in "
                        f"its list after {UNANSWERED} minutes, so nothing began. {again}" if item["refused"] else
                        f"{by}'s request isn't in SquadOps's list after {UNANSWERED} minutes, so nothing began. {again}"), True)
                    was["told"].append(kind)
                self.remember(key, was)
            except Exception as error:
                failed.append(error)
        for item in answer["unheard"]:
            key = f"deploy-unheard:{item['id']}:{item['at']}"
            try:
                if not self.remembered(key, False):
                    self.publish(item, *unheard_notice(item))
                    self.remember(key, True)
            except Exception as error:
                failed.append(error)

    def tell_followed(self, failed):
        followed = []
        for item in self.rpc({"command": "deploy-tracked", "args": {}}):
            was = self.remembered("deploy:" + item["record"], {"told": [], "unread": 0})
            if was.get("over") == "verified":
                break  # Whatever came before it is settled.
            if not was.get("over"):
                followed.append((item, was))
        if not followed:
            return
        try:
            current = self.rpc({"command": "deploy-current", "args": {}})
        except Exception:
            current = None
        for item, was in followed:
            if item is not followed[0][0] and (current is None or item["record"] != current.get("act_on")):
                continue
            try:
                record = current and self.rpc({"command": "deploy-record", "args": {"record": item["record"]}})
            except Exception:
                record = None
            try:
                if record is None:
                    was["unread"] += 1
                    if was["unread"] == UNREAD_DEPLOY:
                        self.publish(item, f"@jladd **SquadOps {item['action']} unread:** I couldn't read how `{item['revision'][:9]}` is "
                                           f"doing for {UNREAD_DEPLOY} minutes, so nothing is assumed. Next: you.", True)
                else:
                    self.tell_record(item, was, record, current)
                # Only now, so that what couldn't be posted is told at the next poll.
                self.remember("deploy:" + item["record"], was)
            except Exception as error:
                failed.append(error)

    def tell_record(self, item, was, record, current):
        state = record["state"]
        # Over, and not let go: the runtime was away when SquadOps gave its box back. It never calls that overdue.
        over = state in {"verified", "refused"}
        held = over and item["record"] in (current.get("act_on"), current.get("box_held_by"))
        was["held"] = was.get("held", 0) + 1 if held else 0
        was["unread"], was["over"] = 0, state if over and not held else None
        told = deploy_notice(item, record, current)
        if told and told[0] not in (*was["told"], item["heard"]):
            self.publish(item, told[1], told[2])
            was["told"].append(told[0])
        elif was["held"] >= STILL_HELD and "held" not in was["told"]:
            self.publish(item, f"@jladd **SquadOps still holds its box** for the {item['action']} of `{item['revision'][:9]}` that " + (
                "it refused, so no Campaign can start. Next: you." if state == "refused" else
                "is verified, so no Campaign can start. When Brett asks for that verification once more, under a new request id, SquadOps "
                "tries again to give it back. Next: you."), True)
            was["told"].append("held")

    def known(self, tracked, packets):
        """Every tracked campaign's name, and which of them have closed, read now or remembered.

        A campaign that can't be read is still named, and one that had closed is no news. On 2026-12-27 SquadOps was
        away for three minutes, and the owner got 15 posts about "this campaign", every one of them closed.
        """
        names = labels(packets)
        if len(packets) < len(tracked):
            # Numbers count a product's campaigns in order, so they are right only when all were read.
            names = {item["id"]: f"the campaign {item.get('definition') or item['id']}" for item in tracked}
        closed = {cid for cid, packet in packets.items() if packet["campaign"]["state"] == "completed"}
        for item in tracked:
            cid = item["id"]
            row = self.db.execute("SELECT value FROM watcher_meta WHERE key=?", ("known:" + cid,)).fetchone()
            was = json.loads(row[0]) if row else {}
            if len(packets) < len(tracked):
                names[cid] = was.get("name") or names[cid]
            if cid not in packets and was.get("closed"):
                closed.add(cid)
            now = {"name": names[cid] if len(packets) == len(tracked) else was.get("name"), "closed": cid in closed}
            if now != was:
                self.db.execute("INSERT OR REPLACE INTO watcher_meta VALUES(?,?)", ("known:" + cid, json.dumps(now)))
        self.db.commit()
        return names, closed

    def unfinished(self, cid):
        """The digest of a published report that still lacked a part, or None."""
        row = self.db.execute("SELECT value FROM watcher_meta WHERE key=?", ("closing:" + cid,)).fetchone()
        return row and row[0]

    def keep_open(self, cid, campaign, facts, page):
        """A report that lacks a part is read again at every poll for a day, and published again only
        when it says something new. An aborted cycle takes a while to stop, and its numbers move."""
        from .closing import waited
        if facts["missing"] and waited(campaign["updated_at"], self.now()) < KEEP_OPEN_S:
            self.db.execute("INSERT OR REPLACE INTO watcher_meta VALUES(?,?)", ("closing:" + cid, digest(page)))
        else:
            self.db.execute("DELETE FROM watcher_meta WHERE key=?", ("closing:" + cid,))

    @staticmethod
    def now():
        from datetime import datetime, timezone
        return datetime.now(timezone.utc).isoformat()

    def refresh_canvas(self, tracked, packets, names):
        """Republish the campaigns canvas only when what it says changed. Best effort: a canvas that
        can't be published never stops the thread posts."""
        if not self.publish_canvas or not packets:
            return
        channels = {item["channel"] for item in tracked if item["id"] in packets}
        for channel in sorted(channels):
            ids = {item["id"] for item in tracked if item["channel"] == channel}
            page = canvas({cid: p for cid, p in packets.items() if cid in ids}, names)
            key, sha = "canvas:" + channel, digest(page)
            old = self.db.execute("SELECT value FROM watcher_meta WHERE key=?", (key,)).fetchone()
            if old and old[0] == sha:
                continue
            try:
                self.publish_canvas(channel, page)
            except Exception:
                continue
            self.db.execute("INSERT OR REPLACE INTO watcher_meta VALUES(?,?)", (key, sha))
            self.db.commit()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--state", default="/var/lib/nostromo-campaign-watch/watch.sqlite3")
    # Every minute: the owner watches the thread, and a poll is cheap and calls no model.
    p.add_argument("--interval", type=int, default=60)
    p.add_argument("--once", action="store_true")
    args = p.parse_args()
    if args.interval < 30:
        p.error("interval must be at least 30 seconds")
    env = dict(os.environ)
    env["BUZZ_RELAY_URL"] = "wss://nostromo.backspring.xyz"
    env["BUZZ_PRIVATE_KEY"] = (Path.home()/".config/nostromo/secrets/buzz.key").read_text().strip()
    config = json.loads(Path("/etc/nostromo/campaign-broker.json").read_text())
    env["BUZZ_AUTH_TAG"] = config["watcher_auth_tag"]
    buzz = "/opt/nostromo/runtime/bin/buzz"

    def run(command, content):
        result = subprocess.run([buzz, *command, "--content", "-"], input=content,
                                text=True, capture_output=True, env=env, timeout=30)
        if result.returncode:
            raise RuntimeError("Buzz publication failed")
        return publication_result(command, result.stdout)

    def publish(item, text, whom=False):
        return run(["messages", "send", "--channel", item["channel"], "--reply-to", item["thread"],
                    *mention(whom, config["public_keys"])], text)

    def publish_report(cid, text, label):
        name = "closing-" + cid
        result = run(["notes", "set", "--name", name, "--title", label + ": closing record"], text)
        expected = "30023:" + helpers_pubkey(env["BUZZ_PRIVATE_KEY"]) + ":" + name
        if result["coordinate"] != expected:
            raise RuntimeError("Buzz note was published under an unexpected coordinate")
        return expected

    def publish_canvas(channel, page):
        # canvas set prints no publication receipt, so only its exit status is checked.
        result = subprocess.run([buzz, "canvas", "set", "--channel", channel, "--content", "-"], input=page,
                                text=True, capture_output=True, env=env, timeout=30)
        if result.returncode:
            raise RuntimeError("Buzz canvas publication failed")

    db = sqlite3.connect(args.state)
    watcher = Watcher(db, call, publish, publish_report, publish_canvas)
    while True:
        try:
            watcher.poll()
        except Exception:
            print("campaign watcher: source unavailable; retrying at the next scheduled observation", flush=True)
        try:
            watcher.tell_deploy()
        except Exception:
            print("campaign watcher: a deployment wasn't told; retrying at the next scheduled observation", flush=True)
        if args.once:
            break
        time.sleep(args.interval)


def helpers_pubkey(key):
    from .decisions import helpers
    return helpers().xonly_pubkey(key)


if __name__ == "__main__":
    main()
