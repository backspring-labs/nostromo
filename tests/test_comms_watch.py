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
        monkeypatch.setattr(cw, "FAULT", {"since": None, "incident": None, "outbox": []}, raising=False)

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
    assert len(sp.pushed) == 1 and sp.pushed[0].startswith("comms-watch's saved state blind since")
    assert sp.path.read_text() == "{"


def test_a_first_run_with_no_saved_state_starts_empty_and_reports_no_fault(tmp_path, monkeypatch):
    sp = Spark(tmp_path, monkeypatch)
    assert not sp.path.exists()
    for k in range(1, 15):
        state = sp.tick(T0 + 60 * k)
    assert state["roles"]["ripley"]["state"] == "healthy" and sp.posted == [] and sp.pushed == []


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
