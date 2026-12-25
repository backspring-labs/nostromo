"""turn-limit: a metered role's turn is stopped once it costs more than its limit, and no other turn is.

The log lines have the shape that the pinned harnesses wrote on 2026-12-24 against a stand-in for the
providers: codex-acp 1.12.0 (Codex 0.154.0) and claude-agent-acp 0.81.2 (Claude Code 2.1.280).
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

    def helper(self):
        """A helper agent's log: its own first line, then a copy of its parent's turns, as if they were new."""
        log = Codex(self.path.parents[5], self.path.stem[8:] + "-helper", parent=self.path.stem[8:])
        log.write(T0 + 1, "session_meta", {"id": self.path.stem[8:]})
        for kind in ("task_started", "task_complete", "task_started", "task_started"):
            log.write(T0 + 500, "event_msg", {"type": kind})
        return log


class Claude:
    """One Claude Code log. Every call costs a dollar."""
    harness, model = "claude-agent-acp", OPUS

    def __init__(self, home, name=SESSION, folder=""):
        self.path = home / ".claude/projects/-home-dallas-src-squad-ops" / folder / f"{name}.jsonl"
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

    def cancel(self, at):
        self.write(at, "user", message={"role": "user", "content": [
            {"type": "text", "text": "[Request interrupted by user for tool use]"}]})

    def helper(self):
        return Claude(self.path.parents[3], "agent-a0d3", f"{self.path.stem}/subagents")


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
    """Claude Code ends an answer while a helper works, and answers again when the helper is done."""
    log.begin(T0 + 10)
    log.call(T0 + 12)
    helper = log.helper()
    log.call(T0 + 14, last=True)
    helper.call(T0 + 16)
    assert turn(log, tmp_path) == (10, 3, True)


def test_a_helper_s_report_does_not_start_the_count_again(tmp_path):
    log = Claude(tmp_path)
    log.begin(T0 + 10)
    log.call(T0 + 12, last=True)
    log.begin(T0 + 20, source="system")
    log.call(T0 + 22)
    assert turn(log, tmp_path) == (10, 2, True)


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
    why = tl.watcher(4.0, lambda since: {}, lambda since: (since, usd, running), Clock())()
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
if ROLE == "ripley":
    path = home / ".codex/sessions/2026/12/24/rollout-x.jsonl"
    begin = {"type": "event_msg", "payload": {"type": "task_started"}}
    call = lambda n: {"type": "event_msg", "payload": {"type": "token_count", "info": {"last_token_usage": {"input_tokens": 1000, "output_tokens": 50000},
                      "total_token_usage": {"total_tokens": 51000 * n}}}}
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


@pytest.mark.parametrize("role", ["ripley", "dallas"])
def test_the_role_is_stopped_and_stays_down(guard, tmp_path, capfd, role):
    ended = f"import signal\nsignal.signal(signal.SIGTERM, lambda *_: (open({str(tmp_path / 'told')!r}, 'w'), sys.exit(0)))"
    before = time.time()
    assert guard(role, "4", harness(role, 6).replace("\nstamp", f"\n{ended}\nstamp", 1) + "time.sleep(30)") == 75
    assert time.time() - before < 20
    said = capfd.readouterr().err
    assert re.search(rf"turn-limit: stopping {role}: the open turn has cost about \$\d\.\d\d, over its limit of \$4\.00", said)
    assert f"crewctl start {role}" in said
    for _ in range(100):  # and its harness was told to end
        if (tmp_path / "told").exists():
            break
        time.sleep(0.05)
    assert (tmp_path / "told").exists()


@pytest.mark.parametrize("role", ["ripley", "dallas"])
def test_a_role_within_its_limit_is_left_alone(guard, capfd, role):
    assert guard(role, "4", harness(role, 2) + "time.sleep(0.5); sys.exit(3)") == 3
    assert "turn-limit" not in capfd.readouterr().err


def test_the_harness_s_own_end_is_the_unit_s(guard):
    assert guard("ripley", "4", "raise SystemExit(0)") == 0
    assert guard("ripley", "4", "raise SystemExit(7)") == 7
    assert guard("ripley", "4", "import os; os.kill(os.getpid(), 9)") == 137


def test_a_stop_reaches_the_harness(tmp_path):
    code = ("import signal, sys, time; signal.signal(signal.SIGTERM, lambda *_: sys.exit(4)); print('up', flush=True); time.sleep(30)")
    p = subprocess.Popen([sys.executable, str(BIN / "turn-limit"), "ripley", "4", sys.executable, "-c", code],
                         stdout=subprocess.PIPE, text=True, env={**os.environ, "HOME": str(tmp_path)})
    assert p.stdout.readline() == "up\n"
    p.send_signal(signal.SIGTERM)
    assert p.wait(15) == 4


@pytest.mark.parametrize("role, usd", [("mother", "4"), ("ripley", "0"), ("nobody", "4")])
def test_a_limit_that_cannot_be_held_starts_nothing(guard, tmp_path, role, usd):
    with pytest.raises(SystemExit, match="can't hold a limit"):
        guard(role, usd, f"open({str(tmp_path / 'started')!r}, 'w')")
    assert not (tmp_path / "started").exists()


def test_a_role_whose_model_has_no_price_does_not_start(guard, tmp_path, monkeypatch):
    real = yaml.safe_load
    monkeypatch.setattr(tl.yaml, "safe_load", lambda text: {"models": {}} if "models:" in text else real(text))
    with pytest.raises(SystemExit, match="needs a price"):
        guard("ripley", "4", f"open({str(tmp_path / 'started')!r}, 'w')")
    assert not (tmp_path / "started").exists()


def test_a_model_without_a_price_counts_at_the_role_s_own(guard, capfd):
    other = harness("dallas", 6).replace("claude-opus-5-5", "claude-unheard-of-9")
    assert guard("dallas", "4", other + "time.sleep(30)") == 75


# ---- how it is wired in ----------------------------------------------------------------------

LAUNCHER = (BIN / "launch-role.sh").read_text()


def launched(amount, provider=""):
    """What the launcher's own lines make of a role's limit: the command it would run."""
    start = LAUNCHER.index('MAX_TURN_USD="$(yaml_agent max_turn_usd)"')
    limit = LAUNCHER[start:LAUNCHER.index("\nfi\n", start) + 4]
    start = LAUNCHER.index("ONE_WORKER_ARG=()")
    last = LAUNCHER[start:LAUNCHER.index('  --agent-command "$AGENT_CMD"', start)].rstrip().rstrip("\\")
    assert "\nexec ${TURN_LIMIT[@]" in last
    script = (f"set -euo pipefail\nREPO={ROOT}\nROLE=ripley\nLOCAL_PROVIDER={provider}\ndie() {{ echo \"$*\" >&2; exit 1; }}\n"
              f"yaml_agent() {{ printf '%s' '{amount}'; }}\n{limit}\n" + last.replace("\nexec ", "\nprintf '%s\\n' ", 1))
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    return r.stdout.split() if r.returncode == 0 else r.stderr.strip()


def test_the_launcher_runs_a_limited_role_under_the_guard_with_one_worker():
    assert launched("4") == [str(BIN / "turn-limit"), "ripley", "4", "buzz-acp", "--agents", "1"]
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
    assert {role: a["max_turn_usd"] for role, a in agents.items() if "max_turn_usd" in a} == {"ripley": 5, "dallas": 4}


def test_the_pinned_harnesses_are_the_ones_whose_logs_were_tried():
    """A new version could write its logs elsewhere or in another way, and the limit would be gone without a word.
    Try a turn past its limit with the new version, with a helper agent and with a message in the middle. Then
    change the version here."""
    lock = (BIN / "versions.lock").read_text()
    assert re.findall(r"^(?:CODEX|CLAUDE_AGENT)_ACP_VERSION=(\S+)", lock, re.M) == ["1.12.0", "0.81.2"]
