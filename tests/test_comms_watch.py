"""B0's health signal, detection and escalation: infrastructure/spark/bin/comms-watch, and the Jetson's
read path, infrastructure/jetson/bin/nostromo-relay-mentions (docs/specs/b0-health-signal.md).

The service's reads and posts (journalctl, ssh, buzz, ntfy) need the Spark. Everything between them
is tick_state() and deliver(), which these drive tick after tick, saving the state to disk and
loading it back each time, as a restart of the service would.
"""

import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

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
    assert item["attempts"] >= 1 and item["push_attempted_at"] is not None and item["pushed_at"] is None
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
