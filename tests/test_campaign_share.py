"""The month's money for Campaigns (runtime/campaigns/share.py), at the real broker and over a real spend record.

The clock stands at 25 October 2026. Money is in millionths of a dollar."""
import contextlib
import importlib.machinery
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml
from test_campaign_automation import DECISION, NOW, REVIEW, finish, proof, rpc, world  # noqa: F401 (world is a fixture)

from runtime.budget.spent import month_start
from runtime.campaigns import share
from runtime.campaigns.core import Refused, Store, canonical
from runtime.campaigns.review import reservation_microusd, timestamp
from runtime.campaigns.share import FIRST, Share, split
from runtime.campaigns.worker import WorkerFailure, run

ROOT = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("spend_record_for_share", str(ROOT / "infrastructure/spark/bin/spend-record"))
_spec = importlib.util.spec_from_loader("spend_record_for_share", _loader)
sr = importlib.util.module_from_spec(_spec)
_loader.exec_module(sr)

DOLLAR = 1_000_000
KEPT = 6 * DOLLAR  # protected_usd of both, in crew/budgets.yaml
MONTH = {role: its["amount_usd"] for role, its in yaml.safe_load((ROOT / "crew/budgets.yaml").read_text())["profiles"].items() if "amount_usd" in its}
LARGEST = reservation_microusd(NOW)
# What the providers answer: 10,000 tokens in and 1,000 out.
USAGE = {"ripley": {"input_tokens": 10000, "output_tokens": 1000}, "dallas": {"input_tokens": 10000, "output_tokens": 1000}}
COST = {"ripley": 80_000, "dallas": 60_000}  # at $5 and $30, and at $4 and $20, for a million


class Record:
    """The spend record of the two, as spend-record writes it."""
    def __init__(self, folder):
        self.folder, self.calls = folder, 0
        for role in ("ripley", "dallas"):
            (folder / role).mkdir(parents=True)
            self.read(role)

    def do(self, role, sql, args=()):
        db = sr.connect(self.folder / role / "calls.sqlite3")
        with db:
            db.execute(sql, args)
        db.close()

    def read(self, role, when=NOW):
        self.do(role, "INSERT OR REPLACE INTO reading VALUES(1,?)", (when,))

    def spends(self, role, usd, review=None):
        """A turn, or the review that this job was."""
        self.calls += 1
        self.do(role, "INSERT INTO calls VALUES(?,?,?,'m',10000,0,0,0,1000,0,NULL,NULL,1,?,NULL)",
                (f"review:{review}" if review else f"k{self.calls}", NOW - 60, "review" if review else "turn", usd))


@pytest.fixture(autouse=True)
def record(tmp_path, monkeypatch):
    found = Record(tmp_path / "spend")
    monkeypatch.setattr("runtime.budget.spent.STATE", found.folder)
    return found


def called(store, role, reserved, usage=None, claimed=NOW - 60, state=None):
    """A review call of another Campaign that was let go."""
    if not store.db.execute("SELECT 1 FROM campaigns WHERE id='cmp_other'").fetchone():
        store.db.execute("INSERT INTO definitions(name,body,sha,inference_mode) VALUES('other',?,'s','shared')",
                         (canonical({"definition": {"crew": {"automation": {"budget": "other", "not_after": "2026-10-25T03:00:00Z"}}}}),))
        store.db.execute("INSERT INTO campaigns VALUES('cmp_other','other','channel','other','mother')")
    n = store.db.execute("SELECT count(*) FROM review_jobs").fetchone()[0]
    store.db.execute("INSERT INTO review_jobs(id,campaign,role,kind,state,payload,reserved,claimed,usage) VALUES(?,'cmp_other',?,'decision',?,'{}',?,?,?)",
                     (f"job_other_{n}", role, state or ("done" if usage else "uncertain"), reserved, claimed, usage if usage is None or type(usage) is str else canonical(usage)))
    store.save()


def left(store, role, now=NOW):
    return Share(store.db, now).left(role)


# ---- what the month has used ---------------------------------------------------------------------

@pytest.mark.parametrize("role", ["ripley", "dallas"])
def test_an_answered_call_counts_at_what_it_cost_and_any_other_at_its_whole_reservation(world, role):
    _, _, store = world
    assert left(store, role) == KEPT
    called(store, role, 500_000, USAGE[role])
    assert left(store, role) == KEPT - COST[role]
    called(store, role, 500_000)
    assert left(store, role) == KEPT - COST[role] - 500_000
    called(store, role, 0)  # queued or cancelled, and never let go
    assert left(store, role) == KEPT - COST[role] - 500_000


@pytest.mark.parametrize("usage", ["{}", "null", "not json", "[]", '{"input_tokens":0,"output_tokens":0}', '{"output_tokens":100}', '{"input_tokens":100}',
                                   '{"input_tokens":-5,"output_tokens":10}', '{"input_tokens":"many","output_tokens":10}',
                                   '{"input_tokens":10,"input_tokens_details":{"cached_tokens":5000},"output_tokens":10}'])
def test_an_answer_that_does_not_say_what_it_used_counts_at_its_reservation(world, usage):
    _, _, store = world
    called(store, "ripley", 500_000, usage)
    assert left(store, "ripley") == KEPT - 500_000


def test_an_answer_that_cost_more_than_its_reservation_counts_in_full(world):
    _, _, store = world
    called(store, "ripley", 50_000, USAGE["ripley"])
    assert left(store, "ripley") == KEPT - COST["ripley"]


def test_the_cost_is_the_one_that_the_spend_record_keeps(world, record):
    _, _, store = world
    prices = yaml.safe_load((ROOT / "crew/prices.yaml").read_text())["models"]
    for role, model, usage in (("ripley", "gpt-5.6-sol", {"input_tokens": 9000, "input_tokens_details": {"cached_tokens": 4000, "cache_write_tokens": 1000}, "output_tokens": 700}),
                               ("dallas", "claude-opus-5-5", {"input_tokens": 3000, "cache_read_input_tokens": 4000, "cache_creation_input_tokens": 2000, "output_tokens": 700, "inference_geo": "us"})):
        called(store, role, 500_000, usage)
        db = sr.connect(record.folder / role / "calls.sqlite3")
        with db:
            sr.keep(db, prices, "review:x", NOW, "review", sr.observed({"model": model, "usage": usage}))
        [usd] = db.execute("SELECT usd FROM calls WHERE kind='review'").fetchone()
        db.close()
        assert usd > 0 and KEPT - left(store, role) == pytest.approx(usd * DOLLAR, abs=1)


def test_a_new_month_starts_with_the_whole_share_when_the_providers_month_does(world):
    _, _, store = world
    first = timestamp("2026-11-01T00:00:00Z")
    called(store, "ripley", 400_000, claimed=first - 1)
    called(store, "ripley", 300_000, claimed=first)
    assert month_start(first) == first
    assert left(store, "ripley", first - 1) == KEPT - 700_000  # both are in or after October's first moment
    assert left(store, "ripley", first) == KEPT - 300_000


# ---- each call, before it is let go ---------------------------------------------------------------

def leave(store, role, amount):
    called(store, role, left(store, role) - amount)
    assert left(store, role) == amount


def job(store, kind):
    return dict(store.db.execute("SELECT * FROM review_jobs WHERE campaign='cmp_test' AND kind=?", (kind,)).fetchone())


def size(store, kind):
    return reservation_microusd(NOW, len(canonical(json.loads(job(store, kind)["payload"])["body"]).encode()))


def to(broker, api, step):
    """Bring the Campaign to where the call of this kind is next. Whose it is."""
    rpc(broker, "mother", "advance", {"campaign": "cmp_test"})
    if step == "review":
        finish(broker, rpc(broker, "ripley", "review-claim"), DECISION)
    if step == "analysis":
        broker.store.db.execute("DELETE FROM review_jobs WHERE campaign='cmp_test'")
        api.campaign["state"] = "completed"
        rpc(broker, "mother", "advance", {"campaign": "cmp_test"})
    return "dallas" if step == "review" else "ripley"


@pytest.mark.parametrize("step,who", [("decision", "ripley"), ("decision", "dallas"), ("review", "dallas"), ("review", "ripley"), ("analysis", "ripley")])
@pytest.mark.parametrize("bound", ["the share", "the whole month"])
@pytest.mark.parametrize("enough", [True, False])
def test_a_call_is_let_go_only_if_the_month_holds_it_and_what_has_to_follow(world, record, step, who, bound, enough):
    """A ruling needs its own call, the closing analysis, and Dallas's check of it. A check needs its own and the
    closing analysis. The closing analysis needs its own. One millionth less, and nothing is let go."""
    broker, api, store = world
    caller = to(broker, api, step)
    need = {("decision", "ripley"): lambda: size(store, "decision") + LARGEST, ("decision", "dallas"): lambda: LARGEST,
            ("review", "dallas"): lambda: size(store, "review"), ("review", "ripley"): lambda: LARGEST,
            ("analysis", "ripley"): lambda: size(store, "analysis")}[step, who]()
    if bound == "the share":
        leave(store, who, need - (not enough))
    else:
        record.spends(who, (Share(store.db, NOW).month(who) - need + (not enough)) / DOLLAR)
        assert Share(store.db, NOW).month(who) == need - (not enough) < left(store, who)
    claimed = rpc(broker, caller, "review-claim")
    control = store.db.execute("SELECT state,reason FROM automation WHERE campaign='cmp_test'").fetchone()
    if enough:
        assert claimed["kind"] == step and job(store, step)["reserved"] == size(store, step) and control["state"] == "active"
    else:
        assert claimed is None and job(store, step)["reserved"] == 0 and job(store, step)["state"] == "cancelled"
        assert control["state"] == "parked" and control["reason"].startswith(f"this month's money for campaigns is used up: {who.capitalize()} has $")
        assert control["reason"].endswith("so no review was made") and (" left of the whole month and " in control["reason"]) == (bound == "the whole month")


@pytest.mark.parametrize("spender", ["ripley", "dallas"])
def test_a_role_that_has_spent_its_month_gets_no_ruling_begun_although_the_share_is_unused(world, record, spender):
    """The outside review's two cases of 27 December 2026: all but a cent, by Ripley, or by Dallas, who has to check it."""
    broker, api, store = world
    to(broker, api, "decision")
    record.spends(spender, MONTH[spender] - 0.01)
    assert left(store, spender) == KEPT
    assert rpc(broker, "ripley", "review-claim") is None and job(store, "decision")["reserved"] == 0
    assert f"{spender.capitalize()} has $0.0{'0' if spender == 'ripley' else '1'} left of the whole month" in store.db.execute("SELECT reason FROM automation").fetchone()[0]


def test_a_call_counts_once_in_the_month_before_and_after_it_is_recorded(world, record):
    _, _, store = world
    month = lambda role: Share(store.db, NOW).month(role)  # noqa: E731
    whole = (MONTH["ripley"] - 3) * DOLLAR  # less the recovery allowance
    assert (month("ripley"), month("dallas")) == (whole, 25 * DOLLAR)
    called(store, "ripley", 500_000, USAGE["ripley"])
    called(store, "ripley", 500_000)  # nobody can say what it cost
    assert month("ripley") == whole - COST["ripley"] - 500_000
    record.spends("ripley", 0.08, review="job_other_0")
    assert month("ripley") == whole - COST["ripley"] - 500_000
    record.spends("ripley", 0.31, review="job_other_1")  # its log came later, and says it
    assert month("ripley") == whole - COST["ripley"] - 310_000
    record.spends("ripley", 1, review="job_of_a_store_that_was_replaced")
    assert month("ripley") == whole - DOLLAR - COST["ripley"] - 310_000


def answers(broker, record, home, role, result, usage, published=True):
    """The role's worker makes its call and keeps the answer, and then spend-record reads that. If Buzz doesn't take
    the answer, the broker never learns what it used."""
    kept = home / ".local/state/nostromo-reviews"
    kept.mkdir(parents=True)

    def persist(jid, answer):
        (kept / f"{jid}.json").write_text(canonical(answer))
        os.utime(kept / f"{jid}.json", (NOW, NOW))

    def refused(*_):
        raise WorkerFailure("buzz_publication", "BuzzRelayError")
    with contextlib.nullcontext() if published else pytest.raises(WorkerFailure):
        run(role, lambda request: broker.handle(role, request), lambda *_: (result, usage), proof if published else refused, persist)
    before = Share(broker.store.db, NOW).month(role)
    assert sr.record(role, home, NOW, record.folder) == 1
    return before, Share(broker.store.db, NOW).month(role)


CACHED = {"cache_read_input_tokens": 10000, "output_tokens": 1000}  # Dallas's: what was read from the cache, and not what was new


@pytest.mark.parametrize("published", [True, False], ids=["published", "not published"])
@pytest.mark.parametrize("role,usage,whole", [
    *[(role, usage, False) for role in ("ripley", "dallas") for usage in ({}, {"output_tokens": 1000}, {"input_tokens": 10000}, {"input_tokens": 0, "output_tokens": 1000})],
    ("ripley", {"input_tokens_details": {"cached_tokens": 10000}, "output_tokens": 1000}, False), ("dallas", CACHED, False),
    ("dallas", {**CACHED, "input_tokens": 0}, True), ("ripley", USAGE["ripley"], True), ("dallas", USAGE["dallas"], True)])
def test_an_answer_that_does_not_say_all_that_it_used_keeps_its_reservation_when_it_is_recorded(world, record, tmp_path, role, usage, whole, published):
    broker, api, store = world
    step = "decision" if role == "ripley" else "review"
    to(broker, api, step)
    room = Share(store.db, NOW).month(role)
    before, after = answers(broker, record, tmp_path / "home", role, DECISION if role == "ripley" else REVIEW, usage, published)
    cost = 22_000 if "cache_read_input_tokens" in usage else COST[role]
    assert room - before == (cost if whole and published else size(store, step))
    assert room - after == pytest.approx(cost if whole else size(store, step), abs=1)


@pytest.mark.parametrize("usage,goes_on", [({}, False), ({"output_tokens": 1000}, False), (USAGE["ripley"], True)], ids=["nothing", "output alone", "all of it"])
def test_no_check_is_let_go_on_money_that_an_unknown_cost_may_have_used(world, record, tmp_path, usage, goes_on):
    """The outside review's second case of 27 December 2026: all but $3.90 spent on other things, and a ruling whose answer didn't say what it used."""
    broker, api, store = world
    to(broker, api, "decision")
    answers(broker, record, tmp_path / "home", "ripley", DECISION, usage)
    record.spends("ripley", MONTH["ripley"] - 3.90)
    assert (rpc(broker, "dallas", "review-claim") is not None) == goes_on
    if not goes_on:
        assert "Ripley has $0.56 left of the whole month and the next step can need $0.75" in store.db.execute("SELECT reason FROM automation").fetchone()[0]


@pytest.mark.parametrize("usage,admitted", [(CACHED, False), (USAGE["dallas"], True)], ids=["cached input alone", "all of it"])
def test_no_campaign_starts_on_money_that_an_unpublished_check_may_have_used(world, record, tmp_path, usage, admitted):
    """The outside review's third case of 27 December 2026: $23.40 of other spending, and a check that Buzz didn't take."""
    broker, api, store = world
    to(broker, api, "review")
    record.spends("dallas", 23.40)
    answers(broker, record, tmp_path / "home", "dallas", REVIEW, usage, published=False)
    if admitted:
        assert Share(store.db, NOW).admits(6) == 6
    else:
        with pytest.raises(Refused, match=r"^Dallas has \$1\.2\d left for campaigns this month, .* can need \$1\.50$"):
            Share(store.db, NOW).admits(6)


def test_a_call_that_is_recorded_during_the_reading_still_counts(world, record, monkeypatch):
    """spend-record is another program, and it can write between any two of the reader's statements."""
    _, _, store = world
    called(store, "ripley", 500_000, USAGE["ripley"])
    connect, at, statements = sqlite3.connect, 0, 1

    class Reader:
        def __init__(self, db):
            self.db, self.close = db, db.close

        def execute(self, *args):
            nonlocal statements
            if statements == at:
                other = connect(record.folder / "ripley/calls.sqlite3", timeout=0)
                try:
                    with other:
                        other.execute("INSERT INTO calls VALUES('review:job_other_0',?,'review','m',10000,0,0,0,1000,0,NULL,NULL,1,0.08,NULL)", (NOW,))
                except sqlite3.OperationalError:
                    pass  # it waits until the reader is done
                other.close()
            statements += 1
            return self.db.execute(*args)
    while at < statements:
        record.do("ripley", "DELETE FROM calls")
        statements = 0
        monkeypatch.setattr("runtime.budget.spent.sqlite3.connect", lambda *args, **kwargs: Reader(connect(*args, **kwargs)))
        month = Share(store.db, NOW).month("ripley")
        monkeypatch.setattr("runtime.budget.spent.sqlite3.connect", connect)
        assert month == (MONTH["ripley"] - 3) * DOLLAR - COST["ripley"], f"written before statement {at}"
        at += 1
    assert at > 4


def test_the_reason_never_says_that_there_is_as_much_left_as_is_needed(world):
    broker, api, store = world
    to(broker, api, "decision")
    leave(store, "dallas", LARGEST - 1)  # $0.749055 of $0.749056
    rpc(broker, "ripley", "review-claim")
    reason = store.db.execute("SELECT reason FROM automation WHERE campaign='cmp_test'").fetchone()[0]
    assert "Dallas has $0.74 left and the next step can need $0.75" in reason


@pytest.mark.parametrize("who", ["ripley", "dallas"])
@pytest.mark.parametrize("again", [True, False])
def test_a_running_campaign_waits_ten_minutes_for_a_spend_record_that_is_not_current(world, record, monkeypatch, who, again):
    """One bad reading is made good by the next, five minutes later. After that the owner is told."""
    broker, api, store = world
    to(broker, api, "decision")
    for role in ("ripley", "dallas"):
        record.read(role, when=NOW + 700)
    record.do(who, "INSERT INTO failure VALUES(1,?,'a damaged line')", (NOW,))
    clock = [NOW]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    for clock[0] in (NOW + 701, NOW + 1300):
        assert rpc(broker, "ripley", "review-claim") is None and job(store, "decision")["state"] == "queued" and api.campaign["state"] != "paused"
    if again:
        record.do(who, "DELETE FROM failure")
        assert rpc(broker, "ripley", "review-claim")["kind"] == "decision" and not store.db.execute("SELECT 1 FROM away").fetchone()
        return
    clock[0] = NOW + 1301
    assert rpc(broker, "ripley", "review-claim") is None and job(store, "decision")["reserved"] == 0 and api.campaign["state"] == "paused"
    assert store.db.execute("SELECT state,reason FROM automation").fetchone()[:] == (
        "parked", f"what {who.capitalize()} has spent this month isn't known, so no review was made. `crewctl spend` says why")


def test_the_owner_is_told_why_and_the_campaign_waits(world):
    from runtime.campaigns.watch import notice
    broker, api, store = world
    to(broker, api, "decision")
    leave(store, "ripley", 100_000)
    rpc(broker, "ripley", "review-claim")
    assert api.campaign["state"] == "paused"
    packet = rpc(broker, "mother", "packet", {"campaign": "cmp_test"})
    assert "This month's money for campaigns is used up: Ripley has $0.10 left" in str(notice(packet, "ShelfNote campaign 2"))
    card = json.loads(store.db.execute("SELECT body FROM decision_cards").fetchone()[0])
    assert "this month's money for campaigns is used up" in card["content"]


# ---- a Campaign, before it is started ---------------------------------------------------------------

def test_the_calls_of_one_increment_fall_to_the_two_as_the_gates_ask():
    # Two gates, each ruled and checked, one revision, and the closing analysis.
    assert FIRST == 6 and split(FIRST) == {"ripley": 4, "dallas": 2}
    assert split(1) == {"ripley": 1, "dallas": 0} and split(3) == {"ripley": 2, "dallas": 1} and split(16) == {"ripley": 9, "dallas": 7}
    assert all(sum(split(n).values()) == n for n in range(1, 61))


@pytest.mark.parametrize("role,need", [("ripley", 4), ("dallas", 2)])
def test_a_campaign_is_admitted_only_if_its_first_increment_and_closing_are_sure(world, role, need):
    _, _, store = world
    leave(store, role, need * LARGEST)
    assert Share(store.db, NOW).admits(40) >= FIRST
    called(store, role, 1)
    with pytest.raises(Refused, match=rf"{role.capitalize()} has \$\d\.\d\d left for campaigns this month, and the reviews of one "
                                      rf"increment and the closing analysis can need \${-(-need * LARGEST // 10_000) / 100:.2f}"):
        Share(store.db, NOW).admits(40)


def test_a_smaller_campaign_needs_only_its_own_calls(world):
    _, _, store = world
    leave(store, "ripley", 2 * LARGEST)
    assert Share(store.db, NOW).admits(3) == 3
    with pytest.raises(Refused):
        Share(store.db, NOW).admits(5)


def test_it_says_how_many_of_the_calls_are_sure(world):
    _, _, store = world
    assert Share(store.db, NOW).admits(41) == 15  # eight of Ripley's come to $5.99, and seven of Dallas's
    assert Share(store.db, NOW).admits(12) == 12
    leave(store, "dallas", 3 * LARGEST)
    assert Share(store.db, NOW).admits(41) == 8  # five of Ripley's and three of Dallas's


@pytest.mark.parametrize("fault,why", [("none", "no record"), ("old", "old"), ("failed", "failed"), ("unpriced", "unpriced"), ("future", "future")])
@pytest.mark.parametrize("role", ["ripley", "dallas"])
def test_spending_that_is_not_known_starts_no_campaign(world, record, role, fault, why):
    _, _, store = world
    if fault == "none":
        (record.folder / role / "calls.sqlite3").unlink()
    elif fault == "failed":
        record.do(role, "INSERT INTO failure VALUES(1,?,'a damaged line')", (NOW,))
    elif fault == "unpriced":
        record.spends(role, None)
    else:
        record.read(role, when=NOW - 901 if fault == "old" else NOW + 60)
    with pytest.raises(Refused, match=f"what {role.capitalize()} has spent this month isn't known, so no new campaign is started"):
        Share(store.db, NOW).admits(FIRST)


@pytest.mark.parametrize("role,recovery,need", [("ripley", 3, 4), ("dallas", 0, 2)])
def test_what_the_role_spent_on_other_things_can_leave_less_than_the_share(world, record, role, recovery, need):
    # Nothing holds back a conversation, and the provider stops at the month's amount. The recovery allowance isn't a Campaign's.
    _, _, store = world
    record.spends(role, MONTH[role] - recovery - need * LARGEST / DOLLAR)
    assert Share(store.db, NOW).admits(FIRST) == FIRST
    record.spends(role, 0.01)
    with pytest.raises(Refused, match=f"{role.capitalize()} has"):
        Share(store.db, NOW).admits(FIRST)


def test_the_campaign_is_not_started_and_squadops_hears_nothing(world):
    broker, api, store = world
    store.db.execute("DELETE FROM automation")
    api.campaign["state"] = "draft"
    leave(store, "ripley", LARGEST)
    with pytest.raises(Refused, match="left for campaigns this month"):
        rpc(broker, "mother", "start", {"campaign": "cmp_test", "reason": "the owner directs it"}, request_id="start-1")
    assert api.posts == [] and not store.db.execute("SELECT 1 FROM automation").fetchone()
    assert not store.db.execute("SELECT 1 FROM receipts WHERE id='start-1'").fetchone(), "so the same request can be sent again"


# ---- from the draft to the launch -------------------------------------------------------------------

@pytest.fixture
def desk(tmp_path, monkeypatch, record):
    import test_campaign_proposals as p
    clock = [p.NOW]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    for role in ("ripley", "dallas"):
        record.read(role, when=p.NOW)
    policy = {"automation_enabled": True, "launch_enabled": True, "decision_channels": [p.CHANNEL],
              "public_keys": {role: p.helpers().xonly_pubkey(key) for role, key in p.KEYS.items()}}
    return p, p.Broker(Store(tmp_path / "desk.sqlite3"), p.squadops, policy, p.verifier(policy, now=lambda: clock[0])), clock


def propose(p, broker):
    return rpc(broker, "ripley", "propose", {"project": "shelfnote", "goal": p.GOAL, "thread": p.THREAD, "goals_commit": p.GOALS_COMMIT})


def test_no_card_is_drafted_that_the_month_cannot_start(desk):
    p, broker, _ = desk
    called(broker.store, "ripley", 4 * DOLLAR, claimed=p.NOW)
    with pytest.raises(Refused, match=r"Ripley has \$2\.00 left for campaigns this month"):
        propose(p, broker)
    assert broker.store.db.execute("SELECT count(*) FROM proposals").fetchone()[0] == 0


def test_the_card_says_how_many_reviews_the_months_money_is_sure_to_cover(desk):
    p, broker, _ = desk
    line = "- **This month's money for campaigns** is sure to cover {} of those reviews. "
    assert line.format(15) in propose(p, broker)["card"]
    called(broker.store, "dallas", 3 * DOLLAR, claimed=p.NOW)
    assert line.format(10) in propose(p, broker)["card"]


def test_a_card_leaves_the_line_out_when_the_month_covers_every_review(desk, monkeypatch):
    p, broker, _ = desk
    monkeypatch.setattr(share, "budgets", lambda: {role: {"amount_usd": 100, "protected_usd": 50} for role in ("ripley", "dallas")})
    assert "This month's money" not in propose(p, broker)["card"]


def test_an_approval_that_the_month_no_longer_pays_for_writes_nothing_and_counts_later(desk, record):
    p, broker, clock = desk
    proposal, card = p.posted_card(broker, clock)
    clock[0] = p.NOW + 120
    record.read("dallas", when=p.NOW - 3600)
    with pytest.raises(Refused, match="what Dallas has spent this month isn't known"):
        rpc(broker, "mother", "proposal-approve", {"proposal": proposal}, decision_event=p.approval(reply_to=card["id"]))
    for table in ("review_budgets", "definitions", "launch_workflows"):
        assert broker.store.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table
    record.read("dallas", when=clock[0])
    assert rpc(broker, "mother", "proposal-approve", {"proposal": proposal}, decision_event=p.approval(reply_to=card["id"]))["approved"] is True


# ---- the figures, and the programs as they are installed ---------------------------------------------

def test_the_owners_figures_let_a_campaign_start_in_a_new_month_even_when_a_price_is_due_for_a_check(world):
    _, _, store = world
    later = timestamp("2027-04-02T00:00:00Z")
    assert reservation_microusd(later) == 2 * LARGEST
    share.budgets.cache_clear()
    for role, need in split(FIRST).items():
        assert share.budgets()[role]["protected_usd"] > 0 and Share(store.db, later).left(role) >= need * 2 * LARGEST


def test_a_reservation_covers_input_that_is_written_to_the_cache(monkeypatch):
    """crew/prices.yaml has that price, and it is higher than plain input."""
    from runtime.campaigns.review import PRICES
    assert all(price["cache_write"] > price["input"] for price in PRICES.values())
    monkeypatch.setitem(PRICES, "gpt-5.6-sol", {**PRICES["gpt-5.6-sol"], "cache_write": 10.0})
    assert reservation_microusd(NOW) == round(((65536 + 4096) * 10 + 8192 * 30) * 1.1) > LARGEST


@pytest.mark.parametrize("program", ["service", "worker", "launch_worker", "watch"])
def test_the_installed_programs_load_the_package_on_its_own(tmp_path, program):
    # /usr/local/lib/nostromo holds one link, `campaigns`, into the release, and python3 -I looks nowhere else.
    (tmp_path / "campaigns").symlink_to(ROOT / "runtime" / "campaigns")
    code = f"import sys; sys.path.insert(0, {str(tmp_path)!r}); import campaigns.{program}; from campaigns.share import budgets; print(budgets()['ripley']['protected_usd'])"
    ran = subprocess.run([sys.executable, "-I", "-B", "-c", code], capture_output=True, text=True, cwd=tmp_path)
    assert (ran.stdout.strip(), ran.returncode) == ("6", 0), ran.stderr
