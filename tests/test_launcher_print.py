"""launch-role.sh, run whole with --print, for every role in the manifest.

The other tests of the launcher run single blocks cut out of it. So on 2026-12-27 a release went live whose launcher
stopped at its own summary: an apostrophe inside ${VAR:-text} in a here-document opens a quote for bash, `bash -n`
accepts it, and no role could have started. Only what surrounds the script is made up here: the account, its secrets,
the programs on its PATH and the engine's answer.
"""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "infrastructure" / "spark" / "bin" / "launch-role.sh"
AGENTS = yaml.safe_load((ROOT / "crew" / "manifest.yaml").read_text())["agents"]


def _program(path, body):
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


def _print(role, tmp_path, **env):
    agent = AGENTS[role]
    home, programs = tmp_path / "home", tmp_path / "bin"
    secrets = home / ".config" / "nostromo" / "secrets"
    for folder in (secrets, home / ".codex", home / ".gemini", programs):
        folder.mkdir(parents=True)
    (secrets / "buzz.pubkey").write_text(agent["buzz_pubkey"] + "\n")
    for file in (secrets / "buzz.key", secrets / f"{agent['provider']}.key",
                 home / ".codex" / "auth.json", home / ".gemini" / "oauth_creds.json"):
        file.write_text("made-up\n")
        file.chmod(0o600)
    for name in {"buzz-acp", "buzz-dev-mcp", "buzz", agent["harness"]}:
        _program(programs / name, "exit 0")
    _program(programs / "id", f"echo {role}")
    _program(programs / "stat", "echo 600")  # GNU's -c, which the Mac's stat doesn't have
    models = json.dumps({"data": [{"id": agent.get("model")}]})
    # It reads its input, as curl does with --config -: the launcher's pipe would fail now and then otherwise.
    _program(programs / "curl", f"""case "$*" in */models*) cat >/dev/null; printf '%s\\n200' '{models}' ;; esac""")
    env_sh = tmp_path / "env.sh"
    env_sh.write_text(f'export PATH="{programs}:$PATH"\n')
    return subprocess.run(
        ["bash", str(LAUNCHER), role, "--print"], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
        env={"PATH": f"{programs}:{os.environ['PATH']}", "HOME": str(home), "NOSTROMO_REPO": str(ROOT),
             "NOSTROMO_ENV": str(env_sh), "NOSTROMO_LOGDIR": str(tmp_path / "logs"), **env})


@pytest.mark.parametrize("role", sorted(AGENTS))
def test_the_launcher_gets_through_its_summary_for_every_role(role, tmp_path):
    done = _print(role, tmp_path)
    assert done.returncode == 0, done.stderr
    assert "bad substitution" not in done.stderr
    assert f"launch-{role}: resolved configuration" in done.stdout
    assert done.stdout.rstrip().splitlines()[-1].startswith("  runtime ")  # the summary's last line
    limit = AGENTS[role].get("context_message_limit")
    assert f"  thread context  {limit if limit is not None else '12 (the harness default)'} earlier messages" in done.stdout


def test_the_launcher_still_refuses_with_its_reason(tmp_path):
    done = _print("mother", tmp_path, NOSTROMO_CONTEXT_MESSAGES="many")
    assert done.returncode == 1
    assert "context_message_limit must be 0 to 100" in done.stderr
