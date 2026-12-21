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


def test_judge_uses_comms_watch_and_asks_for_one_post_per_transition():
    bounds = {"unreachable": 45, "not_receiving": 20, "not_consuming": 30}
    lines = [f"{_stamp(T0 + 5)} DEBUG buzz_acp::relay: sent ping to relay",
             f"{_stamp(T0 + 6)} DEBUG buzz_acp: admitted event — resolved session scope channel_id=c",
             f"{_stamp(T0 - 50)} DEBUG buzz_acp::relay: sent ping to relay"]  # before the start: ignored
    first = judge.judge(cw, lines, T0, AGENT, OWNER, [], None, T0 + 40, bounds)
    assert first["state"] == "not_consuming" and first["post"] and first["posted_at"] == T0 + 40
    again = judge.judge(cw, lines, T0, AGENT, OWNER, [], first, T0 + 42, bounds)
    assert again["state"] == "not_consuming" and again["post"] is None


def test_judge_counts_only_the_owners_mentions():
    bounds = {"unreachable": 45, "not_receiving": 20, "not_consuming": 30}
    lines = [f"{_stamp(T0 + 100)} DEBUG buzz_acp::relay: sent ping to relay"]
    rows = [{"recipient": AGENT, "author": OTHER, "received": T0 + 50, "channel": "c"}]
    assert judge.judge(cw, lines, T0, AGENT, OWNER, rows, None, T0 + 101, bounds)["state"] == "healthy"
    rows[0]["author"] = OWNER
    assert judge.judge(cw, lines, T0, AGENT, OWNER, rows, None, T0 + 101, bounds)["state"] == "not_receiving"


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
