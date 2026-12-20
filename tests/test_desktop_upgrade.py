"""Buzz Desktop's two apps, as desktop-upgrade.sh resolves them (infrastructure/buzz/bin).

The legacy app (block/buzz, 0.x) and Buzz 1.0 (block/buzz-app, 1.x) both ship an image whose app is
named Buzz.app. If 1.0 were installed at /Applications/Buzz.app it would replace the legacy app,
which is the fallback while 1.0 is proved. These tests pin each line's repository, tag, bundle, path
and backups, and check that the two never share a path. Only the script's `line` command runs here:
the others need macOS's signing and disk-image tools and the owner's apps.
"""

import platform
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "infrastructure" / "buzz" / "bin" / "desktop-upgrade.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or platform.machine() not in {"x86_64", "arm64"},
    reason="needs bash, on an architecture the script knows an asset for",
)


def resolve(version, home):
    out = subprocess.run(
        ["bash", str(SCRIPT), "line", version],
        capture_output=True, text=True, check=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
    ).stdout
    return dict(line.split("=", 1) for line in out.splitlines())


def test_script_parses():
    subprocess.run(["bash", "-n", str(SCRIPT)], check=True)


def test_a_1_x_version_is_buzz_1_0_from_buzz_app(tmp_path):
    got = resolve("1.0.21", tmp_path)
    assert got["line"] == "1.0"
    assert got["repo"] == "block/buzz-app"
    assert got["tag"] == "v1.0.21"
    assert got["bundle"] == "xyz.block.buzz.desktop"
    assert got["app"] == "/Applications/Buzz 1.0.app"
    assert got["backups"] == f"{tmp_path}/.nostromo/backups/buzz-desktop-1.0"


def test_a_0_x_version_is_the_legacy_app_unchanged(tmp_path):
    got = resolve("0.5.30", tmp_path)
    assert got["line"] == "legacy"
    assert got["repo"] == "block/buzz"
    assert got["tag"] == "desktop-v0.5.30"
    assert got["bundle"] == "xyz.block.buzz.app"
    assert got["app"] == "/Applications/Buzz.app"
    assert got["backups"] == f"{tmp_path}/.nostromo/backups/buzz-desktop"


def test_the_two_apps_share_no_path(tmp_path):
    new, old = resolve("1.0.21", tmp_path), resolve("0.5.30", tmp_path)
    for key in ("app", "support", "backups", "bundle"):
        assert new[key] != old[key], key


@pytest.mark.parametrize("bad", ["2.0.0", "1.0", "v1.0.21", "latest"])
def test_an_unknown_or_malformed_version_is_refused(bad, tmp_path):
    run = subprocess.run(
        ["bash", str(SCRIPT), "line", bad],
        capture_output=True, text=True, env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
    )
    assert run.returncode != 0


# --- Process inspection, with a stand-in pgrep (no macOS needed) -------------------------------
#
# pgrep exits 0 for a match, 1 for none, and 2 or 3 when it couldn't look. The stand-in plays back
# one scripted result per call, "rc|output", so each test fixes what every check sees, in order.

FAKE_PGREP = """#!/bin/bash
seq="$FAKE_PGREP_SEQ"
line="$(head -n 1 "$seq")"
tail -n +2 "$seq" > "$seq.next" && mv "$seq.next" "$seq"
echo "$*" >> "$seq.calls"
rc="${line%%|*}"; out="${line#*|}"
rc="${rc:-1}"
[ "$rc" = 0 ] && [ -n "$out" ] && printf '%s\\n' "$out"
exit "$rc"
"""


def drive(tmp_path, results, body, line="1.0"):
    """Source the script, stub what needs macOS, run `body`, with pgrep answering `results`."""
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    fake = bindir / "pgrep"
    fake.write_text(FAKE_PGREP)
    fake.chmod(0o755)
    seq = tmp_path / "pgrep.seq"
    seq.write_text("".join(f"{r}\n" for r in results))
    script = f"""
source {SCRIPT}
set_line {line}
verify_app() {{ echo "   (app checks stubbed)"; }}
ledger_row() {{ :; }}
kill() {{ echo "KILL $*"; }}
SETTLE=0
{body}
"""
    run = subprocess.run(
        ["bash", "-c", script], capture_output=True, text=True,
        env={"HOME": str(tmp_path), "PATH": f"{bindir}:/usr/bin:/bin", "FAKE_PGREP_SEQ": str(seq)},
    )
    calls = (tmp_path / "pgrep.seq.calls").read_text().splitlines() if (tmp_path / "pgrep.seq.calls").exists() else []
    return run, calls


@pytest.mark.parametrize("rc", [2, 3])
@pytest.mark.parametrize("line", ["1.0", "legacy"])
def test_agent_check_fails_when_processes_cannot_be_inspected(tmp_path, rc, line):
    func = "verify_no_agents_1_0" if line == "1.0" else "verify_no_agents_legacy"
    run, _ = drive(tmp_path, [f"{rc}|"], f"{func}", line=line)
    assert run.returncode != 0
    assert "cannot inspect processes" in run.stdout


def test_agent_check_passes_only_on_a_real_no_match(tmp_path):
    run, _ = drive(tmp_path, ["1|"], "verify_no_agents_1_0")
    assert run.returncode == 0, run.stdout + run.stderr


def test_agent_check_fails_on_a_running_harness(tmp_path):
    run, _ = drive(tmp_path, ["0|4242 /Applications/Buzz 1.0.app/Contents/MacOS/buzz-acp --relay x"], "verify_no_agents_1_0")
    assert run.returncode != 0
    assert "agent processes running" in run.stdout


@pytest.mark.parametrize("rc", [2, 3])
def test_buzz_running_stops_the_script_when_it_cannot_tell(tmp_path, rc):
    run, _ = drive(tmp_path, [f"{rc}|"], "if buzz_running; then echo RUNNING; else echo NOT-RUNNING; fi")
    assert run.returncode == 3
    assert "RUNNING" not in run.stdout
    assert "cannot tell whether" in run.stderr


def test_quit_never_signals_when_it_cannot_find_the_process(tmp_path):
    # running, then the pid lookup itself fails to inspect
    run, _ = drive(tmp_path, ["0|", "2|"], "quit_buzz")
    assert run.returncode != 0
    assert "KILL" not in run.stdout


def test_purge_refuses_to_touch_files_when_it_cannot_tell(tmp_path):
    agents = tmp_path / "Library" / "Application Support" / "xyz.block.buzz.app" / "agents"
    agents.mkdir(parents=True)
    f = agents / "managed-agents.json"
    original = '[{"name": "x", "pubkey": "' + "a" * 64 + '"}]'
    f.write_text(original)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "pgrep").write_text(FAKE_PGREP)
    (bindir / "pgrep").chmod(0o755)
    seq = tmp_path / "pgrep.seq"
    seq.write_text("2|\n")
    run = subprocess.run(
        ["bash", str(SCRIPT.parent / "purge-desktop-agents.sh")], capture_output=True, text=True,
        env={"HOME": str(tmp_path), "PATH": f"{bindir}:/usr/bin:/bin", "FAKE_PGREP_SEQ": str(seq)},
    )
    assert run.returncode != 0
    assert f.read_text() == original


def test_post_launch_verify_fails_if_the_app_is_not_running(tmp_path):
    run, _ = drive(tmp_path, ["1|"], "cmd_verify --just-launched")
    assert run.returncode != 0
    assert "not running after launch" in run.stderr
    assert "checking its files only" not in run.stdout


def test_post_launch_verify_fails_if_the_app_exits_during_the_settle(tmp_path):
    run, _ = drive(tmp_path, ["0|", "1|"], "cmd_verify --just-launched")
    assert run.returncode != 0
    assert "exited during" in run.stderr


def test_post_launch_verify_passes_when_up_before_and_after_and_no_agents(tmp_path):
    run, calls = drive(tmp_path, ["0|", "0|", "1|"], "cmd_verify --just-launched")
    assert run.returncode == 0, run.stdout + run.stderr
    assert "still running after the settle" in run.stdout
    assert len(calls) == 3


def test_standalone_verify_of_a_closed_app_checks_files_only(tmp_path):
    run, _ = drive(tmp_path, ["1|", "1|"], "cmd_verify")
    assert run.returncode == 0, run.stdout + run.stderr
    assert "checking its files only" in run.stdout
