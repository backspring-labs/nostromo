"""The work record's service and `crewctl work`, over a real socket. GitHub and the ledger are the stand-ins of
test_work_record.py. The kernel tells who is calling only on Linux; elsewhere the tests say it."""
import json
import os
import re
import runpy
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from pathlib import Path

import pytest
from test_work_record import EDITS, ITEM, PROOF, Work

from runtime.work import client, service

ROOT = Path(__file__).resolve().parents[1]
SPARK = ROOT / "infrastructure/spark"


class Crew:
    """The service on its socket, and `crewctl work` as anybody."""

    def __init__(self, folder, monkeypatch, capsys):
        self.work, self.capsys, self.caller, self.folder = Work(folder), capsys, "ripley", folder
        # A socket's path has room for about 100 characters, and pytest's folders are longer.
        self.short = tempfile.TemporaryDirectory(prefix="nw-", dir="/tmp")
        path = self.short.name + "/s"
        monkeypatch.setenv("NOSTROMO_WORK_SOCKET", path)
        monkeypatch.setattr(service, "caller_uid", lambda connection: self.caller)
        monkeypatch.setattr(service.Handler, "timeout", 0.3)
        monkeypatch.setattr(client.os, "getuid", lambda: self.caller)
        self.server = service.Server(path, {"callers": {r: r for r in ("owner", "mother", "ripley", "parker", "ash", "dallas")}}, OneThread(self.work))
        self.server.next = float("inf")  # the tests call its turns themselves
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()

    def __call__(self, caller, *argv):
        self.caller = caller
        code = client.main([str(a) for a in argv])
        out = self.capsys.readouterr()
        return code, (out.out + out.err).strip()

    def file(self, value):
        path = self.folder / "in.json"
        path.write_text(json.dumps(value))
        return path

    def close(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.short.cleanup()


class OneThread:
    """SQLite's connection belongs to one thread, which in the service is the only one."""

    def __init__(self, work):
        self.work, self.breaks = work, None

    @property
    def db(self):
        return self.work.writer.db

    def handle(self, caller, request):
        if self.breaks:
            self.breaks()
        return self.work.writer.handle(caller, request)

    def reconcile(self):
        return self.work.writer.reconcile()

    def settle_all(self):
        return self.work.writer.settle_all()


@pytest.fixture
def crew(tmp_path, monkeypatch, capsys):
    import sqlite3
    real = sqlite3.connect
    monkeypatch.setattr("runtime.work.writer.sqlite3.connect", lambda path, **k: real(path, check_same_thread=False, **k))
    c = Crew(tmp_path, monkeypatch, capsys)
    yield c
    c.close()
    c.work.writer.close()


def opened(crew):
    assert crew("ripley", "open", crew.file(ITEM)) == (0, "NW-1 (issue 200): FINDING:1, held by parker")


# ---- who is calling ---------------------------------------------------------------------------------

def test_the_socket_says_who_is_calling_and_the_request_can_not(crew):
    assert crew("stranger", "list") == (1, "crewctl work: Unix caller is not admitted")
    assert crew("parker", "open", crew.file(ITEM)) == (1, "crewctl work: only ripley or the owner opens an item")
    with pytest.raises(client.Failed, match="unexpected: caller"):
        client.call({"command": "open", "args": ITEM, "request_id": "x", "caller": "ripley"})
    opened(crew)


@pytest.mark.skipif(sys.platform != "linux", reason="SO_PEERCRED is the production Linux boundary")
def test_the_real_service_asks_the_kernel():
    with tempfile.TemporaryDirectory(prefix="nw-") as folder:
        config = {"callers": {str(os.getuid()): "parker"}, "repository": "a/b", "app_id": 1, "installation_id": 1, "key_file": folder + "/none",
                  "journal": folder + "/j.sqlite3", "socket": folder + "/s"}
        Path(folder, "c.json").write_text(json.dumps(config))
        process = subprocess.Popen([sys.executable, "-I", "-B", str(SPARK / "bin/work-service"), "--config", folder + "/c.json"])
        try:
            until = time.monotonic() + 10
            while not Path(folder, "s").exists() and time.monotonic() < until and process.poll() is None:
                time.sleep(0.02)
            assert client.call({"command": "list", "args": {}}, folder + "/s") == []
            with pytest.raises(client.Failed, match="only ripley or the owner opens"):
                client.call({"command": "open", "args": ITEM, "request_id": "x"}, folder + "/s")
            assert Path(folder, "s").stat().st_mode & 0o777 == 0o660 and Path(folder, "j.sqlite3").stat().st_mode & 0o777 == 0o600
        finally:
            process.terminate()
            process.wait(10)


# ---- crewctl work -----------------------------------------------------------------------------------

def test_the_same_command_twice_is_one_request(crew):
    opened(crew)
    assert crew("ripley", "open", crew.file(ITEM)) == (0, "NW-1 (issue 200): FINDING:1, held by parker; it was done before")
    move = ("move", "NW-1", "--at", "FINDING:1", "INVESTIGATING")
    assert crew("parker", *move) == (0, "NW-1 (issue 200): INVESTIGATING:2, held by parker")
    assert crew("parker", *move) == (0, "NW-1 (issue 200): INVESTIGATING:2, held by parker; it was done before")
    assert crew("owner", *move) == (1, "crewctl work: the item is in INVESTIGATING at revision 2 now; read it again")
    assert len(crew.work.github.issues) == 1 and crew.work.agrees()


def test_a_second_restore_is_a_request_of_its_own(crew):
    opened(crew)
    for revision in (2, 3):
        EDITS["body"](crew.work.issue())
        crew.work.writer.reconcile()
        assert "CHANGED OUTSIDE" in crew("parker", "list")[1]
        assert crew("owner", "restore", "NW-1", "--reason", "It stays.") == (0, f"NW-1 (issue 200): FINDING:{revision}, held by parker")
    assert crew.work.agrees()


def test_every_command_reaches_the_record_as_it_was_meant(crew):
    opened(crew)
    for caller, *argv in (
            ("ripley", "amend", "NW-1", "--at", "FINDING:1", crew.file({"scope": "Else."}), "--reason", "r"), ("ripley", "assign", "NW-1", "--at", "FINDING:2", "ash", "--reason", "r"),
            ("ash", "link", "NW-1", "--at", "FINDING:3", "evidence", PROOF), ("ash", "link", "NW-1", "--at", "FINDING:4", "pull_request", 9),
            ("ash", "link", "NW-1", "--at", "FINDING:5", "campaign", "cmp_1"), ("mother", "move", "NW-1", "--at", "FINDING:6", "BLOCKED", "--reason", "The box is taken.")):
        assert crew(caller, *argv)[0] == 0, argv
    now = json.loads(crew("ash", "show", "NW-1", "--json")[1])
    assert (now["scope"], now["holder"], now["state"], now["blocked_from"]) == ("Else.", "ash", "BLOCKED", "FINDING")
    assert [link["to"] for link in now["links"]] == [PROOF, 9, "cmp_1"] and "The box is taken." in crew.work.github.said[200][-1]
    text = crew("ash", "show", "NW-1")[1]
    assert "at BLOCKED:7, held by ash" in text and "  - pull_request 9 (by ash)" in text and "  - FINDING, by its holder or planner" in text
    assert crew("ash", "list", "--holder", "parker") == (0, "no such items") and "NW-1" in crew("ash", "list", "--state", "BLOCKED")[1]


@pytest.mark.parametrize("at", ["FINDING", "FINDING:", ":1", "FINDING:x", "FINDING:-1", None])
def test_nobody_changes_an_item_without_saying_what_they_read(crew, at):
    with pytest.raises(SystemExit) as stopped:
        crew("parker", "move", "NW-1", *(["--at", at] if at else []), "INVESTIGATING")
    assert stopped.value.code == 2 and crew.work.github.writes == 0


def test_a_change_that_waits_for_github_does_not_look_done(crew):
    opened(crew)
    crew.work.github.down = True
    move = ("move", "NW-1", "--at", "FINDING:1", "INVESTIGATING")
    code, said = crew("parker", *move)
    assert code == client.WAITS and said.startswith("NOT CONFIRMED: NW-1 isn't at INVESTIGATING:2 yet. GitHub answered 503; it is in the journal")
    assert "FINDING:1" in crew("ash", "list")[1] and "NOT CONFIRMED on GitHub yet" in crew("ash", "list")[1]
    crew.work.github.down = False
    assert crew("parker", *move) == (0, "NW-1 (issue 200): INVESTIGATING:2, held by parker; it was done before")


def test_without_the_service_or_its_answer_the_caller_knows_what_to_do(crew, monkeypatch):
    monkeypatch.setattr(crew.server, "finish_request", lambda *a: None)  # it ends before it answers
    assert crew("parker", "list") == (1, "crewctl work: no answer. Send the same command again: it is done only once")
    monkeypatch.setenv("NOSTROMO_WORK_SOCKET", crew.short.name + "/none")
    code, said = crew("parker", "list")
    assert code == 1 and "isn't reachable (No such file or directory); nothing was asked" in said


@pytest.mark.parametrize("text", ["{", "[1]", None])
def test_a_file_that_is_not_an_item_asks_nothing(crew, text):
    path = crew.folder / "in.json"
    if text:
        path.write_text(text)
    assert crew("ripley", "open", path)[0] == 1 and crew.work.github.reads == 0


def test_the_runbooks_example_is_an_item(crew):
    example = json.loads(textwrap.dedent(re.search(r"```json\n(.*?)```", (ROOT / "docs/runbooks/work-record.md").read_text(), re.S)[1]))
    crew.work.ledger.good.add(example["reservation"])
    assert crew("ripley", "open", crew.file(example))[0] == 0


@pytest.mark.parametrize("argv, passed", [(["work", "list", "--holder", "ash"], (["list", "--holder", "ash"], False)), (["--json", "work", "show", "NW-1"], (["show", "NW-1"], True)),
                                          (["work", "--help"], (["--help"], False)), (["work"], ([], False))])
def test_crewctl_hands_the_rest_to_the_client(monkeypatch, argv, passed):
    monkeypatch.setenv("NOSTROMO_REPO", str(ROOT))
    ctl = runpy.run_path(str(SPARK / "bin/crewctl"))
    seen = []
    monkeypatch.setattr(client, "main", lambda *a: seen.append(a) or 7)
    monkeypatch.setattr(sys, "argv", ["crewctl", *argv])
    assert ctl["main"]() == 7 and seen == [passed]


def test_the_rest_of_crewctl_works_without_the_client(tmp_path):
    (tmp_path / "crew").mkdir()
    (tmp_path / "crew/manifest.yaml").write_text((ROOT / "crew/manifest.yaml").read_text())
    done = subprocess.run([sys.executable, str(SPARK / "bin/crewctl"), "describe", "ripley"], capture_output=True, text=True,
                          env={**os.environ, "NOSTROMO_REPO": str(tmp_path)})
    assert done.returncode == 0 and "ripley" in done.stdout, done.stderr


# ---- the service holds -----------------------------------------------------------------------------

@pytest.mark.parametrize("sent, said", [(b"nonsense\n", "isn't JSON"), (b"[1]\n", "unexpected request fields"), (b"half", "incomplete"), (b"x" * (service.MAX_REQUEST + 2) + b"\n", "too large"),
                                        (b'{"command":["show"],"args":{}}\n', "failed on this request"), (b"", "incomplete")])
def test_no_request_stops_it_or_holds_the_line(crew, sent, said):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.connect(os.environ["NOSTROMO_WORK_SOCKET"])
        sock.settimeout(5)
        try:
            sock.sendall(sent)
            assert said in json.loads(sock.makefile("rb").readline())["error"]
        except (BrokenPipeError, ConnectionResetError):
            assert len(sent) > service.MAX_REQUEST  # it stopped reading
    crew.capsys.readouterr()  # what the service logged
    assert crew("parker", "list") == (0, "no open items")


def test_an_error_inside_leaves_nothing_half_done_and_nothing_of_the_request_in_the_log(crew):
    opened(crew)

    def breaks():
        crew.server.writer.db.execute("BEGIN IMMEDIATE")
        crew.server.writer.db.execute("DELETE FROM items")
        raise KeyError("what the caller sent")
    crew.server.writer.breaks = breaks
    code, said = crew("parker", "move", "NW-1", "--at", "FINDING:1", "INVESTIGATING")
    assert code == 1 and "failed on this request" in said and "KeyError in test_work_service.py:" in said and "what the caller sent" not in said
    crew.server.writer.breaks = None
    assert crew("parker", "move", "NW-1", "--at", "FINDING:1", "INVESTIGATING")[0] == 0


def test_it_settles_every_minute_and_compares_every_ten(tmp_path, monkeypatch, capsys):
    clock, done = [1000.0], []

    class Writer:
        class db:
            in_transaction = False

        def reconcile(self):
            done.append("compare")
            if len(done) == 11:
                raise RuntimeError("GitHub's words")
            return [{"item": "NW-1"}] if len(done) > 11 else []

        def settle_all(self):
            done.append("settle")
    monkeypatch.setattr(service.time, "monotonic", lambda: clock[0])
    server = service.Server.__new__(service.Server)
    server.writer, server.next, server.turn, server.seen = Writer(), 0, 0, None
    for _ in range(31 * 60):
        server.service_actions()
        clock[0] += 1
    assert done == (["compare"] + ["settle"] * 9) * 3 + ["compare"]
    said = capsys.readouterr().out.splitlines()
    assert said[0].startswith("failed: RuntimeError in") and said[1:] == ['compared with GitHub: [{"item":"NW-1"}]']  # once, not at every turn


def test_an_outage_does_not_hold_the_callers_up(crew, monkeypatch):
    for n in range(4):
        crew.work.opened(title=f"Item {n}")
    crew.work.github.down = True
    before = crew.work.github.reads
    assert crew.work.writer.reconcile() == [{"item": "NW-1", "failed": "GitHub answered 503"}] and crew.work.github.reads == before + 1
    # Three changes wait, and each try takes 20 seconds: the third isn't tried now.
    clock = [0.0]
    for n in (1, 2, 3):
        now = crew.work.now(f"NW-{n}")
        crew.work("parker", "move", item=f"NW-{n}", state=now["state"], revision=now["revision"], to="INVESTIGATING")
    monkeypatch.setattr("runtime.work.writer.time.monotonic", lambda: clock[0])
    tried = []
    monkeypatch.setattr(crew.work.writer, "settle", lambda row: (tried.append(row["item"]), clock.__setitem__(0, clock[0] + 20)))
    crew.work.writer.settle_all()
    assert tried == ["NW-1", "NW-2"]


# ---- the pieces fit ---------------------------------------------------------------------------------

def test_nobody_can_hold_the_line_for_long():
    assert 0 < service.Handler.timeout <= 10


def test_the_unit_the_installer_and_the_client_name_the_same_places():
    unit, installer = (SPARK / "systemd/nostromo-work.service").read_text(), (SPARK / "bin/install-work-record.sh").read_text()
    for said in ("User=nostromo-work\nGroup=nostromo\n", "RuntimeDirectory=nostromo-work\nRuntimeDirectoryMode=0750\n", "StateDirectory=nostromo-work\nStateDirectoryMode=0700\n",
                 "ExecStart=/opt/nostromo/current/infrastructure/spark/bin/work-service\n"):
        assert said in unit
    assert f'"socket": "{client.SOCKET}"' in installer and client.SOCKET.startswith("/run/nostromo-work/") and '"journal": "/var/lib/nostromo-work/' in installer
    assert "SVC=nostromo-work\n" in installer and "CONFIG=/etc/nostromo/work.json\n" in installer
    # GitHub is asked what the App can do before anything is started.
    assert installer.index("--check \\\n") < installer.index("systemctl")
