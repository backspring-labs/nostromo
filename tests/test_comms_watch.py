"""B0's health signal, detection and escalation: infrastructure/spark/bin/comms-watch, and the Jetson's
read path, infrastructure/jetson/bin/nostromo-relay-mentions (docs/specs/b0-health-signal.md).

The service's input and output (journalctl, ssh, buzz, ntfy) need the Spark; these test the parts its
correctness rests on: how journal lines are read, how a role's state is judged, when a post is made,
how a failed post falls back, and what the Jetson's query accepts.
"""

import importlib.machinery
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WATCH = ROOT / "infrastructure" / "spark" / "bin" / "comms-watch"
QUERY = ROOT / "infrastructure" / "jetson" / "bin" / "nostromo-relay-mentions"

loader = importlib.machinery.SourceFileLoader("comms_watch", str(WATCH))
spec = importlib.util.spec_from_loader("comms_watch", loader)
cw = importlib.util.module_from_spec(spec)
sys.modules["comms_watch"] = cw  # dataclasses look their module up while it loads
loader.exec_module(cw)

ROLE, OWNER, PEER, STRANGER = "aa" * 32, "bb" * 32, "cc" * 32, "dd" * 32
UP = {"enabled": True, "active": True, "paused": None}
T0 = 1_800_000_000.0  # the harness's start


def harness(**fields):
    h = cw.Harness(started=T0)
    for k, v in fields.items():
        setattr(h, k, v)
    return h


# --- reading the journal: buzz-acp's own lines, verbatim -----------------------------------------

def test_journal_lines_are_classified_as_buzz_acp_writes_them():
    h = cw.Harness(started=T0)
    lines = [
        "\x1b[2m2026-12-20T17:23:42.266810Z\x1b[0m \x1b[34mDEBUG\x1b[0m buzz_acp: admitted event — resolved "
        "session scope channel_id=9f4ab953 scope=thread:8fcf0d94 thread_scoped=true",
        "2026-12-20T17:23:42.723492Z DEBUG buzz_acp::relay: sent ping to relay",
        "2026-12-20T17:23:45.199182Z DEBUG buzz_acp::acp: idle clock reset: tool call started",
        "2026-12-20T17:23:47.260945Z  WARN buzz_acp::relay: POST /events returned non-retriable HTTP 403 Forbidden",
        "2026-12-20T17:23:47.261038Z DEBUG buzz_acp: agent_returned agent=0 outcome=\"ok\"",
        "WARN buzz_acp::relay: relay connection lost — reconnecting…",
        "DEBUG buzz_acp::relay: connected to relay at wss://nostromo.backspring.xyz",
        "launch-ripley: log level warn,buzz_acp=debug",
    ]
    for n, line in enumerate(lines):
        h.feed(T0 + n, line)
    assert (h.last_admitted, h.last_ping, h.last_progress, h.last_returned) == (T0, T0 + 1, T0 + 2, T0 + 4)
    assert (h.last_lost, h.last_connected) == (T0 + 5, T0 + 6)
    assert h.metric_refused == 1


def test_the_metric_403_is_neither_a_turn_nor_a_failure():
    h = cw.Harness(started=T0)
    h.feed(T0, "WARN pool::metrics: NIP-AM: publish failed: 403")
    h.feed(T0 + 1, "WARN buzz_acp::relay: POST /events returned non-retriable HTTP 403 Forbidden")
    assert h.metric_refused == 2 and h.last_returned is None and h.last_lost is None


# --- the relay side ---------------------------------------------------------------------------

def test_newest_for_role_counts_only_answered_authors_after_the_start():
    rows = [
        {"recipient": ROLE, "author": OWNER, "received": T0 + 100, "channel": "c1"},
        {"recipient": ROLE, "author": STRANGER, "received": T0 + 500, "channel": "c2"},  # not answered
        {"recipient": ROLE, "author": ROLE, "received": T0 + 600, "channel": "c3"},      # itself
        {"recipient": ROLE, "author": PEER, "received": T0 - 10, "channel": "c4"},       # before its start
        {"recipient": PEER, "author": OWNER, "received": T0 + 700, "channel": "c5"},     # another role
    ]
    best = cw.newest_for_role(rows, ROLE, {OWNER, PEER}, T0)
    assert best["channel"] == "c1"
    assert cw.newest_for_role(rows[1:4], ROLE, {OWNER, PEER}, T0) is None


# --- judging a role ---------------------------------------------------------------------------

def test_healthy_when_pinging_and_everything_admitted_was_finished():
    h = harness(last_ping=T0 + 990, last_admitted=T0 + 500, last_returned=T0 + 520)
    newest = {"received": T0 + 500, "channel": "c"}
    assert cw.evaluate(h, newest, UP, T0 + 1000) == ("healthy", "")


def test_systemd_active_never_makes_a_silent_harness_healthy():
    # Active per systemd, but no ping for over 3 min: a hung or deaf harness.
    state, why = cw.evaluate(harness(last_ping=T0 + 10), None, UP, T0 + 10 + 181)
    assert state == "unreachable" and "no relay ping" in why


def test_a_new_harness_gets_the_bound_before_its_first_ping():
    assert cw.evaluate(harness(), None, UP, T0 + 170)[0] == "healthy"
    assert cw.evaluate(harness(), None, UP, T0 + 181)[0] == "unreachable"


def test_a_lost_connection_not_back_within_the_bound_is_unreachable():
    h = harness(last_ping=T0 + 900, last_lost=T0 + 800, last_connected=T0 + 100)
    assert cw.evaluate(h, None, UP, T0 + 990)[0] == "unreachable"
    h.last_connected = T0 + 805
    assert cw.evaluate(h, None, UP, T0 + 990)[0] == "healthy"


def test_a_mention_held_by_the_relay_and_never_admitted_is_not_receiving():
    h = harness(last_ping=T0 + 995, last_admitted=T0 + 100, last_returned=T0 + 120)
    newest = {"received": T0 + 600, "channel": "c9"}
    state, why = cw.evaluate(h, newest, UP, T0 + 600 + 181)
    assert state == "not_receiving" and "c9" in why
    # Within the bound it is not yet a failure.
    assert cw.evaluate(h, newest, UP, T0 + 600 + 170)[0] == "healthy"


def test_clock_slack_between_the_relay_and_the_spark():
    # The relay's clock 20 s ahead: the admitted event looks older than the relay's record of it.
    h = harness(last_ping=T0 + 995, last_admitted=T0 + 580, last_returned=T0 + 590)
    assert cw.evaluate(h, {"received": T0 + 600, "channel": "c"}, UP, T0 + 990)[0] == "healthy"


def test_admitted_and_never_finished_without_progress_is_not_consuming():
    h = harness(last_ping=T0 + 2000, last_admitted=T0 + 1000, last_returned=T0 + 10)
    assert cw.evaluate(h, None, UP, T0 + 1000 + 901)[0] == "not_consuming"
    assert cw.evaluate(h, None, UP, T0 + 1000 + 890)[0] == "healthy"


def test_progress_lines_keep_a_long_turn_healthy():
    h = harness(last_ping=T0 + 3000, last_admitted=T0 + 1000, last_progress=T0 + 2500)
    assert cw.evaluate(h, None, UP, T0 + 3000)[0] == "healthy"


def test_a_harness_below_debug_is_unwatched_not_unreachable():
    # Measured 2026-12-20: Mother and Brett at info log no ping, so they would read as unreachable.
    h = cw.Harness(started=T0)
    h.feed(T0, "launch-mother: log level warn,buzz_acp=info")
    assert h.log_level == "warn,buzz_acp=info"
    assert cw.evaluate(h, None, UP, T0 + 4000)[0] == "unwatched"
    assert cw.step(None, "unwatched", "", "mother", T0)[1] is None
    h.feed(T0, "launch-mother: log level warn,buzz_acp=debug")
    assert cw.evaluate(h, None, UP, T0 + 4000)[0] == "unreachable"


def test_stopped_roles_paused_or_disabled_are_never_failures():
    assert cw.evaluate(None, None, {"enabled": False, "active": False, "paused": None}, T0)[0] == "disabled"
    assert cw.evaluate(None, None, {"enabled": True, "active": False, "paused": "budget"}, T0)[0] == "paused"


def test_an_enabled_unpaused_role_that_is_not_running_is_unreachable():
    assert cw.evaluate(None, None, {"enabled": True, "active": False, "paused": None}, T0)[0] == "unreachable"


def test_unreachable_outranks_not_receiving_and_not_consuming():
    h = harness(last_ping=T0, last_admitted=T0 + 1, last_returned=None)
    assert cw.evaluate(h, {"received": T0 + 5, "channel": "c"}, UP, T0 + 2000)[0] == "unreachable"


# --- when to post ---------------------------------------------------------------------------

def test_a_failure_is_posted_once_then_hourly_then_its_recovery_once():
    keep, text = cw.step(None, "not_receiving", "evidence", "ripley", T0)
    assert text and "ripley is not receiving events" in text and keep["failing_since"] == T0
    saved = {"state": "not_receiving", **keep, "posted_at": T0}
    assert cw.step(saved, "not_receiving", "e", "ripley", T0 + 60)[1] is None
    keep2, text2 = cw.step(saved, "not_receiving", "e", "ripley", T0 + 3600)
    assert text2 and "still" in text2 and keep2["failing_since"] == T0
    keep3, text3 = cw.step(saved, "healthy", "", "ripley", T0 + 4000)
    assert text3 and "recovered" in text3 and keep3["failing_since"] is None
    assert cw.step({"state": "healthy", **keep3}, "healthy", "", "ripley", T0 + 4060)[1] is None


def test_a_change_between_failures_is_posted_and_keeps_its_start():
    saved = {"state": "unreachable", "failing_since": T0, "posted_at": T0}
    keep, text = cw.step(saved, "not_consuming", "e", "brett", T0 + 300)
    assert text and "not consuming" in text and keep["failing_since"] == T0


def test_paused_and_disabled_roles_post_nothing():
    for state in ("paused", "disabled", "healthy"):
        assert cw.step(None, state, "", "dallas", T0)[1] is None
    # A failing role that is then paused on purpose posts no recovery: it isn't healthy.
    assert cw.step({"state": "unreachable", "failing_since": T0}, "paused", "", "dallas", T0 + 60)[1] is None


def test_posts_never_mention_the_crew_and_say_they_are_automated():
    _, text = cw.step(None, "unreachable", "no relay ping for 200 s", "mother", T0)
    assert text.startswith("[comms-watch, automated]") and "systemd is not the signal" in text


# --- delivery: Buzz, then ntfy once, then Buzz again until it lands ----------------------------

def test_delivery_falls_back_to_ntfy_once_and_retries_buzz(monkeypatch):
    calls = []
    monkeypatch.setattr(cw, "post_buzz", lambda text, owner: calls.append("buzz") or (_ for _ in ()).throw(OSError("down")))
    monkeypatch.setattr(cw, "post_ntfy", lambda text: calls.append("ntfy"))
    out = cw.deliver("msg", OWNER, push=True)
    assert calls == ["buzz", "ntfy"] and out["undelivered"] == "msg"
    calls.clear()
    assert cw.deliver("msg", OWNER, push=False) == {} and calls == ["buzz"]  # a retry pushes nothing
    monkeypatch.setattr(cw, "post_buzz", lambda text, owner: calls.append("buzz-ok"))
    assert cw.deliver("msg", OWNER, push=False)["undelivered"] is None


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
    out, argv = _query(f"{ROLE}\n{PEER}\n", tmp_path)
    assert out.returncode == 0
    assert "default_transaction_read_only=on" in argv and "ON_ERROR_STOP=1" in argv
    assert f"'{ROLE}','{PEER}'" in argv and argv.count("SELECT") == 1
    for word in ("INSERT", "UPDATE", "DELETE", "CREATE", "GRANT", "DROP"):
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
