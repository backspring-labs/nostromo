"""A long test run or a build waits while a counted Campaign has the Spark (#126)."""
import json
import os
import socketserver
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest

from runtime.campaigns.core import AT_REST, Broker, Refused, Store
from runtime.campaigns.decisions import verifier

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "infrastructure/spark/bin/run-heavy"
# SquadOps's own list (campaigns/models.py, CampaignState), less the four at rest.
LIVE = ["calibrating", "at_proposal", "awaiting_ruling", "building", "evaluating", "promoting", "repairing", "retrying",
        "launch_blocked", "a_later_state"]


def campaign(name, state, **policy):
    return {"campaign_id": name, "state": state, "policy": {"max_cycles": 3, **policy}}


class SquadOps:
    def __init__(self, **projects):
        self.projects, self.asked = projects, []

    def __call__(self, principal, method, path, body, *, query=None):
        assert (principal, method, body) == ("read", "GET", None)
        self.asked.append((path, query))
        if path == "/api/v1/projects":
            return [{"project_id": p} for p in self.projects]
        assert path == "/api/v1/campaigns"
        start, limit = int(query["offset"]), int(query["limit"])
        return self.projects[query["project_id"]][start:start + limit]


def ask(tmp_path, squadops, caller="parker", args=None):
    broker = Broker(Store(tmp_path / "broker.sqlite3"), squadops, {"public_keys": {}}, verifier({"public_keys": {}}))
    return broker.handle(caller, {"command": "heavy-work", "args": args or {}})


@pytest.mark.parametrize("caller", ["parker", "brett", "ripley"])
def test_each_implementing_role_may_ask(tmp_path, caller):
    assert ask(tmp_path, SquadOps(one=[]), caller) == {"may_begin": True, "counted_campaigns": []}


@pytest.mark.parametrize("state", LIVE)
def test_a_live_counted_campaign_holds_it_in_any_project(tmp_path, state):
    squadops = SquadOps(one=[campaign("cmp-1", "completed", engine_reserved=True)],
                        two=[campaign("cmp-2", state, engine_reserved=True)])
    assert ask(tmp_path, squadops) == {"may_begin": False, "counted_campaigns": [{"campaign": "cmp-2", "state": state}]}


@pytest.mark.parametrize("state", sorted(AT_REST))
def test_a_counted_campaign_at_rest_holds_nothing(tmp_path, state):
    assert ask(tmp_path, SquadOps(one=[campaign("cmp-1", state, engine_reserved=True)]))["may_begin"] is True


def test_a_campaign_that_shares_the_engine_holds_nothing(tmp_path):
    squadops = SquadOps(one=[campaign("cmp-1", "building", engine_reserved=False), campaign("cmp-2", "building")])
    assert ask(tmp_path, squadops)["may_begin"] is True


def test_a_live_one_behind_a_full_page_is_found(tmp_path):
    many = [campaign(f"cmp-{n}", "completed", engine_reserved=True) for n in range(200)]
    squadops = SquadOps(one=many + [campaign("cmp-old", "building", engine_reserved=True)])
    assert ask(tmp_path, squadops)["counted_campaigns"] == [{"campaign": "cmp-old", "state": "building"}]


@pytest.mark.parametrize("projects", [{}, {"one": {"detail": "no"}}, {"one": [{"campaign_id": "cmp-1", "state": "building"}]},
                                      {"one": [campaign("cmp-1", "completed")] * 2000}],
                         ids=["no project", "no list", "no policy", "too many to read"])
def test_what_cannot_be_read_gives_no_permission(tmp_path, projects):
    squadops = SquadOps(**projects)
    if projects.get("one") == {"detail": "no"}:
        squadops.__class__ = type("Odd", (SquadOps,), {"__call__": lambda self, *a, **k:
            [{"project_id": "one"}] if a[2] == "/api/v1/projects" else {"detail": "no"}})
    with pytest.raises((Refused, KeyError)):
        ask(tmp_path, squadops)


def test_it_takes_no_arguments(tmp_path):
    with pytest.raises(Refused):
        ask(tmp_path, SquadOps(one=[]), args={"project": "one"})


# ---- the command a role runs ------------------------------------------------------------------

# As campaignctl prints it. test_the_brokers_own_answer_... holds this shape to the real client.
FREE = {"may_begin": True, "counted_campaigns": []}


def git(where, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=where,
                          check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def clone(tmp_path):
    origin = tmp_path / "origin"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    git(origin, "commit", "-q", "--allow-empty", "-m", "one")
    git(tmp_path, "clone", "-q", str(origin), "clone")
    return tmp_path / "clone"


def run(tmp_path, where, answer, *command, status=0, client=None):
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    text = answer if isinstance(answer, str) else json.dumps(answer)
    (tmp_path / "answer").write_text(text)
    (fake / "campaignctl").write_text(
        f'#!/bin/bash\n[[ "$*" == "heavy-work --args -" && "$(cat)" == "{{}}" ]] || {{ echo "asked otherwise: $*"; exit 9; }}\n'
        f'cat "{tmp_path}/answer"\nexit {status}\n')
    if client:
        (fake / "campaignctl").write_text(client)
    (fake / "campaignctl").chmod(0o755)
    if not any(os.access(Path(d) / "timeout", os.X_OK) for d in os.environ["PATH"].split(":")):
        (fake / "timeout").write_text('#!/bin/bash\nshift\nexec "$@"\n')   # a Mac has none
        (fake / "timeout").chmod(0o755)
    env = {"PATH": f"{fake}:{os.environ['PATH']}", "HOME": str(tmp_path), "GIT_CONFIG_GLOBAL": "/dev/null"}
    return subprocess.run([str(RUN), *command], cwd=where, env=env, capture_output=True, text=True, timeout=60)


def test_it_runs_the_command_and_keeps_its_exit_code(tmp_path, clone):
    done = run(tmp_path, clone, FREE, "bash", "-c", 'echo "$1"; exit 3', "x", "two words")
    assert (done.returncode, done.stdout) == (3, "two words\n")
    assert git(clone, "rev-parse", "--short=12", "HEAD") in done.stderr and "BEHIND" not in done.stderr


@pytest.mark.parametrize("answer,status,says", [
    ({"may_begin": False, "counted_campaigns": [{"campaign": "cmp-2", "state": "building"}]}, 0, "cmp-2 (building)"),
    ({"ok": False, "error": "SquadOps unreachable"}, 1, "SquadOps unreachable"),
    ({"may_begin": "true", "counted_campaigns": []}, 0, "nothing was started"),
    ({}, 0, "can not be read"), ({"ok": True, "result": FREE}, 0, "can not be read"),
    ("[]", 0, "can not be read"), ("null", 0, "can not be read"), ("", 1, "can not be read"),
    ("client input or connection failed", 1, "client input or connection failed"),
])
def test_without_the_exact_permission_nothing_starts(tmp_path, clone, answer, status, says):
    done = run(tmp_path, clone, answer, "touch", "started", status=status)
    assert done.returncode == 75 and says in done.stderr and "nothing was started" in done.stderr
    assert not (clone / "started").exists()


@pytest.mark.parametrize("projects,begins,says", [
    ({"one": []}, True, ""),
    ({"one": [campaign("cmp-2", "building", engine_reserved=True)]}, False, "a counted Campaign has the box: cmp-2 (building)"),
    ({}, False, "SquadOps's projects are unreadable"),
], ids=["free", "counted", "unreadable"])
def test_the_brokers_own_answer_through_the_real_client(tmp_path, clone, projects, begins, says):
    """Parker's first use, 2026-12-27: the box was free and nothing started, because every test here had its own
    idea of what campaignctl prints. This one has the broker, the socket and the client themselves."""
    class Answer(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                asked = json.loads(self.rfile.readline())
                assert asked["command"] == "heavy-work"
                said = {"ok": True, "result": ask(tmp_path, SquadOps(**projects), args=asked["args"])}
            except Refused as error:
                said = {"ok": False, "error": str(error)}
            self.wfile.write(json.dumps(said).encode() + b"\n")

    with tempfile.TemporaryDirectory(dir="/tmp") as short:   # a socket's path has a limit of about 100 characters
        with socketserver.UnixStreamServer(f"{short}/s", Answer) as server:
            thread = threading.Thread(target=server.handle_request, daemon=True)
            thread.start()
            done = run(tmp_path, clone, "", "echo", "ran", client=(
                f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(ROOT)!r})\n"
                f"from runtime.campaigns.cli import main\nsys.argv += ['--socket', {short + '/s'!r}]\nsys.exit(main())\n"))
            thread.join(timeout=10)
    assert (done.returncode, done.stdout) == ((0, "ran\n") if begins else (75, "")) and says in done.stderr


def test_without_the_broker_nothing_starts(tmp_path, clone):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path)}
    done = subprocess.run([str(RUN), "touch", "started"], cwd=clone, env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 75 and not (clone / "started").exists()


def test_a_checkout_behind_main_is_told_and_still_runs(tmp_path, clone):
    for n in range(2):
        git(tmp_path / "origin", "commit", "-q", "--allow-empty", "-m", str(n))
    git(clone, "checkout", "-q", "-b", "nostromo/parker/x")
    (clone / "new").write_text("x")
    done = run(tmp_path, clone, FREE, "echo", "ran")
    assert done.stdout == "ran\n" and "lacks 2 commit(s) of main" in done.stderr and "uncommitted changes" in done.stderr


def test_a_main_that_cannot_be_fetched_is_told_and_does_not_stop_it(tmp_path, clone):
    git(clone, "remote", "set-url", "origin", str(tmp_path / "gone"))
    done = run(tmp_path, clone, FREE, "echo", "ran")
    assert done.stdout == "ran\n" and "may be behind" in done.stderr


def test_it_runs_outside_a_checkout_too(tmp_path):
    (tmp_path / "plain").mkdir()
    done = run(tmp_path, tmp_path / "plain", FREE, "echo", "ran")
    assert (done.returncode, done.stdout, done.stderr) == (0, "ran\n", "")


def test_no_command_is_a_mistake_and_not_a_refusal(tmp_path, clone):
    assert run(tmp_path, clone, FREE).returncode == 64


# ---- the clone ---------------------------------------------------------------------------------

def provision(tmp_path, clone):
    """provision-clone.sh on a clone that is there, without the Python environment: that needs the network."""
    script = (ROOT / "infrastructure/spark/bin/provision-clone.sh").read_text()
    script = script.replace("source /opt/nostromo/runtime/env.sh", ":").replace('ROLE="$(id -un)"', "ROLE=parker")
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "GIT_CONFIG_GLOBAL": "/dev/null", "NOSTROMO_REPO": str(ROOT),
           "SQUADOPS_DEST": str(clone), "NOSTROMO_SKIP_VENV": "1"}
    return subprocess.run(["bash", "-c", script], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60)


def test_a_clean_main_is_brought_up_to_date(tmp_path, clone):
    git(tmp_path / "origin", "commit", "-q", "--allow-empty", "-m", "newer")
    done = provision(tmp_path, clone)
    assert git(clone, "rev-parse", "HEAD") == git(tmp_path / "origin", "rev-parse", "HEAD") and "BEHIND" not in done.stdout


@pytest.mark.parametrize("work", ["a branch", "a changed file"])
def test_somebodys_work_is_left_alone_and_told_that_it_is_behind(tmp_path, clone, work):
    if work == "a branch":
        git(clone, "checkout", "-q", "-b", "nostromo/parker/x")
    else:
        (clone / "new").write_text("x")
    before = git(clone, "rev-parse", "HEAD")
    git(tmp_path / "origin", "commit", "-q", "--allow-empty", "-m", "newer")
    done = provision(tmp_path, clone)
    assert git(clone, "rev-parse", "HEAD") == before and "lacks 1 commit(s) of main" in done.stdout


def test_a_push_to_github_signs_in_as_the_role_and_to_nowhere_else(tmp_path, clone):
    """Parker's `git push` of 2026-12-27 ended with "could not read Username": the clone had no way to sign in."""
    assert provision(tmp_path, clone).returncode == 0
    helper = git(clone, "config", "credential.https://github.com.helper")
    script = ROOT / "infrastructure/github/credential-helper.sh"
    assert helper == f"!{script} parker" and os.access(script, os.X_OK)
    (tmp_path / "helper").write_text(script.read_text())   # the same program, beside a stand-in for the App
    (tmp_path / "mint-token.sh").write_text('#!/bin/sh\necho "a-token-for-$1"\n')
    for program in ("helper", "mint-token.sh"):
        (tmp_path / program).chmod(0o755)
    git(clone, "config", "credential.https://github.com.helper", f"!{tmp_path}/helper parker")
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
    asks = lambda host: subprocess.run(["git", "credential", "fill"], cwd=clone, env=env, capture_output=True, text=True,  # noqa: E731
                                       input=f"protocol=https\nhost={host}\n\n", timeout=60)
    assert "username=x-access-token\npassword=a-token-for-parker\n" in asks("github.com").stdout
    assert asks("example.org").returncode != 0


def test_a_clone_that_cannot_ask_for_main_is_no_ready_clone(tmp_path, clone):
    git(clone, "remote", "set-url", "origin", str(tmp_path / "gone"))
    done = provision(tmp_path, clone)
    assert done.returncode == 1 and "main couldn't be fetched" in done.stderr


# ---- what the roles are told, and what the unit does ------------------------------------------

COMMAND = "/opt/nostromo/current/infrastructure/spark/bin/run-heavy ./scripts/dev/run_regression_tests.sh -n 3"


@pytest.mark.parametrize("path", ["crew/prompts/base-parker.md", "crew/prompts/base-ripley.md", "docs/runbooks/workspace.md"])
def test_the_roles_and_the_runbook_name_one_command(path):
    text = (ROOT / path).read_text()
    assert COMMAND in text and text.count("run_regression_tests.sh") == 1


def test_brett_whose_turn_is_too_short_is_not_told_to_run_it():
    assert "run_regression_tests.sh" not in (ROOT / "crew/prompts/base-brett.md").read_text()


def test_a_run_that_is_ended_for_memory_does_not_take_the_role_with_it():
    unit = (ROOT / "infrastructure/spark/systemd/nostromo@.service").read_text().splitlines()
    assert "OOMPolicy=continue" in unit and "MemoryMax=4G" in unit


def test_what_does_not_fit_in_a_roles_memory_ends_and_does_not_go_to_the_hosts_swap():
    unit = (ROOT / "infrastructure/spark/systemd/nostromo@.service").read_text().splitlines()
    assert [line for line in unit if line.startswith("MemorySwapMax")] == ["MemorySwapMax=0"]
