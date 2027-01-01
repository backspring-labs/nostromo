"""Lambert's role is written in eight places, and the constitution wins over a persona. They have to say the same (D-N26, #140)."""
import re
from pathlib import Path

import yaml

from runtime.campaigns.deploys import ASKS
from runtime.campaigns.host import LOCAL_ROLES

ROOT = Path(__file__).resolve().parents[1]
SPARK = ROOT / "infrastructure/spark"


def read(path):
    return " ".join((ROOT / path).read_text().split())


AGENTS = yaml.safe_load((ROOT / "crew/manifest.yaml").read_text())["agents"]
CAPABILITIES = yaml.safe_load((ROOT / "crew/capabilities.yaml").read_text())["capabilities"]
CONSTITUTION, PERSONA, PROMPT = read("instructions.md"), read("crew/personas/lambert.md"), read("crew/prompts/base-lambert.md")


def test_every_text_gives_the_deploy_request_to_the_role_the_broker_takes_it_from():
    assert ASKS == {"deploy-request": "lambert", "deploy-verify": "brett", "deploy-rollback": "mother"}
    assert CAPABILITIES["deployment_execution"] == "lambert"
    assert "Lambert prepares SquadOps's releases and requests the deployments that the owner has authorized" in CONSTITUTION
    assert "Brett requests its verification, and Mother a rollback" in CONSTITUTION
    assert "you request its deploy through the broker" in PERSONA and "`campaignctl deploy-request`" in PROMPT
    assert "`campaignctl deploy-verify`" in read("crew/personas/brett.md")
    assert "- `deploy-rollback` `" in read("crew/personas/mother.md")
    row, = re.findall(r"\| lambert \|[^|]*\|", read("crew/personas/mother.md"))
    assert "Requests the deploys the owner authorized" in row and "Never verifies, never develops" in row
    runbook = read("docs/runbooks/campaign-control.md")
    for command, role in ASKS.items():
        assert f"| {role.capitalize()} | `{command}` |" in runbook


def test_brett_asks_for_a_verification_only_of_what_waits_for_one():
    """The outside review of 2027-01-01: he was told to ask for it after a failure too. SquadOps refuses that, he stops at a
    refusal, and Mother never hears of the failure."""
    text = (ROOT / "crew/personas/brett.md").read_text()
    section = text[text.index("## Verifying a deployment"):]
    section = section[:section.index("\n## ")]
    cases = dict(re.findall(r"^- \*\*(.+?):\*\* ((?:.|\n(?!- ))+)", section, re.M))
    assert set(cases) == {"It waits for verification", "The verification doesn't match", "The deploy failed", "A rollback failed"}
    assert [case for case, told in cases.items() if "deploy-verify" in told] == ["It waits for verification"]
    assert "`campaignctl deploy-record`" in cases["The deploy failed"] and "tell Mother" in " ".join(cases["The deploy failed"].split())
    assert "tell Mother" in cases["The verification doesn't match"] and "the owner's" in cases["A rollback failed"]


def test_she_is_started_only_after_the_plans_checks():
    runbook = (ROOT / "docs/runbooks/campaign-control.md").read_text()
    steps = runbook[runbook.index("### Starting Lambert"):runbook.index("## The refusal tests of an exercise")]
    order = ["tensorfold.key", "verify-role-isolation.sh", "campaignctl deploy-verify", "campaignctl deploy-rollback",
             "campaignctl deploy-request", 'install-units.sh" lambert', "in Buzz Desktop"]
    found = [steps.index(part) for part in order]
    assert found == sorted(found) and "stop: she isn't started" in " ".join(steps.split())


def test_nothing_still_describes_the_old_role():
    for path in ("instructions.md", "README.md", "crew/personas/lambert.md", "crew/personas/mother.md", "crew/prompts/base-lambert.md",
                 "crew/manifest.yaml", "crew/capabilities.yaml", ".plugin/plugin.json"):
        for old in ("Navigator", "navigation:", "bounded engineering", "gemini", "subscription has usage limits"):
            assert old.lower() not in read(path).lower(), (path, old)


def test_what_she_runs_on_is_what_brett_runs_on_and_costs_nothing():
    same = ("harness", "provider", "model", "model_label", "budget_profile", "max_rounds", "max_turn_duration", "session_policy",
            "max_turns_per_session", "idle_pool_sleep_s")
    assert {k: AGENTS["lambert"][k] for k in same} == {k: AGENTS["brett"][k] for k in same}
    assert AGENTS["lambert"]["budget_profile"] == "local"


def test_she_has_no_github_identity_while_her_texts_say_so():
    # Step 2 (plan §2.14) changes all of them together.
    assert "github" not in AGENTS["lambert"] and "github_identity" not in AGENTS["lambert"]
    assert "You have no GitHub identity yet" in PERSONA and "you change nothing in any repository" in PROMPT


def test_a_counted_campaign_stops_every_role_on_the_local_model():
    local = {role for role, a in AGENTS.items() if a["provider"] in ("tensorfold", "ollama")}
    assert set(LOCAL_ROLES) == local
    names = ", ".join(role.capitalize() for role in LOCAL_ROLES[:-1]) + " and " + LOCAL_ROLES[-1].capitalize()
    assert f"{names} use local inference only" in CONSTITUTION
    rule = (SPARK / "systemd/50-nostromo-campaign-window.rules").read_text()
    assert set(re.findall(r'"nostromo@(\w+)\.service"', rule)) == local
    assert f"for role in {' '.join(LOCAL_ROLES)}; do" in (SPARK / "bin/install-campaign-control.sh").read_text()
