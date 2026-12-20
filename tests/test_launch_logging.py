"""The crew's harness log filter (infrastructure/spark/bin/launch-role.sh).

buzz-acp logs warnings under custom targets (pool::prompt, pool::session, pool::metrics, …) that a
filter naming only `buzz_acp` drops. One of those was the only line that said what the per-turn 403
was: the relay refusing the NIP-AM turn metric. The filter must keep every target's warnings, and
still raise buzz_acp's own level when the manifest asks.
"""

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
