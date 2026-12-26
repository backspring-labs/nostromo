"""A release's two checks: pending on every pull request, completed on the tag (the release roadmap's mechanics)."""
import json
import runpy
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
tool = runpy.run_path(str(ROOT / "infrastructure/github/bin/check-release.py"))
Wrong = tool["Wrong"]
DONE, OPEN = "| CI | #67 | Done |", "| The removal | none | **Open:** the owner's window |"


def git(where, *args):
    done = subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """A clone whose origin is a repository of its own, as in CI."""
    origin, clone = tmp_path / "origin.git", tmp_path / "clone"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
    subprocess.run(["git", "clone", "-q", str(origin), str(clone)], check=True, capture_output=True)
    git(clone, "checkout", "-q", "-b", "main")

    def write(version="0.1.0", plugin=None, section="0.1.0", rows=(DONE,)):
        (clone / ".plugin").mkdir(exist_ok=True)
        (clone / "pyproject.toml").write_text(f'[project]\nname = "x"\nversion = "{version}"\n')
        (clone / ".plugin/plugin.json").write_text(json.dumps({"version": plugin or version}))
        table = "\n".join(["| Row | Record | State |", "|---|---|---|", *rows]) if rows else ""
        (clone / "CHANGELOG.md").write_text(f"# Changelog\n\n## {section}\n\nWords.\n\n### Evidence\n\n{table}\n\n## 0.0.9\n\n### Evidence\n\n{DONE}\n")
        git(clone, "add", "-A")
        git(clone, "commit", "-q", "--allow-empty", "-m", "x")
        git(clone, "push", "-q", "origin", "HEAD:main")
        git(clone, "fetch", "-q", "origin")
    return clone, write


def tag(clone, name):
    git(clone, "tag", name)
    git(clone, "push", "-q", "origin", name)


def test_the_first_release_is_pending_without_any_tag(repo):
    clone, write = repo
    write(rows=(DONE, OPEN))
    assert tool["pending"](clone) == "0.1.0 is pending: 2 rows of evidence, 1 of them open"


def test_a_released_version_needs_nothing_more_and_the_next_one_needs_its_section(repo):
    clone, write = repo
    write()
    tag(clone, "v0.1.0")
    assert "is released" in tool["pending"](clone)
    write(version="0.2.0", section="0.2.0 (not released yet)")
    assert "0.2.0 is pending" in tool["pending"](clone)
    write(version="0.10.0", section="0.10.0")
    tag(clone, "v0.9.0")  # 0.10.0 is above it, though its letters aren't
    assert "0.10.0 is pending" in tool["pending"](clone)


@pytest.mark.parametrize("tags,state,says", [
    ([], {"plugin": "0.2.0"}, "the version markers differ"),
    ([], {"version": "0.2.0", "section": "0.2.0"}, "there is no release yet"),
    ([], {"section": "0.1.01"}, "no section for 0.1.0"),
    ([], {"rows": ()}, "has no evidence index"),
    (["v0.1.0"], {"version": "0.2.0"}, "no section for 0.2.0"),
    (["v0.1.0", "v0.2.0"], {}, "v0.2.0 is released"),
    ([], {"version": "0.1"}, "isn't a version"),
], ids=["markers differ", "a first version of its own", "another section", "no index", "no section", "behind the tag", "no version"])
def test_what_a_pending_release_may_not_be(repo, tags, state, says):
    clone, write = repo
    write()
    for name in tags:
        tag(clone, name)
    write(**state)
    with pytest.raises(Wrong, match=says):
        tool["pending"](clone)


def test_tags_that_cannot_be_read_are_not_taken_for_none(repo, tmp_path):
    clone, write = repo
    write()
    git(clone, "remote", "set-url", "origin", str(tmp_path / "gone"))
    with pytest.raises(Wrong, match="tags can't be read"):
        tool["pending"](clone)


def test_a_complete_release(repo):
    clone, write = repo
    write()
    assert tool["completed"](clone, "v0.1.0") == "v0.1.0 is complete"


@pytest.mark.parametrize("state,name,says", [
    ({}, "v0.2.0", "the tag is v0.2.0"), ({}, "0.1.0", "the tag is 0.1.0"), ({"rows": (DONE, OPEN)}, "v0.1.0", "are open: The removal"),
    ({"section": "0.3.0"}, "v0.1.0", "no section"), ({"rows": ()}, "v0.1.0", "no evidence index"),
], ids=["another tag", "a tag without v", "open evidence", "no section", "no index"])
def test_a_wrong_tag_is_reported(repo, state, name, says):
    clone, write = repo
    write(**state)
    with pytest.raises(Wrong, match=says):
        tool["completed"](clone, name)


def test_a_tag_beside_main_is_reported(repo):
    clone, write = repo
    write()
    git(clone, "commit", "-q", "--allow-empty", "-m", "never merged")
    with pytest.raises(Wrong, match="isn't on main"):
        tool["completed"](clone, "v0.1.0")


def test_both_checks_run_where_the_roadmap_says():
    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    release = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text())
    assert any("check-release.py pending" in (step.get("run") or "") for step in ci["jobs"]["tests"]["steps"])
    assert release[True] == {"push": {"tags": ["v*"]}} and release["permissions"] == {"contents": "read"}
    steps = release["jobs"]["completed"]["steps"]
    assert steps[0]["with"]["fetch-depth"] == 0 and 'completed "$GITHUB_REF_NAME"' in steps[1]["run"]


def test_only_an_organization_owner_may_make_move_or_delete_a_release_tag():
    rule = json.loads((ROOT / "infrastructure/github/rulesets/nostromo/release-tags.json").read_text())
    assert rule["target"] == "tag" and rule["enforcement"] == "active"
    assert rule["conditions"]["ref_name"] == {"include": ["refs/tags/v*"], "exclude": []}
    assert {r["type"] for r in rule["rules"]} == {"creation", "update", "deletion"}
    assert [a["actor_type"] for a in rule["bypass_actors"]] == ["OrganizationAdmin"]
