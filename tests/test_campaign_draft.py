"""Drafting a campaign from a plain-language goal: the registry and presets build the definition."""
import json
import time

import pytest

from runtime.campaigns.core import Broker, Refused, Store
from runtime.campaigns.decisions import verifier
from runtime.campaigns.drafting import PRESETS, draft, render_card
from squadops_standin import CHECK, checked, refuses

NOW = 1793548800.0  # 2026-11-01 16:00 UTC, 11:00 am ET
THREAD = "a" * 64


GOALS_COMMIT = "ae9ad47" + "0" * 33
GOALS_FILE = {"path": "docs/goals.md", "commit": GOALS_COMMIT, "content": "# Goals\n\n1. Readers can find a book.\n"}


def squadops(principal, method, path, body, *, query=None):
    """SquadOps' read of the product's managed clone, at its integrated commit. Like the real client,
    it refuses a query smuggled into the path."""
    if path == CHECK:
        return checked(body)
    assert (principal, method, body) == ("read", "GET", None) and "?" not in path
    if path == "/api/v1/projects/prj-shelfnote/unintegrated-increments":
        return []
    if path == "/api/v1/projects/prj-shelfnote/source-file" and query == {"path": "docs/goals.md"}:
        return dict(GOALS_FILE)
    raise RuntimeError("404")


@pytest.fixture
def broker(tmp_path, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: NOW)
    policy = {"automation_enabled": True, "decision_channels": ["60cf6624-62d1-4c37-9522-f6dbf884fd25"], "public_keys": {}}
    return Broker(Store(tmp_path / "broker.sqlite3"), squadops, policy, verifier(policy, now=lambda: NOW))


GOAL = {"title": "reading status, tags and ratings", "statement": "Work the next items in docs/goals.md",
        "items": ["reading status", "tags", "ratings"]}


def test_a_goal_becomes_a_valid_definition_from_the_registry(broker):
    result = draft(broker, {"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}, NOW)
    definition = result["approval"]["definition"]
    assert definition["project_id"] == "prj-shelfnote"
    # Criterion files sit beside the product's tests (squad-ops #2859); a root one is out of scope.
    assert definition["objective"]["allowed_scope"] == ["backend/**", "tests/**"]
    assert definition["objective"]["target_accepted_increments"] == 3, "the size follows the goal"
    assert definition["policy"]["calibration_profile"] == "campaign-increment-source"
    assert definition["crew"]["paid_dispatches"] == 16 == result["allowance"]["max_dispatches"]
    assert result["allowance"]["cap_microusd"] <= 25000000
    assert result["approval"]["thread"] == THREAD
    assert broker.store.db.execute("SELECT count(*) FROM definitions").fetchone()[0] == 0, "stores nothing"


def test_a_draft_is_put_to_squadopss_check_and_stores_nothing(broker, monkeypatch):
    real, seen = broker.api, []

    def api(principal, method, path, body, **kwargs):
        if path == CHECK:
            seen.append((principal, method, body))
        return real(principal, method, path, body, **kwargs)
    monkeypatch.setattr(broker, "api", api)
    result = draft(broker, {"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}, NOW)
    [(principal, method, body)] = seen
    definition = result["approval"]["definition"]
    assert (principal, method) == ("control", "POST")
    assert (body["project_id"], body["objective"], body["policy"]) == (
        definition["project_id"], definition["objective"], definition["policy"]) and "crew" not in body
    for table in ("definitions", "definition_checks"):
        assert broker.store.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_a_draft_that_squadops_would_refuse_gives_no_card_and_says_why(broker, monkeypatch):
    real = broker.api

    def api(principal, method, path, body, **kwargs):
        if path == CHECK:
            raise refuses("policy.calibration_profile: no profile of that name")
        return real(principal, method, path, body, **kwargs)
    monkeypatch.setattr(broker, "api", api)
    with pytest.raises(Refused, match="SquadOps would refuse this definition: policy.calibration_profile: no profile of that name"):
        draft(broker, {"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}, NOW)


@pytest.mark.parametrize("size", sorted(PRESETS))
def test_every_preset_fits_the_allowance_ceiling(broker, size):
    goal = {**GOAL, "items": [f"item {n}" for n in range(12)]}
    result = draft(broker, {"project": "shelfnote", "goal": goal, "thread": THREAD, "goals_commit": GOALS_COMMIT, "size": size}, NOW)
    increments, hours = PRESETS[size]
    assert result["approval"]["definition"]["objective"]["target_accepted_increments"] == increments
    assert result["allowance"]["cap_microusd"] <= 25000000 and result["allowance"]["max_dispatches"] <= 60
    assert result["approval"]["definition"]["policy"]["max_elapsed_s"] == hours * 3600


def test_the_card_reads_as_a_proposal_without_ids(broker):
    goal = {**GOAL, "items": ["a", "b", "c", "d"]}
    card = draft(broker, {"project": "shelfnote", "goal": goal, "thread": THREAD, "goals_commit": GOALS_COMMIT, "size": "small"}, NOW)["card"]
    assert card.startswith("**ShelfNote campaign 1: reading status, tags and ratings**")
    assert "Reply **approve** to this card to launch" in card and "Left for a later campaign:** d." in card
    assert "crew-shelfnote" not in card and THREAD not in card and "{" not in card
    assert "Approve it by 11:00 am ET, Mon Nov 2" in card
    assert "- **Accepted when:** its own tests pass on the product's runner" in card


def test_names_never_collide_with_an_earlier_definition_or_allowance(broker):
    first = draft(broker, {"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}, NOW)["approval"]["name"]
    broker.store.db.execute("INSERT INTO review_budgets VALUES(?,?)", (first, "{}"))
    broker.store.save()
    second = draft(broker, {"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}, NOW)["approval"]["name"]
    assert first == "crew-shelfnote-20261101-1" and second == "crew-shelfnote-20261101-2"


@pytest.mark.parametrize("args,match", [
    ({"project": "nonesuch", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}, "not in the project registry"),
    ({"project": "../crew/manifest", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}, "registry name"),
    ({"project": "shelfnote", "goal": {"title": "", "statement": "x"}, "thread": THREAD, "goals_commit": GOALS_COMMIT}, "title is required"),
    ({"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT, "size": "huge"}, "small, medium or large"),
    ({"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT, "hours": 12}, "between 1 and 8"),
])
def test_bad_requests_are_refused_in_words(broker, args, match):
    with pytest.raises(Refused, match=match):
        draft(broker, args, NOW)


def test_only_mother_ripley_or_the_owner_can_draft(broker):
    request = {"command": "draft", "args": {"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}}
    assert "card" in broker.handle("mother", request)
    with pytest.raises(Refused, match="belongs to Mother, Ripley or the owner"):
        broker.handle("parker", request)


def test_the_goals_are_read_live_and_the_card_says_which_commit(broker):
    assert rpc_goals(broker) == GOALS_FILE
    card = draft(broker, {"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}, NOW)["card"]
    assert "- **Goals:** from docs/goals.md at ae9ad47." in card


def test_unreadable_goals_refuse_the_draft_with_no_fallback(broker, monkeypatch):
    # 2026-11-01: every draft rebuilt the list from older campaigns, and a stale list launched.
    def down(*args, **kwargs):
        raise RuntimeError("404")
    monkeypatch.setattr(broker, "api", down)
    with pytest.raises(Refused, match="couldn't read ShelfNote's goals .* never draft from an older list"):
        draft(broker, {"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}, NOW)


def test_goals_that_changed_since_they_were_read_refuse_the_draft(broker):
    with pytest.raises(Refused, match="has changed since it was read"):
        draft(broker, {"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": "b" * 40}, NOW)


def test_a_malformed_goals_answer_is_unreadable(broker, monkeypatch):
    monkeypatch.setattr(broker, "api", lambda *a, **k: {"path": "docs/goals.md", "content": "x"})  # no commit
    with pytest.raises(Refused, match="couldn't read"):
        rpc_goals(broker)


def rpc_goals(broker):
    return broker.handle("ripley", {"command": "goals", "args": {"project": "shelfnote"}})


def test_the_crew_can_read_which_squadops_revision_is_live(broker):
    from types import SimpleNamespace
    broker.api = SimpleNamespace(agents=lambda: [
        {"agent_id": "neo", "revision": "1068c094", "deployed_revision": "1068c094", "revision_matches_deploy": True},
        {"agent_id": "nat", "revision": "1068c094", "deployed_revision": "1068c094", "revision_matches_deploy": True}])
    result = broker.handle("ripley", {"command": "squadops-deploy", "args": {}})
    assert result["revision"] == "1068c094" and result["all_match_deploy"] is True
    assert "runtime-API-only change isn't visible" in result["covers"]


HOST = {"host": {"load_one_minute": 0.4, "gpu_utilization_percent": 0.0, "gpu_power_watts": 12.5},
        "engines": [{"engine": "tensorfold", "loaded": ["qwen3.8-27b-tf-nvfp4"]}],
        "box": {"quiet": True, "lease": {"holder": "squad", "expires_at": None}}}


def ready(broker, agents=("online", "online"), **host):
    from types import SimpleNamespace
    broker.api = SimpleNamespace(host=lambda: {**HOST, **host}, agents=lambda: [
        {"agent_id": f"agent-{n}", "runtime_status": status, "lifecycle_state": seen, "revision": "1068c094"}
        for n, (status, seen) in enumerate(a if isinstance(a, tuple) else (a, "READY") for a in agents)])
    return broker.handle("mother", {"command": "squadops-ready", "args": {}})


def test_a_ready_squadops_reads_so_in_one_short_answer(broker):
    result = ready(broker)
    del result["covers"]
    assert result == {"agents": 2, "agents_not_online": [], "every_agent_online": True, "box_quiet": True, "box_held_by": "squad",
                      "box_held_until": None, "models_loaded": [{"engine": "tensorfold", "model": "qwen3.8-27b-tf-nvfp4"}], "engine_loaded": True, "load_one_minute": 0.4, "gpu_utilization_percent": 0.0}


@pytest.mark.parametrize("status,seen", [("degraded", "READY"), ("recovering", "READY"), ("offline", "UNKNOWN"), (None, "READY"),
                                         ("online", "UNKNOWN"), ("online", None),
                                         # The two contradict each other: the first is the outside review's case.
                                         ("online", "CRASHED"), ("online", "BLOCKED"), ("online", "STARTING"), ("online", "STOPPING"),
                                         ("offline", "WORKING"), ("recovering", "WORKING"),
                                         # A state that this doesn't know is never taken for a good one.
                                         ("online", "A_LATER_STATE"), ("online", "ready"), ("online", ""), ("online", ["READY"])])
def test_an_agent_that_takes_no_tasks_is_named(broker, status, seen):
    """After a restart SquadOps's stored "online" outlives a dead agent; its last heartbeat's age does not."""
    result = ready(broker, agents=("online", (status, seen)))
    assert result["every_agent_online"] is False
    assert result["agents_not_online"] == [{"agent_id": "agent-1", "runtime_status": status, "lifecycle_state": seen}]


@pytest.mark.parametrize("seen", ["READY", "WORKING"])
def test_an_agent_is_online_in_the_two_states_that_squadops_calls_so(broker, seen):
    result = ready(broker, agents=("online", ("online", seen)))
    assert result["every_agent_online"] is True and result["agents_not_online"] == []


def test_an_agent_without_a_lifecycle_state_is_named(broker):
    from types import SimpleNamespace
    broker.api = SimpleNamespace(host=lambda: HOST, agents=lambda: [{"agent_id": "agent-0", "runtime_status": "online"}])
    result = broker.handle("mother", {"command": "squadops-ready", "args": {}})
    assert result["every_agent_online"] is False
    assert result["agents_not_online"] == [{"agent_id": "agent-0", "runtime_status": "online", "lifecycle_state": None}]


def test_no_agent_at_all_is_not_ready(broker):
    assert ready(broker, agents=())["every_agent_online"] is False


@pytest.mark.parametrize("engines,loaded", [
    (None, None), ([], []), ([("tensorfold", [])], []), ([("tensorfold", None)], None),
    ([("tensorfold", ["another-model"])], [("tensorfold", "another-model")]),
    ([("ollama", ["qwen3.8-27b-tf-nvfp4"])], [("ollama", "qwen3.8-27b-tf-nvfp4")]),
    ([("tensorfold", ["qwen3.8-27b-tf-nvfp4"]), ("ollama", ["another-model"])],
     [("tensorfold", "qwen3.8-27b-tf-nvfp4"), ("ollama", "another-model")])])
def test_the_engine_is_ready_only_with_the_crews_model_and_no_other(broker, engines, loaded):
    result = ready(broker, engines=engines and [{"engine": e, "loaded": models} for e, models in engines])
    assert result["engine_loaded"] is False
    assert result["models_loaded"] == (loaded and [{"engine": e, "model": m} for e, m in loaded])


def test_a_lease_is_given_with_its_end(broker):
    """SquadOps still lists a lease that has ended."""
    result = ready(broker, box={"quiet": True, "lease": {"holder": "supervisor", "expires_at": "2026-12-24T01:00:00Z"}})
    assert (result["box_held_by"], result["box_held_until"]) == ("supervisor", "2026-12-24T01:00:00Z")


def test_what_squadops_does_not_know_is_null_and_never_quiet(broker):
    result = ready(broker, host={"load_one_minute": None}, box=None)
    assert (result["box_quiet"], result["box_held_by"], result["load_one_minute"], result["gpu_utilization_percent"]) == (None,) * 4


def left_out(broker, monkeypatch, answer):
    """SquadOps's answer on accepted work that the product doesn't have."""
    real = broker.api

    def api(principal, method, path, body, **kwargs):
        if path == "/api/v1/projects/prj-shelfnote/unintegrated-increments":
            assert (principal, method, body, kwargs) == ("read", "GET", None, {})
            if isinstance(answer, Exception):
                raise answer
            return answer
        return real(principal, method, path, body, **kwargs)
    monkeypatch.setattr(broker, "api", api)
    return lambda: draft(broker, {"project": "shelfnote", "goal": GOAL, "thread": THREAD, "goals_commit": GOALS_COMMIT}, NOW)


def increment(campaign="cmp_5", standing="not_contributed", url=None):
    return {"campaign_id": campaign, "campaign_state": "completed", "cycle_id": "cyc_1", "title": "tags", "commit": "f" * 40,
            "standing": standing, "review_url": url}


PULL = "https://github.com/example/shelfnote/pull/7"


@pytest.mark.parametrize("rows,said", [
    # Campaigns 5 and 7: the draft assumed accepted work that was still only on a campaign's branch.
    ([increment(), increment()], "cmp_5 accepted 2 increments, still only on that campaign's branch. Tell"),
    ([increment(standing="contribution_pending", url=PULL)], f"cmp_5 accepted 1 increment, in a pull request that isn't merged: {PULL}. Tell"),
    ([increment(standing="merged_not_synced", url=PULL)], "merged, and SquadOps hasn't synced it yet: "),
    ([increment(standing="contribution_closed", url=PULL)], "closed without a merge: "),
    ([increment(standing="a_later_word")], "cmp_5 accepted 1 increment, not in the product. Tell"),
    ([increment(url="https://example.com/x y")], "still only on that campaign's branch. Tell"),
    ([increment(), increment("cmp_7", "contribution_pending", PULL)], "that campaign's branch; cmp_7 accepted 1 increment, in a pull request"),
])
def test_a_draft_refuses_while_earlier_accepted_work_isnt_in_the_product(broker, monkeypatch, rows, said):
    with pytest.raises(Refused) as refused:
        left_out(broker, monkeypatch, rows)()
    assert str(refused.value).startswith("ShelfNote at ae9ad47 doesn't have earlier campaign work yet. ") and said in str(refused.value)


def test_a_draft_proceeds_once_the_product_has_all_of_it(broker, monkeypatch):
    assert left_out(broker, monkeypatch, [])()["card"]


@pytest.mark.parametrize("answer", [None, {}, {"detail": "no"}, [None], [{}], [{**increment(), "campaign_id": "a b"}],
                                    Refused("SquadOps refused the operation (HTTP 503)"), KeyError("x")])
def test_an_answer_that_cannot_be_read_drafts_nothing(broker, monkeypatch, answer):
    """The stand-in before this left out every campaign that it couldn't read, and drafted."""
    with pytest.raises(Refused, match="doesn't say whether earlier accepted work is in the product"):
        left_out(broker, monkeypatch, answer)()


def test_the_crew_can_read_a_product_file_but_not_outside_it(broker, monkeypatch):
    def api(principal, method, path, body, *, query=None):
        assert "?" not in path
        return {"path": query["path"], "commit": GOALS_COMMIT, "content": "def list_books(): ..."}
    monkeypatch.setattr(broker, "api", api)
    found = broker.handle("dallas", {"command": "source", "args": {"project": "shelfnote", "path": "backend/routes.py"}})
    assert found["content"].startswith("def list_books")
    for bad in ("../etc/passwd", "/etc/passwd", "backend/../../x"):
        with pytest.raises(Refused, match="name a file by its path"):
            broker.handle("dallas", {"command": "source", "args": {"project": "shelfnote", "path": bad}})
    with pytest.raises(Refused, match="drafting roles or the owner"):
        broker.handle("parker", {"command": "source", "args": {"project": "shelfnote", "path": "backend/routes.py"}})


@pytest.mark.parametrize("size,cents", [("small", 1199), ("medium", 2323), ("large", 2500)])
def test_a_drafts_allowance_at_current_prices(broker, size, cents):
    goal = {**GOAL, "items": [f"Item number {n} of the goal." for n in range(8)]}
    result = draft(broker, {"project": "shelfnote", "goal": goal, "thread": THREAD, "goals_commit": GOALS_COMMIT, "size": size}, NOW)
    assert -(-result["allowance"]["cap_microusd"] // 10000) == cents


@pytest.mark.parametrize("size", sorted(PRESETS))
def test_a_draft_still_fits_when_a_price_is_no_longer_trusted(broker, monkeypatch, size):
    # From 2026-11-21, when a promotion ended, until 2026-12-24 every draft of five increments or more
    # was refused: each reservation is doubled then, and medium came to $34.92.
    from runtime.campaigns import review
    monkeypatch.setitem(review.PRICES, "gpt-5.6-sol", {**review.PRICES["gpt-5.6-sol"], "promotional_until": "2026-10-01T00:00:00Z"})
    goal = {**GOAL, "items": [f"Item number {n} of the goal." for n in range(8)]}
    result = draft(broker, {"project": "shelfnote", "goal": goal, "thread": THREAD, "goals_commit": GOALS_COMMIT, "size": size}, NOW)
    assert result["allowance"]["cap_microusd"] <= 25000000
    # The card doesn't promise more reviews than the money is sure to cover: $1.50 is held for each.
    covered = {"small": None, "medium": 16, "large": 16}[size]
    assert ("sure to cover only" in result["card"]) is (covered is not None)
    assert covered is None or f"it's sure to cover only {covered} of them. If it runs out, no more reviews are made and the campaign stops for you." in result["card"]
    assert "Each review is held at twice its price, because a model's price is due for a new check." in result["card"]


@pytest.mark.parametrize("size,covered", [("small", None), ("medium", None), ("large", 33)])
def test_the_card_says_how_many_reviews_the_most_an_allowance_may_be_covers(broker, size, covered):
    goal = {**GOAL, "items": [f"Item number {n} of the goal." for n in range(8)]}
    card = draft(broker, {"project": "shelfnote", "goal": goal, "thread": THREAD, "goals_commit": GOALS_COMMIT, "size": size}, NOW)["card"]
    assert ("the most an allowance may be" in card) is (covered is not None) and "twice its price" not in card
    assert covered is None or f"sure to cover only {covered} of them" in card
