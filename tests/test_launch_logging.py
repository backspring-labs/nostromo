"""The crew's harness log filter (infrastructure/spark/bin/launch-role.sh).

buzz-acp logs warnings under custom targets (pool::prompt, pool::session, pool::metrics, …) that a
filter naming only `buzz_acp` drops. One of those was the only line that said what the per-turn 403
was: the relay refusing the NIP-AM turn metric. The filter must keep every target's warnings, and
still raise buzz_acp's own level when the manifest asks.
"""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "infrastructure" / "spark" / "bin" / "launch-role.sh"


def _filter(level):
    line = next(l for l in LAUNCHER.read_text().splitlines() if l.startswith("export RUST_LOG="))
    env = {"PATH": "/usr/bin:/bin"}
    if level is not None:
        env["NOSTROMO_LOG_LEVEL"] = level
    return subprocess.run(
        ["bash", "-c", f'{line}\nprintf "%s" "$RUST_LOG"'], capture_output=True, text=True, check=True, env=env
    ).stdout


def test_every_target_keeps_its_warnings():
    for level in (None, "info", "debug"):
        directives = _filter(level).split(",")
        assert directives[0] == "warn", (level, directives)


def test_buzz_acp_level_is_raised_on_request_and_info_otherwise():
    assert _filter("debug") == "warn,buzz_acp=debug"
    assert _filter(None) == "warn,buzz_acp=info"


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


def test_claude_code_keeps_its_session_logs_for_more_than_a_year(tmp_path):
    # Without the setting it deletes them after 30 days: Dallas's oldest on 2026-12-24 was from 16 December.
    lines = LAUNCHER.read_text().splitlines()
    start = next(i for i, l in enumerate(lines) if l.strip() == 'mkdir -p "$HOME/.claude"')
    branch = next(l.strip() for l in reversed(lines[:start]) if l.strip().startswith(("if [[ \"$PROVIDER\"", "else", "elif")))
    assert branch == 'if [[ "$PROVIDER" == "anthropic" ]]; then'
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude/settings.json").write_text("left over")
    subprocess.run(["bash", "-euc", "\n".join(lines[start:start + 3])], check=True, env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)})
    assert json.loads((tmp_path / ".claude/settings.json").read_text()) == {"cleanupPeriodDays": 400}
    assert [p.name for p in (tmp_path / ".claude").iterdir()] == ["settings.json"]
