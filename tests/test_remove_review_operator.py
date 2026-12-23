"""The owner's one command for the live removal: it takes SquadOps's box and never gives it back, and it keeps what is
published apart from the rest. The removal itself is tested in test_campaign_auth_provisioning.py."""
import contextlib
import fcntl
import os
import pty
import shutil
import signal
import subprocess
import termios
import time
from pathlib import Path

import pytest
from test_campaign_auth_provisioning import provisioning

SCRIPT = Path(__file__).resolve().parents[1] / "infrastructure/spark/bin/remove-review-operator.sh"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
STANDS_IN = {
    "ssh": '[ "$1 $2" = "-t jladd@spark" ] || exit 99\nexec bash -c "$3"',
    "sudo": '[ "$1" != rm ] || [ -z "${SUDO_ENDED:-}" ] || exit 1\nexec "$@"',
    "hostname": "echo jos-private-spark",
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
echo "holds: the operator holds the box: alice@private.example"
'''
TAKES = "squadops box lease acquire --for 1h --reason maintenance: no Campaign may begin. Let this run out by itself"
REMOVED = f"print({provisioning.MARK + 'Removed operator from its service account'!r}, flush=True)"


@pytest.fixture(scope="module")
def stands_in(tmp_path_factory):
    """The programs the script calls, and SquadOps's folder. Made once, because macOS looks each new program over at its first run."""
    bin = tmp_path_factory.mktemp("bin")
    squadops = tmp_path_factory.mktemp("spark") / "jos private squad ops"
    (squadops / ".venv/bin").mkdir(parents=True)
    for path, does in [*((bin / name, "#!/bin/sh\n" + does + "\n") for name, does in STANDS_IN.items()), (squadops / ".venv/bin/squadops", SQUADOPS)]:
        path.write_text(does)
        path.chmod(0o755)
    (squadops / ".env").write_text("SQUADOPS_ADMIN_PASSWORD=before\nOTHER=x\nSQUADOPS_ADMIN_PASSWORD=a=b$c\n")
    return bin, squadops


def cut_off(command, folder, saved, close, tell):
    """Run it at a terminal of its own, and end it once `saved` is in the log, as in the middle of the wait. When a window is
    closed, the system tells its first program, and the others once that has ended. A shell in the window tells them all."""
    window, inside = pty.openpty()
    os.set_blocking(window, False)
    done = subprocess.Popen(**command, stdin=inside, stdout=inside, stderr=inside, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
    os.close(inside)
    until = time.time() + 20
    while not any(saved in log.read_text() for log in folder.glob("home/.config/nostromo/*")) and time.time() < until:
        time.sleep(0.01)
    if close:
        os.close(window)
    until = time.time() + 10
    while not any(kept.read_text().endswith("\n") for kept in folder.glob("operator-removal-*")) and time.time() < until:
        with contextlib.suppress(OSError):
            os.killpg(done.pid, tell or 0)
        with contextlib.suppress(OSError):  # an open window shows all there is, and macOS keeps a program from ending until then
            close or os.read(window, 65536)
        time.sleep(0.001)
    with contextlib.suppress(OSError):  # whatever is left of it, so that no test leaves anything running
        os.killpg(done.pid, signal.SIGKILL)
    if not close:
        os.close(window)
    done.wait(20)
    return done


@pytest.fixture
def remove(tmp_path, stands_in):
    (bin, squadops), did, script, home = stands_in, tmp_path / "did", tmp_path / SCRIPT.name, tmp_path / "home"
    script.write_text(SCRIPT.read_text())

    def run(removal, commit=COMMIT, ends=None, **env):
        (tmp_path / "removal.py").write_text(f"import os, sys\nopen(os.environ['DID'], 'a').write('removal ' + sys.argv[1] + '\\n')\n{removal}\n")
        command = {"args": ["bash", str(script), *([commit] if commit else [])], "cwd": tmp_path, "start_new_session": True, "env": {
            **os.environ, "HOME": str(home), "PATH": f"{bin}:{os.environ['PATH']}", "DID": str(did), "SQUADOPS": str(squadops), "REMOVAL": str(tmp_path / "removal.py"),
            "SCRIPT": str(script), **env}}
        done = cut_off(command, tmp_path, **ends) if ends else subprocess.run(**command, capture_output=True, text=True)
        done.did = did.read_text().splitlines() if did.exists() else []
        done.password = Path(f"{did}.password")
        done.evidence = [f.read_bytes().decode() for f in tmp_path.glob("operator-removal-*")]  # with any return left in it
        done.log = [f.read_text() for f in home.glob(".config/nostromo/*")]
        return done
    yield run
    for line in did.read_text().splitlines() if did.exists() else []:
        if line.startswith("fetched "):  # its copy of the commit: a run that is cut off here can't always delete it
            shutil.rmtree(line.split(" to ")[1], ignore_errors=True)


def test_it_takes_the_box_then_removes_and_leaves_the_box_held(remove):
    done = remove(REMOVED)
    assert done.returncode == 0, done.stderr
    fetched, *then = done.did
    what, clone = fetched.split(" to ")
    assert what == f"fetched https://github.com/backspring-labs/nostromo.git {COMMIT}"
    assert clone.startswith("/var/tmp/nostromo-root.") and not Path(clone).exists()
    assert then == ["squadops login -u squadops-admin --realm squadops-local", TAKES, "removal --remove-operator"]


@pytest.mark.parametrize("ends, code", [("", 0), ("sys.exit(1)", 1), ("os.kill(os.getpid(), 9)", 137)])
def test_it_never_gives_the_box_back_and_says_so(remove, ends, code):
    # A token from before a change may still be taken by then, whatever this run did: the one before may have been cut off.
    done = remove(f"{REMOVED}; {ends}")
    assert done.returncode == code
    assert done.did[-1] == "removal --remove-operator" and "SquadOps's box isn't given back." in done.stdout


def test_the_password_is_the_last_one_in_the_file_and_is_never_an_argument_or_printed(remove):
    done = remove(REMOVED)
    assert done.password.read_text() == "a=b$c\n"
    assert "a=b$c" not in "".join([*done.did, done.stdout, done.stderr, *done.evidence, *done.log])


@pytest.mark.parametrize("then, ends", [
    ("", None), ("sys.exit(1)", None), ("os.kill(os.getpid(), 9)", None),
    *(("import time; time.sleep(30)", {"saved": "  nothing", "close": close, "tell": tell})
      for close, tell in [(True, None), (True, signal.SIGHUP), (False, signal.SIGINT), (False, signal.SIGTERM)])],
    ids=["done", "stopped", "killed", "window closed", "window with a shell closed", "interrupted", "terminated"])
def test_only_the_marked_lines_are_evidence_and_all_the_rest_stays_in_a_private_log(remove, then, ends):
    # A terminal ends each line with a return as well. "x" is a key pressed meanwhile, which stands before the next line.
    lines = ["  Jo Private", "\r" + provisioning.MARK + "Before:", "Stopped: alice@private.example", "  " + provisioning.MARK + "Jo Private",
             "x" + provisioning.MARK + "Jo Private", "\r" + provisioning.MARK, "x\r" + provisioning.MARK + "  nothing"]
    done = remove(f"sys.stdout.write({chr(13) + chr(10)!r}.join({lines + ['']!r})); sys.stdout.flush()\n{then}", ends=ends)
    assert done.evidence == [f"Nostromo at {COMMIT}\nBefore:\n\n  nothing\n"]
    log, = done.log
    for private in ("jos-private-spark", "jos private squad ops", "alice@private.example", "Jo Private"):
        assert private in log


def test_the_private_log_is_the_owners_alone_and_outside_the_current_folder(remove, tmp_path):
    done = remove(REMOVED)
    log, = (tmp_path / "home/.config/nostromo").iterdir()
    assert log.stat().st_mode & 0o777 == 0o600 and log.parent.stat().st_mode & 0o777 == 0o700
    assert f"Private, never to be published: {log}\n" in done.stdout
    evidence, = tmp_path.glob("operator-removal-*")
    assert f"The evidence, to publish: {evidence}\n" in done.stdout


def test_without_a_line_for_it_there_is_no_evidence(remove):
    done = remove("sys.exit('no staged signing key: /home/jos-private/review.pem')")
    assert done.returncode == 1 and done.evidence == [] and "to publish" not in done.stdout


def test_a_log_that_was_not_saved_whole_makes_it_a_failure(remove, tmp_path, monkeypatch):
    # As on a full disk. Once a window is closed, tee can't show the rest either, and what it saved still counts.
    tee = tmp_path / "bin/tee"
    tee.parent.mkdir()
    tee.write_text(f'#!/bin/sh\n"{shutil.which("tee")}" "$@"\nexit 1\n')
    tee.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tee.parent}:{os.environ['PATH']}")
    done = remove(REMOVED)
    assert done.returncode == 1 and done.evidence == [f"Nostromo at {COMMIT}\nRemoved operator from its service account\n"]


def test_a_copy_it_may_no_longer_delete_does_not_make_it_a_failure(remove):
    # sudo asks again after a quarter of an hour, and nobody may be there to answer.
    done = remove(REMOVED, SUDO_ENDED="yes")
    clone = done.did[0].split(" to ")[1]
    shutil.rmtree(clone)
    assert done.returncode == 0 and "Still on the Spark, and safe to delete: " + clone in done.stdout


def test_an_update_of_this_checkout_during_the_wait_changes_nothing(remove):
    done = remove("open(os.environ['SCRIPT'], 'a').write('\\nexit 7\\n')")
    assert done.returncode == 0 and done.stderr == ""


def test_nothing_is_removed_when_the_box_is_not_to_be_had(remove):
    done = remove("", BUSY="yes")
    assert done.returncode != 0 and done.did[-1] == TAKES


@pytest.mark.parametrize("commit", [None, "main", COMMIT[:12]])
def test_it_runs_only_a_whole_commit(remove, commit):
    done = remove("", commit=commit)
    assert done.returncode == 2 and done.did == []
