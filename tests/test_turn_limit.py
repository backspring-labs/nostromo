"""turn-limit: a metered role's turn is stopped once it costs more than its limit, and no other turn is.

The log lines have the shape that the pinned harnesses wrote on 2026-12-24 against a stand-in for the
providers: codex-acp 1.12.0 (Codex 0.154.0) and claude-agent-acp 0.81.2 (Claude Code 2.1.280). On 2026-12-28
claude-agent-acp 0.120.1 (Claude Code 2.1.355) was tried the same way, and its logs have the same shape.
"""
import importlib.machinery
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "infrastructure/spark/bin"
_loader = importlib.machinery.SourceFileLoader("turn_limit", str(BIN / "turn-limit"))
_spec = importlib.util.spec_from_loader("turn_limit", _loader)
tl = importlib.util.module_from_spec(_spec)
_loader.exec_module(tl)
from runtime.budget import turns  # noqa: E402
from runtime.budget.calls import UnreadableLog  # noqa: E402
from runtime.budget.turns import open_turn  # noqa: E402

T0 = 1798165000.0
GPT, OPUS = "gpt-5.6-sol", "claude-opus-5-5"
A_DOLLAR = {"input": 1.0, "cached_input": 1.0, "cache_write": 1.0, "output": 1.0}  # a million tokens of any kind
SESSION = "01a2aafa-d2d2-7eb0-a5ac-5109da0bfd14"


def stamp(at):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + f".{round(at % 1 * 1000):03d}Z"


class Codex:
    """One Codex log. Every call costs a dollar."""
    harness, model = "codex-acp", GPT

    def __init__(self, home, name="a", parent=None):
        self.path = home / f".codex/sessions/2026/12/24/rollout-{name}.jsonl"
        self.total = 0
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.write(T0, "session_meta", {"id": name, "parent_thread_id": parent})

    def write(self, at, kind, payload):
        with open(self.path, "a") as log:
            log.write(json.dumps({"timestamp": stamp(at), "type": kind, "payload": payload}) + "\n")
        os.utime(self.path, (at, at))

    def begin(self, at):
        self.write(at, "event_msg", {"type": "task_started", "turn_id": "t"})

    def call(self, at, last=False, model=None):
        if model:
            self.write(at, "turn_context", {"model": model})
        self.total += 1_000_000
        usage = {"input_tokens": 900_000, "cached_input_tokens": 0, "output_tokens": 100_000}
        self.write(at, "event_msg", {"type": "token_count", "info": {
            "last_token_usage": usage, "total_token_usage": {"total_tokens": self.total}}})
        if last:
            self.write(at + 0.005, "event_msg", {"type": "task_complete", "turn_id": "t"})

    def cancel(self, at):
        self.write(at, "event_msg", {"type": "turn_aborted", "reason": "interrupted"})

    def message(self, at):
        self.write(at, "response_item", {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "more"}]})

    def helper(self, at=T0 + 12.5):
        """A helper agent's log: its own first line, then a copy of its parent's turns, all from its own beginning."""
        log = Codex(self.path.parents[5], self.path.stem[8:] + "-helper", parent=self.path.stem[8:])
        log.write(at, "session_meta", {"id": self.path.stem[8:]})
        for kind in ("task_started", "task_complete", "task_started", "task_started"):
            log.write(at, "event_msg", {"type": kind})
        return log


class Claude:
    """One Claude Code log. Every call costs a dollar."""
    harness, model = "claude-agent-acp", OPUS

    def __init__(self, home, name=SESSION, folder=""):
        self.path = home / ".claude/projects/-home-ripley-src-squad-ops" / folder / f"{name}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.calls = 0

    def write(self, at, kind, **rest):
        with open(self.path, "a") as log:
            log.write(json.dumps({"timestamp": stamp(at), "type": kind, **rest}) + "\n")
        os.utime(self.path, (at, at))

    def begin(self, at, source="sdk"):
        self.write(at, "queue-operation", operation="enqueue")
        self.write(at, "queue-operation", operation="dequeue")
        self.write(at, "user", promptSource=source, message={"role": "user", "content": [{"type": "text", "text": "hello"}]})

    message = begin  # one that comes while a turn works looks just like one that begins it

    def call(self, at, last=False, stop=None, model=OPUS):
        self.calls += 1
        mid, stop = f"msg_{self.path.stem}_{self.calls}", stop or ("end_turn" if last else "tool_use")
        for block in ("thinking", "text" if last else "tool_use"):  # one line for each block, with the same usage
            self.write(at, "assistant", message={
                "id": mid, "model": model, "stop_reason": stop, "content": [{"type": block}],
                "usage": {"input_tokens": 900_000, "output_tokens": 100_000}})
        if not last:
            self.write(at + 0.5, "user", message={"role": "user", "content": [{"type": "tool_result", "content": "ok"}]})

    def cancel(self, at, text="[Request interrupted by user for tool use]"):
        self.write(at, "user", message={"role": "user", "content": [{"type": "text", "text": text}]})

    def helper(self, at=T0 + 12.5, name="agent-a0d3"):
        log = Claude(self.path.parents[3], name, f"{self.path.stem}/subagents")
        log.write(at, "user", message={"role": "user", "content": "help with this"})
        return log

    def report(self, at):
        """Claude Code tells the agent that its helper is done, and the agent answers."""
        self.write(at, "queue-operation", operation="enqueue", content="<task-notification>")
        self.write(at, "user", promptSource="system", message={"role": "user", "content": [{"type": "text", "text": "done"}]})


@pytest.fixture(params=[Codex, Claude], ids=["codex", "claude"])
def log(request, tmp_path):
    return request.param(tmp_path)


def turn(log, home, since=T0, price=lambda model: A_DOLLAR):
    began, usd, running = open_turn(log.harness, log.model, home, since, price)
    return began - T0, round(usd, 6), running


# ---- what the open turn has cost -------------------------------------------------------------

def test_a_turn_is_counted_while_it_runs(log, tmp_path):
    log.begin(T0 + 10)
    assert turn(log, tmp_path) == (10, 0, False)
    log.call(T0 + 12)
    log.call(T0 + 14)
    assert turn(log, tmp_path) == (10, 2, True)


def test_a_finished_turn_has_nothing_left_to_stop(log, tmp_path):
    log.begin(T0 + 10)
    log.call(T0 + 12)
    log.call(T0 + 14, last=True)
    assert turn(log, tmp_path) == (10, 2, False)


def test_the_next_turn_starts_from_nothing(log, tmp_path):
    for at in (10, 20, 30):
        log.begin(T0 + at)
        log.call(T0 + at + 2)
        log.call(T0 + at + 4, last=True)
    log.begin(T0 + 40)
    log.call(T0 + 42)
    assert turn(log, tmp_path) == (40, 1, True)


def test_a_message_that_comes_while_the_turn_works_does_not_start_the_count_again(log, tmp_path):
    log.begin(T0 + 10)
    log.call(T0 + 12)
    log.call(T0 + 14)
    log.message(T0 + 15)
    log.call(T0 + 16)
    assert turn(log, tmp_path) == (10, 3, True)


def test_a_cancelled_turn_is_over(log, tmp_path):
    log.begin(T0 + 10)
    log.call(T0 + 12)
    log.cancel(T0 + 13)
    assert turn(log, tmp_path) == (10, 1, False)
    log.begin(T0 + 14)
    log.call(T0 + 16)
    assert turn(log, tmp_path) == (14, 1, True)


def test_a_turn_that_was_cut_off_does_not_burden_the_next_session(log, tmp_path):
    log.begin(T0 + 10)
    log.call(T0 + 12)  # and then its harness was killed
    after = type(log)(tmp_path, "b")
    after.begin(T0 + 20)
    after.call(T0 + 22)
    assert turn(log, tmp_path) == (20, 1, True)


def test_a_helper_agent_s_calls_are_the_turn_s(log, tmp_path):
    log.begin(T0 + 10)
    log.call(T0 + 12)
    helper = log.helper()
    helper.call(T0 + 13)
    helper.call(T0 + 14)
    assert turn(log, tmp_path) == (10, 3, True)


def test_a_helper_agent_s_end_is_not_the_turn_s(log, tmp_path):
    log.begin(T0 + 10)
    helper = log.helper()
    helper.call(T0 + 13, last=True)
    assert turn(log, tmp_path) == (10, 1, True)


def test_a_turn_that_waits_for_its_helper_still_runs(log, tmp_path):
    """Claude Code ends an answer while a helper works, and answers again when the helper is done. Codex calls
    the turn complete, and the helper works on."""
    log.begin(T0 + 10)
    log.call(T0 + 12)
    helper = log.helper()
    log.call(T0 + 14, last=True)
    assert turn(log, tmp_path) == (10, 2, True)
    helper.call(T0 + 16)
    assert turn(log, tmp_path) == (10, 3, True)
    helper.call(T0 + 18, last=True)
    assert turn(log, tmp_path) == (10, 4, False)


def test_a_message_that_comes_while_a_helper_works_does_not_start_the_count_again(log, tmp_path):
    """Review of #117 at 0bb8565: $5 became $1. claude-agent-acp itself says "injected" to such a message."""
    log.begin(T0 + 10)
    log.call(T0 + 12)
    helper = log.helper()
    helper.call(T0 + 13)
    log.call(T0 + 14, last=True)
    log.begin(T0 + 20)
    assert turn(log, tmp_path) == (10, 3, True)
    log.call(T0 + 22, last=True)
    helper.call(T0 + 24)
    log.begin(T0 + 30)
    log.call(T0 + 32)
    assert turn(log, tmp_path) == (10, 6, True)


def test_the_first_message_after_the_helper_is_done_begins_a_turn(log, tmp_path):
    log.begin(T0 + 10)
    helper = log.helper()
    log.call(T0 + 14, last=True)
    helper.call(T0 + 16, last=True)
    log.begin(T0 + 20)
    log.call(T0 + 22)
    assert turn(log, tmp_path) == (20, 1, True)


def test_a_helper_that_is_given_more_to_do_works_again(log, tmp_path):
    log.begin(T0 + 10)
    helper = log.helper()
    helper.call(T0 + 13, last=True)
    helper.begin(T0 + 14)
    log.call(T0 + 15, last=True)
    log.begin(T0 + 20)
    helper.call(T0 + 21)
    assert turn(log, tmp_path) == (10, 3, True)


def test_a_message_to_another_session_joins_the_turn_whose_helper_still_works(log, tmp_path):
    log.begin(T0 + 10)
    helper = log.helper()
    log.call(T0 + 14, last=True)
    other = type(log)(tmp_path, "b")
    other.begin(T0 + 20)
    other.call(T0 + 22, last=True)
    helper.call(T0 + 24)
    assert turn(log, tmp_path) == (10, 3, True)


def test_a_cancelled_codex_turn_leaves_its_helper_working(tmp_path):
    log = Codex(tmp_path)
    log.begin(T0 + 10)
    helper = log.helper()
    log.cancel(T0 + 14)
    log.begin(T0 + 15)
    helper.call(T0 + 16)
    assert turn(log, tmp_path) == (10, 1, True)


def test_codex_begins_a_turn_only_after_the_last_one(tmp_path):
    """Even if its log doesn't say how that one ended."""
    log = Codex(tmp_path)
    log.begin(T0 + 10)
    log.call(T0 + 12)
    log.begin(T0 + 20)
    log.call(T0 + 22)
    assert turn(log, tmp_path) == (20, 1, True)


def test_a_cancelled_claude_turn_ends_its_helper(tmp_path):
    """While the turn waits for the helper, only the helper's own log has the cancellation."""
    log = Claude(tmp_path)
    log.begin(T0 + 10)
    helper = log.helper()
    helper.call(T0 + 13)
    log.call(T0 + 14, last=True)
    helper.cancel(T0 + 16)
    assert turn(log, tmp_path) == (10, 2, False)
    log.begin(T0 + 17)
    log.call(T0 + 18)
    assert turn(log, tmp_path) == (17, 1, True)


@pytest.mark.parametrize("text", ["[Request interrupted by user]", "[Request interrupted by user for tool use]"])
def test_claude_writes_a_cancellation_in_two_ways(tmp_path, text):
    """Both were written by the pinned version, in a session's log and in a helper's."""
    log = Claude(tmp_path)
    log.begin(T0 + 10)
    log.call(T0 + 12)
    log.cancel(T0 + 14, text)
    assert turn(log, tmp_path) == (10, 1, False)
    log.begin(T0 + 20)
    log.call(T0 + 22)
    assert turn(log, tmp_path) == (20, 1, True)


QUOTED = [[{"type": "text", "text": "[Request interrupted by user] What does this mean?"}],
          [{"type": "text", "text": "[Request interrupted by user]"}],
          [{"type": "text", "text": "[Request interrupted by user for tool use]"}, {"type": "text", "text": "Why?"}]]


@pytest.mark.parametrize("content", QUOTED, ids=["with a question", "word for word", "two messages in one"])
def test_a_message_that_quotes_a_cancellation_is_a_message(tmp_path, content):
    """Review of #117 at b574571. The pinned version gives every message its source, even with the same words."""
    log = Claude(tmp_path)

    def quoted(at):
        log.write(at, "user", promptSource="sdk", message={"role": "user", "content": content})
    log.begin(T0 + 10)
    log.call(T0 + 12)
    quoted(T0 + 14)  # it ends nothing: $5 became $1 with the next message
    assert turn(log, tmp_path) == (10, 1, True)
    log.begin(T0 + 15)
    log.call(T0 + 16, last=True)
    assert turn(log, tmp_path) == (10, 2, False)
    quoted(T0 + 20)  # and it begins a turn, which then doesn't bear the cost of the last one
    log.call(T0 + 22)
    assert turn(log, tmp_path) == (20, 1, True)


WORDS = [{"type": "text", "text": "[Request interrupted by user]"}]
SAID = {"the agent says it": ("assistant", {"message": {"role": "assistant", "content": WORDS}}),
        "a tool gives it": ("user", {"message": {"role": "user", "content": [{"type": "tool_result", "content": WORDS}]}}),
        "beside a tool's answer": ("user", {"message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}, *WORDS]}}),
        "a message while a tool runs": ("attachment", {"attachment": {"type": "queued_command", "prompt": WORDS}})}


@pytest.mark.parametrize("kind, rest", SAID.values(), ids=SAID.keys())
def test_what_the_agent_says_or_reads_of_a_cancellation_cancels_nothing(tmp_path, kind, rest):
    log = Claude(tmp_path)
    log.begin(T0 + 10)
    log.call(T0 + 12)
    log.write(T0 + 14, kind, **rest)
    log.begin(T0 + 17)
    log.call(T0 + 18)
    assert turn(log, tmp_path) == (10, 2, True)


@pytest.mark.parametrize("session", [None, "0", "z"], ids=["same session", "a log before the helper's", "a log after it"])
@pytest.mark.parametrize("ends", ["cancelled", "finished"])
def test_a_message_in_the_moment_that_the_helper_ends_begins_a_turn(log, tmp_path, ends, session):
    """Review of #117 at b574571: the order of the files decided, and the new turn was stopped for the last one's cost."""
    log.begin(T0 + 10)
    helper = log.helper()
    helper.call(T0 + 13)
    log.call(T0 + 14, last=True)
    if ends == "cancelled":
        helper.cancel(T0 + 20)
    else:
        helper.call(T0 + 20, last=True)
        helper.write(T0 + 20, *(("event_msg", {"type": "task_complete"}) if log.harness == "codex-acp" else ("system",)))
    new = type(log)(tmp_path, session) if session else log
    new.begin(T0 + 20)
    new.call(T0 + 21)
    began, usd, running = turn(log, tmp_path)
    assert (began, usd, running) == (20, 1, True)
    # turn-limit reads on from the beginning that it was given.
    assert turn(log, tmp_path, since=T0 + began) == (20, 1, True)


@pytest.mark.parametrize("name", ["0", "z"], ids=["a log before the session's", "a log after it"])
def test_a_helper_that_starts_in_the_moment_of_a_message_is_that_turn_s(tmp_path, name):
    log = Codex(tmp_path)
    log.begin(T0 + 10)
    log.call(T0 + 12, last=True)
    helper = Codex(tmp_path, name, parent="a")
    log.begin(T0 + 20)
    helper.begin(T0 + 20)
    log.call(T0 + 21, last=True)
    helper.call(T0 + 22)
    assert turn(log, tmp_path) == (20, 2, True)


def test_the_order_within_one_log_is_the_log_s(log, tmp_path):
    """A session that ends one turn and begins the next in the same millisecond works on the next."""
    log.begin(T0 + 10)
    log.call(T0 + 12)
    log.cancel(T0 + 20)
    log.begin(T0 + 20)
    log.call(T0 + 21)
    assert turn(log, tmp_path) == (20, 1, True)


def test_a_helper_s_own_helper_counts_too(tmp_path):
    log = Claude(tmp_path)
    log.begin(T0 + 10)
    helper, inner = log.helper(), log.helper(T0 + 13, "agent-b1e4")
    helper.call(T0 + 14, last=True)
    log.call(T0 + 15, last=True)
    log.report(T0 + 16)
    log.call(T0 + 17, last=True)
    log.begin(T0 + 20)
    inner.call(T0 + 21)
    assert turn(log, tmp_path) == (10, 4, True)


def test_a_message_that_comes_while_claude_answers_its_helper_s_report_is_part_of_the_turn(tmp_path):
    log = Claude(tmp_path)
    log.begin(T0 + 10)
    helper = log.helper()
    log.call(T0 + 14, last=True)
    helper.call(T0 + 16, last=True)
    log.report(T0 + 17)
    log.begin(T0 + 18)
    log.call(T0 + 20)
    assert turn(log, tmp_path) == (10, 3, True)


def test_a_helper_s_report_does_not_start_the_count_again(tmp_path):
    log = Claude(tmp_path)
    log.begin(T0 + 10)
    log.call(T0 + 12, last=True)
    log.report(T0 + 20)
    log.call(T0 + 22)
    assert turn(log, tmp_path) == (10, 2, True)


@pytest.mark.parametrize("first", [True, False])
def test_marks_and_costs_are_of_the_same_moment(log, tmp_path, monkeypatch, first):
    """Review of #117 at 0bb8565: a last answer written between two readings of a log had its cost counted and
    its end missed, so that a finished turn seemed to run."""
    log.begin(T0 + 10)
    log.call(T0 + 12)
    real, opened = turns.lines, []

    def lines(path, now):
        opened.append(path)
        if first:
            log.call(T0 + 14, last=True)
        records = list(real(path, now))
        if not first:
            log.call(T0 + 14, last=True)
        return records
    monkeypatch.setattr(turns, "lines", lines)
    assert turn(log, tmp_path) == ((10, 2, False) if first else (10, 1, True))
    assert len(opened) == 1


@pytest.mark.parametrize("stop, over", [("end_turn", True), ("stop_sequence", True), ("refusal", True),
                                        ("tool_use", False), ("max_tokens", False), ("pause_turn", False), ("new", False)])
def test_only_a_known_end_of_an_answer_ends_a_claude_turn(tmp_path, stop, over):
    log = Claude(tmp_path)
    log.begin(T0 + 10)
    log.call(T0 + 12, stop=stop)
    assert turn(log, tmp_path) == (10, 1, not over)


def test_what_came_before_the_harness_started_does_not_count(log, tmp_path):
    log.begin(T0 + 10)
    log.call(T0 + 12)
    log.call(T0 + 32)
    assert turn(log, tmp_path, since=T0 + 30) == (30, 1, True)
    assert turn(log, tmp_path, since=T0 + 40) == (40, 0, False)


def test_a_log_without_a_known_beginning_counts_in_full(log, tmp_path):
    log.call(T0 + 12)
    log.call(T0 + 14)
    assert turn(log, tmp_path) == (0, 2, True)


def test_each_call_is_priced_by_its_own_model(log, tmp_path):
    log.begin(T0 + 10)
    log.call(T0 + 12, model="dear")
    log.call(T0 + 14, model="cheap")
    dear = {k: v * 3 for k, v in A_DOLLAR.items()}
    assert turn(log, tmp_path, price={"dear": dear, "cheap": A_DOLLAR}.get) == (10, 4, True)


def test_the_latest_of_several_sessions_decides_whatever_their_order(log, tmp_path):
    log.path = log.path.with_name(log.path.name.replace("a.jsonl", "z.jsonl").replace(SESSION, "z"))  # sorts last
    log.begin(T0 + 10)
    log.call(T0 + 12, last=True)
    later = type(log)(tmp_path, "b")
    later.begin(T0 + 20)
    later.call(T0 + 22, last=True)
    assert turn(log, tmp_path) == (20, 1, False)


def test_a_log_damaged_before_the_start_is_not_read(log, tmp_path):
    with open(log.path, "a") as f:
        f.write("damaged\n")
    os.utime(log.path, (T0 + 5, T0 + 5))
    after = type(log)(tmp_path, "b")
    after.begin(T0 + 20)
    after.call(T0 + 22)
    assert turn(log, tmp_path, since=T0 + 15) == (20, 1, True)


def test_a_line_that_is_still_being_written_waits_whatever_its_age(log, tmp_path):
    log.begin(T0 + 10)
    log.call(T0 + 12)
    with open(log.path, "a") as f:
        f.write('{"timestamp": "2026-')
    os.utime(log.path, (T0 + 13, T0 + 13))
    assert turn(log, tmp_path) == (10, 1, True)


def test_a_damaged_line_is_not_passed_over(log, tmp_path):
    log.begin(T0 + 10)
    with open(log.path, "a") as f:
        f.write('{"timestamp": "2026-\n')
    log.call(T0 + 12)
    with pytest.raises(UnreadableLog, match="line .* is damaged"):
        turn(log, tmp_path)


# ---- when the role is stopped ----------------------------------------------------------------

class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.mark.parametrize("usd, running, stops", [(3.99, True, False), (4.0, True, False), (4.01, True, True), (9.0, False, False)])
def test_only_a_running_turn_over_its_limit_is_stopped(usd, running, stops):
    why = tl.watcher(4.0, lambda since: {}, lambda since: (since, usd, running), Clock(), lambda s: None)()
    assert (why is not None) == stops
    if stops:
        assert why == "the open turn has cost about $4.01, over its limit of $4.00"


def test_logs_are_read_again_only_when_they_have_changed_and_from_the_turn_s_beginning():
    clock, size, asked = Clock(), [1], []

    def read(since):
        asked.append(since)
        return 1500.0, 1.0, True
    look = tl.watcher(4.0, lambda since: {"log": size[0]}, read, clock)
    look(), look(), look()
    assert asked == [1000.0]
    size[0] = 2
    look()
    assert asked == [1000.0, 1500.0]


@pytest.mark.parametrize("error, said", [(UnreadableLog("line 7 is damaged"), "line 7 is damaged"),
                                         (KeyError("a secret"), "KeyError"), (PermissionError("a secret"), "PermissionError")])
def test_a_minute_without_a_reading_stops_the_role(error, said):
    clock = Clock()

    def read(since):
        raise error
    look = tl.watcher(4.0, lambda since: {}, read, clock)
    assert look() is None
    clock.now += 59
    assert look() is None
    clock.now += 1
    why = look()
    assert why == f"what the open turn costs can't be read ({said}), so its limit can't be held"


def test_a_reading_that_works_again_starts_the_minute_again():
    clock, broken = Clock(), [True]

    def read(since):
        if broken[0]:
            raise OSError
        return since, 1.0, True
    look = tl.watcher(4.0, lambda since: {}, read, clock)
    for state in (True, False, True):
        broken[0] = state
        assert look() is None
        clock.now += 50


def test_two_failures_far_apart_are_not_a_minute_without_a_reading():
    clock, broken = Clock(), [False]

    def files(since):
        if broken[0]:
            raise OSError
        return {"log": 1}  # nothing new in it all the while
    look = tl.watcher(4.0, files, lambda since: (since, 1.0, True), clock)
    for state in (False, True, False, False, True):
        broken[0] = state
        assert look() is None
        clock.now += 50


def test_logs_that_cannot_even_be_listed_stop_the_role_too():
    clock = Clock()

    def files(since):
        raise OSError
    look = tl.watcher(4.0, files, lambda since: (since, 0, False), clock)
    assert look() is None
    clock.now += 60
    assert "can't be read (OSError)" in look()


def on_disk(log, home, clock, pause=lambda s: None):
    """The watcher as main() makes it, over real logs with a limit of $4."""
    return tl.watcher(4.0, lambda since: tl.grown(home, log.harness, since),
                      lambda since: open_turn(log.harness, log.model, home, since, lambda model: A_DOLLAR), clock, pause)


FOLDERS = {"codex-acp": (".codex", ".codex/sessions", ".codex/sessions/2026", ".codex/sessions/2026/12", ".codex/sessions/2026/12/24"),
           "claude-agent-acp": (".claude", ".claude/projects", ".claude/projects/-home-ripley-src-squad-ops",
                                f".claude/projects/-home-ripley-src-squad-ops/{SESSION}",
                                f".claude/projects/-home-ripley-src-squad-ops/{SESSION}/subagents")}


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any folder")
@pytest.mark.parametrize("mode", [0o300, 0o600, 0o000], ids=["no listing", "no entry", "nothing"])
@pytest.mark.parametrize("log, folder", [(k, f) for k in (Codex, Claude) for f in FOLDERS[k.harness]], indirect=["log"])
def test_a_log_folder_that_cannot_be_read_stops_the_role_after_a_minute(log, folder, tmp_path, mode):
    """Review of #117 at 0bb8565: Python's glob passes over such a folder, and the role went on without a limit."""
    clock = Clock()
    clock.now = T0
    look = on_disk(log, tmp_path, clock)
    log.begin(T0 + 10)
    log.call(T0 + 11)
    helper = log.helper()
    assert look() is None
    try:
        (tmp_path / folder).chmod(mode)
        if mode == 0o300:  # the harness can still write there
            for n in range(5):
                (helper if "subagents" in folder else log).call(T0 + 13 + n)
        for _ in range(12):
            assert look() is None
            clock.now += 5
        assert "can't be read" in look() and "PermissionError" in look() and folder in look()
    finally:
        (tmp_path / folder).chmod(0o700)
    assert look() == ("the open turn has cost about $6.00, over its limit of $4.00" if mode == 0o300 else None)


@pytest.mark.parametrize("home", ["empty folders", "no folders"])
def test_a_role_that_has_not_worked_yet_is_not_one_whose_logs_cannot_be_read(log, tmp_path, home):
    log.path.unlink(missing_ok=True)
    clock = Clock()
    clock.now = T0
    look = on_disk(log, tmp_path if home == "empty folders" else tmp_path / "none", clock)
    for _ in range(30):
        assert look() is None
        clock.now += 5


@pytest.mark.parametrize("over", [False, True])
def test_a_log_that_goes_away_matters_only_while_its_turn_runs(log, tmp_path, over):
    clock = Clock()
    clock.now = T0
    look = on_disk(log, tmp_path, clock)
    log.begin(T0 + 10)
    log.call(T0 + 11, last=over)
    assert look() is None
    log.path.unlink()
    said = []
    for _ in range(13):
        said.append(look())
        clock.now += 5
    assert said[:-1] == [None] * 12
    assert said[-1] is None if over else "a log of the open turn is gone" in said[-1]


def test_a_turn_that_ends_right_after_its_last_cost_is_not_stopped(log, tmp_path):
    log.begin(T0 + 10)
    for n in range(5):
        log.call(T0 + 11 + n)
    clock, paused = Clock(), []
    clock.now = T0

    def pause(seconds):
        paused.append(seconds)
        log.call(T0 + 20, last=True)
    assert on_disk(log, tmp_path, clock, pause)() is None
    assert paused == [tl.CONFIRM_S]


@pytest.mark.parametrize("calls, stops", [(1, False), (6, True)])
def test_the_next_turn_is_judged_by_its_own_cost(log, tmp_path, calls, stops):
    log.begin(T0 + 10)
    for n in range(5):
        log.call(T0 + 11 + n)
    clock = Clock()
    clock.now = T0

    def pause(seconds):
        log.call(T0 + 20, last=True)
        log.begin(T0 + 21)
        for n in range(calls):
            log.call(T0 + 22 + n)
    look = on_disk(log, tmp_path, clock, pause)
    assert (look() == "the open turn has cost about $6.00, over its limit of $4.00") == stops


def test_a_change_during_the_reading_has_it_read_again(log, tmp_path):
    """The turn ends in one log after that log was read and before the next one was."""
    log.begin(T0 + 10)
    helper = log.helper()
    for n in range(5):
        helper.call(T0 + 13 + n, last=n == 4)
    log.call(T0 + 19)
    clock, readings = Clock(), []
    clock.now = T0

    def read(since):
        found = open_turn(log.harness, log.model, tmp_path, since, lambda model: A_DOLLAR)
        readings.append(found)
        if len(readings) == 1:
            log.call(T0 + 20, last=True)
        return found
    look = tl.watcher(4.0, lambda since: tl.grown(tmp_path, log.harness, since), read, clock, lambda s: pytest.fail("over?"))
    assert look() is None
    assert [running for *_, running in readings] == [True, False]


def test_logs_that_change_during_every_reading_stop_the_role_too():
    clock, size = Clock(), iter(range(10_000))
    look = tl.watcher(4.0, lambda since: {"log": next(size)}, lambda since: (since, 1.0, True), clock)
    assert look() is None
    clock.now += 60
    assert "they changed during every reading" in look()


# ---- as the role's main process --------------------------------------------------------------

@pytest.fixture
def guard(tmp_path, monkeypatch):
    kept = {n: signal.getsignal(n) for n in (signal.SIGTERM, signal.SIGINT)}
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(tl, "EVERY_S", 0.05)
    yield lambda role, usd, code: tl.main(["turn-limit", role, usd, sys.executable, "-c", code])
    for number, handler in kept.items():
        signal.signal(number, handler)


HARNESS = """
import json, os, pathlib, sys, time
stamp = lambda: __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
home = pathlib.Path(os.environ["HOME"]); time.sleep(0.05)
if ROLE == "dallas":
    path = home / ".codex/sessions/2026/12/24/rollout-x.jsonl"
    begin = {"type": "event_msg", "payload": {"type": "task_started"}}
    call = lambda n: {"type": "event_msg", "payload": {"type": "token_count", "info": {"last_token_usage": {"input_tokens": 1000, "output_tokens": 80000},
                      "total_token_usage": {"total_tokens": 81000 * n}}}}
else:
    path = home / ".claude/projects/-w/s.jsonl"
    begin = {"type": "user", "promptSource": "sdk", "message": {"content": "hi"}}
    call = lambda n: {"type": "assistant", "message": {"id": f"m{n}", "model": "claude-opus-5-5", "stop_reason": "tool_use",
                      "usage": {"input_tokens": 1000, "output_tokens": 50000}}}
path.parent.mkdir(parents=True)
with open(path, "a") as log:
    for n in range(CALLS + 1):
        print(json.dumps({"timestamp": stamp(), **(call(n) if n else begin)}), file=log, flush=True); time.sleep(0.02)
"""


def harness(role, calls):
    return HARNESS.replace("ROLE", repr(role)).replace("CALLS", str(calls))


@pytest.mark.parametrize("role", ["dallas", "ripley"])
def test_the_role_is_stopped_and_stays_down(guard, tmp_path, capfd, role):
    ended = f"import signal\nsignal.signal(signal.SIGTERM, lambda *_: (open({str(tmp_path / 'told')!r}, 'w'), sys.exit(0)))"
    before = time.time()
    assert guard(role, "4", harness(role, 6).replace("\nstamp", f"\n{ended}\nstamp", 1) + "time.sleep(30)") == 75
    assert time.time() - before < 20
    said = capfd.readouterr().err
    assert re.search(rf"^turn-limit: stopping {role}: the open turn has cost about \$\d\.\d\d, over its limit of \$4\.00$", said, re.M)
    assert f"crewctl start {role}" in said
    for _ in range(100):  # and its harness was told to end
        if (tmp_path / "told").exists():
            break
        time.sleep(0.05)
    assert (tmp_path / "told").exists()


@pytest.mark.parametrize("role", ["dallas", "ripley"])
def test_a_role_within_its_limit_is_left_alone(guard, capfd, role):
    assert guard(role, "4", harness(role, 2) + "time.sleep(0.5); sys.exit(3)") == 3
    assert "turn-limit" not in capfd.readouterr().err


def test_the_harness_s_own_end_is_the_unit_s(guard):
    assert guard("dallas", "4", "raise SystemExit(0)") == 0
    assert guard("dallas", "4", "raise SystemExit(7)") == 7
    assert guard("dallas", "4", "import os; os.kill(os.getpid(), 9)") == 137


def test_only_the_guard_keeps_the_role_down(guard, capfd):
    """75 is the unit's "stay down". From the harness it is an exit like any other, and the unit restarts it."""
    assert guard("dallas", "4", "raise SystemExit(75)") == 1
    said = capfd.readouterr().err
    assert "the harness ended with 75 by itself" in said and "stopping" not in said


def test_a_stop_reaches_the_harness(tmp_path):
    code = ("import signal, sys, time; signal.signal(signal.SIGTERM, lambda *_: sys.exit(4)); print('up', flush=True); time.sleep(30)")
    p = subprocess.Popen([sys.executable, str(BIN / "turn-limit"), "dallas", "4", sys.executable, "-c", code],
                         stdout=subprocess.PIPE, text=True, env={**os.environ, "HOME": str(tmp_path)})
    assert p.stdout.readline() == "up\n"
    p.send_signal(signal.SIGTERM)
    assert p.wait(15) == 4


@pytest.mark.parametrize("role, usd", [("mother", "4"), ("dallas", "0"), ("nobody", "4")])
def test_a_limit_that_cannot_be_held_starts_nothing(guard, tmp_path, role, usd):
    with pytest.raises(SystemExit, match="can't hold a limit"):
        guard(role, usd, f"open({str(tmp_path / 'started')!r}, 'w')")
    assert not (tmp_path / "started").exists()


def test_a_role_whose_model_has_no_price_does_not_start(guard, tmp_path, monkeypatch):
    real = yaml.safe_load
    monkeypatch.setattr(tl.yaml, "safe_load", lambda text: {"models": {}} if "models:" in text else real(text))
    with pytest.raises(SystemExit, match="needs a price"):
        guard("dallas", "4", f"open({str(tmp_path / 'started')!r}, 'w')")
    assert not (tmp_path / "started").exists()


def test_a_model_without_a_price_counts_at_the_role_s_own(guard, capfd):
    other = harness("ripley", 6).replace("claude-opus-5-5", "claude-unheard-of-9")
    assert guard("ripley", "4", other + "time.sleep(30)") == 75


# ---- how it is wired in ----------------------------------------------------------------------

LAUNCHER = (BIN / "launch-role.sh").read_text()


def launched(amount, provider=""):
    """What the launcher's own lines make of a role's limit: the command it would run."""
    start = LAUNCHER.index('MAX_TURN_USD="$(yaml_agent max_turn_usd)"')
    limit = LAUNCHER[start:LAUNCHER.index("\nfi\n", start) + 4]
    start = LAUNCHER.index("ONE_WORKER_ARG=()")
    last = LAUNCHER[start:LAUNCHER.index('  --agent-command "$AGENT_CMD"', start)].rstrip().rstrip("\\")
    assert "\nexec ${TURN_LIMIT[@]" in last
    script = (f"set -euo pipefail\nREPO={ROOT}\nROLE=dallas\nLOCAL_PROVIDER={provider}\ndie() {{ echo \"$*\" >&2; exit 1; }}\n"
              f"yaml_agent() {{ printf '%s' '{amount}'; }}\n{limit}\n" + last.replace("\nexec ", "\nprintf '%s\\n' ", 1))
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    return r.stdout.split() if r.returncode == 0 else r.stderr.strip()


def test_the_launcher_runs_a_limited_role_under_the_guard_with_one_worker():
    assert launched("4") == [str(BIN / "turn-limit"), "dallas", "4", "buzz-acp", "--agents", "1"]
    assert launched("2.50")[2] == "2.50"


def test_the_launcher_leaves_a_role_without_a_limit_as_it_was():
    assert launched("") == ["buzz-acp"]
    assert launched("", provider="1") == ["buzz-acp", "--agents", "1"]


@pytest.mark.parametrize("amount", ["four", "-4", "$4", "4.", "4 5"])
def test_the_launcher_refuses_an_amount_that_is_not_one(amount):
    assert "is not an amount in dollars" in launched(amount)


def test_the_unit_keeps_a_role_down_after_the_guard_s_exit():
    unit = (ROOT / "infrastructure/spark/systemd/nostromo@.service").read_text().splitlines()
    assert f"RestartPreventExitStatus={tl.STAY_DOWN}" in unit and f"SuccessExitStatus={tl.STAY_DOWN}" in unit


def test_ripley_and_dallas_have_the_owner_s_limits_and_nobody_else_has_one():
    agents = yaml.safe_load((ROOT / "crew/manifest.yaml").read_text())["agents"]
    assert {role: a["max_turn_usd"] for role, a in agents.items() if "max_turn_usd" in a} == {"ripley": 5, "dallas": 4, "parker": 10}


def test_the_pinned_harnesses_are_the_ones_whose_logs_were_tried():
    """A new version could write its logs elsewhere or in another way, and the limit would be gone without a word.
    Try a turn past its limit with the new version, with a helper agent and with a message in the middle. Then
    change the version here."""
    lock = (BIN / "versions.lock").read_text()
    assert re.findall(r"^(?:CODEX|CLAUDE_AGENT)_ACP_VERSION=(\S+)", lock, re.M) == ["1.12.0", "0.120.1"]
