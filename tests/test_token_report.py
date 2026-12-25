"""token-report.sh reads a role's session logs as that role (infrastructure/spark/bin).

From the Mac it goes over ssh <role>@spark. Run by the role itself on the Spark it must read directly:
in N1 (2026-12-16) Ripley ran it there, and the ssh to its own host failed host-key verification.
These stub `id`, `ssh` and `python3`, so they need neither the Spark nor a role's logs.
"""

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "infrastructure" / "spark" / "bin" / "token-report.sh"


def run(tmp_path, user, on_spark=False):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    stubs = {
        "id": f'#!/bin/sh\n[ "$1" = "-un" ] && echo {user}\n',
        "ssh": '#!/bin/sh\necho "SSH $1" >> "$CALLS"\ncat > /dev/null\n',
        "python3": '#!/bin/sh\necho "LOCAL $2" >> "$CALLS"\ncat > /dev/null\n',
    }
    for name, body in stubs.items():
        (bindir / name).write_text(body)
        (bindir / name).chmod(0o755)
    calls = tmp_path / "calls"
    spark = tmp_path / "nostromo-src"
    if on_spark:
        spark.mkdir(exist_ok=True)
    r = subprocess.run(
        ["bash", str(SCRIPT), "ripley", "--since", "2026-12-01"], capture_output=True, text=True,
        env={"PATH": f"{bindir}:/usr/bin:/bin", "CALLS": str(calls), "NOSTROMO_SPARK_REPO": str(spark)},
    )
    return r, (calls.read_text().split("\n") if calls.exists() else [])


def test_the_role_itself_reads_locally_without_ssh(tmp_path):
    r, calls = run(tmp_path, "ripley", on_spark=True)
    assert r.returncode == 0, r.stderr
    assert "LOCAL ripley" in calls
    assert not any(c.startswith("SSH") for c in calls)


def test_from_the_mac_it_reads_over_ssh_as_the_role(tmp_path):
    r, calls = run(tmp_path, "jladd", on_spark=False)
    assert r.returncode == 0, r.stderr
    assert "SSH ripley@spark" in calls
    assert not any(c.startswith("LOCAL") for c in calls)


def test_another_user_on_the_spark_is_refused(tmp_path):
    r, calls = run(tmp_path, "parker", on_spark=True)
    assert r.returncode == 2
    assert "run this as ripley itself" in r.stderr
    assert calls == []


def test_an_off_spark_account_named_like_the_role_still_uses_ssh(tmp_path):
    # Review of #76: matching the username alone would read locally on any machine.
    r, calls = run(tmp_path, "ripley", on_spark=False)
    assert r.returncode == 0, r.stderr
    assert "SSH ripley@spark" in calls
    assert not any(c.startswith("LOCAL") for c in calls)


def report(home, role="ripley"):
    """The script's own Python, on the logs in `home`."""
    body = SCRIPT.read_text().split("<<'PY'\n", 1)[1].rsplit("\nPY\n", 1)[0]
    body = body.replace("/opt/nostromo/nostromo-src/crew", str(ROOT / "crew"))
    shared = base64.b64encode((ROOT / "runtime/budget/calls.py").read_bytes()).decode()
    return subprocess.run([sys.executable, "-B", "-", role, "2026-12-01", "0", "4,0.4,20", shared], input=body,
                          capture_output=True, text=True, env={**os.environ, "HOME": str(home)})


@pytest.mark.parametrize("role, name, record", [
    ("ripley", ".codex/sessions/2026/12/24/rollout-2026-12-24T10-00-00-x.jsonl", {"type": "event_msg", "payload": {"type": "token_count", "info": {
        "last_token_usage": {"input_tokens": 100000, "output_tokens": 0}, "total_token_usage": {"total_tokens": 100000}}}}),
    ("dallas", ".claude/projects/-home-dallas-src/x.jsonl", {"type": "assistant", "message": {
        "id": "msg_1", "model": "claude-opus-5-5", "usage": {"input_tokens": 100000, "output_tokens": 0}}}),
])
def test_a_damaged_line_stops_the_report_and_one_being_written_does_not(tmp_path, role, name, record):
    log, line = tmp_path / name, json.dumps({"timestamp": "2026-12-24T15:00:00.000Z", **record})
    log.parent.mkdir(parents=True)
    log.write_text(line + "\n" + line[:60])
    r = report(tmp_path, role)
    assert r.returncode == 0 and "$  0.40" in r.stdout, r.stderr
    log.write_text(line[:60] + "\n" + line + "\n")
    r = report(tmp_path, role)
    assert r.returncode == 1 and "total since" not in r.stdout
    assert r.stderr == f"token-report: {log}: line 1 is damaged. The report stops here, because its total would be too low.\n"


def test_a_call_that_codex_logged_twice_is_counted_once(tmp_path):
    # Nine of Ripley's 1,123 records were such copies (2026-12-24).
    usage = {"input_tokens": 100000, "cached_input_tokens": 0, "output_tokens": 0, "total_tokens": 100000}
    record = {"timestamp": "2026-12-24T15:00:00.000Z", "type": "event_msg", "payload": {"type": "token_count", "info": {
        "last_token_usage": usage, "total_token_usage": {"total_tokens": 100000}}}}
    log = tmp_path / ".codex/sessions/2026/12/24/rollout-2026-12-24T10-00-00-x.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text((json.dumps(record) + "\n") * 2)
    r = report(tmp_path)
    assert r.returncode == 0, r.stderr
    total = next(line for line in r.stdout.splitlines() if line.startswith("total since"))
    assert total.split()[3:5] == ["1", "100K"] and total.endswith("$  0.40"), total


def test_a_helper_agent_s_calls_are_in_the_report(tmp_path):
    # Claude Code keeps a helper agent's log a folder deeper than the session's.
    for name, mid in (("x.jsonl", "msg_1"), ("x/subagents/agent-a0d3.jsonl", "msg_2")):
        log = tmp_path / ".claude/projects/-home-dallas-src" / name
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(json.dumps({"timestamp": "2026-12-24T15:00:00.000Z", "type": "assistant", "message": {
            "id": mid, "model": "claude-opus-5-5", "usage": {"input_tokens": 100000, "output_tokens": 0}}}) + "\n")
    r = report(tmp_path, "dallas")
    assert r.returncode == 0, r.stderr
    total = next(line for line in r.stdout.splitlines() if line.startswith("total since"))
    assert total.split()[3] == "2" and total.endswith("$  0.80"), total


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any folder")
def test_a_log_folder_that_cannot_be_listed_stops_the_report(tmp_path):
    folder = tmp_path / ".claude/projects/-home-dallas-src"
    folder.mkdir(parents=True)
    (folder / "x.jsonl").write_text("")
    folder.chmod(0o300)
    try:
        r = report(tmp_path, "dallas")
    finally:
        folder.chmod(0o700)
    assert r.returncode == 1 and "total since" not in r.stdout
    assert "token-report: .claude/projects/-home-dallas-src: PermissionError" in r.stderr, r.stderr


def test_a_campaign_s_reviews_are_in_the_report(tmp_path):
    folder = tmp_path / ".local/state/nostromo-reviews"
    folder.mkdir(parents=True)
    (folder / "job_0123456789abcdef.json").write_text(json.dumps({"model": "gpt-5.6-sol", "usage": {
        "input_tokens": 100000, "output_tokens": 0}}))
    r = report(tmp_path)
    assert r.returncode == 0 and "bounded review 0123456789ab" in r.stdout, r.stderr
