"""infrastructure/spark/acp-v1/claude-agent-acp: buzz-acp's opening line, with the version that the present adapter takes.

With the real adapter it was tried on the Spark on 2026-12-28, against a model server that was made up. Here a small
program is in the adapter's place, and says back what it got.
"""
import json
import os
import subprocess
from pathlib import Path

ACP_V1 = Path(__file__).resolve().parents[1] / "infrastructure/spark/acp-v1/claude-agent-acp"
OPENING = {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": 2, "clientInfo": {"name": "buzz-acp"}}}


def adapter(tmp_path, body="exec cat"):
    program = tmp_path / "claude-agent-acp"
    program.write_text(f"#!/bin/sh\n{body}\n")
    program.chmod(0o755)
    return {"PATH": f"{tmp_path}:/usr/bin:/bin"}


def said_to_it(tmp_path, text):
    done = subprocess.run([ACP_V1], input=text, capture_output=True, timeout=30, env=adapter(tmp_path))
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_the_opening_offers_version_1_and_nothing_else_of_it_changes(tmp_path):
    first, rest = said_to_it(tmp_path, json.dumps(OPENING).encode() + b"\n").split(b"\n", 1)
    assert json.loads(first) == {**OPENING, "params": {**OPENING["params"], "protocolVersion": 1}} and rest == b""


def test_all_that_follows_arrives_byte_for_byte(tmp_path):
    later = json.dumps(OPENING).encode() + b"\n" + "{\"text\": \"caf\u00e9\",  \"n\": 2}\n".encode() + b"x" * 300_000 + b"\nno end of line"
    assert said_to_it(tmp_path, json.dumps(OPENING).encode() + b"\n" + later).split(b"\n", 1)[1] == later


def test_another_opening_is_left_alone(tmp_path):
    for line in (b'{"method": "initialize", "params": {"protocolVersion": 1}}\n', b'{"method": "session/new"}\n', b"[2]\n", b"not json\n", b""):
        assert said_to_it(tmp_path, line) == line


def test_an_answer_comes_before_the_input_ends(tmp_path):
    """buzz-acp waits for each answer. A line that was held back would stop both for good."""
    it = subprocess.Popen([ACP_V1], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=adapter(tmp_path))
    for line in (json.dumps(OPENING).encode() + b"\n", b'{"id": 1}\n'):
        it.stdin.write(line)
        it.stdin.flush()
        assert it.stdout.readline()
    it.stdin.close()
    assert it.wait(10) == 0


def test_when_the_adapter_ends_its_exit_code_and_its_silence_are_seen(tmp_path):
    it = subprocess.Popen([ACP_V1, "an argument"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=adapter(tmp_path, 'echo "$1"; exit 7'))
    assert it.stdout.read() == b"an argument\n"  # to its end, although the input is still open
    assert it.wait(10) == 7
    it.stdin.close()


def test_what_the_role_runs_gets_the_usual_signals(tmp_path):
    """Python ignores SIGPIPE, and a program that it starts would too: `yes | head` would never end."""
    done = subprocess.run([ACP_V1], input=b"", capture_output=True, timeout=30, env=adapter(tmp_path, "yes 2>&1 | head -1"))
    assert done.stdout == b"y\n"


def test_without_the_real_one_it_says_so(tmp_path):
    done = subprocess.run([ACP_V1], input=b"", capture_output=True, text=False, env={"PATH": "/usr/bin:/bin"})
    assert done.returncode == 1 and b"not on the PATH" in done.stderr
    done = subprocess.run([ACP_V1], input=b"", capture_output=True, env={"PATH": f"{ACP_V1.parent}:/usr/bin:/bin"}, timeout=30)
    assert done.returncode == 1  # and it never starts itself


def test_its_name_is_the_one_buzz_acp_knows():
    assert ACP_V1.name == "claude-agent-acp" and os.access(ACP_V1, os.X_OK)
