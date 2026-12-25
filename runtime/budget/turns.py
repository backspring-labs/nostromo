"""What a role's open turn has cost so far, read from its harness's own session logs. Used by turn-limit.

A role under a limit runs one turn at a time (launch-role.sh), so every call since the turn began is the
turn's, whichever log has it. That includes the calls of helper agents, which have logs of their own.
"""
import os

from runtime.budget.calls import LOGS, changed, claude_calls, codex_calls, cost, epoch, lines

# How Claude Code ends an answer. After anything else, such as a tool call, more of the turn is to come.
ENDS = ("end_turn", "stop_sequence", "refusal")
WHATEVER_ITS_AGE = 0  # for lines(): a last line in pieces is one call at most, and no reason to stop a role


def codex_marks(path):
    """("began" or "ended", time) for each turn in one Codex log."""
    for number, record in enumerate(lines(path, WHATEVER_ITS_AGE)):
        payload = record.get("payload")
        kind = payload.get("type") if isinstance(payload, dict) else None
        if number == 0 and record.get("type") == "session_meta" and payload.get("parent_thread_id"):
            return  # a helper agent's log, which begins with a copy of its parent's turns
        if record.get("type") == "event_msg" and kind == "task_started":
            yield "began", epoch(record["timestamp"])
        elif record.get("type") == "event_msg" and kind in ("task_complete", "turn_aborted"):
            yield "ended", epoch(record["timestamp"])


def claude_marks(path):
    """The same for one Claude Code log, which has no marks of its own.

    A turn begins with a message from Buzz (source "sdk") when the answer before it was finished. One that
    comes while the turn works is part of it, though the log writes it in the same way."""
    if os.path.basename(os.path.dirname(path)) == "subagents":
        return
    finished = True
    for record in lines(path, WHATEVER_ITS_AGE):
        message = record.get("message")
        if record.get("isSidechain") or not isinstance(message, dict):
            continue
        if record.get("type") == "assistant":
            finished = message.get("stop_reason") in ENDS
            if finished:
                yield "ended", epoch(record["timestamp"])
        elif record.get("type") == "user" and record.get("promptSource") == "sdk":
            if finished:
                yield "began", epoch(record["timestamp"])
        elif record.get("type") == "user" and interrupted(message.get("content")):
            finished = True
            yield "ended", epoch(record["timestamp"])


def interrupted(content):
    """Whether Claude Code wrote this in the owner's place, when a turn was cancelled."""
    blocks = content if isinstance(content, list) else [{"text": content}]
    return any(isinstance(b, dict) and str(b.get("text", "")).startswith("[Request interrupted by user") for b in blocks)


def open_turn(harness, model, home, since, price):
    """(when the last turn began, what it has cost, whether it still runs), from the logs that changed since.

    It still runs if a call came after the last end of an answer. A Claude turn that waits for a helper agent
    has finished an answer, and goes on when the helper has."""
    began = ended = since
    calls = {}
    for path in changed(home, LOGS[harness], since):
        for mark, at in (codex_marks if harness == "codex-acp" else claude_marks)(path):
            if mark == "began":
                began = max(began, at)
            else:
                ended = max(ended, at)
        session = os.path.basename(path)
        for key, at, call in (codex_calls(path, session, model, WHATEVER_ITS_AGE) if harness == "codex-acp"
                              else claude_calls(path, WHATEVER_ITS_AGE)):
            calls[key] = at, call
    turn = [(at, cost(call, price(call["model"]))) for at, call in calls.values() if at >= began]
    return began, sum(usd for _, usd in turn), any(at > ended for at, _ in turn)
