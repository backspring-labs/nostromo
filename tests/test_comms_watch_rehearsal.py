"""The comms-watch rehearsal's own pieces (infrastructure/jetson/bin/rehearse-comms-watch.sh): the judge's
reading of the harness container's log, the link's deafen filter (wire_tap.FrameFilter), stopping the stub
(signal_proc), and what makes a seed pass (seeds.sh, checks.py).

The rehearsal itself needs Docker and the Spark's binaries, so it runs by hand.
"""

import importlib.util
import json
import signal
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
B0 = ROOT / "infrastructure" / "jetson" / "rehearsal" / "b0"
COMMS = ROOT / "infrastructure" / "jetson" / "rehearsal" / "comms"


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


judge = _load(COMMS / "judge.py", "cw_judge")
wire_tap = _load(B0 / "wire_tap.py", "cw_wire_tap")
cw = judge.load_watch()

AGENT, OWNER, OTHER = "ab" * 32, "cd" * 32, "ef" * 32
T0 = 1_800_000_000.0


# --- reading the harness container's log --------------------------------------------------------

def test_parse_line_reads_the_tracing_timestamp_and_strips_colour():
    line = "\x1b[2m2026-12-21T02:35:25.612786Z\x1b[0m \x1b[34mDEBUG\x1b[0m buzz_acp::relay: sent ping to relay"
    ts, msg = judge.parse_line(line)
    assert abs(ts - 1797820525.612786) < 1e-6
    assert msg.endswith("sent ping to relay")


def test_parse_line_without_a_fraction_and_lines_without_a_stamp():
    assert judge.parse_line("2026-12-21T02:35:25Z  WARN x: y") == (1797820525.0, "WARN x: y")
    for line in ("", "Traceback (most recent call last):", "   2026-12-21 not a stamp"):
        assert judge.parse_line(line) is None


def _stamp(t):
    import datetime as dt
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


BOUNDS = {"unreachable": 45, "not_receiving": 20, "not_consuming": 30}


class Poster:
    def __init__(self):
        self.texts = []

    def __call__(self, text):
        self.texts.append(text)
        return f"id{len(self.texts)}"


def _push(text):
    raise AssertionError("no push while Buzz takes every post")


def test_journal_after_feeds_only_new_lines_and_advances_past_untimed_ones():
    lines = [f"{_stamp(T0 + 1)} DEBUG buzz_acp::relay: sent ping to relay", "stub stderr, no stamp",
             f"{_stamp(T0 - 50)} DEBUG buzz_acp::relay: sent ping to relay",  # before the start
             f"{_stamp(T0 + 3)} DEBUG buzz_acp::relay: sent ping to relay"]
    assert [c for _, _, c in judge.journal_after(lines, None, T0)] == [1, 4]
    assert [c for _, _, c in judge.journal_after(lines, 1, T0)] == [4]
    tail = judge.journal_after(lines[:2], 1, T0)  # only an untimed line is new: the cursor still moves
    assert tail == [(T0, "", 2)]
    assert judge.journal_after(lines, 4, T0) == []


def test_tick_runs_comms_watch_posts_a_failure_once_and_keeps_the_cursor():
    poster = Poster()
    lines = [f"{_stamp(T0 + 5)} DEBUG buzz_acp::relay: sent ping to relay",
             f"{_stamp(T0 + 6)} DEBUG buzz_acp: admitted event — resolved session scope channel_id="
             "0f8e6c1a-1111-4222-8333-444455556666 scope=thread:x",
             f"{_stamp(T0 + 6)} DEBUG buzz_acp: agent_claimed agent=0 channel=c"]
    rows = [{"recipient": AGENT, "author": OWNER, "id": "e1", "received": T0 + 6,
             "channel": "0f8e6c1a-1111-4222-8333-444455556666"}]
    state, first = judge.tick(cw, {}, T0 + 40, lines, rows, T0, AGENT, OWNER, BOUNDS, poster, _push)
    assert first["state"] == "not_consuming" and len(first["posted"]) == 1
    assert first["pending"] == 0 and first["outstanding"] is True
    assert state["roles"]["agent"]["tracker"]["cursor"] == 3
    state, again = judge.tick(cw, state, T0 + 42, lines, rows, T0, AGENT, OWNER, BOUNDS, poster, _push)
    assert again["state"] == "not_consuming" and again["posted"] == []


def test_tick_counts_only_the_owners_mentions():
    lines = [f"{_stamp(T0 + 100)} DEBUG buzz_acp::relay: sent ping to relay"]
    rows = [{"recipient": AGENT, "author": OTHER, "id": "e1", "received": T0 + 50, "channel": "c"}]
    _, s = judge.tick(cw, {}, T0 + 101, lines, rows, T0, AGENT, OWNER, BOUNDS, Poster(), _push)
    assert s["state"] == "healthy" and s["pending"] == 0
    rows[0]["author"] = OWNER
    _, s = judge.tick(cw, {}, T0 + 101, lines, rows, T0, AGENT, OWNER, BOUNDS, Poster(), _push)
    assert s["state"] == "not_receiving" and s["pending"] == 1


def test_an_unreadable_relay_is_degraded_and_never_posts_a_recovery():
    poster = Poster()
    claimed = [f"{_stamp(T0 + 5)} DEBUG buzz_acp::relay: sent ping to relay",
               f"{_stamp(T0 + 6)} DEBUG buzz_acp: agent_claimed agent=0 channel=c"]
    state, s = judge.tick(cw, {}, T0 + 40, claimed, [], T0, AGENT, OWNER, BOUNDS, poster, _push)
    assert s["state"] == "not_consuming" and len(poster.texts) == 1
    done = claimed + [f"{_stamp(T0 + 41)} DEBUG buzz_acp: agent_returned agent=0 outcome=\"ok\"",
                      f"{_stamp(T0 + 42)} DEBUG buzz_acp::relay: sent ping to relay"]
    state, s = judge.tick(cw, state, T0 + 43, done, None, T0, AGENT, OWNER, BOUNDS, poster, _push)
    assert s["state"] == "degraded" and s["posted"] == [] and s["incident"] is not None
    state, s = judge.tick(cw, state, T0 + 45, done, [], T0, AGENT, OWNER, BOUNDS, poster, _push)
    assert s["state"] == "healthy" and len(s["posted"]) == 1 and "recovered" in poster.texts[-1]


# --- the link's deafen filter -------------------------------------------------------------------

UPGRADE = b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n\r\n"


def frame(payload: bytes, opcode=1, fin=True) -> bytes:
    n = len(payload)
    head = bytes([(0x80 if fin else 0) | opcode])
    head += bytes([n]) if n < 126 else bytes([126]) + n.to_bytes(2, "big")
    return head + payload


EVENT = json.dumps(["EVENT", "ch-1", {"id": "ab" * 32, "kind": 9, "content": "x" * 300}]).encode()
EOSE = json.dumps(["EOSE", "ch-1"]).encode()
OK = json.dumps(["OK", "ab" * 32, True, ""]).encode()


def run(f, stream, step=5):
    out = b""
    for i in range(0, len(stream), step):
        out += f.feed(stream[i:i + step])
    return out


def test_hearing_forwards_every_byte_unchanged():
    f = wire_tap.FrameFilter()
    stream = UPGRADE + frame(EVENT) + frame(b"", opcode=9) + frame(EOSE)
    assert run(f, stream) == stream and f.dropped == 0


def test_deaf_swallows_events_and_passes_pings_pongs_and_other_messages():
    f = wire_tap.FrameFilter()
    f.deaf = True
    ping, pong = frame(b"p", opcode=9), frame(b"p", opcode=10)
    stream = UPGRADE + frame(EVENT) + ping + frame(OK) + pong + frame(EOSE)
    assert run(f, stream) == UPGRADE + ping + frame(OK) + pong + frame(EOSE)
    assert f.dropped == 1


def test_a_fragmented_event_is_dropped_whole_with_its_interleaved_control_frame_kept():
    f = wire_tap.FrameFilter()
    f.deaf = True
    ping = frame(b"", opcode=9)
    stream = UPGRADE + frame(EVENT[:40], fin=False) + ping + frame(EVENT[40:], opcode=0) + frame(EOSE)
    assert run(f, stream, step=3) == UPGRADE + ping + frame(EOSE)


def test_toggling_mid_stream_keeps_frame_boundaries():
    f = wire_tap.FrameFilter()
    out = f.feed(UPGRADE + frame(EVENT))
    f.deaf = True
    out += f.feed(frame(EVENT) + frame(EOSE))
    f.deaf = False
    out += f.feed(frame(EVENT))
    assert out == UPGRADE + frame(EVENT) + frame(EOSE) + frame(EVENT) and f.dropped == 1


def test_plain_http_and_deflate_are_passed_untouched_and_deflate_is_flagged():
    f = wire_tap.FrameFilter()
    f.deaf = True
    http = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}"
    assert run(f, http) == http and not f.unfilterable
    g = wire_tap.FrameFilter()
    g.deaf = True
    head = UPGRADE.replace(b"\r\n\r\n", b"\r\nSec-WebSocket-Extensions: permessage-deflate\r\n\r\n")
    stream = head + frame(b"\x01\x02", opcode=1)
    assert run(g, stream) == stream and g.unfilterable


def test_the_b0_link_stays_byte_for_byte_unless_filtering_is_asked_for():
    text = (B0 / "link_proxy.py").read_text()
    assert 'FILTER = os.environ.get("LINK_FILTER") == "1"' in text
    assert "if FILTER:" in text
    assert "LINK_FILTER" not in (ROOT / "infrastructure" / "jetson" / "bin" / "rehearse-b0.sh").read_text()


# --- stopping the stub, and only the stub (review of #83, finding 1) ---------------------------------

signal_proc = _load(COMMS / "signal_proc.py", "cw_signal_proc")
HARNESS_ARGV = ["/b/buzz-acp", "--relay-url", "ws://relay:3000", "--agent-command", "python3",
                "--agent-args", "/s/stub_agent.py,/out/turns.jsonl", "--idle-timeout", "900"]
STUB_ARGV = ["python3", "/s/stub_agent.py", "/out/turns.jsonl"]


class Procs:
    """A /proc with the processes of the harness container, and a kill that acts on it."""

    def __init__(self, root, argvs):
        self.root, self.killed, self.also_stops = root, [], {}
        for pid, argv in argvs.items():
            (root / str(pid)).mkdir()
            (root / str(pid) / "cmdline").write_bytes("\0".join(argv).encode() + b"\0")
            self.state(pid, "S")
        (root / "self").mkdir()  # non-numeric entries are ignored

    def state(self, pid, state):
        (self.root / str(pid) / "stat").write_text(f"{pid} (odd ) name) {state} 1 1 0")

    def kill(self, pid, sig):
        self.killed.append((pid, sig))
        for target in (pid, *self.also_stops.get(pid, [])):
            self.state(target, "T" if sig == signal.SIGSTOP else "S")

    def send(self, name):
        return signal_proc.send(name, "stub_agent.py", str(self.root), self.kill, wait=0.1)


CONTAINER = {1: ["/sbin/docker-init", "--", *HARNESS_ARGV], 7: HARNESS_ARGV, 20: STUB_ARGV,
             30: ["python3", "/cw/signal_proc.py", "STOP", "stub_agent.py"], 31: ["sh", "-c", "python3 stub_agent.py"]}


def test_only_the_stub_is_signalled_though_the_harness_names_it_in_its_arguments(tmp_path):
    procs = Procs(tmp_path, CONTAINER)
    assert procs.send("STOP") == {"signal": "STOP", "stub": [20], "harness": [7]}
    assert procs.killed == [(20, signal.SIGSTOP)]
    assert "error" not in procs.send("CONT") and procs.killed[1:] == [(20, signal.SIGCONT)]


@pytest.mark.parametrize("change, found", [
    ({20: None}, "0 and 1"), ({21: STUB_ARGV}, "2 and 1"), ({7: None}, "1 and 0"), ({8: HARNESS_ARGV}, "1 and 2")])
def test_nothing_is_signalled_unless_there_is_one_stub_and_one_harness(change, found, tmp_path):
    procs = Procs(tmp_path, {p: a for p, a in {**CONTAINER, **change}.items() if a})
    assert f"found {found}" in procs.send("STOP")["error"] and procs.killed == []


def test_a_harness_that_stops_too_or_a_stub_that_does_not_is_an_error(tmp_path):
    procs = Procs(tmp_path, CONTAINER)
    procs.also_stops = {20: [7]}
    assert "harness was stopped too" in procs.send("STOP")["error"]
    assert "the harness is stopped" in procs.send("CONT")["error"] and len(procs.killed) == 1
    procs.state(7, "S"), procs.state(20, "S")
    assert "not stopped" in procs.send("CONT")["error"] and len(procs.killed) == 1
    procs.kill = lambda pid, sig: None
    assert "had no effect" in procs.send("STOP")["error"]


def test_the_harness_does_not_run_as_the_containers_protected_first_process():
    script = (ROOT / "infrastructure" / "jetson" / "bin" / "rehearse-comms-watch.sh").read_text()
    assert 'docker run -d --init --name "$N-harness"' in script


# --- what makes a seed pass (review of #83, findings 2 and 3) ----------------------------------------

checks = _load(COMMS / "checks.py", "cw_checks")
POSTER = "99" * 32

STEP = r"""
import json, pathlib, sys
T, phase = pathlib.Path(sys.argv[1]), sys.argv[2]
script = json.loads((T / "script.json").read_text())
step = script.pop(0) if script else {"after": 2, "state": json.loads((T / "last").read_text()), "posts": []}
(T / "script.json").write_text(json.dumps(script))
(T / "last").write_text(json.dumps(step["state"]))
(T / "clock").write_text(str(int((T / "clock").read_text()) + int(step["after"] * 1000)))
posts = [{"id": i, "subject": "agent", "kind": k, "state": st, "text": ""} for k, st, i in step["posts"]]
with open(T / "out" / "ledger.jsonl", "a") as f:
    f.write(json.dumps({"phase": phase, "now": 0, "state": step["state"], "posted": posts}) + "\n")
channel = json.loads((T / "channel").read_text())
channel += [{"id": p["id"], "pubkey": sys.argv[3]} for p in posts if p["id"] not in step.get("lost", [])]
(T / "channel").write_text(json.dumps(channel))
print(json.dumps({"state": step["state"], "evidence": "", "incident": None, "pending": 0, "posted": posts}))
"""
CALLER = r"""
set -euo pipefail
T="$1"; CW="$2"; POSTER_PUB="$3"
sleep() { :; }
vm_ms() { cat "$T/clock"; }
et() { echo "$1"; }
say() { echo "== $*"; }
record() { python3 -c 'import json,sys; print(json.dumps(dict(zip(sys.argv[1::2], sys.argv[2::2]))))' "$@" >> "$T/results"; }
judge() { python3 "$T/step.py" "$T" "$PHASE" "$POSTER_PUB"; }
read_channel() { cat "$T/channel"; }
source "$CW/seeds.sh"
"""
START = 1_000_000  # the seed's time, in ms


def rehearse(tmp_path, ticks, body=None):
    """seeds.sh itself, on scripted ticks (seconds since the last, state, posts). Returns (FAILED, the
    result rows, what it said)."""
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "ledger.jsonl").write_text("")
    (tmp_path / "results").write_text("")
    (tmp_path / "step.py").write_text(STEP)
    (tmp_path / "clock").write_text(str(START))
    (tmp_path / "channel").write_text(json.dumps([{"id": "m1", "pubkey": OWNER}]))
    (tmp_path / "script.json").write_text(json.dumps(
        [{"after": t[0], "state": t[1], "posts": t[2], **(t[3] if len(t) > 3 else {})} for t in ticks]))
    body = body or f"begin seed unreachable\nseed one {START} unreachable 35 true"
    out = subprocess.run(["bash", "-c", CALLER + body + '\necho "FAILED=$FAILED"', "rehearsal", str(tmp_path),
                          str(COMMS), POSTER], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    rows = [json.loads(line) for line in (tmp_path / "results").read_text().splitlines()]
    return out.stdout.splitlines()[-1] == "FAILED=1", rows, out.stdout


FAIL, RECOVER = ("failure", "unreachable", "f1"), ("recovery", "unreachable", "r1")


def test_a_seed_with_one_failure_and_one_recovery_in_time_passes(tmp_path):
    failed, (row,), out = rehearse(tmp_path, [(20, "healthy", []), (15, "unreachable", [FAIL]), (120, "healthy", [RECOVER])])
    assert not failed, out  # each exactly at its limit
    assert (row["detected"], row["after_s"], row["recovered"], row["recovered_after_s"]) == ("yes", "35.0", "yes", "120.0")
    assert row["one_failure_one_recovery_read_back"] == "yes"


@pytest.mark.parametrize("ticks", [
    [(10, "unreachable", [FAIL, ("failure", "unreachable", "f2")]), (10, "healthy", [RECOVER])],
    [(10, "unreachable", [FAIL]), (10, "healthy", [RECOVER, ("recovery", "unreachable", "r2")])],
    [(10, "unreachable", [FAIL]), (10, "unreachable", [("failure", "unreachable", "f2")]), (10, "healthy", [RECOVER])],
    [(10, "unreachable", [FAIL]), (10, "unreachable", [("repeat", "unreachable", "p1")]), (10, "healthy", [RECOVER])],
    [(10, "not_receiving", [("failure", "not_receiving", "x1")]), (10, "unreachable", [FAIL]), (10, "healthy", [RECOVER])],
    [(10, "unreachable", [FAIL]), (10, "healthy", [("recovery", "unreachable", "f1")])],
    [(10, "unreachable", [FAIL], {"lost": ["f1"]}), (10, "healthy", [RECOVER])],
], ids=["two-failures", "two-recoveries", "a-second-failure-later", "a-repeat", "another-state-first", "one-id-twice",
        "not-in-the-channel"])
def test_a_seed_with_any_other_posts_fails(ticks, tmp_path):
    failed, (row,), out = rehearse(tmp_path, ticks)
    assert failed and row["one_failure_one_recovery_read_back"] == "no" and "POSTS NOT AS EXPECTED" in out


@pytest.mark.parametrize("ticks, row_says", [
    ([(40, "unreachable", [FAIL]), (5, "healthy", [RECOVER])], ("no", "yes")),
    ([(35.001, "unreachable", [FAIL]), (5, "healthy", [RECOVER])], ("no", "yes")),
    ([(10, "unreachable", []), (30, "unreachable", [FAIL]), (5, "healthy", [RECOVER])], ("no", "yes")),
    ([(10, "unreachable", [FAIL]), (120.001, "healthy", [RECOVER])], ("yes", "no")),
], ids=["detected-at-40-of-35", "just-over", "judged-in-time-but-delivered-late", "recovered-late"])
def test_a_late_detection_or_recovery_fails_though_the_state_is_right(ticks, row_says, tmp_path):
    failed, (row,), _ = rehearse(tmp_path, ticks)
    assert failed and (row["detected"], row["recovered"]) == row_says
    assert row["one_failure_one_recovery_read_back"] == "yes"  # only the time is wrong


def test_the_time_already_gone_since_the_seed_counts(tmp_path):
    body = f"begin seed unreachable\nseed one {START - 30_000} unreachable 35 true"
    failed, (row,), _ = rehearse(tmp_path, [(10, "unreachable", [FAIL]), (5, "healthy", [RECOVER])], body)
    assert failed and row["after_s"] == "40.0"


WHOLE = """begin baseline; tick; tick; check phase --phase baseline || true
begin degraded; degraded_tick "healthy role" none; tick; check phase --phase degraded || true
begin first unreachable; seed one "$(vm_ms)" unreachable 35 true
begin second unreachable; seed two "$(vm_ms)" unreachable 35 true
begin end; tick; check run "${EXPECT[@]}" --limit 50 || true"""
QUIET = [(3, "healthy", []), (3, "healthy", []), (3, "degraded", []), (3, "healthy", [])]
SECOND = [(9, "unreachable", [("failure", "unreachable", "f2")]), (5, "healthy", [("recovery", "unreachable", "r2")])]
CLEAN = [*QUIET, (9, "unreachable", [FAIL]), (5, "healthy", [RECOVER]), *SECOND, (3, "healthy", [])]


def test_a_whole_clean_run_passes(tmp_path):
    failed, rows, out = rehearse(tmp_path, CLEAN, WHOLE)
    assert not failed, out
    assert len(rows) == 3


@pytest.mark.parametrize("tick", [0, 1, 2, 3, 6, 8], ids=["baseline", "baseline-again", "degraded", "after-degraded",
                                                          "between-seeds", "end"])
def test_an_unexpected_post_on_any_tick_fails_the_run(tick, tmp_path):
    ticks = [list(t) for t in CLEAN]
    # Between seeds: the first seed's recovery, posted again on the second seed's first tick.
    ticks[tick][2] = [("recovery", "unreachable", "x1"), *ticks[tick][2]]
    failed, _, out = rehearse(tmp_path, ticks, WHOLE)
    assert failed and "POSTS NOT AS EXPECTED" in out


def _ledger(*posts, phase="seed"):
    return [{"phase": phase, "now": 0, "state": "", "posted": [
        {"id": i, "subject": "agent", "kind": k, "state": st} for k, st, i in posts]}]


def test_the_channel_must_hold_exactly_the_ledgers_posts():
    ledger, expect = _ledger(FAIL, RECOVER), {"seed": "unreachable"}
    good = [("m1", OWNER), ("f1", POSTER), ("r1", POSTER)]
    assert checks.check_run(ledger, expect, good, POSTER, 50) == (["f1", "r1"], [])
    for channel, says in [(good + [("z9", POSTER)], "no tick recorded posting it"),  # accepted, but unknown to us
                          (good[:2], "isn't in the channel"), ([("f1", OWNER), *good[2:]], "another author")]:
        assert any(says in p for p in checks.check_run(ledger, expect, channel, POSTER, 50)[1]), says
    assert "reached its limit" in checks.check_run(ledger, expect, good, POSTER, 3)[1][0]
    assert "nothing was expected of" in checks.check_run(ledger + _ledger(phase="stray"), expect, good, POSTER, 50)[1][0]
    assert "no tick ran" in checks.check_run(ledger, {**expect, "end": None}, good, POSTER, 50)[1][0]


def test_pings_are_counted_from_when_the_stub_was_stopped(tmp_path):
    log = tmp_path / "harness.log"
    log.write_text("".join(f"{_stamp(T0 + s)} DEBUG buzz_acp::relay: {m}\n" for s, m in [
        (1, "sent ping to relay"), (31, "sent ping to relay"), (40, "OK for event"), (61, "sent ping to relay")]))
    assert [checks.pings(log, int((T0 + s) * 1000)) for s in (0, 2, 62)] == [3, 2, 0]


def test_judge_prints_only_its_summary_even_on_a_posting_tick(tmp_path):
    # comms-watch's log() prints "posted: ..." to stdout. In the first run of record that line came
    # ahead of the summary on every posting tick, so those ticks were unreadable (2026-12-20).
    log = tmp_path / "harness.log"
    log.write_text(f"{_stamp(T0 + 5)} DEBUG buzz_acp::relay: sent ping to relay\n"
                   f"{_stamp(T0 + 6)} DEBUG buzz_acp: agent_claimed agent=0 channel=c\n")
    rows = tmp_path / "rows.jsonl"
    rows.write_text("")
    post = tmp_path / "post.sh"
    post.write_text("#!/usr/bin/env bash\ncat > /dev/null\necho ev123\n")
    post.chmod(0o755)
    out = subprocess.run([sys.executable, str(COMMS / "judge.py"), "--log", str(log), "--rows", str(rows),
                          "--state", str(tmp_path / "state.json"), "--started", str(T0), "--role", AGENT,
                          "--owner", OWNER, "--post-cmd", str(post), "--push-log", str(tmp_path / "push"),
                          "--now", str(T0 + 40), "--phase", "p1", "--ledger", str(tmp_path / "ledger")],
                         capture_output=True, text=True, check=True)
    lines = out.stdout.splitlines()
    assert len(lines) == 1
    summary = json.loads(lines[0])
    assert summary["state"] == "not_consuming" and [p["id"] for p in summary["posted"]] == ["ev123"]
    assert "posted:" in out.stderr
    (tick,) = checks.load_ledger(tmp_path / "ledger")  # and the tick's posts are in the ledger
    assert tick["phase"] == "p1" and [(p["id"], p["subject"], p["kind"], p["state"]) for p in tick["posted"]] == [
        ("ev123", "agent", "failure", "not_consuming")]
