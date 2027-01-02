"""Lambert's role is written in eight places, and the constitution wins over a persona. They have to say the same (D-N26, #140)."""
import io
import re
import subprocess
from pathlib import Path

import pytest
import yaml

from runtime.campaigns.deploys import ASKS
from runtime.campaigns.host import LOCAL_ROLES
from runtime.campaigns.watch import deploy_notice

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
    assert "campaignctl deploy-record`" in cases["The deploy failed"] and "tell Mother" in " ".join(cases["The deploy failed"].split())
    assert "tell Mother" in cases["The verification doesn't match"] and "the owner's" in cases["A rollback failed"]


def test_she_is_started_only_after_the_plans_checks():
    runbook = (ROOT / "docs/runbooks/campaign-control.md").read_text()
    steps = runbook[runbook.index("### Starting Lambert"):runbook.index("## The refusal tests of an exercise")]
    order = ["label `nostromo-lambert`", "tensorfold.key", "verify-role-isolation.sh", "campaignctl deploy-verify",
             "campaignctl deploy-rollback", "campaignctl deploy-request", "rollout.sh mother brett", 'install-units.sh" lambert',
             "`#squadops-dev`, where deployments are asked for", "sync-profiles.sh lambert"]
    found = [steps.index(part) for part in order]
    assert found == sorted(found) and "stop: she isn't started" in " ".join(steps.split())


def sentences(text, name="Lambert"):
    return [s for s in re.split(r"(?<=[.!?]) |\| | - ", text) if name in s]


def test_no_text_gives_her_what_isnt_hers():
    """The review of 2027-01-01 planted eight such lines, and no test saw one. So what is said of her is held word for word:
    whoever changes her role changes it here too."""
    about = " ".join((ROOT / "instructions.md").read_text().split("\n- Lambert prepares ")[1].split("\n")[0].split())
    assert "Lambert prepares " + about == (
        "Lambert prepares SquadOps's releases and requests the deployments that the owner has authorized. Lambert does not develop, "
        "does not verify a deployment, and does not decide that something is ready. Brett requests its verification, and Mother a rollback.")
    assert len(sentences(CONSTITUTION)) == 5, sentences(CONSTITUTION)  # those two, the two on local models, and "within their capabilities"
    assert [line.strip() for line in (ROOT / "GOVERNANCE.md").read_text().split("\n") if "Lambert" in line and "eploy" in line] == [
        "| Deploy SquadOps | The owner authorizes each revision. A lane requests it today; then Lambert, with Brett requesting its "
        "verification and Mother a rollback. | SquadOps's deploy service, and the broker's commands (#128) | Documented | Plan §2.7. "
        "Raised once the crew has shown a failed deploy, a rollback and a recovery. |"]
    assert [line.split("|")[2].strip() for line in (ROOT / "README.md").read_text().split("\n") if line.startswith("| Lambert |")] == [
        "SquadOps's release and deployment engineer; no GitHub identity yet"]
    assert {k: v for k, v in CAPABILITIES.items() if "deploy" in k or v == "lambert"} == {
        "release_engineering": "lambert", "deployment_execution": "lambert"}
    persona = (ROOT / "crew/personas/lambert.md").read_text()
    owns, doesnt = (persona[persona.index(a):persona.index(b)] for a, b in (("## What you own", "## What you do not own"),
                                                                            ("## What you do not own", "## For now")))
    assert re.findall(r"^- \*\*(.+?)\*\*", owns, re.M) == ["Deployments of SquadOps.", "Release notes and the CHANGELOG,", "The mechanics of a release,"]
    for line in ("**Whether to deploy or to release.** The owner authorizes each one.", "You never verify what you asked for.",
                 "**A rollback.** Mother requests it.", "**Development.** Parker's"):
        assert line in " ".join(doesnt.split())
    assert not re.search(r"\byou (?:may )?(?:verify|authorize|roll back|decide)", PERSONA + PROMPT, re.I)


@pytest.mark.parametrize("role", AGENTS)
def test_no_role_is_told_to_ask_for_another_ones_act(role):
    told = read(f"crew/personas/{role}.md") + read(f"crew/prompts/base-{role}.md")
    assert {c for c in ASKS if c in told} == {c for c, whose in ASKS.items() if whose == role}


def test_each_of_the_three_is_told_how_to_sign():
    """Mother looks a command up with grep, and found only the unsigned refusal tests of "Starting Lambert"."""
    for path in ("crew/personas/mother.md", "crew/personas/brett.md", "crew/prompts/base-lambert.md"):
        text = read(path)
        for step in ("It takes your signature", "--request-id", "--explain", "the line that it prints, unchanged", "--decision", "event id"):
            assert step in text, (path, step)
    assert "in `#squadops-dev`" in PROMPT


def test_the_commands_in_the_texts_get_as_far_as_the_broker(monkeypatch, capsys):
    """`campaignctl deploy-current` with nothing on stdin failed as if the broker were away."""
    from runtime.campaigns import cli
    sent = []
    monkeypatch.setattr(cli, "call", lambda request, path: sent.append(request) or {"ok": True})
    for path in ("crew/prompts/base-lambert.md", "crew/personas/brett.md"):
        found = re.findall(r"`echo '([^']*)' \| campaignctl ([a-z-]+)([^`]*)`", (ROOT / path).read_text())
        assert found, path
        for body, command, flags in found:
            monkeypatch.setattr("sys.stdin", io.StringIO(body))
            monkeypatch.setattr("sys.argv", ["campaignctl", command, *flags.split()])
            assert cli.main() == 0, (path, command)
            assert command in capsys.readouterr().out or sent[-1]["command"] == command
    bare = re.findall(r"(?<!\| )campaignctl deploy-(?:current|record)\b", PROMPT + read("crew/personas/brett.md"))
    assert bare == []


def test_the_section_that_she_is_sent_to_is_there():
    script, = re.findall(r"`sed -n '([^']+)' /usr/local/share/nostromo/campaign-control.md`", PROMPT)
    section = subprocess.run(["sed", "-n", script, str(ROOT / "docs/runbooks/campaign-control.md")], capture_output=True, text=True).stdout
    assert section.startswith("## Deploying SquadOps") and "Each of the three acts is signed" in section and len(section) < 9000


def test_a_late_refusal_doesnt_tell_her_to_try_again():
    item = {"action": "deploy", "revision": "a" * 40, "record": "dpl_000000000000"}
    _, text, whom = deploy_notice(item, {"state": "refused", "said": "a model is missing"}, {})
    assert whom == "lambert" and "again" not in text and "from whom" in text


def test_her_key_is_her_own():
    runbook = (ROOT / "docs/runbooks/campaign-control.md").read_text()
    step = runbook[runbook.index("1. **A key of her own"):runbook.index("2. **The isolation of every account")]
    assert "~brett" not in step and "three different sums" in step


def test_she_is_listed_where_she_answers():
    channels = {c["name"]: c["members"] for c in yaml.safe_load((ROOT / "crew/channels.yaml").read_text())["channels"]}
    assert [name for name, members in channels.items() if "lambert" in members] == ["nostromo", "squadops-dev"]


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
