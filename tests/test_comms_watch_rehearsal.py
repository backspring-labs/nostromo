"""The comms-watch rehearsal's own pieces (infrastructure/jetson/bin/rehearse-comms-watch.sh): the judge's
reading of the harness container's log, and the link's deafen filter (wire_tap.FrameFilter).

The rehearsal itself needs Docker and the Spark's binaries, so it runs by hand.
"""

import importlib.util
import json
import sys
from pathlib import Path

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


# --- stopping the stub: the helper never signals itself ------------------------------------------

signal_proc = _load(COMMS / "signal_proc.py", "cw_signal_proc")


def _proc(tmp_path, pid, cmdline):
    d = tmp_path / str(pid)
    d.mkdir()
    (d / "cmdline").write_bytes(cmdline)


def test_signal_proc_skips_itself_and_its_parent(tmp_path):
    # Its own command line names the needle; a first version matched itself, stopped itself, and hung
    # the rehearsal (2026-12-20).
    _proc(tmp_path, 10, b"python3\x00/s/stub_agent.py\x00/out/turns.jsonl")
    _proc(tmp_path, 20, b"python3\x00/cw/signal_proc.py\x00STOP\x00stub_agent.py")
    _proc(tmp_path, 21, b"docker-exec-parent\x00stub_agent.py")
    _proc(tmp_path, 30, b"/b/buzz-acp\x00--relay-url")
    (tmp_path / "self").mkdir()  # non-numeric entries are ignored
    assert signal_proc.targets(b"stub_agent.py", str(tmp_path), skip={20, 21}) == [10]


def test_judge_prints_only_its_summary_even_on_a_posting_tick(tmp_path):
    # comms-watch's log() prints "posted: ..." to stdout. In the first run of record that line came
    # ahead of the summary on every posting tick, so those ticks were unreadable (2026-12-20).
    import subprocess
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
                          "--now", str(T0 + 40)], capture_output=True, text=True, check=True)
    lines = out.stdout.splitlines()
    assert len(lines) == 1
    summary = json.loads(lines[0])
    assert summary["state"] == "not_consuming" and [p["id"] for p in summary["posted"]] == ["ev123"]
    assert "posted:" in out.stderr
