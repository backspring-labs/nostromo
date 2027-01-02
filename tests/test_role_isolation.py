"""verify-role-isolation.sh tries every role against every other (the outside review of 2027-01-01: it tried 7 of 42 pairs).

`ssh` is replaced by one that runs the script's own commands here, on homes of which only the caller's can be opened. They all
belong to whoever runs the tests, so a mode says with its first digit what another account would get.
"""
import itertools
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "infrastructure/spark/bin/verify-role-isolation.sh"
ROLES = ["mother", "ash", "ripley", "dallas", "parker", "brett", "lambert"]
PAIRS = list(itertools.permutations(ROLES, 2))
SECRETS = ".config/nostromo/secrets"
pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="root opens every file, whatever its mode")

SSH = """#!/usr/bin/env python3
import os, subprocess, sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
args = [a for a in sys.argv[1:] if a not in ("-n", "-o", "BatchMode=yes")]
role, command = args[0].split("@")[0], args[1]
if (root / "away").exists() and (root / "away").read_text() == role:
    sys.exit(255)
def every(at):  # itself and all below, each opened on the way down
    at.chmod(0o700 if at.is_dir() else 0o600)
    return [at] + [found for below in (at.iterdir() if at.is_dir() else ()) for found in every(below)]
for home in (root / "home").iterdir():
    for at in reversed(every(home)):
        if home.name != role:
            at.chmod(0)
for line in (root / "leaks").read_text().splitlines():
    reader, other, path, mode = line.split()
    if reader == role:
        home = root / "home" / other
        way = [home, *reversed([home / part for part in Path(path).parents]), home / path] if path != "." else [home]
        for at in way:
            at.chmod(0o700)
        for at in reversed(way):  # a folder that can be passed through isn't one that can be listed
            at.chmod(int(mode, 8) if at == way[-1] else 0o100)
def here(text):
    return text.replace("/home/", f"{root}/home/").replace("/opt/nostromo", f"{root}/opt/nostromo").replace("/tmp/squadops-sandbox", f"{root}/none")
env = {"HOME": str(root / "home" / role), "PATH": f"{root}/bin:/usr/bin:/bin"}
sys.exit(subprocess.run(["bash", "-c", here(command)], input=None if "-n" in sys.argv else here(sys.stdin.read()), text=True, env=env,
                        stdin=subprocess.DEVNULL if "-n" in sys.argv else None).returncode)
"""


@pytest.fixture
def spark(tmp_path):
    for role in [*ROLES, "nostromo", "jladd"]:
        folder = tmp_path / "home" / role / SECRETS / ("mother" if role == "nostromo" else "")
        folder.mkdir(parents=True)
        (folder / "buzz.key").write_text(f"the secret of {role}")
    (tmp_path / "home/ash/.codex").mkdir()
    (tmp_path / "home/ash/.codex/auth.json").write_text("the secret of ash")
    node = tmp_path / "opt/nostromo/runtime/bin/node"
    node.parent.mkdir(parents=True)
    (tmp_path / "bin").mkdir()
    for name, text in {"bin/ssh": SSH, "bin/docker": "#!/bin/sh\nexit 1\n", "bin/sudo": "#!/bin/sh\nexit 1\n",
                       "bin/curl": "#!/bin/sh\nprintf 401\n", "opt/nostromo/runtime/bin/node": "#!/bin/sh\n"}.items():
        (tmp_path / name).write_text(text)
        (tmp_path / name).chmod(0o755)
    (tmp_path / "opt/nostromo").chmod(0o555)
    yield tmp_path

    def unlock(at):  # from the top down, or pytest can't remove it
        at.chmod(0o700)
        for below in at.iterdir() if at.is_dir() else ():
            unlock(below)
    unlock(tmp_path / "home")
    unlock(tmp_path / "opt")


def run(spark, *leaks):
    """What it says of each pair, its exit, and all it printed."""
    (spark / "leaks").write_text("\n".join(" ".join(leak) for leak in leaks))
    done = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env={"PATH": f"{spark}/bin:/usr/bin:/bin", "HOME": str(spark)})
    said, role = {}, None
    for line in done.stdout.splitlines():
        if heading := re.match(r"  (\w+) \(uid", line):
            role = heading[1]
        elif pair := re.match(r"    (PASS  cannot read (\w+): its home|FAIL  can read of (\w+):(.*)|FAIL  (\w+): no credential file)", line):
            other = pair[2] or pair[3] or pair[5]
            assert (role, other) not in said
            said[role, other] = pair[4].strip() if pair[3] else None if pair[2] else "nothing tried"
    assert "the secret of" not in done.stdout + done.stderr
    return said, done.returncode, done.stdout + done.stderr


def test_every_role_is_tried_against_every_other(spark):
    said, code, text = run(spark)
    assert code == 0 and text.strip().endswith("every role is isolated from every other, and from the owner"), text
    assert {pair for pair in said if pair[1] != "nostromo"} == set(PAIRS) and len(PAIRS) == 42
    assert {role for role, other in said if other == "nostromo"} == set(ROLES) and set(said.values()) == {None}
    assert "cannot read ash: its home, its secrets folder, 2 credential files" in text  # with Codex's own sign-in


@pytest.mark.parametrize("step", range(1, 7))
def test_one_readable_file_in_any_pair_fails_the_run(spark, step):
    """Each role can read one file of one other, by its name only. The six runs go through all 42 pairs."""
    leaks = [(role, ROLES[(i + step) % 7], f"{SECRETS}/buzz.key", "400") for i, role in enumerate(ROLES)]
    said, code, text = run(spark, *leaks)
    assert code == 1 and "AT LEAST ONE ROLE IS NOT ISOLATED" in text
    assert {pair: what for pair, what in said.items() if what} == {leak[:2]: f"{SECRETS}/buzz.key" for leak in leaks}


@pytest.mark.parametrize("other, path, mode, told", [
    ("ash", ".codex/auth.json", "400", ".codex/auth.json"), ("parker", ".", "500", "its home"),
    ("parker", SECRETS, "500", "its secrets folder"), ("nostromo", f"{SECRETS}/mother/buzz.key", "400", f"{SECRETS}/mother/buzz.key")])
def test_a_single_opening_is_named(spark, other, path, mode, told):
    said, code, _ = run(spark, ("lambert", other, path, mode))
    assert code == 1 and {pair: what for pair, what in said.items() if what} == {("lambert", other): told}


@pytest.mark.parametrize("account", ["lambert", "nostromo"])
def test_an_account_that_cant_be_reached_is_no_pass(spark, account):
    (spark / "away").write_text(account)
    _, code, text = run(spark)
    assert code == 1 and f"FAIL  {account} can't be reached" in text and "every role is isolated" not in text


def test_an_account_without_a_credential_file_is_no_pass(spark):
    (spark / "home/brett" / SECRETS / "buzz.key").unlink()
    said, code, text = run(spark)
    assert code == 1 and "FAIL  brett has no credential file" in text
    assert all(said[role, "brett"] == "nothing tried" for role in ROLES if role != "brett")


@pytest.mark.parametrize("login", [True, False])
def test_a_supervisor_without_a_secret_is_tried_all_the_same(spark, login):
    """As on the Spark on 2027-01-02: its secrets folder is empty, and the check called that a failure."""
    home = spark / "home/nostromo"
    (home / SECRETS / "mother/buzz.key").unlink()
    (home / SECRETS / "mother").rmdir()
    if login:
        (home / ".ssh").mkdir()
        (home / ".ssh/authorized_keys").write_text("the secret of nostromo")
    said, code, text = run(spark)
    assert code == 0 and "FAIL" not in text and set(said.values()) == {None}, text
    assert text.count(f"cannot read nostromo: its home, its secrets folder, {int(login)} credential files") == len(ROLES)
    said, code, _ = run(spark, ("brett", "nostromo", SECRETS, "500"))
    assert code == 1 and said["brett", "nostromo"] == "its secrets folder"


@pytest.mark.parametrize("name", ["a'; touch ran; '", "$(touch ran)", "two words"])
def test_a_files_name_runs_nothing_in_another_account(spark, name):
    (spark / "home/brett" / SECRETS / name).write_text("the secret of brett")
    _, code, text = run(spark)
    assert code == 1 and "brett has a credential file with an odd name" in text and not list(spark.rglob("ran"))
