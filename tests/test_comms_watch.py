"""B0's health signal, detection and escalation: infrastructure/spark/bin/comms-watch, and the Jetson's
read path, infrastructure/jetson/bin/nostromo-relay-mentions (docs/specs/b0-health-signal.md).

The service's reads and posts (journalctl, ssh, buzz, ntfy) need the Spark. Everything between them
is tick_state() and deliver(), which these drive tick after tick, saving the state to disk and
loading it back each time, as a restart of the service would.
"""

import datetime as dt
import importlib.machinery
import importlib.util
import itertools
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WATCH = ROOT / "infrastructure" / "spark" / "bin" / "comms-watch"
QUERY = ROOT / "infrastructure" / "jetson" / "bin" / "nostromo-relay-mentions"

loader = importlib.machinery.SourceFileLoader("comms_watch", str(WATCH))
spec = importlib.util.spec_from_loader("comms_watch", loader)
cw = importlib.util.module_from_spec(spec)
sys.modules["comms_watch"] = cw
loader.exec_module(cw)

ROLE, OWNER, STRANGER = "aa" * 32, "bb" * 32, "dd" * 32
CH, CH2 = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
UP = {"enabled": True, "active": True, "paused": None}
T0 = 1_800_000_000.0  # the harness's start
KEYS, ANSWERED = {"ripley": ROLE}, {"ripley": {OWNER}}


# --- journal lines, as buzz-acp at cc28660 writes them --------------------------------------------

def ping(ts):
    return (ts, "2026-12-20T17:23:42.723492Z DEBUG buzz_acp::relay: sent ping to relay", f"c-{ts}")


def admitted(ts, ch=CH):
    return (ts, f"\x1b[2m2026-12-17T01:16:20Z\x1b[0m DEBUG buzz_acp: admitted event — resolved session scope "
                f"channel_id={ch} scope=thread:d1eef847 thread_scoped=true", f"c-{ts}-a")


def claimed(ts):
    return (ts, f"DEBUG buzz_acp: agent_claimed agent=0 channel={CH} scope=thread:d1eef847 affinity_hit=false",
            f"c-{ts}-c")


def dispatch(ts, dispatched, depth):
    return (ts, f"DEBUG buzz_acp: dispatch_pending dispatched={dispatched} queue_depth={depth}", f"c-{ts}-d")


def returned(ts):
    return (ts, 'DEBUG buzz_acp: agent_returned agent=0 outcome="ok"', f"c-{ts}-r")


def progress(ts):
    return (ts, "DEBUG buzz_acp::acp: idle clock reset: tool call started", f"c-{ts}-p")


def mention(n, received, ch=CH, author=OWNER):
    return {"recipient": ROLE, "author": author, "id": f"{n:064x}", "received": received, "channel": ch}


class World:
    """The Spark as the watch sees it, tick by tick, with the state on disk in between."""

    def __init__(self, tmp_path, buzz_up=True, ntfy_up=True):
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.path = tmp_path / "watch.json"
        self.buzz_up, self.ntfy_up = buzz_up, ntfy_up
        self.posted, self.pushed = [], []
        self.unit = (UP, T0, "inv-1")

    def post(self, text):
        if not self.buzz_up:
            raise OSError("relay down")
        self.posted.append(text)

    def push(self, text):
        if not self.ntfy_up:
            raise OSError("ntfy down")
        self.pushed.append(text)

    def tick(self, now, lines=(), relay=(), relay_ok=True, journal_ok=True):
        state = cw.load(self.path)  # as a freshly started service would
        state = cw.tick_state(state, now, KEYS, {"ripley": self.unit},
                              {"ripley": list(lines) if journal_ok else None},
                              list(relay) if relay_ok else None, KEYS, ANSWERED)
        state["outbox"] = cw.deliver(state["outbox"], self.post, self.push, now)
        cw.save(self.path, state)
        return state["roles"]["ripley"]["state"], state


def pings(a, b):
    return [ping(t) for t in range(int(a), int(b), 30)]


# --- reading the journal ----------------------------------------------------------------------

def test_journal_lines_drive_the_tracker_as_buzz_acp_writes_them():
    t = cw.new_tracker("inv", T0)
    for line in [ping(T0 + 1), admitted(T0 + 2), claimed(T0 + 2.1), dispatch(T0 + 2.2, 1, 0), progress(T0 + 3),
                 (T0 + 4, "WARN buzz_acp::relay: POST /events returned non-retriable HTTP 403 Forbidden", "x"),
                 returned(T0 + 5), dispatch(T0 + 5.1, 0, 0),
                 (T0 + 6, "launch-ripley: log level warn,buzz_acp=debug", "y")]:
        cw.feed(t, line[0], line[1])
    assert t["last_ping"] == T0 + 1 and t["last_admitted"] == T0 + 2 and t["last_returned"] == T0 + 5
    assert t["credits"] == {CH: [T0 + 2]} and t["metric_refused"] == 1
    assert t["busy"] == [] and t["work_since"] is None and t["log_level"] == "warn,buzz_acp=debug"


def test_the_metric_403_is_neither_progress_nor_a_turn():
    t = cw.new_tracker("inv", T0)
    cw.feed(t, T0, "WARN pool::metrics: NIP-AM: publish failed: 403")
    assert t["metric_refused"] == 1 and t["last_progress"] is None and t["last_returned"] is None


SIGNALS = ["sent ping to relay", "relay connection lost", "connected to relay at", f"admitted event channel_id={CH} scope=thread:d1eef847",
           f"!cancel received channel={CH}", f"agent_claimed agent=0 channel={CH} scope=thread:d1eef847",
           'agent_returned agent=0 outcome="ok"', "requeueing failed batch with backoff", "dispatch_pending dispatched=1 queue_depth=3",
           "idle clock reset", "llm: call completed", "NIP-AM: publish failed"]


@pytest.mark.parametrize("words", SIGNALS)
def test_what_a_model_writes_is_never_a_signal(words):
    """Mother's and Brett's journals have what the model said and the tools it named (launch-role.sh). The harness writes
    the text as it is, so each further line of it is a journal line of its own. Lines captured on the Spark, 2026-12-30."""
    t = cw.new_tracker("inv", T0)
    cw.feed(t, T0, "launch-brett: log level warn,buzz_acp=debug,acp::stream=info,acp::tool=info,pool::prompt=info")
    before = json.dumps(t)
    for line in [f"2026-12-30T14:31:31.892332Z  INFO acp::stream: {words}", f"\x1b[2m2026-12-30T14:31:31Z\x1b[0m \x1b[32m INFO\x1b[0m acp::stream: {words}",
                 f"2026-12-30T14:31:31.892332Z  INFO prompt{{session_id=ses_1}}: acp::stream: The log says: {words}",
                 words, f"The log says: {words}", f"2026-12-30T14:31:31.684413Z  INFO acp::tool: tool_call: {words} (other)",
                 "launch-brett: log level warn"]:
        cw.feed(t, T0 + 60, line)
    assert json.dumps(t) == before
    cw.feed(t, T0 + 60, f"2026-12-30T14:31:31.892332Z DEBUG buzz_acp::relay: {words}")  # the harness's own still counts
    assert json.dumps(t) != before


def test_a_role_whose_words_are_logged_is_still_watched(tmp_path):
    t = cw.new_tracker("inv", T0)
    for ts, line in [(T0, "launch-brett: log level warn,buzz_acp=debug,acp::stream=info,acp::tool=info,pool::prompt=info"),
                     (T0 + 30, ping(T0 + 30)[1])]:
        cw.feed(t, ts, line)
    assert cw.evaluate(t, UP, T0 + 40, True, True)[0] == "healthy"


# --- review finding 1: continuous mentions must not conceal not_receiving ---------------------------

def test_mentions_every_minute_never_admitted_are_caught_and_stay_caught(tmp_path):
    w = World(tmp_path)
    states, relay = [], []
    for k in range(30):
        now = T0 + 60 * (k + 1)
        relay.append(mention(k, T0 + 60 * k + 5))
        states.append(w.tick(now, pings(now - 60, now + 1), relay)[0])
    first = states.index("not_receiving")
    assert first <= 3  # the first mention, at T0+5, is overdue from T0+185
    assert set(states[first:]) == {"not_receiving"}
    assert sum("not receiving events" in p and "still" not in p for p in w.posted) == 1


def test_mentions_every_minute_each_admitted_stay_healthy(tmp_path):
    w = World(tmp_path)
    relay = []
    for k in range(30):
        now = T0 + 60 * (k + 1)
        relay.append(mention(k, T0 + 60 * k + 5))
        lines = pings(now - 60, now + 1) + [admitted(T0 + 60 * k + 6), claimed(T0 + 60 * k + 6),
                                            dispatch(T0 + 60 * k + 6, 1, 0), returned(T0 + 60 * k + 20),
                                            dispatch(T0 + 60 * k + 20, 0, 0)]
        assert w.tick(now, sorted(lines), relay)[0] == "healthy", k
    assert w.posted == []


def test_an_admission_read_before_its_mention_appears_still_accounts_for_it(tmp_path):
    # The relay is read first, then the journal: a mention stored in between is admitted before the
    # watch has seen it. The admission waits as a credit.
    w = World(tmp_path)
    assert w.tick(T0 + 60, pings(T0, T0 + 61) + [admitted(T0 + 50)], [])[0] == "healthy"
    for k in range(2, 8):
        now = T0 + 60 * k
        assert w.tick(now, pings(now - 60, now + 1), [mention(1, T0 + 49)])[0] == "healthy"


def test_an_admission_in_another_channel_does_not_account_for_a_mention(tmp_path):
    w = World(tmp_path)
    states = []
    for k in range(1, 6):
        now = T0 + 60 * k
        extra = [admitted(T0 + 11, CH2)] if k == 1 else []
        states.append(w.tick(now, pings(now - 60, now + 1) + extra, [mention(1, T0 + 10, CH)])[0])
    assert states[-1] == "not_receiving"


def test_mentions_by_authors_it_does_not_answer_are_not_expected(tmp_path):
    w = World(tmp_path)
    for k in range(1, 8):
        now = T0 + 60 * k
        assert w.tick(now, pings(now - 60, now + 1), [mention(1, T0 + 5, author=STRANGER)])[0] == "healthy"


# --- review finding 2: continuous admissions must not conceal not_consuming -----------------------

def _busy_world(tmp_path, with_progress):
    w = World(tmp_path)
    states, relay = [], []
    for k in range(30):
        now = T0 + 60 * (k + 1)
        at = T0 + 60 * k + 6
        relay.append(mention(k, at - 1))
        lines = pings(now - 60, now + 1) + [admitted(at)]
        lines += [claimed(at), dispatch(at, 1, 0)] if k == 0 else [dispatch(at, 0, 0)]  # later ones steer in
        if with_progress:
            lines.append(progress(at + 10))
        states.append(w.tick(now, sorted(lines), relay)[0])
    return w, states


def test_admissions_every_minute_with_no_progress_are_caught_at_the_first_admissions_deadline(tmp_path):
    w, states = _busy_world(tmp_path, with_progress=False)
    first = states.index("not_consuming")
    # Work began at T0+6; the deadline is 900 s later, so the tick at T0+960 is the first past it.
    assert first == 15
    assert set(states[first:]) == {"not_consuming"}
    assert sum("not consuming" in p and "still" not in p for p in w.posted) == 1


def test_genuine_progress_keeps_a_long_turn_healthy(tmp_path):
    _, states = _busy_world(tmp_path, with_progress=True)
    assert set(states) == {"healthy"}


def test_a_completed_turn_closes_the_incident(tmp_path):
    w, _ = _busy_world(tmp_path, with_progress=False)
    now = T0 + 60 * 31
    assert w.tick(now, [returned(now - 5), dispatch(now - 5, 0, 0)] + pings(now - 60, now + 1))[0] == "healthy"
    assert "has recovered" in w.posted[-1] and "not_consuming" in w.posted[-1]


# --- how a turn ends (issue #87) ------------------------------------------------------------------
# The lines are the harness's own: tests/fixtures/buzz-acp-turn-endings.txt, from the crew's buzz-acp.

def _harness_log():
    runs, name = {}, None
    for line in (ROOT / "tests" / "fixtures" / "buzz-acp-turn-endings.txt").read_text().splitlines():
        if line.startswith("== "):
            name = line[3:]
            runs[name] = []
        elif not line.startswith("#"):
            stamp, message = line.split(None, 1)
            at = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
            runs[name].append((at, message, f"{name}-{len(runs[name])}"))
    return runs


HARNESS_LOG = _harness_log()
REQUEUE = next(m for _, m, _ in HARNESS_LOG["one-agent"] if "requeueing failed batch" in m)
# outcome -> the harness's line for it. An error ends a turn in two ways, so it is keyed by both.
ENDINGS = {}
for _, _m, _ in [line for run in HARNESS_LOG.values() for line in run]:
    if _found := re.search(r'outcome="(\w+)"', _m):
        ENDINGS.setdefault(("transport " if "transport" in _m else "") + _found.group(1), _m)
FAILED = ["project_context_indeterminate", "error", "transport error", "exited", "idle_timeout", "hard_timeout"]
STOPPED = ["cancelled", "cancel_drain_timeout"]


def claim(ts, agent=0, thread="d1eef847"):
    return (ts, f"DEBUG buzz_acp: agent_claimed agent={agent} channel={CH} scope=thread:{thread} affinity_hit=false",
            f"c-{ts}-c{agent}")


def ended(ts, how, agent=0, requeued=False):
    """The harness's line for that ending, after the one it writes first when it requeues the work."""
    line = (ts, ENDINGS[how].replace("agent=0", f"agent={agent}").replace("agent=1", f"agent={agent}"), f"c-{ts}-e")
    return ([(ts, REQUEUE, f"c-{ts}-q")] if requeued else []) + [line]


def turn(start, end, how, depth=0, agent=0, thread="d1eef847", tools=True, waiting=0):
    """One whole turn, with a tool call just before it ends. waiting and depth: the queue as it begins and
    after it ends. A failed one's work is requeued if depth > 0."""
    return ([claim(start, agent, thread), dispatch(start, 1, waiting)] + ([progress(end - 1)] if tools else [])
            + ended(end, how, agent, requeued=depth > 0 and how in FAILED) + [dispatch(end, 0, depth)])


def working(start, end, how, **queue):
    """A turn that makes a tool call every minute."""
    return turn(start, end, how, **queue) + [progress(ts) for ts in range(int(start) + 50, int(end), 60)]


def play(w, lines, until, start=T0):
    """Tick each minute from start, each tick reading its own minute of the lines. Returns {minute: state}."""
    states = {}
    for k in range(1, int(until) + 1):
        now = start + 60 * k
        due = [line for line in lines if now - 60 <= line[0] < now]
        states[k] = w.tick(now, sorted(pings(now - 60, now) + due, key=lambda line: line[0]))[0]
    return states


def throughout(lines, until, start=T0):
    """The state around every line, not only on the minute: just after it, and just before the next.
    Returns the changes, [(minutes from start, state)], so a gap between two lines can't hide between ticks."""
    t, changes = cw.new_tracker("inv", start), []
    lines = sorted(lines + pings(start, start + 60 * until), key=lambda line: line[0])
    for line, after in zip(lines, [*(line[0] for line in lines[1:]), start + 60 * until]):
        cw.feed(t, line[0], line[1])
        for now in (line[0], max(line[0], after - 0.001)):
            state = cw.evaluate(t, UP, now, True, True)[0]
            if not changes or changes[-1][1] != state:
                changes.append((round((now - start) / 60, 1), state))
    return changes


HEALTHY = [(0, "healthy")]


def test_the_harness_log_holds_every_ending():
    assert set(ENDINGS) == {"ok", *FAILED, *STOPPED}


@pytest.mark.parametrize("how", FAILED + STOPPED)
def test_after_any_ending_an_idle_role_is_healthy(how, tmp_path):
    w = World(tmp_path)
    assert set(play(w, [admitted(T0 + 5), *turn(T0 + 6, T0 + 30, how)], 40).values()) == {"healthy"}
    assert w.posted == []


@pytest.mark.parametrize("how", FAILED + STOPPED)
def test_an_ending_frees_only_its_own_agent(how):
    t = cw.new_tracker("inv", T0)
    for line in [claim(T0, 0, "aaaaaaaa"), claim(T0 + 1, 1, "bbbbbbbb"), dispatch(T0 + 1, 2, 0),
                 *ended(T0 + 9, how, agent=1), dispatch(T0 + 9, 0, 0)]:
        cw.feed(t, line[0], line[1])
    assert t["busy"] == [0] and list(t["turns"]) == ["0"] and cw.outstanding(t) and t["work_since"] == T0
    assert t["last_progress"] is None  # an ending isn't progress
    assert cw.evaluate(t, UP, T0 + 901, True, True, {**cw.BOUNDS, "unreachable": 9999})[0] == "not_consuming"


@pytest.mark.parametrize("how", FAILED + STOPPED)
def test_requeued_work_never_answered_is_caught_at_its_first_deadline(how, tmp_path):
    w = World(tmp_path)
    states = play(w, [admitted(T0 + 5), *turn(T0 + 6, T0 + 300, how, depth=1, tools=False)], 30)
    assert [k for k, s in states.items() if s != "healthy"] == list(range(16, 31))  # 15 min from T0 + 5


@pytest.mark.parametrize("how", FAILED + STOPPED)
def test_a_tick_between_an_ending_and_the_requeue_keeps_the_works_start(how, tmp_path):
    w = World(tmp_path)
    w.tick(T0 + 60, [*pings(T0, T0 + 60), claim(T0 + 6), dispatch(T0 + 6, 1, 0),
                      *ended(T0 + 59, how, requeued=how in FAILED)])
    _, state = w.tick(T0 + 120, [dispatch(T0 + 61, 0, 1), *pings(T0 + 60, T0 + 120)])
    assert state["roles"]["ripley"]["tracker"]["work_since"] == T0 + 6


@pytest.mark.parametrize("tools", [True, False], ids=["with-tool-calls", "with-none"])
@pytest.mark.parametrize("how", FAILED)
def test_repeated_failures_cannot_postpone_not_consuming(how, tools, tmp_path):
    # A four-minute turn every five minutes, each failing, its work requeued. Then one ends ok.
    w = World(tmp_path)
    lines = [admitted(T0 + 1)]
    for k in range(10):
        lines += turn(T0 + 2 + 300 * k, T0 + 242 + 300 * k, how, depth=1, tools=tools)
    states = play(w, lines + turn(T0 + 3002, T0 + 3242, "ok"), 60)
    first = next(k for k, s in states.items() if s == "not_consuming")
    # The deadline is 15 min after the first turn's last progress (at 241 s), or after the work's start.
    # A turn that began before it may finish first: with tool calls, one fails at 19:02.
    assert first == (20 if tools else 16)
    assert {s for k, s in states.items() if first <= k <= 54} == {"not_consuming"}  # no flapping
    assert {s for k, s in states.items() if k > 54} == {"healthy"}
    assert len(w.posted) == 2 and "is not consuming" in w.posted[0] and "has recovered" in w.posted[1]
    assert ("failed and retried" in w.posted[0]) == tools


def test_a_stream_of_new_conversations_that_each_fail_cannot_postpone_it_either(tmp_path):
    w = World(tmp_path)
    lines = [line for k in range(12) for line in
             [admitted(T0 + 1 + 240 * k), *turn(T0 + 2 + 240 * k, T0 + 200 + 240 * k, "error", depth=k + 1,
                                               waiting=k, thread=f"{k:08x}")]]
    states = play(w, lines, 48)
    assert set(list(states.values())[20:]) == {"not_consuming"}


def test_brief_failures_then_a_long_good_retry_stay_healthy(tmp_path):
    w = World(tmp_path)
    retry = [claim(T0 + 40), dispatch(T0 + 40, 1, 0), *[progress(T0 + s) for s in range(100, 3600, 300)],
             *ended(T0 + 3600, "ok"), dispatch(T0 + 3600, 0, 0)]
    lines = [admitted(T0 + 1), *turn(T0 + 2, T0 + 8, "error", depth=1), *turn(T0 + 14, T0 + 20, "exited", depth=1), *retry]
    assert set(play(w, lines, 70).values()) == {"healthy"}


def test_a_long_turn_that_fails_once_is_not_overdue_at_once(tmp_path):
    w = World(tmp_path)
    first = [claim(T0 + 2), dispatch(T0 + 2, 1, 0), *[progress(T0 + s) for s in range(100, 3600, 300)],
             *ended(T0 + 3600, "idle_timeout", requeued=True), dispatch(T0 + 3600, 0, 1)]
    states = play(w, [*first, *turn(T0 + 3606, T0 + 4000, "ok")], 80)
    assert set(states.values()) == {"healthy"}


@pytest.mark.parametrize("how", STOPPED)
def test_a_turn_redirected_by_newer_messages_keeps_the_progress_it_made(how, tmp_path):
    # Steering cancels the turn and restarts it with the new message: routine, and not a failure.
    w = World(tmp_path)
    lines = [line for k in range(12) for line in turn(T0 + 2 + 240 * k, T0 + 241 + 240 * k, how, depth=1)]
    assert set(play(w, lines, 48).values()) == {"healthy"}
    # With no tool call in any of them, the cancellations themselves are not progress.
    stuck = [line for k in range(12) for line in turn(T0 + 2 + 240 * k, T0 + 241 + 240 * k, how, depth=1, tools=False)]
    assert play(World(tmp_path / "stuck"), stuck, 48)[16] == "not_consuming"


# A failed turn's retry, redirected by a newer message (review of #88 at 2edf10a).
FAILED_ONCE = [admitted(T0 + 1), *turn(T0 + 2, T0 + 8, "error", depth=1)]


# The replacement is claimed at once, across a tick (review of #88 at d575eca), or, the agent having
# crashed three times in a minute, once the harness starts it again 5 min later.
@pytest.mark.parametrize("cancelled, replaced", [(1200, 1201), (1199, 1201), (1199, 1500)])
@pytest.mark.parametrize("how", STOPPED)
def test_a_good_retry_that_is_redirected_stays_healthy(how, cancelled, replaced, tmp_path):
    w = World(tmp_path)
    lines = [*FAILED_ONCE, *working(T0 + 14, T0 + cancelled, how, depth=1), *working(T0 + replaced, T0 + 2400, "ok")]
    assert set(play(w, lines, 55).values()) == {"healthy"} and w.posted == []
    assert throughout(lines, 55) == HEALTHY


@pytest.mark.parametrize("how", STOPPED)
def test_a_replacement_that_never_arrives_is_caught_15_minutes_after_the_cancellation(how, tmp_path):
    w = World(tmp_path)
    lines = [*FAILED_ONCE, *working(T0 + 14, T0 + 1199, how, depth=1)]
    states = play(w, lines, 90)
    assert {states[k] for k in range(1, 35)} == {"healthy"} and {states[k] for k in range(35, 91)} == {"not_consuming"}
    assert sum("is not consuming" in p for p in w.posted) == 1


@pytest.mark.parametrize("how", STOPPED)
def test_a_replacement_that_never_arrives_is_caught_while_other_conversations_succeed(how, tmp_path):
    lines = [*FAILED_ONCE, *turn(T0 + 14, T0 + 20, "error", depth=1), *working(T0 + 30, T0 + 1199, how, depth=1)]
    for k in range(8):  # the harness never takes it up again, though its agent works on
        lines += working(T0 + 1210 + 600 * k, T0 + 1800 + 600 * k, "ok", depth=1, waiting=1, thread=f"{k:08x}")
    states = play(World(tmp_path), lines, 95)
    assert {states[k] for k in range(1, 36)} == {"healthy"} and {states[k] for k in range(41, 96)} == {"not_consuming"}


@pytest.mark.parametrize("how", STOPPED)
def test_a_redirected_retry_that_waits_behind_another_conversation_stays_healthy(how, tmp_path):
    # The role's only agent takes up another conversation's work first, for half an hour.
    lines = [*FAILED_ONCE, *working(T0 + 14, T0 + 1199, how, depth=2),
             *working(T0 + 1201, T0 + 3000, "ok", depth=1, waiting=1, thread="bbbbbbbb"),
             *working(T0 + 3001, T0 + 3600, "ok")]
    assert set(play(World(tmp_path), lines, 75).values()) == {"healthy"} and throughout(lines, 75) == HEALTHY


@pytest.mark.parametrize("how", STOPPED)
def test_two_redirected_conversations_sharing_an_agent_stay_healthy(how, tmp_path):
    # The one that waits is still waiting when the other, 20 min into its turn, is redirected as well.
    lines = [*FAILED_ONCE, *working(T0 + 14, T0 + 1199, how, depth=2),
             *working(T0 + 1201, T0 + 2399, how, depth=2, waiting=1, thread="bbbbbbbb"),
             *working(T0 + 2401, T0 + 3000, "ok", depth=1, waiting=1),
             *working(T0 + 3001, T0 + 3600, "ok", thread="bbbbbbbb")]
    assert set(play(World(tmp_path), lines, 75).values()) == {"healthy"} and throughout(lines, 75) == HEALTHY


@pytest.mark.parametrize("failures", [1, 2])
@pytest.mark.parametrize("how", STOPPED)
def test_awaiting_a_replacement_covers_other_work_only_if_that_failed_once(how, failures):
    # One conversation fails, and waits while another's turn is redirected 20 min in, its replacement 5 min late.
    lines = [admitted(T0 + 1)]
    for k in range(failures):
        lines += turn(T0 + 2 + 10 * k, T0 + 8 + 10 * k, "error", depth=2, waiting=1, thread="aaaaaaaa")
    lines += working(T0 + 30, T0 + 1199, how, depth=2, waiting=1, thread="bbbbbbbb")
    lines += working(T0 + 1500, T0 + 2000, "ok", depth=1, waiting=1, thread="bbbbbbbb")
    lines += working(T0 + 2001, T0 + 2600, "ok", thread="aaaaaaaa")
    changes = throughout(lines, 60)
    assert changes == HEALTHY if failures == 1 else changes[1] == (20.0, "not_consuming")


@pytest.mark.parametrize("how", STOPPED)
def test_a_good_retry_redirected_again_and_again_stays_healthy(how, tmp_path):
    lines = [line for k in range(5) for line in working(T0 + 14 + 600 * k, T0 + 610 + 600 * k, how, depth=1)]
    lines = [*FAILED_ONCE, *lines, *working(T0 + 3014, T0 + 3600, "ok")]
    assert set(play(World(tmp_path), lines, 70).values()) == {"healthy"} and throughout(lines, 70) == HEALTHY


@pytest.mark.parametrize("how", STOPPED)
def test_a_redirected_retry_whose_replacement_fails_again_is_caught_at_once(how, tmp_path):
    w = World(tmp_path)
    lines = [*FAILED_ONCE, *working(T0 + 14, T0 + 1200, how, depth=1), *working(T0 + 1201, T0 + 1500, "error", depth=1)]
    for k in range(6):  # and it goes on failing, redirected each time too
        lines += working(T0 + 1510 + 300 * k, T0 + 1650 + 300 * k, how, depth=1)
        lines += working(T0 + 1651 + 300 * k, T0 + 1780 + 300 * k, "error", depth=1)
    states = play(w, lines, 55)
    assert {states[k] for k in range(1, 26)} == {"healthy"}  # the replacement fails at 25:00
    assert {states[k] for k in range(26, 56)} == {"not_consuming"}
    assert len(w.posted) == 1  # raised once, and not cleared by any redirection


@pytest.mark.parametrize("others", [0, 1], ids=["alone", "with-another-always-queued"])
@pytest.mark.parametrize("how", STOPPED)
def test_redirecting_between_failures_does_not_postpone_not_consuming(how, others, tmp_path):
    lines, queue = [admitted(T0 + 1)], {"depth": 1 + others, "waiting": others}
    for at in range(int(T0) + 2, int(T0) + 3000, 240):  # fails, its retry is redirected, the replacement fails
        lines += turn(at, at + 58, "error", **queue) + turn(at + 64, at + 148, how, **queue)
        lines += turn(at + 150, at + 233, "error", **queue)
    states = play(World(tmp_path), lines, 50)
    assert {states[k] for k in range(1, 16)} == {"healthy"} and {states[k] for k in range(17, 51)} == {"not_consuming"}


def test_a_turn_the_owner_stopped_lends_its_start_to_nothing_later():
    t = cw.new_tracker("inv", T0)
    for line in [*FAILED_ONCE, claim(T0 + 14), dispatch(T0 + 14, 1, 0), *ended(T0 + 60, "cancelled"),
                 dispatch(T0 + 60, 0, 0), claim(T0 + 5000)]:  # stopped, nothing queued; much later, a new message
        cw.feed(t, line[0], line[1])
    assert t["failing"] == {} and t["turns"]["0"][1] == T0 + 5000


# One conversation fails once, then waits while the role's only agent works on another.
WAITED = [admitted(T0 + 1), *turn(T0 + 2, T0 + 8, "error", depth=2, waiting=1, thread="aaaaaaaa"),
          *working(T0 + 9, T0 + 1800, "ok", depth=1, waiting=1, thread="bbbbbbbb")]


def test_work_that_failed_once_and_waited_behind_another_conversation_stays_healthy(tmp_path):
    lines = [*WAITED, *working(T0 + 1801, T0 + 3000, "ok", thread="aaaaaaaa")]
    assert set(play(World(tmp_path), lines, 60).values()) == {"healthy"} and throughout(lines, 60) == HEALTHY


def test_work_that_waited_and_then_keeps_failing_is_caught_15_minutes_on(tmp_path):
    lines = [line for k in range(9) for line in
             turn(T0 + 1801 + 300 * k, T0 + 2080 + 300 * k, "error", depth=1, thread="aaaaaaaa")]
    states = play(World(tmp_path), [*WAITED, *lines], 75)
    assert {states[k] for k in range(1, 45)} == {"healthy"} and {states[k] for k in range(46, 76)} == {"not_consuming"}


def test_other_conversations_successes_do_not_postpone_repeated_failures(tmp_path):
    lines = []
    for k in range(12):  # one agent: this conversation fails, another ends ok, and so on
        lines += turn(T0 + 2 + 300 * k, T0 + 60 + 300 * k, "error", depth=2, waiting=1, thread="aaaaaaaa")
        lines += turn(T0 + 61 + 300 * k, T0 + 295 + 300 * k, "ok", depth=1, waiting=1, thread=f"{k:08x}")
    states = play(World(tmp_path), lines, 60)
    assert {states[k] for k in range(20, 61)} == {"not_consuming"}


def test_one_agents_success_does_not_settle_anothers_failing_work(tmp_path):
    w = World(tmp_path)
    lines = []
    for k in range(12):  # agent 0 keeps failing in one thread; agent 1 keeps succeeding in others
        lines += turn(T0 + 2 + 300 * k, T0 + 60 + 300 * k, "error", depth=1, agent=0, thread="aaaaaaaa")
        lines += turn(T0 + 90 + 300 * k, T0 + 280 + 300 * k, "ok", depth=1, waiting=1, agent=1, thread=f"{k:08x}")
    lines += turn(T0 + 3602, T0 + 3650, "ok", agent=0, thread="aaaaaaaa")
    states = play(w, lines, 65)
    assert states[15] == "healthy" and {states[k] for k in range(20, 61)} == {"not_consuming"}
    assert {states[k] for k in range(62, 66)} == {"healthy"}
    assert sum("has recovered" in p for p in w.posted) == 1


@pytest.mark.parametrize("before", [0, 2], ids=["at-its-first-failure", "after-two-retries"])
def test_work_the_harness_gave_up_on_does_not_count_against_the_rest_of_the_queue(before, tmp_path):
    # One conversation's work is dropped (an auth error, say) while others wait behind it, and the queue
    # doesn't empty for 40 min.
    w, lines = World(tmp_path), []
    for at in (T0 + 2, T0 + 14)[:before]:
        lines += turn(at, at + 6, "error", depth=5, waiting=4, thread="aaaaaaaa")
    lines += [claim(T0 + 30, thread="aaaaaaaa"), dispatch(T0 + 30, 1, 4), *ended(T0 + 60, "error"), dispatch(T0 + 60, 0, 4)]
    for k in range(4):
        lines += turn(T0 + 61 + 600 * k, T0 + 650 + 600 * k, "ok", depth=3 - k, waiting=3 - k, thread=f"{k:08x}")
    assert set(play(w, lines, 60).values()) == {"healthy"}


def test_an_errors_own_text_is_not_read_as_another_line():
    t = cw.new_tracker("inv", T0)
    cw.feed(t, T0 + 1, claim(T0 + 1)[1])
    cw.feed(t, T0 + 2, ENDINGS["error"] + ": relay connection lost; POST /events returned non-retriable HTTP 403")
    assert t["busy"] == [] and t["last_lost"] is None and t["metric_refused"] == 0


def test_in_the_harnesss_own_log_a_replacement_takes_the_cancelled_turns_start():
    t, starts = cw.new_tracker("inv", T0), []
    for ts, message, _ in HARNESS_LOG["after-one-failure"]:
        cw.feed(t, ts, message)
        if "agent_claimed" in message:
            starts.append((ts, t["turns"]["0"][1]))
    # Twice: a first turn, which fails; its retry, which is cancelled; and the replacement.
    for first, retry, replacement in (starts[:3], starts[3:6]):
        assert first[0] == first[1] and retry[0] == retry[1] and replacement[1] == retry[0] < replacement[0]


def test_the_harnesss_own_redirections_stay_healthy_when_the_retry_was_long():
    # The same log, with 20 min of work put into each retry before the message that redirects it. After a
    # cancel-drain timeout the harness restarts its agent, and claims the replacement over a second later.
    log, lines, later, admissions = HARNESS_LOG["after-one-failure"], [], 0, 0
    for ts, message, cursor in log:
        admissions += "admitted event" in message
        if "admitted event" in message and admissions in (2, 4):
            lines += [progress(ts + later + s) for s in range(0, 1200, 60)]
            later += 1200
        lines.append((ts + later, message, cursor))
    gaps = [b[0] - a[0] for a, b in zip(lines, lines[5:]) if "cancel_drain_timeout" in a[1] and "agent_claimed" in b[1]]
    assert len(gaps) == 1 and gaps[0] > 1
    assert throughout(lines, 45, start=log[0][0]) == HEALTHY


@pytest.mark.parametrize("run, later", [
    ("cancelled", "healthy"), ("two-agents", "healthy"), ("after-one-failure", "healthy"),
    ("one-agent", "not_consuming")])  # the breaker opened with two messages still queued, and nobody to take them
def test_the_harness_logs_replayed(run, later, tmp_path):
    lines = [(ts - HARNESS_LOG[run][0][0] + T0, message, cursor) for ts, message, cursor in HARNESS_LOG[run]]
    states = play(World(tmp_path), lines, 30)
    assert {states[k] for k in range(1, 15)} == {"healthy"} and states[30] == later


# --- review finding 3: missing evidence must never establish recovery ----------------------------

def _not_receiving(w):
    relay = [mention(1, T0 + 5)]
    for k in range(1, 5):
        now = T0 + 60 * k
        w.tick(now, pings(now - 60, now + 1), relay)
    assert w.tick(T0 + 300, pings(T0 + 240, T0 + 301), relay)[0] == "not_receiving"
    return relay


def test_an_unreadable_relay_does_not_close_not_receiving(tmp_path):
    w = World(tmp_path)
    _not_receiving(w)
    for k in range(6, 12):
        now = T0 + 60 * k
        assert w.tick(now, pings(now - 60, now + 1), relay_ok=False)[0] == "not_receiving"
    assert not any("recovered" in p for p in w.posted)


def test_matching_while_the_relay_is_unreadable_is_degraded_not_healthy(tmp_path):
    w = World(tmp_path)
    relay = _not_receiving(w)
    now = T0 + 360
    state, _ = w.tick(now, pings(now - 60, now + 1) + [admitted(T0 + 330)], relay_ok=False)
    assert state == "degraded"
    assert not any("recovered" in p for p in w.posted)
    now = T0 + 420
    assert w.tick(now, pings(now - 60, now + 1), relay)[0] == "healthy"  # positive evidence, at last
    assert "ripley has recovered" in w.posted[-1]


def test_an_unreadable_journal_neither_fails_nor_recovers(tmp_path):
    w = World(tmp_path / "a")
    relay = _not_receiving(w)
    state, saved = w.tick(T0 + 360, journal_ok=False, relay=relay)
    assert state == "degraded" and saved["roles"]["ripley"]["incident"]["state"] == "not_receiving"
    w2 = World(tmp_path / "b")
    assert w2.tick(T0 + 60, journal_ok=False)[0] == "degraded" and w2.posted == []


def test_sustained_blindness_is_notified_once_then_its_end(tmp_path):
    w = World(tmp_path)
    for k in range(1, 20):
        now = T0 + 60 * k
        w.tick(now, pings(now - 60, now + 1), relay_ok=False)
    blind = [p for p in w.posted if "comms-watch is blind" in p]
    assert len(blind) == 1 and "relay unreadable" in blind[0]
    now = T0 + 60 * 20
    w.tick(now, pings(now - 60, now + 1), [])
    assert "comms-watch has recovered" in w.posted[-1]


# --- review finding 4: a failure is delivered before its recovery, across restarts ----------------

def test_an_undelivered_failure_is_delivered_before_its_recovery(tmp_path):
    w = World(tmp_path, buzz_up=False, ntfy_up=False)
    relay = _not_receiving(w)  # the failure happens while Buzz and ntfy are both down
    item = json.loads(w.path.read_text())["outbox"][0]
    assert item["kind"] == "failure" and item["delivered_at"] is None
    assert item["attempts"] >= 1 and item["push_attempts"] >= 1 and item["pushed_at"] is None
    w.buzz_up = True  # the next tick, after a restart: the role is fine again and Buzz is back
    now = T0 + 360
    assert w.tick(now, pings(now - 60, now + 1) + [admitted(T0 + 330)], relay)[0] == "healthy"
    assert len(w.posted) == 2
    assert "not receiving" in w.posted[0] and "has recovered" in w.posted[1]
    assert json.loads(w.path.read_text())["outbox"] == []


def test_ntfy_is_pushed_once_per_item_not_every_tick(tmp_path):
    w = World(tmp_path, buzz_up=False)
    relay = [mention(1, T0 + 5)]
    for k in range(1, 12):
        now = T0 + 60 * k
        w.tick(now, pings(now - 60, now + 1), relay)
    assert len(w.pushed) == 1


def test_a_restarted_service_does_not_notify_twice(tmp_path):
    w = World(tmp_path)
    relay = _not_receiving(w)
    count = len(w.posted)
    for k in range(6, 20):  # every tick reloads from disk, as after a restart
        now = T0 + 60 * k
        w.tick(now, pings(now - 60, now + 1), relay)
    assert len(w.posted) == count == 1


def test_an_open_incident_is_renotified_hourly(tmp_path):
    w = World(tmp_path)
    relay = _not_receiving(w)
    for k in range(6, 70):
        now = T0 + 60 * k
        w.tick(now, pings(now - 60, now + 1), relay)
    assert sum("still not receiving" in p for p in w.posted) == 1


# --- review finding 5: D5's ntfy payload -------------------------------------------------------

def test_the_ntfy_payload_is_the_subject_state_and_times_only(tmp_path):
    w = World(tmp_path, buzz_up=False)
    _not_receiving(w)
    assert len(w.pushed) == 1
    text = w.pushed[0]
    assert re.fullmatch(r"ripley not_receiving since [0-9: -]+ ET \(at [0-9: -]+ ET\)", text), text
    assert CH not in text and "mention" not in text and "channel" not in text


# --- re-review finding 1: a failed ntfy push is retried, with backoff ------------------------------

def test_ntfy_restored_while_buzz_stays_down_reaches_the_owner(tmp_path):
    # The reviewer's case: Buzz and ntfy both down when the failure happens; ntfy alone comes back
    # and the watch runs on for 75 minutes.
    w = World(tmp_path, buzz_up=False, ntfy_up=False)
    relay = _not_receiving(w)
    assert w.pushed == []
    w.ntfy_up = True
    restored = T0 + 300
    pushed_at = []
    for k in range(6, 6 + 75):
        now = T0 + 60 * k
        before = len(w.pushed)
        w.tick(now, pings(now - 60, now + 1), relay)
        pushed_at += [now] * (len(w.pushed) - before)
    assert w.posted == []
    first = w.pushed[0]
    assert first.startswith("ripley not_receiving since") and pushed_at[0] - restored <= 900
    assert w.pushed.count(first) == 1  # landed once, never pushed again
    assert len(w.pushed) == 2 and pushed_at[1] >= T0 + 3600  # and the hourly repeat, by ntfy
    # Buzz comes back after a restart: the failure, then one repeat, in order. Nothing is pushed again.
    w.buzz_up = True
    now = T0 + 60 * 81
    w.tick(now, pings(now - 60, now + 1), relay)
    assert len(w.posted) == 2 and "is not receiving" in w.posted[0] and "still not receiving" in w.posted[1]
    assert len(w.pushed) == 2 and json.loads(w.path.read_text())["outbox"] == []


def test_ntfy_retries_back_off_to_a_cap_and_keep_going(tmp_path):
    w = World(tmp_path, buzz_up=False, ntfy_up=False)
    tries = []
    real = w.push

    def push(text):
        tries.append(now)
        real(text)
    w.push = push
    relay = [mention(1, T0 + 5)]
    for k in range(1, 70):
        now = T0 + 60 * k
        w.tick(now, pings(now - 60, now + 1), relay)
    gaps = [b - a for a, b in zip(tries, tries[1:])]
    assert gaps[:5] == [60, 120, 240, 480, 900] and set(gaps[5:]) == {900}
    saved = json.loads(w.path.read_text())["outbox"]
    assert saved[0]["push_attempts"] == len(tries) and saved[0]["pushed_at"] is None


def test_a_failed_push_holds_back_later_pushes_so_ntfy_keeps_the_order(tmp_path):
    outbox = []
    cw.incident_step(None, "not_receiving", "e", "ripley", T0, outbox)
    cw.incident_step({"state": "not_receiving", "since": T0, "notified": T0}, "healthy", "", "ripley", T0 + 60,
                     outbox)
    pushed = []

    def push(text):
        if "recovered" not in text and not pushed_ok:
            raise OSError("down")
        pushed.append(text)

    def post(_):
        raise OSError("down")
    pushed_ok = False
    outbox = cw.deliver(outbox, post, push, T0 + 60)
    assert pushed == []  # the recovery waits behind the failure's failed push
    pushed_ok = True
    outbox = cw.deliver(outbox, post, push, T0 + 130)
    assert [p.split()[1] for p in pushed] == ["not_receiving", "recovered"]


# --- re-review finding 2: one unreadable source never stops the tick ---------------------------------

def journal_json(lines):
    return "\n".join(json.dumps({"__REALTIME_TIMESTAMP": str(int(ts * 1e6)), "MESSAGE": msg, "__CURSOR": cur})
                     for ts, msg, cur in lines) + "\n"


class Spark:
    """tick() itself, run tick after tick with its state on disk, its reads and posts faked at the
    process boundary: journalctl through subprocess.run, so read_journal's own handling is tested."""

    def __init__(self, tmp_path, monkeypatch):
        self.path = tmp_path / "watch.json"
        self.relay, self.journal, self.hung = [], {"ripley": [], "brett": []}, set()
        self.posted, self.pushed, self.crew_error = [], [], None
        self.started = {"ripley": T0, "brett": T0}
        keys = {"ripley": ROLE, "brett": "cc" * 32}
        monkeypatch.setattr(cw, "STATE", tmp_path)
        monkeypatch.setattr(cw, "FAULT", {"since": None, "incident": None, "outbox": []})
        monkeypatch.setattr(cw, "UNSAVED", {"state": None, "error": None}, raising=False)

        def crew():
            if self.crew_error:
                raise self.crew_error
            return OWNER, keys, {r: {OWNER} for r in keys}, set()
        monkeypatch.setattr(cw, "crew", crew)
        monkeypatch.setattr(cw, "unit_status", lambda r, local: (UP, self.started[r], f"inv-{r}"))
        monkeypatch.setattr(cw, "relay_rows", lambda keys: list(self.relay))
        monkeypatch.setattr(cw, "post_buzz", lambda text, owner: self.posted.append(text))
        monkeypatch.setattr(cw, "post_ntfy", lambda text: self.pushed.append(text))

        def run(argv, **kw):
            assert argv[0] == "journalctl"
            role = argv[2].split("@")[1]
            if role in self.hung:
                raise subprocess.TimeoutExpired(argv, kw.get("timeout"))
            if "--after-cursor" in argv:
                cur = argv[argv.index("--after-cursor") + 1]
                lines = [l for l in self.journal[role] if l[2] > cur]
            else:
                lines = self.journal[role]
            return subprocess.CompletedProcess(argv, 0, journal_json(lines), "")
        monkeypatch.setattr(cw.subprocess, "run", run)

    def tick(self, now):
        for role in self.journal:
            self.journal[role] += [(t, "DEBUG buzz_acp::relay: sent ping to relay", f"c-{t:014.3f}")
                                   for t in range(int(now - 60), int(now + 1), 30)]
        cw.run_tick(now)
        try:
            return json.loads(self.path.read_text())
        except (OSError, ValueError):
            return None  # a test has made it unusable


def test_a_journal_that_times_out_leaves_the_other_roles_judged_and_the_outbox_delivered(tmp_path, monkeypatch):
    sp = Spark(tmp_path, monkeypatch)
    sp.relay = [{"recipient": "cc" * 32, "author": OWNER, "id": "e1" * 32, "received": T0 + 5, "channel": CH}]
    for k in range(1, 6):
        state = sp.tick(T0 + 60 * k)
    assert state["roles"]["brett"]["state"] == "not_receiving" and len(sp.posted) == 1
    sp.hung = {"ripley"}  # ripley's journalctl now times out, every tick
    sp.journal["brett"].append((T0 + 330, f"DEBUG buzz_acp: admitted event — resolved session scope "
                                          f"channel_id={CH} scope=x", "c-1800000330.000-a"))
    states = []
    for k in range(6, 20):
        now = T0 + 60 * k
        state = sp.tick(now)
        assert state["roles"]["brett"]["at"] == now  # judged every tick
        states.append(state["roles"]["ripley"]["state"])
    assert state["roles"]["brett"]["state"] == "healthy" and "brett has recovered" in sp.posted[1]
    assert set(states) == {"degraded"} and state["outbox"] == []
    blind = [p for p in sp.posted if "comms-watch is blind" in p]
    assert len(blind) == 1 and "ripley's journal unreadable" in blind[0]
    sp.hung = set()
    state = sp.tick(T0 + 60 * 20)
    assert state["roles"]["ripley"]["state"] == "healthy" and "comms-watch has recovered" in sp.posted[-1]


def test_ticks_that_fail_outright_still_deliver_and_become_blindness(tmp_path, monkeypatch):
    sp = Spark(tmp_path, monkeypatch)
    sp.tick(T0 + 60)
    # A failure was queued while Buzz was down; then every tick fails before reading anything.
    state = json.loads(sp.path.read_text())
    cw.incident_step(None, "not_receiving", "e", "ripley", T0 + 60, state["outbox"])
    cw.save(sp.path, state)
    sp.crew_error = RuntimeError("crew/allowlist.yaml unreadable")
    for k in range(2, 14):
        sp.tick(T0 + 60 * k)
    assert "ripley is not receiving" in sp.posted[0]  # delivered by the failed tick, as the owner last known
    blind = [p for p in sp.posted if "comms-watch is blind" in p]
    assert len(blind) == 1 and "its ticks failing" in blind[0] and "allowlist" in blind[0]
    sp.crew_error = None
    sp.tick(T0 + 60 * 14)
    assert "comms-watch has recovered" in sp.posted[-1]


def test_read_journal_returns_none_on_a_timeout(monkeypatch):
    def hang(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw["timeout"])
    monkeypatch.setattr(cw.subprocess, "run", hang)
    assert cw.read_journal("ripley", None, T0, "inv") is None


# --- re-review finding 3: missing systemd evidence is degraded, never a recovery ---------------------

def test_an_active_unit_with_no_start_time_neither_recovers_nor_loses_its_evidence(tmp_path):
    for broken in [(UP, None, "inv-1"), (UP, T0, ""), (None, None, "")]:
        w = World(tmp_path / str(len(broken[2])) / str(broken[0] is None))
        relay = _not_receiving(w)
        w.unit = broken
        for k in range(6, 18):
            now = T0 + 60 * k
            state, saved = w.tick(now, pings(now - 60, now + 1), relay)
            assert state == "degraded", broken
            rec = saved["roles"]["ripley"]
            assert rec["incident"]["state"] == "not_receiving" and rec["tracker"]["pending"], broken
        assert not any("recovered" in p for p in w.posted), broken
        blind = [p for p in w.posted if "comms-watch is blind" in p]
        assert len(blind) == 1 and "ripley's unit status unreadable" in blind[0], broken
        w.unit = (UP, T0, "inv-1")  # systemd reads again: the mention is still outstanding
        now = T0 + 60 * 18
        assert w.tick(now, pings(now - 60, now + 1), relay)[0] == "not_receiving"
        assert sum("ripley is not receiving" in p for p in w.posted) == 1  # the same incident, not a new one


def _systemctl(monkeypatch, stdout="", rc=0, exc=None):
    def run(argv, **kw):
        assert argv[:2] == ["systemctl", "show"] and "--timestamp=unix" in argv
        if exc:
            raise exc
        return subprocess.CompletedProcess(argv, rc, stdout, "")
    monkeypatch.setattr(cw.subprocess, "run", run)


def test_unit_status_reads_systemds_unix_start_time_and_reports_what_it_cannot_read(monkeypatch, tmp_path):
    monkeypatch.setattr(cw, "BUDGET_STATE", tmp_path)
    monkeypatch.setattr(cw, "MODE_FILE", tmp_path / "mode")
    _systemctl(monkeypatch, "ActiveState=active\nUnitFileState=enabled\nActiveEnterTimestamp=@1797820627\n"
                            "InvocationID=d2bd\n")
    assert cw.unit_status("ripley", False) == (UP, 1797820627.0, "d2bd")
    _systemctl(monkeypatch, "ActiveState=active\nUnitFileState=enabled\nActiveEnterTimestamp=\nInvocationID=d2bd\n")
    assert cw.unit_status("ripley", False)[1] is None
    _systemctl(monkeypatch, "ActiveState=active\nUnitFileState=enabled\nActiveEnterTimestamp=Sun 2026-12-20\n")
    assert cw.unit_status("ripley", False)[1] is None
    _systemctl(monkeypatch, "", rc=1)
    assert cw.unit_status("ripley", False)[0] is None
    _systemctl(monkeypatch, exc=subprocess.TimeoutExpired(["systemctl"], 30))
    assert cw.unit_status("ripley", False)[0] is None


# --- second re-review: a saved state that can't be used is never overwritten ---------------------------

def _unreadable(path):
    path.chmod(0)
    return lambda: path.chmod(0o600)


def _holding(damaged):
    def damage(path):
        good = path.read_bytes()
        path.write_bytes(damaged(good))
        return lambda: path.write_bytes(good)
    return damage


DAMAGE = {
    "unreadable": _unreadable,
    "truncated": _holding(lambda good: good[: len(good) // 2]),
    "empty": _holding(lambda good: b""),
    "not utf-8": _holding(lambda good: b"\xff\xfe" + good),
    "null": _holding(lambda good: b"null"),
    "a null outbox": _holding(lambda good: json.dumps({**json.loads(good), "outbox": None}).encode()),
    "a foreign outbox item": _holding(lambda good: json.dumps({**json.loads(good), "outbox": [{"a": 1}]}).encode()),
    "a malformed incident": _holding(lambda good: json.dumps(
        {**json.loads(good), "watch": {"incident": "x"}}).encode()),
    "a malformed role": _holding(lambda good: json.dumps({**json.loads(good), "roles": {"ripley": []}}).encode()),
}


@pytest.mark.parametrize("kind", DAMAGE)
def test_a_saved_state_that_cannot_be_used_is_kept_reported_and_resumed_from(kind, tmp_path, monkeypatch):
    if kind == "unreadable" and os.geteuid() == 0:
        pytest.skip("root reads a mode-0 file")
    sp = Spark(tmp_path, monkeypatch)
    sp.relay = [{"recipient": k, "author": OWNER, "id": i * 32, "received": T0 + 5, "channel": CH}
                for k, i in ((ROLE, "e1"), ("cc" * 32, "e2"))]
    buzz = cw.post_buzz

    def down(*_):
        raise OSError("down")
    monkeypatch.setattr(cw, "post_buzz", down)
    monkeypatch.setattr(cw, "post_ntfy", down)
    for k in range(1, 6):
        before = sp.tick(T0 + 60 * k)
    assert [o["subject"] for o in before["outbox"]] == ["ripley", "brett"]
    incidents = {r: before["roles"][r]["incident"] for r in ("ripley", "brett")}
    assert all(incidents.values())

    # The file goes bad with its directory still writable, and Buzz back. Nothing reads or replaces it.
    monkeypatch.setattr(cw, "post_buzz", buzz)
    repair = DAMAGE[kind](sp.path)
    inode, damaged = sp.path.stat().st_ino, None if kind == "unreadable" else sp.path.read_bytes()
    for k in range(6, 16):
        sp.tick(T0 + 60 * k)
        assert sp.path.stat().st_ino == inode
    assert sp.posted == []  # not yet 10 min
    for k in range(16, 20):
        sp.tick(T0 + 60 * k)
    assert sp.path.stat().st_ino == inode and (damaged is None or sp.path.read_bytes() == damaged)
    assert len(sp.posted) == 1 and "can't use its saved state" in sp.posted[0]

    repair()
    after = sp.tick(T0 + 60 * 20)
    assert ["ripley is not receiving" in p for p in sp.posted[1:3]] == [True, False]
    assert "brett is not receiving" in sp.posted[2]
    assert len(sp.posted) == 4 and "saved state has recovered" in sp.posted[3]
    assert {r: after["roles"][r]["incident"] for r in incidents} == incidents  # the same ones, still open
    sp.tick(T0 + 60 * 21)
    assert len(sp.posted) == 4


def test_a_saved_state_fault_reaches_ntfy_when_buzz_is_down(tmp_path, monkeypatch):
    sp = Spark(tmp_path, monkeypatch)
    sp.tick(T0 + 60)
    sp.path.write_text("{")

    def down(*_):
        raise OSError("down")
    monkeypatch.setattr(cw, "post_buzz", down)
    for k in range(2, 20):
        sp.tick(T0 + 60 * k)
    assert len(sp.pushed) == 1 and sp.pushed[0].startswith("comms-watch's saved state not_usable since")
    assert sp.path.read_text() == "{"


def test_a_first_run_with_no_saved_state_starts_empty_and_reports_no_fault(tmp_path, monkeypatch):
    sp = Spark(tmp_path, monkeypatch)
    assert not sp.path.exists()
    for k in range(1, 15):
        state = sp.tick(T0 + 60 * k)
    assert state["roles"]["ripley"]["state"] == "healthy" and sp.posted == [] and sp.pushed == []


# --- #84: a state that can't be saved is carried in memory ----------------------------------------------

class Outage(Spark):
    """Spark, with Buzz, ntfy and the state directory each able to go down, and the service to restart."""

    def __init__(self, tmp_path, monkeypatch):
        super().__init__(tmp_path, monkeypatch)
        self.down = set()
        self.relay = [{"recipient": ROLE, "author": OWNER, "id": "e1" * 32, "received": T0 + 5, "channel": CH}]
        real = cw.save

        def through(name, sent):
            def send(text, *_):
                if name in self.down:
                    raise OSError(f"{name} is down")
                sent.append(text)
            return send

        def save(path, data):
            if "disk" in self.down:
                raise OSError(28, "No space left on device")
            real(path, data)
        monkeypatch.setattr(cw, "post_buzz", through("buzz", self.posted))
        monkeypatch.setattr(cw, "post_ntfy", through("ntfy", self.pushed))
        monkeypatch.setattr(cw, "save", save)

    def ticks(self, first, last):
        for k in range(first, last + 1):
            state = self.tick(T0 + 60 * k)
        return state

    def admit(self, role, ts):
        """The role's harness admits a mention, which accounts for its oldest outstanding one."""
        self.journal[role].append((ts, f"DEBUG buzz_acp: admitted event — resolved session scope channel_id={CH} "
                                       "scope=x", f"c-{ts:014.3f}-a"))
        self.journal[role].append((ts + 1, 'DEBUG buzz_acp: agent_returned agent=0 outcome="ok"',
                                   f"c-{ts + 1:014.3f}-r"))
        self.journal[role].append((ts + 1, "DEBUG buzz_acp: dispatch_pending dispatched=1 queue_depth=0",
                                   f"c-{ts + 1:014.3f}-s"))

    def restart(self):
        """A new process: whatever was held only in memory is gone."""
        cw.UNSAVED.update(state=None, error=None)
        cw.FAULT.update(since=None, incident=None, outbox=[])


def told(sent, *words):
    return sum(all(w in text for w in words) for text in sent)


RIPLEY_DOWN, RIPLEY_UP = "ripley is not receiving", "ripley has recovered"  # the first tick of each is 4 and 6


def test_a_new_failure_is_posted_once_while_the_state_cannot_be_saved(tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    sp.ticks(1, 3)
    sp.down = {"disk"}
    sp.ticks(4, 13)
    assert told(sp.posted, RIPLEY_DOWN) == 1


def test_a_failure_already_queued_on_disk_is_posted_once(tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    sp.down = {"buzz", "ntfy"}
    assert len(sp.ticks(1, 5)["outbox"]) == 1
    sp.down = {"disk"}
    sp.ticks(6, 15)
    assert told(sp.posted, RIPLEY_DOWN) == 1


def test_a_new_failure_is_pushed_once_when_buzz_is_down_too(tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    sp.ticks(1, 3)
    sp.down = {"disk", "buzz"}
    sp.ticks(4, 13)
    assert told(sp.pushed, "ripley not_receiving") == 1 and sp.posted == []


def test_a_recovery_is_posted_once_while_the_state_cannot_be_saved(tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    sp.ticks(1, 5)
    sp.down = {"disk"}
    sp.admit("ripley", T0 + 330)
    sp.ticks(6, 15)
    assert told(sp.posted, RIPLEY_DOWN) == 1 and told(sp.posted, RIPLEY_UP) == 1


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes to a read-only directory")
def test_a_really_unwritable_directory_posts_once_and_is_saved_to_once_writable(tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    sp.ticks(1, 3)
    before = sp.path.read_bytes()
    tmp_path.chmod(0o500)
    try:
        sp.ticks(4, 13)
        assert sp.path.read_bytes() == before
    finally:
        tmp_path.chmod(0o700)
    state = sp.ticks(14, 14)
    assert told(sp.posted, RIPLEY_DOWN) == 1
    assert state["roles"]["ripley"]["incident"]["since"] == T0 + 240


def test_a_failed_tick_continues_from_memory_too(tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    sp.down = {"buzz", "ntfy"}
    sp.ticks(1, 5)
    sp.down = {"disk"}
    sp.ticks(6, 7)
    sp.crew_error = RuntimeError("crew/allowlist.yaml unreadable")
    sp.ticks(8, 12)
    sp.crew_error = None
    sp.ticks(13, 14)
    assert told(sp.posted, RIPLEY_DOWN) == 1


def test_the_first_save_that_works_writes_the_latest_state_not_the_file_it_left(tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    stale = sp.ticks(1, 5)  # ripley's incident is open, posted and saved
    assert stale["roles"]["ripley"]["incident"]
    sp.down = {"disk"}
    sp.admit("ripley", T0 + 330)
    sp.relay.append({"recipient": "cc" * 32, "author": OWNER, "id": "e2" * 32, "received": T0 + 400, "channel": CH})
    assert sp.ticks(6, 20) == stale  # the file is as it was; ripley recovered at 6, brett failed at 10
    latest = json.loads(json.dumps(cw.UNSAVED["state"]))
    sp.down = {"buzz", "ntfy"}  # nothing is delivered on the tick that saves
    saved = sp.ticks(21, 21)
    assert cw.UNSAVED == {"state": None, "error": None}
    assert saved["roles"]["ripley"]["incident"] is None and saved["roles"]["ripley"]["state"] == "healthy"
    assert saved["roles"]["brett"]["incident"] == latest["roles"]["brett"]["incident"]
    assert saved["roles"]["brett"]["incident"]["since"] == T0 + 600
    for role in ("ripley", "brett"):  # the journal's place and the mentions known, too
        old, new = latest["roles"][role]["tracker"], saved["roles"][role]["tracker"]
        assert new["cursor"] > old["cursor"] > stale["roles"][role]["tracker"]["cursor"]
        assert new["known"] == old["known"]
    # A restart now resumes from what was saved: nothing already posted is posted again.
    sp.restart()
    sp.down = set()
    sp.ticks(22, 40)
    assert [told(sp.posted, w) for w in (RIPLEY_DOWN, RIPLEY_UP, "brett is not receiving")] == [1, 1, 1]


@pytest.mark.parametrize("order", list(itertools.permutations(["buzz", "ntfy", "disk"])), ids="-".join)
def test_buzz_ntfy_and_writes_all_down_then_back_in_each_order(order, tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    sp.ticks(1, 3)
    sp.down = {"buzz", "ntfy", "disk"}
    sp.ticks(4, 5)  # ripley fails at 4
    sp.admit("ripley", T0 + 330)  # and recovers at 6
    sp.relay.append({"recipient": "cc" * 32, "author": OWNER, "id": "e2" * 32, "received": T0 + 400, "channel": CH})
    sp.ticks(6, 20)  # brett fails at 10; the fault is due from 14
    assert sp.posted == sp.pushed == []
    k = 20
    for service in order:  # each comes back 17 min after the last: longer than ntfy's longest backoff
        sp.down.remove(service)
        state = sp.ticks(k + 1, k + 17)
        k += 17
    # Buzz has each notice once, each subject's failure before its recovery.
    notices = [RIPLEY_DOWN, RIPLEY_UP, "brett is not receiving", "comms-watch can't save its state",
               "comms-watch's saved state has recovered"]
    assert [told(sp.posted, n) for n in notices] == [1] * 5
    at = [next(i for i, text in enumerate(sp.posted) if n in text) for n in notices]
    assert at[0] < at[1] < at[2] and at[3] < at[4]
    # ntfy has each once if it was back before Buzz, and those queued in the outage not at all otherwise.
    minimal = ["ripley not_receiving since", "ripley recovered", "brett not_receiving since",
               "comms-watch's saved state not_saved since"]
    assert [told(sp.pushed, n) for n in minimal] == [int(order.index("ntfy") < order.index("buzz"))] * 4
    # The file holds the present, with nothing waiting, and a restart repeats nothing.
    assert state["outbox"] == [] and state["roles"]["ripley"]["incident"] is None
    assert state["roles"]["brett"]["incident"]["since"] == T0 + 600
    sent = len(sp.posted), len(sp.pushed)
    sp.restart()
    sp.tick(T0 + 60 * (k + 1))
    assert (len(sp.posted), len(sp.pushed)) == sent


def test_a_restart_during_the_outage_repeats_a_delivered_notice_at_most_once(tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    sp.ticks(1, 3)
    sp.down = {"disk"}
    sp.ticks(4, 8)
    assert told(sp.posted, RIPLEY_DOWN) == 1
    sp.restart()
    sp.ticks(9, 20)
    assert told(sp.posted, RIPLEY_DOWN) == 2  # once more, not once a tick


def test_a_restart_during_the_outage_loses_what_was_only_queued_in_memory(tmp_path, monkeypatch):
    """The documented limit ("What a restart loses"), pinned: undelivered notices held only in memory go
    with the process. A failure that still holds is found again; one that came and went is not."""
    sp = Outage(tmp_path, monkeypatch)
    sp.ticks(1, 3)
    sp.down = {"buzz", "ntfy", "disk"}
    sp.ticks(4, 5)
    sp.admit("ripley", T0 + 330)
    sp.relay.append({"recipient": "cc" * 32, "author": OWNER, "id": "e2" * 32, "received": T0 + 400, "channel": CH})
    sp.ticks(6, 11)
    assert [(o["subject"], o["kind"]) for o in cw.UNSAVED["state"]["outbox"]] == [
        ("ripley", "failure"), ("ripley", "recovery"), ("brett", "failure")]
    sp.restart()
    sp.down = set()
    sp.ticks(12, 20)
    assert told(sp.posted, "ripley") == 0  # lost: it failed and recovered in the outage
    assert told(sp.posted, "brett is not receiving") == 1  # still failing, so detected again


@pytest.mark.parametrize("kind", DAMAGE)
def test_a_file_that_goes_bad_while_the_state_is_in_memory_is_not_overwritten(kind, tmp_path, monkeypatch):
    if kind == "unreadable" and os.geteuid() == 0:
        pytest.skip("root reads a mode-0 file")
    sp = Outage(tmp_path, monkeypatch)
    sp.ticks(1, 3)
    sp.down = {"disk"}
    sp.ticks(4, 5)
    repair = DAMAGE[kind](sp.path)
    inode, damaged = sp.path.stat().st_ino, None if kind == "unreadable" else sp.path.read_bytes()
    sp.down = set()  # writes work again, but the file is not one to write over
    sp.admit("ripley", T0 + 330)
    sp.ticks(6, 20)
    assert sp.path.stat().st_ino == inode and (damaged is None or sp.path.read_bytes() == damaged)
    assert told(sp.posted, RIPLEY_DOWN) == told(sp.posted, RIPLEY_UP) == 1  # still judged, from memory
    assert told(sp.posted, "can't save its state") == 1
    repair()
    state = sp.ticks(21, 21)  # the repaired file is the older one: memory's state replaces it
    assert state["roles"]["ripley"]["incident"] is None and state["roles"]["ripley"]["at"] == T0 + 60 * 21
    assert told(sp.posted, "saved state has recovered") == 1 and cw.UNSAVED["state"] is None


MONITORING_CONTINUES = ("Monitoring continues from memory wherever evidence remains available. If the service "
                        "restarts before persistence recovers, undelivered notices may be lost and delivered "
                        "notices may repeat.")


@pytest.mark.parametrize("buzz_up", [True, False], ids=["buzz", "ntfy"])
@pytest.mark.parametrize("hung", [{"ripley"}, {"ripley", "brett"}], ids=["one-journal", "every-journal"])
def test_unreadable_journals_and_failed_writes_together_are_told_without_contradiction(
        hung, buzz_up, tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    sp.relay = []
    sp.ticks(1, 3)
    sp.hung, sp.down = set(hung), {"disk"} | (set() if buzz_up else {"buzz"})
    sp.ticks(4, 20)
    roles = cw.UNSAVED["state"]["roles"]
    assert {r: roles[r]["state"] for r in roles} == {
        r: "degraded" if r in hung else "healthy" for r in ("ripley", "brett")}
    sent = sp.posted if buzz_up else sp.pushed
    assert len(sent) == 2  # both faults, once each
    if buzz_up:
        blind, unsaved = (next(t for t in sent if w in t) for w in ("comms-watch is blind", "can't save its state"))
        assert all(f"{r}'s journal unreadable" in blind for r in hung)
        # What it can't read is the blindness notice's to say: this one claims nothing about it.
        assert MONITORING_CONTINUES in unsaved and "blind" not in unsaved and "still judged" not in unsaved
    else:
        assert told(sent, "comms-watch blind since") == told(sent, "saved state not_saved since") == 1
    # Each recovers on its own, whichever is first.
    sp.hung = set()
    sp.ticks(21, 22)
    assert told(sent, "comms-watch", "recovered") == 1 and told(sent, "saved state", "recovered") == 0
    sp.down.discard("disk")
    sp.ticks(23, 24)
    assert told(sent, "saved state", "recovered") == 1 and len(sent) == 4


def test_the_owner_is_told_blindness_and_the_two_saved_state_faults_apart(tmp_path, monkeypatch):
    def notices(name, begin):
        with monkeypatch.context() as m:
            (tmp_path / name).mkdir()
            sp = Outage(tmp_path / name, m)
            sp.relay = []
            sp.ticks(1, 3)
            begin(sp)
            sp.ticks(4, 16)
            buzz, sp.posted[:] = list(sp.posted), []
            sp.restart()
            sp.down.add("buzz")
            sp.ticks(17, 29)
            return buzz, list(sp.pushed)
    blind, blind_push = notices("blind", lambda sp: sp.hung.add("ripley"))
    unsaved, unsaved_push = notices("unsaved", lambda sp: sp.down.add("disk"))
    unusable, unusable_push = notices("unusable", lambda sp: sp.path.write_text("{"))
    assert [len(x) for x in (blind, unsaved, unusable, unsaved_push, unusable_push)] == [1] * 5
    assert "comms-watch is blind: ripley's journal unreadable" in blind[0] and "sav" not in blind[0]
    assert "comms-watch can't save its state: OSError" in unsaved[0] and "blind" not in unsaved[0]
    assert MONITORING_CONTINUES in unsaved[0] and "No role is judged" not in unsaved[0]
    assert "comms-watch can't use its saved state" in unusable[0] and "No role is judged" in unusable[0]
    assert unsaved_push[0].startswith("comms-watch's saved state not_saved since")
    assert unusable_push[0].startswith("comms-watch's saved state not_usable since")
    assert blind_push == []  # already posted, and its incident is on disk: a restart doesn't repeat it


def test_only_the_readable_signal_failing_to_save_is_a_save_fault_not_blindness(tmp_path, monkeypatch):
    sp = Outage(tmp_path, monkeypatch)
    sp.relay = []
    real = cw.save

    def save(path, data):
        if path.name != "watch.json":
            raise OSError(28, "No space left on device")
        real(path, data)
    monkeypatch.setattr(cw, "save", save)
    state = sp.ticks(1, 15)
    assert state["watch"]["state"] == "ok" and state["roles"]["ripley"]["at"] == T0 + 900
    assert len(sp.posted) == 1 and "can't save its state" in sp.posted[0]


# --- what's never escalated -------------------------------------------------------------------

def test_paused_disabled_and_unwatched_roles_post_nothing_and_close_nothing():
    for unit, expect in [({"enabled": False, "active": False, "paused": None}, "disabled"),
                         ({"enabled": True, "active": False, "paused": "budget"}, "paused")]:
        assert cw.evaluate(None, unit, T0, True, True)[0] == expect
    t = cw.new_tracker("inv", T0)
    cw.feed(t, T0, "launch-mother: log level warn,buzz_acp=info")
    assert cw.evaluate(t, UP, T0 + 4000, True, True)[0] == "unwatched"
    outbox = []
    inc = {"state": "unreachable", "since": T0, "notified": T0}
    for state in ("paused", "disabled", "unwatched", "degraded"):
        assert cw.incident_step(inc, state, "", "x", T0 + 60, outbox) == inc
    assert outbox == []


OVER = "the open turn has cost about $5.10, over its limit of $5.00"
UNREADABLE = "what the open turn costs can't be read (line 7 is damaged), so its limit can't be held"


def _stopped(monkeypatch, tmp_path, active, local, status, journal):
    """The unit as systemd shows it, and what turn-limit left in the journal (an exception: it can't be read)."""
    monkeypatch.setattr(cw, "BUDGET_STATE", tmp_path)
    monkeypatch.setattr(cw, "MODE_FILE", tmp_path / "mode")

    def run(argv, **kw):
        if argv[0] == "systemctl":
            return subprocess.CompletedProcess(argv, 0, f"ActiveState={active}\nUnitFileState=enabled\nInvocationID=d2bd\n"
                                                        f"ActiveEnterTimestamp=@1797820627\nExecMainStatus={status}\n", "")
        assert argv[:2] == ["journalctl", "_SYSTEMD_INVOCATION_ID=d2bd"] and kw["timeout"]
        if isinstance(journal, Exception):
            raise journal
        return subprocess.CompletedProcess(argv, 0, journal, "")
    monkeypatch.setattr(cw.subprocess, "run", run)
    return cw.unit_status("ripley", local)[0]


@pytest.mark.parametrize("why", [OVER, UNREADABLE])
def test_a_role_that_turn_limit_stopped_is_unreachable_for_the_reason_it_gave(monkeypatch, tmp_path, why):
    unit = _stopped(monkeypatch, tmp_path, "inactive", False, "75", f"turn-limit: stopping ripley: {why}\n")
    assert cw.evaluate(None, unit, T0, True, True) == (
        "unreachable", f"stopped by turn-limit: {why}. `crewctl start ripley` brings it back")


@pytest.mark.parametrize("journal", ["", "turn-limit: stopping dallas: x\n", OSError("no"), subprocess.TimeoutExpired("journalctl", 30)])
def test_without_turn_limit_s_own_word_nothing_is_said_of_a_limit(monkeypatch, tmp_path, journal):
    unit = _stopped(monkeypatch, tmp_path, "inactive", False, "75", journal)
    assert cw.evaluate(None, unit, T0, True, True) == (
        "unreachable", "it ended with 75, which keeps it down; `crewctl logs ripley` says more. `crewctl start ripley` brings it back")


@pytest.mark.parametrize("active, local, status", [("inactive", False, "0"), ("inactive", True, "75"), ("active", False, "75")])
def test_any_other_stop_is_not_turn_limit_s(monkeypatch, tmp_path, active, local, status):
    unit = _stopped(monkeypatch, tmp_path, active, local, status, AssertionError("nothing to look up"))
    assert "why_down" not in unit


def test_an_enabled_unpaused_role_that_is_not_running_is_unreachable():
    assert cw.evaluate(None, {"enabled": True, "active": False, "paused": None}, T0, True, True)[0] == "unreachable"


def test_systemd_active_never_makes_a_silent_harness_healthy(tmp_path):
    w = World(tmp_path)
    assert w.tick(T0 + 200, [ping(T0 + 10)])[0] == "unreachable"


def test_a_harness_restart_starts_its_tracker_afresh(tmp_path):
    w = World(tmp_path)
    relay = _not_receiving(w)
    w.unit = (UP, T0 + 400, "inv-2")  # restarted: mentions before its start are not expected of it
    now = T0 + 460
    assert w.tick(now, pings(T0 + 400, now + 1), relay)[0] == "healthy"


# --- the Jetson's query: what it accepts --------------------------------------------------------

def _query(stdin, tmp_path):
    fake = tmp_path / "docker"
    fake.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$@" > "$(dirname "$0")/argv"\n')
    fake.chmod(0o755)
    out = subprocess.run(["bash", str(QUERY)], input=stdin, capture_output=True, text=True,
                         env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"})
    argv = (tmp_path / "argv").read_text() if (tmp_path / "argv").exists() else ""
    return out, argv


def test_query_runs_one_read_only_select_for_valid_keys(tmp_path):
    out, argv = _query(f"{ROLE}\n{OWNER}\n", tmp_path)
    assert out.returncode == 0
    assert "default_transaction_read_only=on" in argv and "statement_timeout" in argv and "ON_ERROR_STOP=1" in argv
    assert f"'{ROLE}','{OWNER}'" in argv and "n <= 200" in argv
    for word in ("INSERT", "UPDATE", "DELETE", "CREATE", "GRANT", "DROP", "ALTER"):
        assert word not in argv


def test_query_refuses_anything_but_hex_keys(tmp_path):
    for bad in ("x' OR 1=1 --\n", "AA" * 32 + "\n", "ab" * 31 + "\n"):
        out, argv = _query(bad, tmp_path)
        assert out.returncode == 2 and argv == ""


def test_query_refuses_more_than_sixteen_keys_and_does_nothing_for_none(tmp_path):
    out, argv = _query("".join(f"{i:064x}\n" for i in range(17)), tmp_path)
    assert out.returncode == 2 and argv == ""
    out, argv = _query("\n", tmp_path)
    assert out.returncode == 0 and argv == ""


def test_the_jetson_key_can_run_only_the_query():
    text = (ROOT / "infrastructure" / "jetson" / "bin" / "install-relay-mentions.sh").read_text()
    assert "restrict,command=\"sudo -n %s\"" in text
    assert "NOPASSWD: %s" in text and "visudo -cf" in text
    assert "GRANT" not in text and "CREATE ROLE" not in text


def test_query_refuses_input_that_never_ends(tmp_path):
    # Found over a real SSH path (verify-relay-mentions-ssh.sh): `ssh -tt` with no input left the
    # root process waiting on stdin for ever.
    fake = tmp_path / "docker"
    fake.write_text("#!/usr/bin/env bash\necho ran > \"$(dirname \"$0\")/argv\"\n")
    fake.chmod(0o755)
    proc = subprocess.Popen(["bash", str(QUERY)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True,
                            env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}",
                                 "NOSTROMO_RELAY_READ_TIMEOUT": "2"})
    proc.stdin.write(ROLE + "\n")
    proc.stdin.flush()  # and never closed
    try:
        rc = proc.wait(timeout=5)
    finally:
        proc.kill()
    assert rc == 2 and not (tmp_path / "argv").exists()


def test_query_accepts_a_last_line_without_a_newline(tmp_path):
    out, argv = _query(ROLE, tmp_path)
    assert out.returncode == 0 and f"'{ROLE}'" in argv
