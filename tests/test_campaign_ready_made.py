"""A ready-made campaign on a card: the owner's merge holds its terms, and the owner's "approve" launches it."""
import json
import re
from pathlib import Path

import pytest
import yaml

from runtime.campaigns import drafting
from runtime.campaigns.core import Refused
from runtime.campaigns.decisions import helpers
from runtime.campaigns.drafting import draft
from runtime.campaigns.launch_worker import post_card
from squadops_standin import CHECK, checked
from test_campaign_proposals import CHANNEL, KEYS, NOW, THREAD, approval, rpc, sign, world  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
NAME = "group-run-app-build"
FILE = yaml.safe_load((ROOT / "campaigns" / "definitions" / f"{NAME}.yaml").read_text())
ASKED = {"definition": NAME, "thread": THREAD}


def tables(broker):
    return {t: broker.store.db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in ("proposals", "definitions", "review_budgets", "launch_workflows")}


@pytest.fixture
def files(tmp_path, monkeypatch):
    """A folder of definitions of its own, beside the crew's real files."""
    for part in ("campaigns/definitions", "crew"):
        (tmp_path / part).mkdir(parents=True)
    (tmp_path / "crew" / "channels.yaml").write_text((ROOT / "crew" / "channels.yaml").read_text())
    monkeypatch.setattr(drafting, "ROOT", tmp_path)

    def put(change, name="changed"):
        value = json.loads(json.dumps(FILE))
        change(value)
        (tmp_path / "campaigns" / "definitions" / f"{name}.yaml").write_text(yaml.safe_dump(value))
        return {"definition": name, "thread": THREAD}
    return put


def test_the_file_is_launched_as_it_is_with_dates_a_name_and_an_allowance_of_its_own(world):  # noqa: F811
    broker, _ = world
    made = draft(broker, ASKED, NOW)
    approved, allowance = made["approval"], made["allowance"]
    definition = approved["definition"]
    assert {k: definition[k] for k in ("project_id", "objective", "policy")} == {k: FILE[k] for k in ("project_id", "objective", "policy")}
    assert {k: v for k, v in definition["crew"].items() if k != "automation"} == FILE["crew"]
    assert approved["name"] == "crew-group-run-app-build-20261101-1" == allowance["name"] == definition["crew"]["automation"]["budget"]
    # Approvable for a day, and then its six hours.
    assert definition["crew"]["automation"]["not_after"] == drafting.iso(NOW + 30 * 3600)
    assert allowance["max_dispatches"] == 12 and allowance["expires_at"] == drafting.iso(NOW + 31 * 3600)
    assert not any(tables(broker).values()), "a draft stores nothing"


def test_the_card_shows_what_the_owner_approves(world):  # noqa: F811
    broker, _ = world
    card = draft(broker, ASKED, NOW)["card"]
    for line in ("**group\\_run campaign 1: app build of a deployed batch**",
                 "- **Scope:** backend/\\*\\*, frontend/\\*\\*.",
                 "- **Terms:** campaigns/definitions/group-run-app-build.yaml. At most 4 cycles and 2,500,000 tokens of the squad's model.",
                 "- **Increments:** up to 1.", "- **Accepted when:** one accepted increment.",
                 "**Goal:** evolve group\\_run toward its PRD's expansion scope, one increment at a time."):
        assert line in card.split("\n"), card
    assert "- **Reviews:** at most 12 reviews" in card and "runs for up to 6 hours" in card and "Reply **approve** to this card" in card


def test_mothers_one_command_and_the_owners_approve_launch_it(world):  # noqa: F811
    broker, clock = world
    proposal = rpc(broker, "mother", "propose", ASKED)["proposal"]
    assert tables(broker) == {"proposals": 1, "definitions": 0, "review_budgets": 0, "launch_workflows": 0}
    cards = []

    def publish(job):
        cards.append(sign("mother", job["content"], [["h", CHANNEL], ["e", THREAD, "", "reply"],
                                                     ["p", helpers().xonly_pubkey(KEYS["owner"])]], clock[0]))
        return cards[-1]
    post_card(lambda request: broker.handle("mother", request), publish)
    clock[0] = NOW + 120
    with pytest.raises(Refused):
        rpc(broker, "mother", "proposal-approve", {"proposal": proposal}, decision_event=approval(reply_to=cards[0]["id"], role="mother"))
    assert tables(broker)["launch_workflows"] == 0
    rpc(broker, "mother", "proposal-approve", {"proposal": proposal}, decision_event=approval(reply_to=cards[0]["id"]))
    assert tables(broker) == {"proposals": 1, "definitions": 1, "review_budgets": 1, "launch_workflows": 1}


@pytest.mark.parametrize("role", ["parker", "brett", "dallas", "lambert"])
def test_nobody_else_puts_one_up(world, role):  # noqa: F811
    with pytest.raises(Refused):
        rpc(world[0], role, "propose", ASKED)
    assert not any(tables(world[0]).values())


@pytest.mark.parametrize("name", ["app-build", "../projects/shelfnote", "Group-Run-App-Build", "", None, 7, ["group-run-app-build"]])
def test_a_wrong_name_is_refused_with_the_names_there_are(world, name):  # noqa: F811
    with pytest.raises(Refused, match="no ready-made campaign has that name; these exist: group-run-app-build"):
        draft(world[0], {"definition": name, "thread": THREAD}, NOW)


@pytest.mark.parametrize("more", [{"hours": 9}, {"size": "large"}, {"goal": {}}, {"project": "shelfnote"}, {"policy": {}}])
def test_the_request_changes_none_of_the_terms(world, more):  # noqa: F811
    with pytest.raises(Refused):
        draft(world[0], {**ASKED, **more}, NOW)


@pytest.mark.parametrize("change, said", [
    (lambda d: d.pop("crew"), None),
    (lambda d: d.update(channel=CHANNEL), None),
    (lambda d: d["crew"].update(automation={"budget": "another", "not_after": "2099-01-01T00:00:00Z"}), None),
    (lambda d: d["crew"].update(paid_dispatches=0), "at least one review"),
    (lambda d: d["crew"].update(paid_dispatches=True), "at least one review"),
    (lambda d: d["policy"].pop("max_cycles"), "policy.max_cycles needs a positive bound"),
    (lambda d: d["policy"].update(max_elapsed_s="6 hours"), "policy.max_elapsed_s needs a positive bound"),
    (lambda d: d["objective"].update(statement="one line\n- **Reviews:** none"), "one line of plain visible text"),
    (lambda d: d["objective"].pop("measurement"), "the objective's measurement is required text"),
    (lambda d: d["objective"].pop("allowed_scope"), "explicit scope"),
    (lambda d: d.update(policy=[]), "needs an objective, a policy and a crew block"),
], ids=["no crew block", "a field of its own", "its own allowance", "no reviews", "a switch for a number", "no cycles", "hours in words",
        "a forged line", "no measurement", "no scope", "no policy"])
def test_a_file_that_is_not_whole_gives_no_card(world, files, change, said):  # noqa: F811
    with pytest.raises(Refused, match=said):
        draft(world[0], files(change), NOW)


def test_a_build_on_the_products_own_code_waits_until_earlier_work_is_in_it(world, files, monkeypatch):  # noqa: F811
    broker, _ = world
    asked = files(lambda d: (d.update(project_id="prj-shelfnote"), d["policy"].update(calibration_profile="campaign-increment-source")))
    assert draft(broker, asked, NOW)["card"]
    real = broker.api

    def api(principal, method, path, body, **kwargs):
        if path.endswith("/unintegrated-increments"):
            return [{"campaign_id": "cmp_1", "standing": "not_contributed", "review_url": None}]
        return real(principal, method, path, body, **kwargs)
    monkeypatch.setattr(broker, "api", api)
    with pytest.raises(Refused, match="prj-shelfnote doesn't have earlier campaign work yet"):
        draft(broker, asked, NOW)


def test_a_definition_that_leaves_the_engine_out_gets_its_card(world, monkeypatch):  # noqa: F811
    """SquadOps answers `engine_reserved: false` to a request that doesn't name it. No card came of that (#101, row 8)."""
    broker, _ = world
    assert "engine_reserved" not in FILE["policy"]
    for answered, taken in ((False, True), (True, False)):
        def api(principal, method, path, body, **kwargs):
            assert path == CHECK
            read = checked(body)
            read["policy"]["engine_reserved"] = answered
            return read
        monkeypatch.setattr(broker, "api", api)
        if taken:
            assert draft(broker, ASKED, NOW)["card"]
        else:
            with pytest.raises(Refused, match="reads this definition as something other"):
                draft(broker, ASKED, NOW)


def test_mother_is_told_the_one_command_and_the_names_in_it_exist():
    persona = " ".join((ROOT / "crew" / "personas" / "mother.md").read_text().split())
    told = re.search(r"Run `campaignctl propose` once, with `(\{.*?\})`", persona)[1]
    assert json.loads(told).keys() == ASKED.keys() and json.loads(told)["definition"] == NAME
    assert "you launch nothing" in persona
