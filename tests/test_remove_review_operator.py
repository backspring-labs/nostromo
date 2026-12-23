"""The owner's one command for the live removal: it holds SquadOps's box around it, and gives the box back only when
that is safe. The removal itself is tested in test_campaign_auth_provisioning.py."""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "infrastructure/spark/bin/remove-review-operator.sh"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
STANDS_IN = {
    "ssh": '[ "$1 $2" = "-t jladd@spark" ] || exit 99\nexec bash -c "$3"',
    "sudo": 'exec "$@"',
    "git": 'case "$3" in fetch) echo "fetched $7 $8 to $2" >> "$DID" ;; checkout) mkdir -p "$2/infrastructure/spark/bin"; '
           'cp "$REMOVAL" "$2/infrastructure/spark/bin/prepare-campaign-auth.py" ;; esac',
    "docker": 'echo "$SQUADOPS"',
}
SQUADOPS = '''#!/bin/sh
echo "squadops $*" >> "$DID"
if [ "$1" = login ]; then echo "$SQUADOPS_PASSWORD" > "$XDG_CONFIG_HOME/signed-in"; exit 0; fi
[ -f "$XDG_CONFIG_HOME/signed-in" ] && [ -z "${SQUADOPS_PASSWORD:-}" ] || exit 4
cp "$XDG_CONFIG_HOME/signed-in" "$DID.password"
[ "$3" != acquire ] || [ -z "${BUSY:-}" ] || { echo "a Campaign is live" >&2; exit 1; }
[ "$3" != release ] || [ -z "${GONE:-}" ] || { echo "nobody holds the box" >&2; exit 13; }
'''
MAY_GO_BACK = "print(\"SquadOps's box needn't be held any longer.\")"
TAKES, GIVES_BACK = "squadops box lease acquire --for 1h --reason maintenance: no Campaign may begin", "squadops box lease release"


@pytest.fixture
def remove(tmp_path):
    bin, squadops, did, script = tmp_path / "bin", tmp_path / "squad ops", tmp_path / "did", tmp_path / SCRIPT.name
    script.write_text(SCRIPT.read_text())
    (squadops / ".venv/bin").mkdir(parents=True), bin.mkdir()
    for path, does in [*((bin / name, "#!/bin/sh\n" + does + "\n") for name, does in STANDS_IN.items()), (squadops / ".venv/bin/squadops", SQUADOPS)]:
        path.write_text(does)
        path.chmod(0o755)
    (squadops / ".env").write_text("SQUADOPS_ADMIN_PASSWORD=before\nOTHER=x\nSQUADOPS_ADMIN_PASSWORD=a=b$c\n")

    def run(removal, commit=COMMIT, **env):
        (tmp_path / "removal.py").write_text(f"import os, sys\nopen(os.environ['DID'], 'a').write('removal ' + sys.argv[1] + '\\n')\n{removal}\n")
        done = subprocess.run(["bash", str(script), *([commit] if commit else [])], capture_output=True, text=True, cwd=tmp_path, env={
            **os.environ, "PATH": f"{bin}:{os.environ['PATH']}", "DID": str(did), "SQUADOPS": str(squadops), "REMOVAL": str(tmp_path / "removal.py"),
            "SCRIPT": str(script), **env})
        done.did = did.read_text().splitlines() if did.exists() else []
        done.password = Path(f"{did}.password")
        done.saved = "".join(f.read_text() for f in tmp_path.glob("operator-removal-*.txt"))
        return done
    return run


def test_the_box_is_held_around_the_removal_and_then_given_back(remove):
    done = remove("print('Removed operator from its service account'); " + MAY_GO_BACK)
    assert done.returncode == 0, done.stderr
    fetched, *then = done.did
    what, clone = fetched.split(" to ")
    assert what == f"fetched https://github.com/backspring-labs/nostromo.git {COMMIT}"
    assert clone.startswith("/var/tmp/nostromo-root.") and not Path(clone).exists()
    assert then == ["squadops login -u squadops-admin --realm squadops-local", TAKES, "removal --remove-operator",
                    GIVES_BACK + " --reason maintenance finished", "squadops --format json box lease show"]
    assert "Removed operator from its service account" in done.saved and f"Nostromo at {COMMIT}" in done.saved


def test_the_password_is_the_last_one_in_the_file_and_is_never_an_argument_or_printed(remove):
    done = remove("print('Removed operator from its service account')")
    assert done.password.read_text() == "a=b$c\n"
    assert "a=b$c" not in "".join(done.did) + done.stdout + done.stderr + done.saved


def test_the_box_goes_back_when_the_owner_says_no_and_it_is_still_a_failure(remove):
    # As the removal prints it: there is no line break after its question.
    done = remove("print('Type remove: ', end=''); " + MAY_GO_BACK + "; sys.exit(1)")
    assert done.returncode == 1 and GIVES_BACK in "\n".join(done.did)


@pytest.mark.parametrize("ends", ["sys.exit(1)", "sys.exit(0)", "os.kill(os.getpid(), 9)"])
def test_the_box_is_kept_unless_the_removal_says_it_may_go_back(remove, ends):
    # Cut off in its wait, or run again just after that: an older token may still carry the role.
    done = remove("print('Removed operator from its service account', flush=True); " + ends)
    assert (done.returncode == 0) == (ends == "sys.exit(0)")
    assert GIVES_BACK not in "\n".join(done.did) and "box stays held until its hour is up" in done.saved


def test_a_box_that_was_given_back_before_is_a_failure_and_its_log_is_still_printed(remove):
    done = remove(MAY_GO_BACK, GONE="yes")
    assert done.returncode == 1 and done.did[-1] == "squadops --format json box lease show"


def test_an_update_of_this_checkout_during_the_wait_changes_nothing(remove):
    done = remove("open(os.environ['SCRIPT'], 'a').write('\\nexit 7\\n'); " + MAY_GO_BACK)
    assert done.returncode == 0 and done.stderr == ""


def test_nothing_is_removed_when_the_box_is_not_to_be_had(remove):
    done = remove("", BUSY="yes")
    assert done.returncode != 0 and done.did[-1] == TAKES


@pytest.mark.parametrize("commit", [None, "main", COMMIT[:12]])
def test_it_runs_only_a_whole_commit(remove, commit):
    done = remove("", commit=commit)
    assert done.returncode == 2 and done.did == []
