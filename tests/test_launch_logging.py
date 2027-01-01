"""The crew's harness log filter (infrastructure/spark/bin/launch-role.sh).

buzz-acp logs warnings under custom targets (pool::prompt, pool::session, pool::metrics, …) that a
filter naming only `buzz_acp` drops. One of those was the only line that said what the per-turn 403
was: the relay refusing the NIP-AM turn metric. The filter must keep every target's warnings, and
still raise buzz_acp's own level when the manifest asks.
"""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "infrastructure" / "spark" / "bin" / "launch-role.sh"


def _filter(level, harness="claude-agent-acp"):
    lines = LAUNCHER.read_text().splitlines()
    end = next(i for i, l in enumerate(lines) if l.startswith("export RUST_LOG="))
    block = "\n".join(lines[lines.index('SPEECH=""'):end + 1])
    env = {"PATH": "/usr/bin:/bin", "HARNESS": harness}
    if level is not None:
        env["NOSTROMO_LOG_LEVEL"] = level
    return subprocess.run(
        ["bash", "-euo", "pipefail", "-c", f'{block}\nprintf "%s" "$RUST_LOG"'], capture_output=True, text=True, check=True, env=env
    ).stdout


def test_every_target_keeps_its_warnings():
    for level in (None, "info", "debug"):
        directives = _filter(level).split(",")
        assert directives[0] == "warn", (level, directives)


def test_buzz_acp_level_is_raised_on_request_and_info_otherwise():
    assert _filter("debug") == "warn,buzz_acp=debug"
    assert _filter(None) == "warn,buzz_acp=info"


def test_what_mother_and_brett_say_is_logged_and_what_they_think_is_not():
    """buzz-agent keeps no log, so on 2026-12-29 nobody could say why Brett had stopped. The other harnesses keep their own."""
    said = _filter("debug", "buzz-agent").removeprefix("warn,buzz_acp=debug,").split(",")
    assert said == ["acp::stream=info", "acp::tool=info", "pool::prompt=info"]
    agents = yaml.safe_load((ROOT / "crew/manifest.yaml").read_text())["agents"]
    assert {role for role, a in agents.items() if a["harness"] == "buzz-agent"} == {"mother", "brett", "lambert"}
    for harness in {a["harness"] for a in agents.values()} - {"buzz-agent"}:
        assert _filter("debug", harness) == "warn,buzz_acp=debug", harness


def test_the_to_do_list_can_hold_a_turn_open():
    """buzz-agent asks only the tool servers it is told to, by the name buzz-acp gives them: the command's file name."""
    text = LAUNCHER.read_text()
    [server] = re.findall(r"^    export MCP_HOOK_SERVERS=(\S+)$", text, re.M)
    commands = {Path(c.strip('"')).stem for c in re.findall(r"--mcp-command (\S+)", text)}
    assert commands == {server}
    # and a new build of the harness is refused if it no longer reads the setting
    gate = next(l for l in (LAUNCHER.parent / "build-buzz.sh").read_text().splitlines() if l.startswith("VARS="))
    read = subprocess.run(["bash", "-c", f'{gate}\nprintf "%s" "$VARS"'], capture_output=True, text=True, check=True,
                          env={"PATH": "/usr/bin:/bin", "LAUNCHER": str(LAUNCHER)}).stdout.split()
    assert {"MCP_HOOK_SERVERS", "BUZZ_AGENT_REQUIRE_REPLY"} <= set(read)


def test_rust_log_is_always_set():
    # Unset, buzz-acp falls back to `buzz_acp=info` alone, which drops every custom target.
    text = LAUNCHER.read_text()
    assert "unset RUST_LOG" not in text
    assert len(re.findall(r"^export RUST_LOG=", text, re.M)) == 1


def _default_level(provider):
    """The launcher's own default, for a role of this provider, with nothing set in the environment."""
    lines = LAUNCHER.read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("LOCAL_PROVIDER="))
    end = next(i for i, l in enumerate(lines) if l.startswith(': "${NOSTROMO_LOG_LEVEL:='))
    block = "\n".join(lines[start:end + 1])
    return subprocess.run(["bash", "-c", f'PROVIDER={provider}\n{block}\nprintf "%s" "$NOSTROMO_LOG_LEVEL"'],
                          capture_output=True, text=True, check=True, env={"PATH": "/usr/bin:/bin"}).stdout


def test_every_role_defaults_to_debug_local_ones_included():
    # B0's health signal reads admitted events, finished turns and relay pings, logged only at debug.
    # D1 (2026-12-20): Mother (tensorfold) and Brett (ollama) were at info and could not be watched.
    for provider in ("tensorfold", "ollama", "anthropic", "openai"):
        assert _default_level(provider) == "debug", provider


def test_an_explicit_level_still_wins():
    lines = LAUNCHER.read_text().splitlines()
    line = next(l for l in lines if l.startswith(': "${NOSTROMO_LOG_LEVEL:='))
    out = subprocess.run(["bash", "-c", f'{line}\nprintf "%s" "$NOSTROMO_LOG_LEVEL"'], capture_output=True,
                         text=True, check=True, env={"PATH": "/usr/bin:/bin", "NOSTROMO_LOG_LEVEL": "info"}).stdout
    assert out == "info"


# ---- how long Claude Code keeps its session logs ---------------------------------------------
# It deletes them after 30 days by itself, and Dallas's oldest on 2026-12-24 was from 16 December.

def _keep_logs(home, days="400"):
    """Run the launcher's own lines for keep_logs_days, as the role would."""
    lines = LAUNCHER.read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.strip() == 'KEEP_LOGS_DAYS="$(yaml_agent keep_logs_days)"')
    branch = next(l.strip() for l in reversed(lines[:start]) if l.strip().startswith(('if [[ "$PROVIDER"', "else", "elif")))
    assert branch == 'if [[ "$PROVIDER" == "anthropic" ]]; then'
    end = lines.index("      fi", start)
    script = (f'ROLE=dallas\ndie() {{ echo "launch-$ROLE: $*" >&2; exit 1; }}\nyaml_agent() {{ printf %s "{days}"; }}\n'
              + "\n".join(lines[start:end + 1]) + "\necho started")
    return subprocess.run(["bash", "-euo", "pipefail", "-c", script], capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], "HOME": str(home)})


def _settings(home, text):
    path = home / ".claude/settings.json"
    path.parent.mkdir()
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    path.chmod(0o600)
    return path


def test_the_logs_are_kept_where_there_are_no_settings_yet(tmp_path):
    assert _keep_logs(tmp_path).stdout == "started\n"
    assert json.loads((tmp_path / ".claude/settings.json").read_text()) == {"cleanupPeriodDays": 400, "attribution": False}
    assert [p.name for p in (tmp_path / ".claude").iterdir()] == ["settings.json"]


@pytest.mark.parametrize("before", [{}, {"cleanupPeriodDays": 30}, {"cleanupPeriodDays": 400}, {"attribution": {"commit": "By Claude"}}],
                         ids=["not set", "set to 30", "only the days", "another signature"])
def test_every_other_setting_stays_as_it_is(tmp_path, before):
    """Review of #118 at 2be1b65: permissions and the language were lost."""
    others = {"permissions": {"deny": ["Bash(rm:*)", "Read(.env)"], "allow": ["Bash(git log:*)"]}, "language": "français",
              "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "/usr/bin/true"}]}]},
              "env": {"A": "1"}, "a setting nobody knows": [1, 2.5, None, True]}
    path = _settings(tmp_path, json.dumps({**before, **others}))
    assert _keep_logs(tmp_path).stdout == "started\n"
    after = json.loads(path.read_text())
    assert after.pop("cleanupPeriodDays") == 400 and after.pop("attribution") is False
    assert after == others and list(after) == list(others)
    assert path.stat().st_mode & 0o777 == 0o600
    assert [p.name for p in path.parent.iterdir()] == ["settings.json"]


def test_settings_that_already_say_so_are_not_written_again(tmp_path):
    path = _settings(tmp_path, '{"language":"en",   "cleanupPeriodDays":400,"attribution":false}')
    was = path.stat()
    assert _keep_logs(tmp_path).stdout == "started\n"
    assert (path.stat().st_ino, path.stat().st_mtime_ns) == (was.st_ino, was.st_mtime_ns)


@pytest.mark.parametrize("text", ["", "left over", '{"permissions": {"deny": ["Bash(rm:*)"]}', '{"language": "en",}', "[]", "null",
                                  '"a"', b'{"language": "\xff"}',
                                  # Review of #118 at 9441746: the first permissions were lost, and NaN and Infinity were written.
                                  '{"permissions": {"deny": ["Bash(rm:*)"]}, "permissions": {"allow": ["Read"]}}',
                                  '{"cleanupPeriodDays": 400, "env": {"A": "1", "A": "2"}}', '{"hooks": [[{"a": 1, "a": 1}]]}',
                                  '{"model": "a", "env": {}, "language": "en", "model": "b"}',
                                  '{"other": NaN}', '{"other": Infinity}', '{"other": -Infinity}', '{"other": 1e400}',
                                  '{"other": [{"deep": -1e400}]}'])
def test_settings_that_cannot_be_understood_are_left_alone_and_the_role_does_not_start(tmp_path, text):
    path = _settings(tmp_path, text)
    r = _keep_logs(tmp_path)
    assert r.returncode == 1 and "started" not in r.stdout
    assert ".claude/settings.json: " in r.stderr and "Traceback" not in r.stderr
    assert "launch-dallas: Claude Code's settings were left as they are" in r.stderr
    assert path.read_bytes() == (text if isinstance(text, bytes) else text.encode())
    assert [p.name for p in path.parent.iterdir()] == ["settings.json"]


def test_the_owner_is_told_which_entry_is_there_twice(tmp_path):
    _settings(tmp_path, '{"env": {"A": "a secret", "A": "another"}}')
    r = _keep_logs(tmp_path)
    assert 'settings.json: it has "A" twice in one place' in r.stderr and "secret" not in r.stderr


def test_one_name_in_two_places_and_ordinary_numbers_are_no_fault(tmp_path):
    path = _settings(tmp_path, '{"a": {"x": 1}, "b": {"x": 2.5}, "c": [1e3, -0.25, 12345678901234567890]}')
    assert _keep_logs(tmp_path).stdout == "started\n"
    assert json.loads(path.read_text()) == {"a": {"x": 1}, "b": {"x": 2.5}, "c": [1000.0, -0.25, 12345678901234567890],
                                            "cleanupPeriodDays": 400, "attribution": False}


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes anywhere")
def test_settings_that_cannot_be_written_are_left_whole(tmp_path):
    path = _settings(tmp_path, '{"language": "en"}')
    path.parent.chmod(0o500)
    try:
        r = _keep_logs(tmp_path)
        assert r.returncode == 1 and "Permission denied" in r.stderr and "Traceback" not in r.stderr and path.read_text() == '{"language": "en"}'
    finally:
        path.parent.chmod(0o700)


def test_a_role_without_the_setting_keeps_its_settings_untouched(tmp_path):
    assert _keep_logs(tmp_path, days="").stdout == "started\n"
    assert not (tmp_path / ".claude").exists()


@pytest.mark.parametrize("days", ["0", "-1", "a year", "1.5"])
def test_only_a_number_of_days_is_one(tmp_path, days):
    r = _keep_logs(tmp_path, days)
    assert r.returncode == 1 and "is not a number of days" in r.stderr
    assert not (tmp_path / ".claude").exists()


def test_the_logs_of_every_role_on_claude_are_kept_for_400_days():
    agents = yaml.safe_load((LAUNCHER.parents[3] / "crew/manifest.yaml").read_text())["agents"]
    on_claude = {role for role, a in agents.items() if a["harness"] == "claude-agent-acp"}  # the launcher reads it for no other
    assert {role: a["keep_logs_days"] for role, a in agents.items() if "keep_logs_days" in a} == dict.fromkeys(on_claude, 400)
