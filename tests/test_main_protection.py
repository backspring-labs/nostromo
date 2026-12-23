"""Nostromo main's ruleset, and the script that proves it (infrastructure/github)."""
import copy
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "infrastructure" / "github" / "bin" / "verify-main-protection.py"
WANT = json.loads((ROOT / "infrastructure" / "github" / "rulesets" / "nostromo" / "main.json").read_text())
spec = importlib.util.spec_from_file_location("verify_main_protection", SCRIPT)
vp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vp)


def rule(ruleset, kind):
    return next(r for r in ruleset["rules"] if r["type"] == kind)["parameters"]


def test_every_required_check_is_a_job_that_runs_on_every_pull_request():
    # A required check that nothing reports would block every merge.
    ci = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())
    required = {c["context"] for c in rule(WANT, "required_status_checks")["required_status_checks"]}
    assert required == set(ci["jobs"]) == {"tests", "secrets"}
    assert ci[True]["pull_request"] is None  # YAML reads `on` as True; no path or branch filter
    assert set(yaml.safe_load(vp.WORKFLOW)["jobs"]) == required


def test_nobody_bypasses_it_and_only_github_actions_can_report_its_checks():
    assert WANT["bypass_actors"] == [] and WANT["enforcement"] == "active"
    assert {c["integration_id"] for c in rule(WANT, "required_status_checks")["required_status_checks"]} == {15368}


def _live(change):
    live = {**copy.deepcopy(WANT), "id": 1, "source_type": "Repository", "current_user_can_bypass": "never"}
    rule(live, "pull_request")["a_field_github_added"] = False
    change(live)
    return live


def test_the_readback_ignores_only_fields_github_adds():
    assert vp.differences(WANT, _live(lambda live: None)) == []


@pytest.mark.parametrize("change, said", [
    (lambda r: r["bypass_actors"].append({"actor_type": "OrganizationAdmin", "bypass_mode": "always"}), "bypass_actors.*extra"),
    (lambda r: r.update(enforcement="disabled"), "enforcement: 'disabled'"),
    (lambda r: r["rules"].pop(0), "deletion is missing"),
    (lambda r: rule(r, "required_status_checks")["required_status_checks"].pop(), "secrets is missing"),
    (lambda r: rule(r, "required_status_checks")["required_status_checks"][0].pop("integration_id"), "integration_id: GitHub doesn't show it"),
    (lambda r: rule(r, "pull_request")["allowed_merge_methods"].append("squash"), "squash is extra"),
    (lambda r: r["conditions"]["ref_name"]["exclude"].append("refs/heads/main"), "exclude.*extra"),
])
def test_the_readback_reports_every_weakening(change, said):
    assert re.search(said, "\n".join(vp.differences(WANT, _live(change))))


LAB, LAB_ID = "backspring-labs/nostromo-protection-lab", 1506548633
HERE = {"full_name": LAB, "id": LAB_ID, "default_branch": "main"}
GH = """#!{python}
import json, os, sys
calls, answers = "{tmp}/calls", json.load(open("{tmp}/answers.json"))
method, path = sys.argv[3], sys.argv[4]
open(calls, "a").write(method + " " + path + "\\n")
code, answer, *then = answers.get(method + " " + path, [1, {{"message": "Not Found"}}])
[os.system(c) for c in then]
print(answer if isinstance(answer, str) else json.dumps(answer))
sys.exit(code)
"""


@pytest.fixture
def github(tmp_path):
    """`gh` answers from a table and writes down each call. `git` does too, unless a test gives it a remote."""
    (tmp_path / "gh").write_text(GH.format(python=sys.executable, tmp=tmp_path))
    (tmp_path / "git").write_text(f"#!/bin/sh\necho \"git $*\" >> {tmp_path}/calls\nexit 1\n")
    (tmp_path / "gh").chmod(0o755), (tmp_path / "git").chmod(0o755), (tmp_path / "calls").touch()

    def run(*args, answers=None, **env):
        (tmp_path / "answers.json").write_text(json.dumps(answers or {}))
        out = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                             env={"PATH": f"{tmp_path}:/usr/bin:/bin", "HOME": str(tmp_path), **env})
        return out, (tmp_path / "calls").read_text().splitlines()
    run.path = tmp_path
    return run


@pytest.mark.parametrize("answer, said", [
    ([0, {**HERE, "full_name": "backspring-labs/nostromo"}], "shows backspring-labs/nostromo with ID 1506548633"),
    ([0, {**HERE, "id": 1360215974}], "shows backspring-labs/nostromo-protection-lab with ID 1360215974"),
    ([0, {**HERE, "id": str(LAB_ID)}], "shows"),
    ([0, {"full_name": "backspring-labs/nostromo", "id": 1360215974}], "shows backspring-labs/nostromo with ID 1360215974"),  # a redirect
    ([0, {**HERE, "full_name": "backspring-labs/renamed-lab"}], "shows backspring-labs/renamed-lab"),
    ([1, {"message": "Not Found"}], "shows Not Found"),
    ([1, {"message": "Bad credentials"}], "shows Bad credentials"),
    ([1, "error connecting to api.github.com"], "error connecting"),
    ([0, ""], "shows None"),
    ([0, "<html>an outage page</html>"], "outage page"),
    ([0, {"full_name": LAB}], "with ID None"),
    ([0, {"id": LAB_ID}], "shows None with ID"),
    ([0, [HERE]], "shows"),
])
def test_prove_changes_nothing_unless_github_shows_the_test_repository_itself(github, answer, said):
    out, calls = github("prove", answers={f"GET repos/{LAB}": answer})
    assert out.returncode == 1 and said in out.stderr and out.stderr.rstrip().endswith("Nothing was changed")
    assert calls == [f"GET repos/{LAB}"]  # one question, and neither a change nor a git command after it


@pytest.mark.parametrize("args", [("prove", "backspring-labs/nostromo"), ("prove", LAB), ("prove", "--repo", "x/y"), ("readback",), ()])
def test_prove_takes_no_repository(github, args):
    out, calls = github(*args)
    assert out.returncode == 1 and "verify-main-protection.py prove" in out.stderr and calls == []


@pytest.fixture
def remote(github):
    """git's own test repository: a bare one on this machine, holding a main. Returns that main's commit."""
    git = ["/usr/bin/git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main"]
    bare, work = github.path / "lab.git", github.path / "work"
    for cmd in (["init", "-q", "--bare", str(bare)], ["init", "-q", str(work)], ["-C", str(work), "commit", "-q", "--allow-empty", "-m", "a"],
                ["-C", str(work), "push", "-q", str(bare), "HEAD:refs/heads/main"]):
        subprocess.run(git + cmd, check=True, capture_output=True)
    (github.path / "git").unlink()
    again = " ".join(git) + f" -C {work}"
    return SimpleNamespace(
        moves=f"{again} commit -q --allow-empty -m b && {again} push -q {bare} HEAD:refs/heads/main",
        env={"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{bare}.insteadOf", "GIT_CONFIG_VALUE_0": f"git@github.com:{LAB}.git"},
        main=lambda: subprocess.run(["/usr/bin/git", "-C", str(bare), "rev-parse", "main"], capture_output=True, text=True, check=True).stdout.strip())


def _lab(main, delete):
    by_id = f"repositories/{LAB_ID}"
    return {f"GET repos/{LAB}": [0, HERE], f"GET {by_id}/branches/main": [0, {"commit": {"sha": main}}],
            f"GET {by_id}/rulesets": [0, [{"id": 7}]], f"DELETE {by_id}/rulesets/7": delete}


def test_prove_stops_if_gits_repository_is_not_the_one_with_that_id(github, remote):
    before = remote.main()
    out, calls = github("prove", answers=_lab("0" * 40, [0, ""]), **remote.env)
    assert out.returncode == 1 and "isn't the repository with ID 1506548633. Nothing was changed" in out.stderr
    assert not [c for c in calls if not c.startswith("GET ")] and remote.main() == before


def test_every_change_prove_makes_is_addressed_by_the_id(github, remote):
    # The refusals above mean something only if the right repository does get this far.
    before = remote.main()
    out, calls = github("prove", answers=_lab(before, [1, {"message": "stop here"}]), **remote.env)
    assert out.returncode == 1 and "stop here" in out.stderr
    assert [c for c in calls if not c.startswith("GET ")] == [f"DELETE repositories/{LAB_ID}/rulesets/7"]


def test_a_main_that_moved_since_the_checks_is_not_overwritten(github, remote):
    before = remote.main()
    out, _ = github("prove", answers=_lab(before, [0, "", remote.moves]), **remote.env)
    assert out.returncode == 1 and "git push" in out.stderr and "stale info" in out.stderr
    log = subprocess.run(["/usr/bin/git", "-C", str(github.path / "lab.git"), "log", "--format=%s", "main"], capture_output=True, text=True).stdout.split()
    assert log == ["b", "a"]  # the move is still there, and nothing of prove's


def _shown(change=lambda answers: None):
    """What GitHub answers an admin when the ruleset is live, as read from the test repository on 2026-12-22."""
    listed = {"id": 1, "name": "main", "source_type": "Repository", "enforcement": "active"}
    on_main = [{**copy.deepcopy(r), "ruleset_id": 1, "ruleset_source_type": "Repository"} for r in WANT["rules"]]
    answers = {"GET repos/x/y/rulesets": [0, [listed]], "GET repos/x/y/rulesets/1": [0, _live(lambda live: None)],
               "GET repos/x/y/rules/branches/main": [0, on_main]}
    change(answers)
    return answers


def test_readback_passes_only_on_the_whole_ruleset_in_force_on_main(github):
    out, calls = github("readback", "x/y", answers=_shown())
    assert out.returncode == 0 and "x/y: matches the file, and is in force on main" in out.stdout
    assert all(c.startswith("GET ") for c in calls)


def _at(path, *keys):
    """Take one field out of an answer, or put null in its place."""
    def without(answers, null=False):
        at = answers["GET repos/x/y/" + path][1]
        for k in keys[:-1]:
            at = next(r for r in at if r["type"] == k) if isinstance(at, list) and isinstance(k, str) else at[k]
        at.pop(keys[-1])
        if null:
            at[keys[-1]] = None
    return without


@pytest.mark.parametrize("null", [False, True])
@pytest.mark.parametrize("keys", [
    ("bypass_actors",), ("enforcement",), ("target",), ("conditions",), ("conditions", "ref_name"), ("conditions", "ref_name", "include"),
    ("conditions", "ref_name", "exclude"), ("rules",), ("rules", "pull_request", "parameters"),
    ("rules", "pull_request", "parameters", "allowed_merge_methods"), ("rules", "pull_request", "parameters", "dismiss_stale_reviews_on_push"),
    ("rules", "required_status_checks", "parameters", "required_status_checks"),
    ("rules", "required_status_checks", "parameters", "required_status_checks", 0, "integration_id"),
], ids=lambda keys: ".".join(map(str, keys)) if isinstance(keys, tuple) else None)
def test_a_field_github_leaves_out_is_never_a_match(github, keys, null):
    out, _ = github("readback", "x/y", answers=_shown(lambda a: _at("rulesets/1", *keys)(a, null)))
    assert out.returncode == 1 and "x/y: NOT VERIFIED" in out.stdout and "matches" not in out.stdout
    assert f"{keys[-1]}: GitHub doesn't show it" in out.stdout
    assert "Run this as an admin of the repository" in out.stdout  # what to do about it


@pytest.mark.parametrize("change, said", [
    (lambda a: a["GET repos/x/y/rules/branches/main"][1].clear(), "deletion: not in force on main"),  # main isn't the default branch
    (lambda a: a["GET repos/x/y/rules/branches/main"][1].pop(), "required_status_checks: not in force on main"),
    (lambda a: a["GET repos/x/y/rules/branches/main"][1][2].update(ruleset_id=2), "pull_request: not in force on main"),
    (lambda a: a["GET repos/x/y/rulesets"][1].clear(), "no ruleset named 'main'"),
    (lambda a: a["GET repos/x/y/rulesets"][1][0].update(source_type="Organization"), "no ruleset named 'main'"),
])
def test_a_ruleset_that_does_not_hold_main_is_never_a_match(github, change, said):
    out, _ = github("readback", "x/y", answers=_shown(change))
    assert out.returncode == 1 and said in out.stdout and "x/y: NOT VERIFIED" in out.stdout


@pytest.mark.parametrize("path", ["rulesets", "rulesets/1", "rules/branches/main"])
@pytest.mark.parametrize("answer", [[1, {"message": "Not Found"}], [0, ""], [0, "<html>an outage page</html>"], [0, "7"]])
def test_an_unreadable_answer_is_not_verified_and_says_which(github, path, answer):
    out, _ = github("readback", "x/y", answers=_shown(lambda a: a.update({"GET repos/x/y/" + path: answer})))
    assert out.returncode == 1 and f"NOT VERIFIED: GitHub didn't show its {path}" in out.stderr
    assert "Run this as an admin" in out.stderr and "matches" not in out.stdout
