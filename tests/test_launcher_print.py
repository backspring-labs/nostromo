"""launch-role.sh, run whole with --print, for every role in the manifest.

The other tests of the launcher run single blocks cut out of it. So on 2026-12-27 a release went live whose launcher
stopped at its own summary: an apostrophe inside ${VAR:-text} in a here-document opens a quote for bash, `bash -n`
accepts it, and no role could have started. Only what surrounds the script is made up here: the account, its secrets,
the programs on its PATH and the engine's answer.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "infrastructure" / "spark" / "bin" / "launch-role.sh"
AGENTS = yaml.safe_load((ROOT / "crew" / "manifest.yaml").read_text())["agents"]


def _program(path, body):
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


def _print(role, tmp_path, started=None, **env):
    """With --print. With `started`, for real: then that is the body of the program in buzz-acp's place."""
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
    if started:
        _program(programs / "buzz-acp", started)
        subprocess.run(["git", "init", "-q", str(home / "src" / "squad-ops")], check=True)
        (tmp_path / "logs").mkdir()
        _program(programs / "python3", f'exec "{sys.executable}" "$@"')  # turn-limit needs PyYAML
    _program(programs / "id", f"echo {role}")
    # GNU's -c, which the Mac's stat doesn't have
    _program(programs / "stat", f"""case "$*" in *%U*) echo {role} ;; *%G*) echo nostromo ;; */logs) echo 2750 ;; *) echo 600 ;; esac""")
    models = json.dumps({"data": [{"id": agent.get("model")}]})
    # It reads its input, as curl does with --config -: the launcher's pipe would fail now and then otherwise.
    _program(programs / "curl", f"""case "$*" in */models*) cat >/dev/null; printf '%s\\n200' '{models}' ;; esac""")
    env_sh = tmp_path / "env.sh"
    env_sh.write_text(f'export PATH="{programs}:$PATH"\n')
    return subprocess.run(
        ["bash", str(LAUNCHER), role, *([] if started else ["--print"])], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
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


@pytest.mark.parametrize("role", ["ripley", "parker"])
def test_a_role_on_claude_starts_with_its_model_its_limits_and_the_older_protocol(role, tmp_path):
    done = _print(role, tmp_path, started='printf "arg %s\\n" "$@"; env')
    assert done.returncode == 0, done.stderr
    said = done.stdout.splitlines()
    command = said[said.index("arg --agent-command") + 1].removeprefix("arg ")
    assert command == str(ROOT / "infrastructure/spark/acp-v1/claude-agent-acp") and os.access(command, os.X_OK)
    for setting in (f"ANTHROPIC_MODEL={AGENTS[role]['model']}", "ANTHROPIC_API_KEY=made-up", "CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK=1",
                    "CLAUDE_CODE_DISABLE_CLAUDE_MDS=1",
                    "BASH_MAX_OUTPUT_LENGTH=16000", "MAX_MCP_OUTPUT_TOKENS=4000", "CLAUDE_CODE_FILE_READ_MAX_OUTPUT_TOKENS=10000",
                    "CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000", "CLAUDE_CODE_PROMPT_CACHE_TTL=1h"):
        assert setting in said
    assert not any(line.startswith("OPENAI_API_KEY=") for line in said)


def test_dallas_on_codex_is_started_without_it(tmp_path):
    done = _print("dallas", tmp_path, started='printf "arg %s\\n" "$@"; env')
    assert done.returncode == 0, done.stderr
    said = done.stdout.splitlines()
    assert said[said.index("arg --agent-command") + 1] == "arg codex-acp"
    assert "OPENAI_API_KEY=made-up" in said and not any(line.startswith("ANTHROPIC_") for line in said)
    config = (tmp_path / "home/.codex/config.toml").read_text()
    assert f'model = "{AGENTS["dallas"]["model"]}"' in config and "tool_output_token_limit = 4000" in config
    assert 'model_reasoning_effort = "medium"' in config


def test_the_launcher_still_refuses_with_its_reason(tmp_path):
    done = _print("mother", tmp_path, NOSTROMO_CONTEXT_MESSAGES="many")
    assert done.returncode == 1
    assert "context_message_limit must be 0 to 100" in done.stderr
