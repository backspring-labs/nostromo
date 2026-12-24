"""The owner's one command for the live removal: it takes SquadOps's box and never gives it back, and it keeps what is
published apart from the rest. The removal itself is tested in test_campaign_auth_provisioning.py."""
import contextlib
import fcntl
import hashlib
import os
import pty
import re
import shutil
import signal
import subprocess
import sys
import termios
import time
from pathlib import Path

import pytest
from test_campaign_auth_provisioning import provisioning

SCRIPT = Path(__file__).resolve().parents[1] / "infrastructure/spark/bin/remove-review-operator.sh"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
STANDS_IN = {
    "caffeinate": '[ "$1" = -i ] || exit 98\nshift\nexport AWAKE=yes\nexec "$@"',
    "ssh": '[ "$1 $2, awake: ${AWAKE:-}" = "-t jladd@spark, awake: yes" ] || exit 99\nexec bash -c "$3"',
    "sudo": '[ "$1" != rm ] || [ -z "${SUDO_ENDED:-}" ] || exit 1\nexec "$@"',
    "hostname": "echo jos-private-spark",
    # A run that is killed outright leaves its own folder, so that goes where the test's files are.
    "mktemp": '[ "$*" != -d ] || exec /usr/bin/mktemp -d "$OWN/own.XXXXXX"\nexec /usr/bin/mktemp "$@"',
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
echo "key in SquadOps's program: ${EVIDENCE_KEY:-none}"
[ -z "${SAYS:-}" ] || printf '%s\n' "$SAYS"
'''
TAKES = "squadops box lease acquire --for 1h --reason maintenance: no Campaign may begin. Let this run out by itself"
LOST = "os.kill(os.getppid(), 9); os.kill(os.getpid(), 9)"
# It stands in for the removal, but what it prints as evidence comes from the real program.
REMOVAL = f"""import contextlib, importlib.util, io, os, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("real", {provisioning.__file__!r})
real = importlib.util.module_from_spec(spec)
spec.loader.exec_module(real)
evidence, MARK = real.evidence, real.MARK
def shown(text):  # one line of evidence, as a terminal shows it: a return ends it as well
    with contextlib.redirect_stdout(io.StringIO()) as out:
        evidence(text)
    return out.getvalue().replace(chr(10), chr(13) + chr(10))
def write(*parts):
    sys.stdout.write("".join(parts))
    sys.stdout.flush()
open(os.environ["DID"], "a").write("removal " + sys.argv[1] + chr(10))
"""
REMOVED = "evidence('Removed operator from its service account')"
ONLY_THAT = f"Nostromo at {COMMIT}\nRemoved operator from its service account\n"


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


def cut_off(command, folder, saved, close):
    """Run it at a terminal that shows nothing more, as when its owner pauses it. Once `saved` ends the evidence, in the
    middle of the wait, close that window, or kill all of it outright. `left` is whether a closed window leaves any running."""
    window, inside = pty.openpty()
    os.set_blocking(inside, False)
    with contextlib.suppress(BlockingIOError):
        while True:
            os.write(inside, b"x" * 100)
    os.set_blocking(inside, True)
    done = subprocess.Popen(**command, stdin=inside, stdout=inside, stderr=inside, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
    os.close(inside)
    kept, until = "", time.time() + 20
    while not kept.endswith(saved) and time.time() < until:
        time.sleep(0.01)
        with contextlib.suppress(FileNotFoundError):  # it tries that file first, and deletes it again
            kept = "".join(f.read_text() for f in folder.glob("operator-removal-*.txt"))
    if not close:
        os.killpg(done.pid, signal.SIGKILL)
    os.close(window)
    done.left, until = True, time.time() + 10
    while done.left and time.time() < until:
        done.poll()
        try:
            os.killpg(done.pid, 0)
            time.sleep(0.01)
        except OSError:
            done.left = False
    with contextlib.suppress(OSError):  # so that no test leaves anything running
        os.killpg(done.pid, signal.SIGKILL)
    done.wait(20)
    return done


@pytest.fixture
def remove(tmp_path, stands_in):
    (bin, squadops), did, script, home = stands_in, tmp_path / "did", tmp_path / SCRIPT.name, tmp_path / "home"
    script.write_text(SCRIPT.read_text())

    def run(removal, commit=COMMIT, ends=None, **env):
        (tmp_path / "removal.py").write_text(f"{REMOVAL}{removal}\n")
        command = {"args": ["bash", str(script), *([commit] if commit else [])], "cwd": tmp_path, "start_new_session": True, "env": {
            **os.environ, "HOME": str(home), "PATH": f"{tmp_path / 'instead'}:{bin}:{os.environ['PATH']}", "DID": str(did), "SQUADOPS": str(squadops), "REMOVAL": str(tmp_path / "removal.py"),
            "SCRIPT": str(script), "OWN": str(tmp_path), **env}}
        done = cut_off(command, tmp_path, **ends) if ends else subprocess.run(**command, capture_output=True, text=True)
        done.did = did.read_text().splitlines() if did.exists() else []
        done.password = Path(f"{did}.password")
        done.evidence = [f.read_bytes().decode() for f in tmp_path.glob("operator-removal-*.txt") if f.is_file()]  # with any return left in it
        done.log = [f.read_text() for f in home.glob(".config/nostromo/*.log")]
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
    ("", None), ("sys.exit(1)", None), ("os.kill(os.getpid(), 9)", None), (LOST, None),
    *(("import time; time.sleep(30)", {"saved": "  nothing\n", "close": close}) for close in (True, False))],
    ids=["done", "stopped", "killed", "its connection lost", "its window closed", "all of it killed outright"])
def test_only_the_marked_lines_are_evidence_and_all_the_rest_stays_in_a_private_log(remove, then, ends):
    # "x" is a key pressed meanwhile, which stands before the next line. Cut off, it ends in the middle of a line.
    done = remove(f"""write("  Jo Private\\r\\n", shown("Before:"), "Stopped: alice@private.example\\r\\n", "  " + MARK + "Jo Private\\r\\n",
      "x" + MARK + "Jo Private\\r\\n", shown(""), "x" + shown("  nothing"), shown("Removed")[:-9] if {bool(ends or then == LOST)} else "")
{then}""", ends=ends)
    if ends:
        assert not done.left
    else:
        assert "may not be whole" not in done.stdout
    assert done.evidence == [f"Nostromo at {COMMIT}\nBefore:\n\n  nothing\n"]
    log, = done.log
    for private in ("jos-private-spark", "jos private squad ops", "alice@private.example", "Jo Private"):
        assert private in log


FORGED = "1  alice@private.example"


@pytest.mark.parametrize("says", [
    "EVIDENCE  alice@private.example",  # the outside review's case
    "EVIDENCE  ", "EVIDENCE    ", "EVIDENCE  " + FORGED, f"EVIDENCE  {'0' * 16}  {FORGED}", f"EVIDENCE  0  {FORGED}", f"EVIDENCE    {FORGED}",
    f"EVIDENCE  {hashlib.sha256(FORGED.encode()).hexdigest()[:16]}  {FORGED}",
    f"EVIDENCE  {hashlib.sha256(('  ' + FORGED).encode()).hexdigest()[:16]}  {FORGED}",  # signed with no key
    "EVIDENCE  alice@private.example\r\nEVIDENCE  Jo Private",
    "EVIDENCE  x  last[$(touch \"$DID.ran\")]  alice@private.example",  # bash would run that, if it took it for the number
])
def test_nothing_that_another_program_prints_is_evidence_however_it_is_marked(remove, tmp_path, says):
    done = remove(REMOVED, SAYS=says)
    assert done.evidence == [ONLY_THAT] and says.split("\r")[0] in done.log[0]
    assert done.returncode == 1 and "The evidence may not be whole" in done.stdout
    assert not (tmp_path / "did.ran").exists()


@pytest.mark.parametrize("second, saved", [
    ('shown("Two")[:-2] + "k\\r\\n"', "One\nThree\n"),  # a key pressed at that instant, which Linux does put there
    ('shown("Two").replace("Two", "Tkwo")', "One\nThree\n"),
    ('shown("Two").replace("2  Two", "9  Two")', "One\nThree\n"),
    ('shown("Two")[:-2] + "Stopped: alice@private.example\\r\\n"', "One\nThree\n"),
    ('shown("Two") and ""', "One\nThree\n"),  # lost on the way
    ('one + shown("Two")', "One\nTwo\nThree\n"),  # the first line again
])
def test_a_damaged_missing_or_repeated_line_is_never_saved_and_costs_no_other(remove, second, saved):
    done = remove(f'one = shown("One"); write(one, {second}, shown("Three"))')
    assert done.evidence == [f"Nostromo at {COMMIT}\n{saved}"]
    assert done.returncode == 1 and "The evidence may not be whole" in done.stdout


def test_the_key_is_new_each_time_and_only_the_removal_has_it(remove):
    keys = set()
    for _ in range(2):
        done = remove(f"""{REMOVED}
import subprocess
print("key in a program it starts:", subprocess.run(["sh", "-c", "echo ${{EVIDENCE_KEY:-none}}"], capture_output=True, text=True).stdout)
open(os.environ["DID"], "a").write("key " + real.KEY + chr(10))""")
        key = done.did[-1].removeprefix("key ")
        assert re.fullmatch("[0-9a-f]{64}", key) and key not in "".join([done.stdout, done.stderr, *done.evidence, *done.log])
        assert "key in SquadOps's program: none\n" in done.stdout and "key in a program it starts: none\n" in done.stdout
        keys.add(key)
    assert len(keys) == 2


@pytest.mark.parametrize("program", ["openssl", "shasum"])
def test_without_a_key_or_the_means_to_check_it_nothing_is_published(remove, instead, program):
    instead(program, "exit 1")
    done = remove(REMOVED, SAYS="EVIDENCE    " + FORGED)
    assert done.returncode == 1 and done.evidence == []
    assert (done.did == []) == (program == "openssl")  # no key: nothing is begun


def test_the_private_log_is_the_owners_alone_and_outside_the_current_folder(remove, tmp_path):
    done = remove(REMOVED)
    log, = (tmp_path / "home/.config/nostromo").iterdir()
    assert log.stat().st_mode & 0o777 == 0o600 and log.parent.stat().st_mode & 0o777 == 0o700
    assert f"Private, never to be published: {log}\n" in done.stdout
    evidence, = tmp_path.glob("operator-removal-*.txt")
    assert f"The evidence, to publish: {evidence}\n" in done.stdout


def test_without_a_line_for_it_there_is_no_evidence(remove):
    done = remove("sys.exit('no staged signing key: /home/jos-private/review.pem')")
    assert done.returncode == 1 and done.evidence == [] and "to publish" not in done.stdout


@pytest.fixture
def instead(tmp_path):
    """Puts a program where the script finds it before any other of that name."""
    def put(name, does):
        path = tmp_path / "instead" / name
        path.parent.mkdir()
        path.write_text(f"#!/bin/sh\n{does}\n")
        path.chmod(0o755)
    return put


@pytest.mark.parametrize("there", [".", "home/.config/nostromo"], ids=["no log", "no evidence"])
def test_nothing_is_begun_unless_both_files_can_be_saved(remove, instead, tmp_path, there):
    instead("date", "echo no/such")  # so each file would be in one more folder, and only one of the two has that
    (tmp_path / there / "operator-removal-no").mkdir(parents=True)
    done = remove(REMOVED)
    assert done.returncode == 1 and done.did == []


def test_nothing_is_begun_when_its_text_for_the_spark_cannot_be_read(remove, instead):
    # As on a full disk. ssh would run an empty text then, and that succeeds.
    instead("cat", '[ ! -e "$DID.tried" ] || exec /bin/cat; touch "$DID.tried"; exit 1')
    done = remove(REMOVED)
    assert done.returncode == 1 and done.did == []


def test_a_log_that_was_not_saved_whole_makes_it_a_failure(remove, instead):
    instead("tee", f'"{shutil.which("tee")}" "$@"\nexit 1')  # as when the disk fills up
    done = remove(REMOVED)
    assert done.returncode == 1 and done.evidence == [ONLY_THAT]


def test_evidence_that_was_not_saved_whole_makes_it_a_failure_and_all_is_still_shown(remove, tmp_path):
    # It is a folder from the second line on, so nothing more can be saved in it.
    done = remove(f"""{REMOVED}
import glob, time
kept, until = [], time.time() + 10
while not kept and time.time() < until:
    time.sleep(0.01)
    kept = [f for f in glob.glob({str(tmp_path / "operator-removal-*.txt")!r}) if os.path.getsize(f)]
os.remove(kept[0]); os.mkdir(kept[0])
for i in range(3):
    evidence(f"WRONG {{i}}")
    time.sleep(0.1)""")
    assert done.returncode == 1 and "The evidence may not be whole" in done.stdout
    assert all(f"WRONG {i}" in shown for shown in (done.stdout, *done.log) for i in range(3))


def test_closing_a_bash_window_cannot_leave_ssh_stopped(remove, instead):
    # That bash takes its terminal back first. When ssh then puts the terminal in order, this signal would stop it for good.
    instead("ssh", f"exec '{sys.executable}' -c 'import signal, sys; sys.exit(signal.getsignal(signal.SIGTTOU) != signal.SIG_IGN)'")
    assert remove("").returncode == 0


def test_a_copy_it_may_no_longer_delete_does_not_make_it_a_failure(remove):
    # sudo asks again after a quarter of an hour, and nobody may be there to answer.
    done = remove(REMOVED, SUDO_ENDED="yes")
    clone = done.did[0].split(" to ")[1]
    shutil.rmtree(clone)
    assert done.returncode == 0 and "Still on the Spark, and safe to delete: " + clone in done.stdout


def test_an_update_of_this_checkout_during_the_wait_changes_nothing(remove):
    done = remove("open(os.environ['SCRIPT'], 'w').write('exit 7\\n' * 999)")
    assert done.returncode == 0 and done.stderr == ""


def test_nothing_is_removed_when_the_box_is_not_to_be_had(remove):
    done = remove("", BUSY="yes")
    assert done.returncode != 0 and done.did[-1] == TAKES


@pytest.mark.parametrize("commit", [None, "main", COMMIT[:12]])
def test_it_runs_only_a_whole_commit(remove, commit):
    done = remove("", commit=commit)
    assert done.returncode == 2 and done.did == []
