"""The B0 rehearsal's judgement (plan §2.2, conditions 1 and 2): infrastructure/jetson/rehearsal/b0.

The rehearsal itself needs Docker and the Spark's binaries, so it runs by hand
(infrastructure/jetson/bin/rehearse-b0.sh). These check the two pieces of logic it rests on: which
event ids the stub agent counts as delivered, and how the verdict reads a turn log.
"""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B0 = ROOT / "infrastructure" / "jetson" / "rehearsal" / "b0"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"b0_{name}", B0 / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


stub = _load("stub_agent")
verdict = _load("verdict")
sys.path.insert(0, str(B0))  # link_proxy imports wire_tap as its sibling
wire_tap = _load("wire_tap")

A, B, C, D = ("a" * 64, "b" * 64, "c" * 64, "d" * 64)


def prompt(session, *ids):
    return {"t": 0, "session": session, "event_ids": list(ids)}


def cancel(session):
    return {"t": 0, "cancel": session}


# The quiet reconnect's evidence: the link saw the relay re-send B and C, and the harness logged a
# duplicate drop for each. Wire lines 0-1 are before the quiet reconnect, 2-4 after it.
WIRE = [
    {"conn": 1, "ws": True, "deflate": False}, {"conn": 1, "sub": "ch", "id": A, "kind": 9},
    {"conn": 3, "ws": True, "deflate": False},
    {"conn": 3, "sub": "ch", "id": B, "kind": 9}, {"conn": 3, "sub": "ch", "id": C, "kind": 9},
]
RUN = {"baseline": A, "gap": [B, C], "marks": {"baseline": 1, "cut": 1, "restored": 3, "quiet": 3},
       "wire_marks": {"restored": 2, "quiet": 5}, "dup_marks": {"restored": 1, "quiet": 3}}


def judge(records, run=RUN, wire=WIRE):
    return verdict.judge(records, run, wire)


def test_stub_counts_only_framed_event_ids():
    text = f"Event ID: {A}\nChannel: x\n<context>\nmentioned {B} earlier\n</context>\nEvent ID: {C}"
    assert stub.event_ids(text) == [A, C]
    assert stub.event_ids(stub.prompt_text([{"type": "text", "text": text}])) == [A, C]


def test_stub_answers_a_prompt_and_logs_it(tmp_path):
    log = tmp_path / "turns.jsonl"
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 2}},
        {"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": "/"}},
        {"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
         "params": {"sessionId": "b0-stub-1", "prompt": [{"type": "text", "text": f"Event ID: {A}"}]}},
        {"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": "b0-stub-1"}},
    ]
    out = subprocess.run([sys.executable, str(B0 / "stub_agent.py"), str(log)], check=True,
                         input="".join(json.dumps(m) + "\n" for m in msgs), capture_output=True, text=True)
    replies = [json.loads(line) for line in out.stdout.splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3]
    assert replies[2]["result"] == {"stopReason": "end_turn"}
    records = [json.loads(line) for line in log.read_text().splitlines()]
    assert records[0]["event_ids"] == [A] and records[1]["cancel"] == "b0-stub-1"


def test_clean_run_passes():
    v = judge([prompt("s1", A), prompt("s2", B), prompt("s3", C)], RUN)
    assert v["condition_1"]["pass"] and v["condition_2"]["pass"]


def test_a_missing_gap_event_fails_condition_1():
    v = judge([prompt("s1", A), prompt("s2", B)], {**RUN, "marks": {**RUN["marks"], "restored": 2, "quiet": 2}})
    assert not v["condition_1"]["pass"] and v["condition_1"]["missing"] == [C]


def test_a_replayed_event_in_a_second_completed_turn_fails_both():
    v = judge([prompt("s1", A), prompt("s2", B), prompt("s3", C), prompt("s4", B)],
                      {**RUN, "marks": {**RUN["marks"], "restored": 4, "quiet": 4}})
    assert not v["condition_2"]["pass"] and v["condition_2"]["completed_more_than_once"] == {B: 2}
    assert not v["condition_1"]["pass"]


def test_a_turn_after_the_quiet_reconnect_fails_condition_2():
    v = judge([prompt("s1", A), prompt("s2", B), prompt("s3", C), prompt("s4", D)],
                      {**RUN, "marks": {**RUN["marks"], "quiet": 4}})
    assert v["condition_1"]["pass"] and not v["condition_2"]["pass"]
    assert v["condition_2"]["turns_after_quiet_reconnect"] == 1


def test_a_steered_redispatch_is_not_a_duplicate():
    # Steer: B's turn is cancelled when C arrives in the same thread, and both are re-sent together.
    records = [prompt("s1", A), prompt("s1", B), cancel("s1"), prompt("s2", B, C)]
    v = judge(records, {**RUN, "marks": {**RUN["marks"], "restored": 4, "quiet": 4}})
    assert v["condition_1"]["pass"] and v["condition_2"]["pass"]
    assert v["steered"]["events"] == [B] and v["steered"]["cancelled_turns"] == 1


def test_a_cancel_for_another_session_does_not_excuse_a_duplicate():
    records = [prompt("s1", A), prompt("s2", B), cancel("s9"), prompt("s3", B, C)]
    v = judge(records, {**RUN, "marks": {**RUN["marks"], "restored": 4, "quiet": 4}})
    assert not v["condition_2"]["pass"]


def test_delivery_while_the_link_was_down_means_the_cut_failed():
    v = judge([prompt("s1", A), prompt("s2", B), prompt("s3", C)],
                      {**RUN, "marks": {"baseline": 1, "cut": 2, "restored": 3, "quiet": 3}})
    assert not v["condition_1"]["pass"] and v["condition_1"]["delivered_while_cut"] == [B]


# --- review of 2026-12-20: a cancelled duplicate must not escape --------------------------------

def test_a_cancelled_prompt_for_an_already_processed_event_fails_both():
    # A completes; gap event B completes; another prompt for B starts and is cancelled; C completes.
    records = [prompt("s1", A), prompt("s2", B), prompt("s3", B), cancel("s3"), prompt("s4", C)]
    v = judge(records, {**RUN, "marks": {**RUN["marks"], "restored": 5, "quiet": 5}})
    assert not v["condition_1"]["pass"] and v["condition_1"]["dispatched_again"] == [B]
    assert not v["condition_2"]["pass"] and v["condition_2"]["status"] == "FAIL"
    assert v["condition_2"]["prompts_for_processed_events"] == [
        {"record": 2, "session": "s3", "events": [B], "cancelled": True}]
    assert v["steered"]["events"] == []


def test_steer_redispatch_with_the_cancel_still_passes():
    # The legitimate case, unchanged: B's turn is cancelled before it completes, then re-sent with C.
    records = [prompt("s1", A), prompt("s2", B), cancel("s2"), prompt("s3", B, C)]
    v = judge(records, {**RUN, "marks": {**RUN["marks"], "restored": 4, "quiet": 4}})
    assert v["condition_1"]["pass"] and v["condition_2"]["pass"]
    assert v["condition_2"]["prompts_for_processed_events"] == []


def test_a_duplicate_inside_a_steered_redispatch_is_caught():
    # B completed; later a steered prompt carries B again with C: B is a duplicate even so.
    records = [prompt("s1", A), prompt("s2", B), prompt("s3", C), cancel("s3"), prompt("s4", B, C)]
    v = judge(records, {**RUN, "marks": {**RUN["marks"], "restored": 5, "quiet": 5}})
    assert not v["condition_2"]["pass"]
    assert [d["events"] for d in v["condition_2"]["prompts_for_processed_events"]] == [[B]]


# --- review of 2026-12-20: the quiet reconnect needs positive evidence of a replay ---------------

CLEAN = [prompt("s1", A), prompt("s2", B), prompt("s3", C)]


def test_quiet_reconnect_with_replay_evidence_passes():
    ev = judge(CLEAN)["condition_2"]["quiet_replay"]
    assert ev["present"] and ev["replayed_processed"] == [B, C] and ev["replayed_frames"] == 2
    assert ev["harness_duplicate_drops"] == 2


def test_no_turns_but_no_replay_seen_is_inconclusive():
    # A broken replay subscription: re-authentication, then nothing re-sent and nothing dropped.
    v = judge(CLEAN, {**RUN, "dup_marks": {"restored": 1, "quiet": 1}}, WIRE[:3])
    assert v["condition_1"]["pass"]
    assert not v["condition_2"]["pass"] and v["condition_2"]["status"] == "INCONCLUSIVE"
    assert "no already-processed event" in v["condition_2"]["quiet_replay"]["why_not"]


def test_no_wire_record_is_inconclusive():
    v = judge(CLEAN, {k: v for k, v in RUN.items() if k != "wire_marks"}, None)
    assert v["condition_2"]["status"] == "INCONCLUSIVE"


def test_replayed_but_not_dropped_by_the_harness_is_inconclusive():
    v = judge(CLEAN, {**RUN, "dup_marks": {"restored": 1, "quiet": 2}})
    assert v["condition_2"]["status"] == "INCONCLUSIVE"
    assert "only 1 duplicate drop" in v["condition_2"]["quiet_replay"]["why_not"]


def test_only_new_events_on_the_wire_are_not_replay_evidence():
    wire = WIRE[:3] + [{"conn": 3, "sub": "ch", "id": D, "kind": 9}]
    v = judge(CLEAN, {**RUN, "wire_marks": {"restored": 2, "quiet": 4}}, wire)
    assert v["condition_2"]["status"] == "INCONCLUSIVE"


def test_replay_only_on_the_old_connection_is_inconclusive():
    # Review of 2026-12-20 at f46ec95: a processed event replayed on the connection from before the
    # second cut, with its one duplicate drop; then the quiet reconnect's new WebSocket, which
    # carries nothing. The window holds replay evidence, but not from the reconnect.
    wire = WIRE[:2] + [
        {"conn": 2, "ws": True, "deflate": False},
        {"conn": 2, "sub": "ch", "id": B, "kind": 9},   # old connection, inside the window
        {"conn": 3, "ws": True, "deflate": False},      # the quiet reconnect: nothing replayed
    ]
    run = {**RUN, "wire_marks": {"restored": 3, "quiet": 5}, "dup_marks": {"restored": 1, "quiet": 2}}
    v = judge(CLEAN, run, wire)
    assert v["condition_2"]["status"] == "INCONCLUSIVE"
    ev = v["condition_2"]["quiet_replay"]
    assert ev["new_connections"] == [3] and ev["replayed_frames"] == 0
    assert ev["processed_frames_on_older_connections"] == 1
    assert "older connection only" in ev["why_not"]


def test_replay_on_the_new_connection_alongside_an_old_one_passes():
    wire = WIRE[:2] + [
        {"conn": 2, "sub": "ch", "id": B, "kind": 9},
        {"conn": 3, "ws": True, "deflate": False},
        {"conn": 3, "sub": "ch", "id": C, "kind": 9},
    ]
    run = {**RUN, "wire_marks": {"restored": 2, "quiet": 5}, "dup_marks": {"restored": 1, "quiet": 3}}
    ev = judge(CLEAN, run, wire)["condition_2"]["quiet_replay"]
    assert ev["present"] and ev["replayed_processed"] == [C] and ev["processed_frames_on_older_connections"] == 1


def test_no_new_connection_during_the_quiet_reconnect_is_inconclusive():
    wire = WIRE[:2] + [{"conn": 1, "sub": "ch", "id": B, "kind": 9}]
    v = judge(CLEAN, {**RUN, "wire_marks": {"restored": 2, "quiet": 3}}, wire)
    assert v["condition_2"]["status"] == "INCONCLUSIVE"
    assert "no WebSocket connection" in v["condition_2"]["quiet_replay"]["why_not"]


def test_a_stream_the_link_could_not_follow_is_inconclusive():
    wire = WIRE + [{"conn": 3, "error": "inflate failed"}]
    v = judge(CLEAN, {**RUN, "wire_marks": {"restored": 2, "quiet": 6}}, wire)
    assert v["condition_2"]["status"] == "INCONCLUSIVE"


def test_a_failure_outranks_missing_evidence():
    records = CLEAN + [prompt("s4", D)]
    v = judge(records, {**RUN, "marks": {**RUN["marks"], "quiet": 4}}, None)
    assert v["condition_2"]["status"] == "FAIL"


def test_exit_status_distinguishes_inconclusive(tmp_path):
    turns, run, wire = tmp_path / "turns.jsonl", tmp_path / "run.json", tmp_path / "wire.jsonl"
    turns.write_text("".join(json.dumps(r) + "\n" for r in CLEAN))
    run.write_text(json.dumps(RUN))
    wire.write_text("".join(json.dumps(w) + "\n" for w in WIRE))
    go = lambda *a: subprocess.run([sys.executable, str(B0 / "verdict.py"), *map(str, a)],  # noqa: E731
                                   capture_output=True, text=True).returncode
    assert go(turns, run, wire) == 0
    assert go(turns, run) == 2
    run.write_text(json.dumps({**RUN, "marks": {**RUN["marks"], "restored": 2, "quiet": 2}}))
    assert go(turns, run, wire) == 1


# --- the link's wire tap ---------------------------------------------------------------------

def frame(payload: bytes, opcode=1, fin=True, rsv1=False, mask=None) -> bytes:
    b0 = (0x80 if fin else 0) | (0x40 if rsv1 else 0) | opcode
    n = len(payload)
    head = bytes([b0]) + (bytes([n | (0x80 if mask else 0)]) if n < 126 else
                          bytes([126 | (0x80 if mask else 0)]) + n.to_bytes(2, "big") if n < 65536 else
                          bytes([127 | (0x80 if mask else 0)]) + n.to_bytes(8, "big"))
    if mask:
        payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        head += mask
    return head + payload


UPGRADE = b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n"


def event_msg(i, sub="ch", kind=9):
    return json.dumps(["EVENT", sub, {"id": i, "kind": kind, "content": "x" * 200}]).encode()


def test_tap_reads_events_split_across_reads_and_fragments():
    tap = wire_tap.WsTap()
    big = event_msg(A, kind=1) + b" " * 70000  # past the 16-bit length
    stream = (UPGRADE + frame(event_msg(A)) + frame(b"ping", opcode=9)
              + frame(event_msg(B)[:50], fin=False) + frame(b"", opcode=10)
              + frame(event_msg(B)[50:], opcode=0) + frame(big) + frame(json.dumps(["EOSE", "ch"]).encode()))
    got = []
    for i in range(0, len(stream), 7):  # seven bytes at a time
        got += tap.feed(stream[i:i + 7])
    events = [wire_tap.relay_events(m) for m in got]
    assert [e[1] for e in events if e] == [A, B, A]
    assert events[-1] is None and tap.error is None


def test_tap_inflates_permessage_deflate():
    import zlib
    def deflate(data, c):
        out = c.compress(data) + c.flush(zlib.Z_SYNC_FLUSH)
        assert out.endswith(b"\x00\x00\xff\xff")
        return out[:-4]
    c = zlib.compressobj(wbits=-15)
    head = UPGRADE.replace(b"\r\n\r\n", b"\r\nSec-WebSocket-Extensions: permessage-deflate\r\n\r\n")
    tap = wire_tap.WsTap()
    got = tap.feed(head + frame(deflate(event_msg(A), c), rsv1=True) + frame(deflate(event_msg(B), c), rsv1=True))
    assert tap.deflate and [wire_tap.relay_events(m)[1] for m in got] == [A, B]


def test_tap_flags_a_compressed_frame_it_was_not_told_about():
    tap = wire_tap.WsTap()
    assert tap.feed(UPGRADE + frame(b"\x01\x02", rsv1=True)) == [] and tap.error


def test_tap_ignores_plain_http_and_masked_frames_are_unmasked():
    tap = wire_tap.WsTap()
    assert tap.feed(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}" + frame(event_msg(A))) == []
    tap = wire_tap.WsTap()
    assert wire_tap.relay_events(tap.feed(UPGRADE + frame(event_msg(C), mask=b"\x01\x02\x03\x04"))[0])[1] == C
