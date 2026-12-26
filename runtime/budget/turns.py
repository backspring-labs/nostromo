"""What a role's open turn has cost so far, read from its harness's own session logs. Used by turn-limit.

A role under a limit runs one turn at a time (launch-role.sh), so every call since the turn began is the
turn's, whichever log has it. That includes the calls of helper agents, which have logs of their own.

A turn is over when the role's own answer is finished and no helper agent works any more. A message that comes
before that belongs to it. Both harnesses let a helper go on after the answer: Claude Code keeps the turn open
for it, while Codex calls the turn complete, and even a cancelled turn leaves its helper working.
"""
import os

from runtime.budget.calls import LOGS, changed, claude_calls, codex_calls, cost, epoch, lines

# How Claude Code ends an answer. After anything else, such as a tool call, more of the turn is to come.
ENDS = ("end_turn", "stop_sequence", "refusal")
# What it writes when a turn or a helper agent is cancelled, as the whole of a record of its own.
CANCELLED = ("[Request interrupted by user]", "[Request interrupted by user for tool use]")
WHATEVER_ITS_AGE = 0  # for lines(): a last line in pieces is one call at most, and no reason to stop a role


def codex_marks(records):
    """(time, "message", "works" or "rests") from one Codex log. A helper agent's log begins with a copy of its
    parent's marks, all from the moment that the helper began, and its own come after them."""
    for record in records:
        payload = record.get("payload")
        if record.get("type") != "event_msg" or not isinstance(payload, dict):
            continue
        at = epoch(record["timestamp"])
        if payload.get("type") == "task_started":
            yield at, "rests"  # whatever the log says before it: Codex starts a turn only after the last one
            yield at, "message"
        elif payload.get("type") in ("task_complete", "turn_aborted"):
            yield at, "rests"


def claude_marks(records):
    """The same from one Claude Code log, which has no marks of its own. A message from Buzz has the source
    "sdk", and the report of a helper agent, which Claude Code answers by itself, has "system"."""
    for record in records:
        message = record.get("message")
        if record.get("type") not in ("assistant", "user") or not isinstance(message, dict):
            continue
        at = epoch(record["timestamp"])
        if message.get("stop_reason") in ENDS or cancelled(record):
            yield at, "rests"
        else:
            yield at, "message" if record.get("promptSource") == "sdk" else "works"


def cancelled(record):
    """Whether Claude Code wrote this record itself, in the owner's place, when a turn was cancelled. A message has
    a source, whatever its words are, and what the model says is no user record."""
    return (record["type"] == "user" and not record.get("promptSource")
            and record["message"].get("content") in [[{"type": "text", "text": text}] for text in CANCELLED])


def in_order(logs, helpers):
    """The marks of every log as one story, from (path, marks) pairs. Each log's own order stays.

    Two logs can have marks of the same millisecond, and nothing in them says which came first. Then what ends
    comes before what begins: a message in the very moment that a helper ends begins a new turn, so nobody's turn
    is stopped for the cost of the one before. If the message did come first, the count starts again once too
    early. And a session's marks come before a helper's, so work that begins with a message is that message's."""
    moments = {}
    for path, marks in logs:
        for at, mark in marks:
            moments.setdefault(at, {}).setdefault(path, []).append(mark)
    for at in sorted(moments):
        for path, marks in sorted(moments[at].items(), key=lambda log: (log[1][-1] != "rests", log[0] in helpers)):
            for mark in marks:
                yield at, path, mark


def is_helper(path, records):
    """Whether a helper agent wrote this log, in either harness."""
    first = records[0].get("payload") if records else None
    return os.path.basename(os.path.dirname(path)) == "subagents" or bool(
        isinstance(first, dict) and records[0].get("type") == "session_meta" and first.get("parent_thread_id"))


def open_turn(harness, model, home, since, price):
    """(when the last turn began, what it has cost, whether it still runs), from the logs that changed since.

    Each log is read once, so that its marks and its costs are of the same moment."""
    calls, marks, helpers = {}, [], set()
    for path in changed(home, LOGS[harness], since):
        records = list(lines(path, WHATEVER_ITS_AGE))
        if is_helper(path, records):
            helpers.add(path)
        read, found = ((codex_marks, codex_calls(records, os.path.basename(path), model)) if harness == "codex-acp"
                       else (claude_marks, claude_calls(records)))
        marks.append((path, list(read(records))))
        for key, at, call in found:
            calls[key] = at, call
    began = over = since
    working = set()
    for at, path, mark in in_order(marks, helpers):
        if mark == "rests":
            working.discard(path)
            if not working:
                over = at
            continue
        if mark == "message" and path not in helpers:
            # One turn at a time: a session that still seems to work was cut off if another one gets a message.
            working = {other for other in working if other in helpers or other == path}
            if not working:
                began = max(began, at)
        working.add(path)
    # An answer that came in the very moment that the turn begins is still the one before's.
    turn = [(at, cost(call, price(call["model"]))) for at, call in calls.values() if at > began]
    return began, sum(usd for _, usd in turn), any(at > over for at, _ in turn)
