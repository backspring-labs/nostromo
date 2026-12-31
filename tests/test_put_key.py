"""put-key.sh: a role's new key is kept only after the provider has answered for it, and is never shown.

ssh, the clipboard and the provider are made up; what runs "on the Spark" runs here, in a home of its own.
"""
import os
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "infrastructure/providers/put-key.sh"
KEY = "sk-made-up-0123456789"


@pytest.fixture
def put(tmp_path):
    secrets, programs = tmp_path / "home/.config/nostromo/secrets", tmp_path / "bin"
    secrets.mkdir(parents=True)
    programs.mkdir()

    def run(role, clipboard=KEY + "\n", answer=200):
        for name, body in {"pbpaste": f"cat '{tmp_path}/clipboard'", "ssh": f'echo "$1" > {tmp_path}/account; shift; HOME={tmp_path}/home exec bash -c "$1"',
                           "curl": f'echo "$@" > {tmp_path}/asked; cat > {tmp_path}/headers; printf {answer}'}.items():
            (programs / name).write_text(f"#!/bin/bash\n{body}\n")
            (programs / name).chmod(0o755)
        (tmp_path / "clipboard").write_text(clipboard)
        done = subprocess.run(["bash", str(SCRIPT), role], capture_output=True, text=True, timeout=30, env={"PATH": f"{programs}:{os.environ['PATH']}"})
        assert KEY not in done.stdout + done.stderr
        return done
    run.secrets, run.there = secrets, tmp_path
    return run


@pytest.mark.parametrize("role, provider, model, header", [
    ("ripley", "anthropic", "claude-opus-5-6", f"x-api-key: {KEY}"), ("parker", "anthropic", "claude-sonnet-5-6", f"x-api-key: {KEY}"),
    ("dallas", "openai", "gpt-6.2-sol", f"Authorization: Bearer {KEY}")])
def test_a_key_that_works_is_put_where_the_role_reads_it(put, role, provider, model, header):
    done = put(role)
    assert done.returncode == 0 and done.stdout.startswith("OK: "), done.stderr
    kept = put.secrets / f"{provider}.key"
    assert kept.read_text() == KEY + "\n" and stat.S_IMODE(kept.stat().st_mode) == 0o600
    assert [p.name for p in put.secrets.iterdir()] == [f"{provider}.key"]
    assert (put.there / "account").read_text() == f"{role}@spark\n"
    asked = (put.there / "asked").read_text()
    assert asked.rstrip().endswith(f"/v1/models/{model}") and KEY not in asked  # arguments are in the process list
    assert f'header = "{header}"' in (put.there / "headers").read_text()


@pytest.mark.parametrize("clipboard, answer, why", [(KEY, 401, "answered 401"), (KEY, "000", "answered 000"), ("an address\n", 200, "not a key"), ("", 200, "not a key")])
def test_one_that_does_not_leaves_everything_as_it_was(put, clipboard, answer, why):
    before = put.secrets / "anthropic.key"
    before.write_text("the one before\n")
    done = put("ripley", clipboard, answer)
    assert done.returncode == 1 and why in done.stderr and "nothing was changed" in done.stderr
    assert before.read_text() == "the one before\n" and [p.name for p in put.secrets.iterdir()] == ["anthropic.key"]


@pytest.mark.parametrize("role", ["mother", "ash", "nobody"])
def test_a_role_without_a_paid_key_gets_none(put, role):
    assert put(role).returncode == 1 and not list(put.secrets.iterdir())
