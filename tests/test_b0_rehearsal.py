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

A, B, C, D = ("a" * 64, "b" * 64, "c" * 64, "d" * 64)


def prompt(session, *ids):
    return {"t": 0, "session": session, "event_ids": list(ids)}


def cancel(session):
    return {"t": 0, "cancel": session}


RUN = {"baseline": A, "gap": [B, C], "marks": {"baseline": 1, "cut": 1, "restored": 3, "quiet": 3}}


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
    v = verdict.judge([prompt("s1", A), prompt("s2", B), prompt("s3", C)], RUN)
    assert v["condition_1"]["pass"] and v["condition_2"]["pass"]


def test_a_missing_gap_event_fails_condition_1():
    v = verdict.judge([prompt("s1", A), prompt("s2", B)], {**RUN, "marks": {**RUN["marks"], "restored": 2, "quiet": 2}})
    assert not v["condition_1"]["pass"] and v["condition_1"]["missing"] == [C]


def test_a_replayed_event_in_a_second_completed_turn_fails_both():
    v = verdict.judge([prompt("s1", A), prompt("s2", B), prompt("s3", C), prompt("s4", B)],
                      {**RUN, "marks": {**RUN["marks"], "restored": 4, "quiet": 4}})
    assert not v["condition_2"]["pass"] and v["condition_2"]["completed_more_than_once"] == {B: 2}
    assert not v["condition_1"]["pass"]


def test_a_turn_after_the_quiet_reconnect_fails_condition_2():
    v = verdict.judge([prompt("s1", A), prompt("s2", B), prompt("s3", C), prompt("s4", D)],
                      {**RUN, "marks": {**RUN["marks"], "quiet": 4}})
    assert v["condition_1"]["pass"] and not v["condition_2"]["pass"]
    assert v["condition_2"]["turns_after_quiet_reconnect"] == 1


def test_a_steered_redispatch_is_not_a_duplicate():
    # Steer: B's turn is cancelled when C arrives in the same thread, and both are re-sent together.
    records = [prompt("s1", A), prompt("s1", B), cancel("s1"), prompt("s2", B, C)]
    v = verdict.judge(records, {**RUN, "marks": {**RUN["marks"], "restored": 4, "quiet": 4}})
    assert v["condition_1"]["pass"] and v["condition_2"]["pass"]
    assert v["steered"]["events"] == [B] and v["steered"]["cancelled_turns"] == 1


def test_a_cancel_for_another_session_does_not_excuse_a_duplicate():
    records = [prompt("s1", A), prompt("s2", B), cancel("s9"), prompt("s3", B, C)]
    v = verdict.judge(records, {**RUN, "marks": {**RUN["marks"], "restored": 4, "quiet": 4}})
    assert not v["condition_2"]["pass"]


def test_delivery_while_the_link_was_down_means_the_cut_failed():
    v = verdict.judge([prompt("s1", A), prompt("s2", B), prompt("s3", C)],
                      {**RUN, "marks": {"baseline": 1, "cut": 2, "restored": 3, "quiet": 3}})
    assert not v["condition_1"]["pass"] and v["condition_1"]["delivered_while_cut"] == [B]
