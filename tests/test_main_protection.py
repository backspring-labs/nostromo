"""Nostromo main's ruleset, and the script that proves it (infrastructure/github)."""
import copy
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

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
    (lambda r: rule(r, "required_status_checks")["required_status_checks"][0].pop("integration_id"), "integration_id: None"),
    (lambda r: rule(r, "pull_request")["allowed_merge_methods"].append("squash"), "squash is extra"),
    (lambda r: r["conditions"]["ref_name"]["exclude"].append("refs/heads/main"), "exclude.*extra"),
])
def test_the_readback_reports_every_weakening(change, said):
    assert re.search(said, "\n".join(vp.differences(WANT, _live(change))))


@pytest.mark.parametrize("repo", ["backspring-labs/nostromo", "backspring-labs/squad-ops", "x/protection-lab-2"])
def test_prove_refuses_any_repository_but_a_lab(repo, tmp_path):
    (tmp_path / "gh").write_text(f"#!/bin/sh\necho called >> {tmp_path}/called\n")
    (tmp_path / "gh").chmod(0o755)
    out = subprocess.run([sys.executable, str(SCRIPT), "prove", repo], capture_output=True, text=True,
                         env={"PATH": f"{tmp_path}:/usr/bin:/bin"})
    assert out.returncode != 0 and "refusing" in out.stderr and not (tmp_path / "called").exists()
