"""The budget ledger (plan §2.10) together with the real work writer, over a spend record like the Spark's.

The clock starts on 15 January 2027. Money is in cents inside, and in dollars at the edges."""
import datetime
import importlib.machinery
import importlib.util
import re
import shutil
import sqlite3
from pathlib import Path

import pytest
import yaml
from test_work_record import ITEM, Work
from test_work_service import Crew

from runtime.budget import client
from runtime.budget.ledger import Ledger
from runtime.campaigns.core import Refused
from runtime.campaigns.review import MODELS as CHECKS
from runtime.work import service
from runtime.work.github import Away

ROOT = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("spend_record_for_ledger", str(ROOT / "infrastructure/spark/bin/spend-record"))
_spec = importlib.util.spec_from_loader("spend_record_for_ledger", _loader)
sr = importlib.util.module_from_spec(_spec)
_loader.exec_module(sr)
PAID = ("ripley", "dallas", "parker")
AGENTS = yaml.safe_load((ROOT / "crew/manifest.yaml").read_text())["agents"]


def at(*when):
    return datetime.datetime(*when, tzinfo=datetime.timezone.utc).timestamp()


class Budget(Work):
    def __init__(self, folder):
        self.spend, self.calls = folder / "spend", 0
        for role in PAID:
            (self.spend / role).mkdir(parents=True)
        super().__init__(folder)
        self.read()

    def start(self):
        self.ledger = Ledger(self.path, self.spend, now=lambda: self.clock)
        super().start()

    def restart(self):
        self.ledger.close()
        super().restart()

    def read(self, *roles, when=None):
        """The spend record's timer: the logs were read just now."""
        for role in roles or PAID:
            db = sr.connect(self.spend / role / "calls.sqlite3")
            with db:
                db.execute("INSERT OR REPLACE INTO reading VALUES(1,?)", (self.clock if when is None else when,))
            db.close()

    def spends(self, role, usd, kind="turn", when=None, model=None):
        self.calls += 1
        model = model or kind == "review" and CHECKS.get(role) or AGENTS[role]["model"]
        db = sr.connect(self.spend / role / "calls.sqlite3")
        with db:
            db.execute("INSERT INTO calls VALUES(?,?,?,?,0,0,0,0,0,0,NULL,NULL,NULL,?,NULL)", (f"k{self.calls}", self.clock if when is None else when, kind, model, usd))
        db.close()

    def later(self, seconds=60):
        self.clock += seconds
        self.read()

    def reserve(self, caller="ripley", work_class="planned", what="Keep the lease", **lines):
        return self(caller, "reserve", what=what, **{"class": work_class}, lines=lines or {"parker": 8, "dallas": 2})["reservation"]

    def month(self, role):
        return self.writer.handle("mother", {"command": "budget", "args": {}})["roles"][role]

    def used(self, rid, role):
        rows = self.writer.handle("mother", {"command": "budget", "args": {}})["reservations"]
        return next(r["lines"][role]["used"] for r in rows if r["reservation"] == rid)


@pytest.fixture
def work(tmp_path):
    w = Budget(tmp_path)
    yield w
    w.ledger.close()
    w.writer.close()


def refused(match):
    return pytest.raises(Refused, match=match)


# ---- what there is room for -------------------------------------------------------------------------
def test_the_owners_figures_are_the_ones_in_the_files(work):
    """The room of an untouched month: the budget, less what is protected and one whole turn."""
    profiles = yaml.safe_load((ROOT / "crew/budgets.yaml").read_text())["profiles"]
    agents = yaml.safe_load((ROOT / "crew/manifest.yaml").read_text())["agents"]
    for role in PAID:
        its, turn = profiles[role], agents[role]["max_turn_usd"]
        kept = its.get("protected_usd", 0) + its.get("recovery_usd", 0)
        assert work.month(role)["free"] == 100 * (its["amount_usd"] - kept - turn) > 0, role
    assert work.month("parker")["free"] == 3500


def test_cash_and_the_claude_credits_are_shown_apart(work):
    seen = _asked(work)
    assert {role: month["paid_from"] for role, month in seen["roles"].items()} == {"ripley": "claude_credits", "dallas": "cash", "parker": "claude_credits"}
    said = {line.split()[0]: line.rpartition(". ")[2] for line in client.shown(seen).splitlines() if "paid from" in line}
    # The checks of Campaigns stay with the companies they were at, so for two roles somebody else pays for those.
    assert said == {"ripley": "Turns are paid from the Claude credits, checks of Campaigns from cash",
                    "dallas": "Turns are paid from cash, checks of Campaigns from the Claude credits",
                    "parker": "Turns are paid from the Claude credits"}


def _release(w, folder, change):
    """The ledger starts again, from a release whose manifest is changed."""
    crew = folder / "crew"
    shutil.copytree(ROOT / "crew", crew)
    manifest = yaml.safe_load((crew / "manifest.yaml").read_text())
    change(manifest["agents"])
    (crew / "manifest.yaml").write_text(yaml.safe_dump(manifest))
    w.ledger.close()
    w.writer.ledger = w.ledger = Ledger(w.path, w.spend, now=lambda: w.clock, crew=crew)


def test_a_paid_role_without_a_limit_for_its_turns_gets_nothing(tmp_path):
    w = Budget(tmp_path)
    _release(w, tmp_path, lambda agents: agents["parker"].pop("max_turn_usd"))
    with refused("nothing says what one turn of Parker's can cost at most"):
        w.reserve()
    assert w.reserve(dallas=1) == "NB-1"
    w.ledger.close()
    w.writer.close()


def test_a_reservation_takes_the_room_and_its_release_gives_it_back(work):
    before = {r: work.month(r)["free"] for r in PAID}
    rid = work.reserve(parker=8, dallas=2.50)
    assert rid == "NB-1" and work.month("parker")["free"] == before["parker"] - 800 and work.month("dallas")["free"] == before["dallas"] - 250
    assert work.month("ripley")["free"] == before["ripley"]
    work("ripley", "release", reservation=rid, reason="It isn't done after all.")
    assert {r: work.month(r)["free"] for r in PAID} == before
    with refused("the reservation NB-1 is released"):
        work("ripley", "add", reservation=rid, lines={"parker": 1}, reason="More.")


def test_two_reservations_cannot_take_the_same_money(work):
    room = work.month("dallas")["free"] / 100
    work.reserve(parker=1, dallas=room - 1)
    with refused(rf"\$1\.01 for Dallas don't fit\. There is room for \$1\.00 this month: \$0\.00 of \$25\.00 spent, \$6\.00 kept .* \$4\.00 for a turn"):
        work.reserve(what="Another", parker=1, dallas=1.01)
    work.reserve(what="Another", parker=1, dallas=1)
    assert work.month("dallas")["free"] == 0
    with refused("There is room for \\$0.00"):
        work("ripley", "add", reservation="NB-1", lines={"dallas": 0.01}, reason="More.")


def test_what_is_refused_reserves_nothing(work):
    with refused("for Dallas don't fit"):
        work.reserve(parker=1, dallas=24)
    assert work.month("parker")["reserved"] == 0 and work.writer.handle("ripley", {"command": "budget", "args": {}})["reservations"] == []
    assert work.reserve() == "NB-1"


def test_a_request_that_breaks_halfway_leaves_nothing(work, monkeypatch):
    from runtime.budget import ledger
    real = ledger.canonical

    def breaks(value):
        if "reservation" in value:
            raise MemoryError
        return real(value)
    monkeypatch.setattr(ledger, "canonical", breaks)  # the reservation is written, and its answer isn't yet
    with pytest.raises(MemoryError):
        work.reserve()
    monkeypatch.setattr(ledger, "canonical", real)
    assert _asked(work)["reservations"] == [] and work.reserve() == "NB-1"


def test_money_that_is_spent_is_not_there_to_reserve(work):
    before = work.month("parker")["free"]
    work.spends("parker", 3.005)
    assert work.month("parker")["free"] == before - 301  # up to the next cent
    work.spends("parker", 40, when=at(2026, 12, 31, 23, 59, 59))
    assert work.month("parker")["free"] == before - 301
    work.spends("parker", 1, when=at(2027, 1, 1))
    assert work.month("parker")["free"] == before - 401


def test_campaign_reviews_draw_on_their_protected_share_first(work):
    before = work.month("dallas")
    work.spends("dallas", 5, kind="review")
    assert work.month("dallas")["free"] == before["free"] and work.month("dallas")["protected"] == before["protected"] - 500
    work.spends("dallas", 3, kind="review")  # two dollars more than their share
    assert work.month("dallas")["free"] == before["free"] - 200 and work.month("dallas")["protected"] == 0


@pytest.mark.parametrize("asks", ["reserve", "budget"])
def test_a_review_recorded_in_the_middle_of_a_request_makes_no_room(tmp_path, monkeypatch, asks):
    """The spend record is another program's, and it doesn't wait for the ledger. Dallas has $15 before
    whichever of the request's readings of her record the review's fifty cents arrive."""
    connect, asked, readings = sqlite3.connect, 0, 1
    while asked < readings:
        (tmp_path / str(asked)).mkdir()
        w, readings = Budget(tmp_path / str(asked)), 0

        def reads(where, *args, **kwargs):
            nonlocal readings
            if "dallas/calls.sqlite3?mode=ro" in str(where):
                if readings == asked:
                    w.spends("dallas", 0.50, "review")
                readings += 1
            return connect(where, *args, **kwargs)
        monkeypatch.setattr(sqlite3, "connect", reads)
        if asks == "budget":
            seen = _asked(w)
            assert (seen["roles"]["dallas"]["free"], seen["credits"]["free"]) == (1500, 7600), f"recorded before reading {asked}"
        else:
            with refused(r"\$15\.50 for Dallas don't fit. There is room for \$15\.00"):
                w.reserve(parker=1, dallas=15.50)
        monkeypatch.setattr(sqlite3, "connect", connect)
        assert w.month("dallas")["free"] == 1500
        w.ledger.close()
        w.writer.close()
        asked += 1
    assert asked > 1


def test_the_recovery_allowance_is_never_given_out(work):
    work.spends("ripley", 70, kind="review")
    assert work.month("ripley")["protected"] == 300 and work.month("ripley")["free"] < 0
    with refused("There is room for \\$0.00"):
        work.reserve(ripley=0.01, dallas=1)


# ---- unknown or stale spending ------------------------------------------------------------------------
@pytest.mark.parametrize("break_it, said", [
    (lambda w: (w.spend / "dallas/calls.sqlite3").unlink(), "no readable record"),
    (lambda w: w.read("dallas", when=w.clock - 901), "the last reading of its logs is old"),
    (lambda w: w.read("dallas", when=w.clock + 3600), "the last reading of its logs is old"),
    (lambda w: w.spends("dallas", None), "1 calls have no price"),
    (lambda w: _failed(w), "the last reading of its logs failed"),
])
def test_unknown_or_stale_spending_admits_nothing(work, break_it, said):
    rid = work.reserve()
    work.opened(reservation=rid)
    break_it(work)
    with refused(f"what Dallas has spent isn't known .*{said}"):
        work.reserve(what="Another")
    with refused(f"what Dallas has spent isn't known .*{said}"):
        work.to("parker", "INVESTIGATING")
    assert work.now()["state"] == "FINDING"
    assert re.search(r"(UNKNOWN|NOT CURRENT), nothing is admitted: ", client.shown(_asked(work)))
    # What stops the work, or records it, needs no money.
    assert work.to("parker", "BLOCKED", reason="Nobody knows what is left.")["state"] == "BLOCKED"


def _failed(w, role="dallas"):
    db = sr.connect(w.spend / role / "calls.sqlite3")
    with db:
        db.execute("INSERT INTO failure VALUES(1,?,'x.jsonl: line 3 is damaged')", (w.clock,))
    db.close()


def _asked(work):
    return work.writer.handle("mother", {"command": "budget", "args": {}})


@pytest.mark.parametrize("lost", [lambda w: (w.spend / "ripley/calls.sqlite3").unlink(), lambda w: w.read("ripley", when=w.clock - 901)], ids=["no record", "an old one"])
def test_another_roles_unknown_spending_stops_only_who_shares_its_money(work, lost):
    """Parker's turns and Ripley's come out of the same credits; Dallas's are cash."""
    work.opened(reservation=work.reserve())
    lost(work)
    with refused("what Ripley has spent isn't known"):
        work.to("parker", "INVESTIGATING")
    with refused("what Ripley has spent isn't known"):
        work.reserve(what="Another")
    assert "the Claude credits together: UNKNOWN, nothing is admitted from them: what Ripley has spent" in client.shown(_asked(work))
    assert work.reserve(what="Only the review", dallas=2) == "NB-2"


# ---- the Claude credits, which Ripley and Parker share ---------------------------------------------------
def test_the_two_budgets_are_more_than_the_credits_and_the_credits_hold(work):
    """The room in the untouched credits: $100, less a turn of each, Ripley's recovery and Dallas's checks of Campaigns."""
    ripley, parker, shared = work.month("ripley")["free"], work.month("parker")["free"], _asked(work)["credits"]["free"]
    assert shared == 100 * (100 - 5 - 10 - 3 - 6) and ripley + parker > shared
    assert work.reserve(ripley=ripley / 100, dallas=1) == "NB-1"  # alone it fits
    left = (shared - ripley) / 100
    with refused(rf"\$20\.00 for Parker don't fit into the Claude credits\. There is room for \${left:.2f} in them this month: .* of \$100\.00 spent"):
        work.reserve(what="Another", parker=20, dallas=1)
    assert work.reserve(what="Another", parker=left, dallas=1) == "NB-2"
    assert _asked(work)["credits"]["free"] == 0 < work.month("parker")["free"]


def test_one_reservation_for_both_is_measured_together(work):
    work.spends("ripley", 40)
    with refused(r"\$50\.00 for Parker and Ripley don't fit into the Claude credits\. There is room for \$36\.00"):
        work.reserve(ripley=20, parker=30, dallas=1)
    assert work.reserve(ripley=6, parker=30, dallas=1) == "NB-1"


def test_only_what_the_credits_pay_for_counts_against_them(work):
    before = _asked(work)["credits"]
    work.spends("ripley", 2, kind="review")  # at OpenAI
    work.spends("dallas", 7)  # at OpenAI
    assert _asked(work)["credits"] == before
    work.spends("dallas", 2, kind="review")  # at Anthropic, out of the $6 that were kept for it
    assert _asked(work)["credits"] == {**before, "spent": 200, "protected": before["protected"] - 200}
    work.spends("dallas", 5, kind="review")
    assert _asked(work)["credits"]["free"] == before["free"] - 100


def test_an_item_stops_when_the_credits_are_used_up_although_the_roles_own_budget_isnt(work):
    rid = work.reserve(parker=8, dallas=2)
    work.opened(reservation=rid)
    work.spends("ripley", 66)
    work.later()
    assert work.to("parker", "INVESTIGATING")["state"] == "INVESTIGATING"
    work.spends("ripley", 11)
    assert work.month("parker")["free"] > 0
    with refused(r"the Claude credits have no room for another turn this month: \$77\.00 of \$100\.00 spent"):
        work.to("parker", "DIAGNOSED")


# ---- a role that changes company, or stops being paid, within the month -------------------------------------
def _december(w):
    """What December 2026 came to. Ripley and Parker went from OpenAI to Anthropic on the 28th, and Dallas the other way."""
    for role, usd, model in (("ripley", 10.05, "gpt-5.6-sol"), ("ripley", 17.53, "claude-opus-5-6"), ("parker", 9.17, "gpt-5.6-sol"),
                             ("parker", 10.75, "claude-sonnet-5-6"), ("dallas", 4.51, "claude-opus-5-5"), ("dallas", 16.82, "gpt-5.6-sol")):
        w.spends(role, usd, model=model)


def test_each_call_counts_at_the_company_that_was_paid_for_it(work):
    """The outside review of #173: the month of a switch counted wholly at the company that the role is with now."""
    before = _asked(work)["credits"]
    _december(work)
    seen = _asked(work)
    assert seen["credits"] == {**before, "spent": 1753 + 1075 + 451, "free": before["free"] - 3279}
    # A role's own budget is for its month, wherever it was spent.
    assert {role: seen["roles"][role]["spent"] for role in PAID} == {"ripley": 2758, "dallas": 2133, "parker": 1992}
    told = {line.split()[0]: line for line in client.shown(seen).splitlines() if "paid from" in line}
    assert "$17.53 of what is spent came from the Claude credits" in told["ripley"] and "$4.51 of what is spent" in told["dallas"]


def test_a_switch_to_the_credits_opens_the_room_that_there_is_and_no_more(work):
    work.spends("ripley", 20, model="gpt-5.6-sol")
    work.spends("dallas", 10, model="claude-opus-5-5")
    room = 100 - 10 - (5 + 10 + 3 + 6)  # less what Dallas took, a turn of each, Ripley's recovery and the checks
    with refused(rf"There is room for \${room}\.00 in them this month: \$10\.00 of \$100\.00 spent"):
        work.reserve(ripley=room - 35 + 0.01, parker=35, dallas=0.5)
    assert work.reserve(ripley=room - 35, parker=35, dallas=0.5) == "NB-1"


def _parker_is_local(agents):
    agents["parker"] = {**agents["brett"], "display_name": "Parker"}


def test_what_a_role_took_from_the_credits_stays_counted_when_it_goes_local(work, tmp_path):
    work.spends("parker", 20)
    work.later()
    (work.spend / "notes.txt").write_text("a file is nobody's record")
    rid = work.reserve(parker=8, dallas=2)
    work.opened(reservation=rid)
    before = _asked(work)["credits"]
    _release(work, tmp_path, _parker_is_local)
    work.clock += 3600
    work.read("ripley", "dallas")  # nobody reads Parker's logs any more, so the last reading grows old
    after = _asked(work)
    assert "parker" not in after["roles"] and after["credits"]["spent"] == before["spent"] == 2000
    assert after["credits"]["free"] == before["free"] + 800 + 1000, "the reservation and the turn are free again"
    # The item goes on: its next step costs nothing now, and what was reserved for it holds nobody up.
    assert work.to("parker", "INVESTIGATING")["state"] == "INVESTIGATING"


@pytest.mark.parametrize("break_it, said", [
    (lambda w: w.spends("parker", None), "1 calls have no price"),
    (lambda w: _failed(w, "parker"), "the last reading of its logs failed"),
    (lambda w: (w.spend / "parker/calls.sqlite3").unlink(), "no readable record"),
])
def test_an_incomplete_record_of_a_role_that_went_local_still_admits_nothing(work, tmp_path, break_it, said):
    _release(work, tmp_path, _parker_is_local)
    break_it(work)
    with refused(f"what Parker has spent isn't known .*{said}"):
        work.reserve(ripley=1, dallas=1)
    assert work.reserve(dallas=1) == "NB-1", "Dallas's turns are cash"


def test_a_call_of_nobody_knows_which_company_admits_nothing(work):
    work.spends("ripley", 1, model="gone-from-the-table", when=work.clock - 40 * 86400)
    assert _asked(work)["credits"]["spent"] == 0, "last month's doesn't matter any more"
    work.spends("ripley", 1, model="gone-from-the-table")
    with refused("crew/prices.yaml doesn't say which company 'gone-from-the-table' is from"):
        work.reserve(ripley=1, dallas=1)


# ---- an item and its reservation ------------------------------------------------------------------------
def test_an_item_needs_a_reservation_of_its_own(work):
    with refused("no such reservation in the budget ledger"):
        work.opened(reservation="res_1")
    rid = work.reserve()
    work.opened(reservation=rid)
    with refused("NB-1 is the reservation of NW-1; each item has its own"):
        work.opened(reservation=rid, title="Another")
    with refused("NW-1 works on it"):
        work("ripley", "release", reservation=rid, reason="Away with it.")


def test_the_class_and_everybody_who_works_on_it_have_to_be_covered(work):
    defect = work.reserve(work_class="defect")
    with refused("was reserved for the class defect, and the item is planned"):
        work.opened(reservation=defect)
    rid = work.reserve(dallas=2, what="Only the review")
    with refused("NB-2 holds nothing for Parker, who works on the item"):
        work.opened(reservation=rid)
    # Brett runs on the Spark's own model, so nothing is reserved for that.
    work.opened(reservation=rid, holder="brett", lane="a")
    with refused("NB-2 holds nothing for Parker"):
        work.do("ripley", "assign", holder="parker", reason="Brett is busy.")
    work("ripley", "add", reservation=rid, lines={"parker": 5}, reason="Parker takes it.")
    assert work.do("ripley", "assign", holder="parker", reason="Brett is busy.")["holder"] == "parker"


def test_a_reservation_without_the_review_is_refused(work):
    with refused("every item is reviewed by Dallas, so the review needs an amount as well"):
        work.reserve(parker=8)


def test_turns_count_while_the_next_step_is_the_roles(work):
    rid = work.reserve()
    work.spends("parker", 1)  # before the item was there
    work.later()
    work.opened(reservation=rid)
    work.later()
    work.spends("parker", 1.25)
    work.spends("parker", 7, kind="review")  # a Campaign's
    work.spends("dallas", 1)  # it isn't Dallas's turn
    assert (work.used(rid, "parker"), work.used(rid, "dallas")) == (125, 0)
    work.later()
    work.reviewed()
    work.later()
    work.spends("dallas", 0.75)
    work.spends("parker", 0.10)  # in this lane the holder can also merge, so the wait is Parker's as well
    assert (work.used(rid, "parker"), work.used(rid, "dallas")) == (135, 75)
    work.later()
    work.to("parker", "BLOCKED", reason="Waiting for a run.")
    work.later()
    work.spends("dallas", 0.50)
    assert work.used(rid, "dallas") == 75
    # What is used of a reservation is spent, and isn't held a second time.
    month = work.month("dallas")
    assert (month["spent"], month["reserved"]) == (225, 125)


def test_an_item_that_used_up_its_reservation_stops_and_asks(work):
    rid = work.reserve(parker=2, dallas=1)
    work.opened(reservation=rid)
    work.to("parker", "INVESTIGATING")
    work.later()
    work.spends("parker", 1.99)
    assert work.to("parker", "DIAGNOSED")["state"] == "DIAGNOSED" and work.ledger.used_up() == []
    work.later()
    work.spends("parker", 0.01)
    with refused(r"Parker's \$2\.00 for this item are used up \(NB-1\)\. Ask Ripley or the owner"):
        work.to("parker", "FIX_FRAMED")
    assert work.ledger.used_up() == [{"item": "NW-1", "role": "parker", "reservation": rid, "reserved": 200, "used": 200}]
    assert "parker: $2.00 of $2.00  USED UP" in client.shown(_asked(work))
    with refused("only Ripley or the owner reserves money"):
        work("parker", "add", reservation=rid, lines={"parker": 5}, reason="I need more.")
    work("ripley", "add", reservation=rid, lines={"parker": 1}, reason="The cause is found; the fix is small.")
    assert work.to("parker", "FIX_FRAMED")["state"] == "FIX_FRAMED"


def _escalated(work, **lines):
    rid = work.reserve(**{"parker": 8, "dallas": 2, **lines})
    work.opened(reservation=rid)
    work.to("parker", "INVESTIGATING", "DIAGNOSED", "FIX_FRAMED", "IMPLEMENTING")
    work.to("parker", "ESCALATED", reason="The premise is wrong.")
    work.later()
    return rid


def test_the_planners_ruling_on_an_escalation_is_covered_as_well(work):
    """Ripley's month is used up, one dollar of it on this escalation, and nothing is reserved for that."""
    rid = _escalated(work)
    work.spends("ripley", 65, when=at(2027, 1, 14))
    work.spends("ripley", 1)
    assert work.ledger.used_up() == [{"item": "NW-1", "role": "ripley", "reservation": rid, "reserved": 0, "used": 100}]
    with refused("NB-1 holds nothing for Ripley, who works on the item"):
        work.to("ripley", "INVESTIGATING", reason="Look again.")
    with refused("for Ripley don't fit"):
        work("ripley", "add", reservation=rid, lines={"ripley": 2}, reason="The ruling.")
    assert work.now()["state"] == "ESCALATED"
    assert work.to("ripley", "BLOCKED", reason="No money for it this month.")["state"] == "BLOCKED"
    assert work.to("ripley", "CLOSED", reason="Not worth more.")["state"] == "CLOSED"


def test_with_an_amount_for_the_ruling_the_escalation_goes_back(work):
    rid = _escalated(work)
    work("ripley", "add", reservation=rid, lines={"ripley": 1}, reason="The ruling.")
    work.spends("ripley", 1)
    with refused(r"Ripley's \$1\.00 for this item are used up"):
        work.to("ripley", "INVESTIGATING", reason="Look again.")
    work("ripley", "add", reservation=rid, lines={"ripley": 0.50}, reason="The ruling took longer.")
    assert work.to("ripley", "INVESTIGATING", reason="Look again.")["state"] == "INVESTIGATING"


def test_a_used_up_reservation_can_still_be_stopped_and_dropped(work):
    rid = work.reserve(parker=1, dallas=1)
    work.opened(reservation=rid)
    work.later()
    work.spends("parker", 5)
    work.to("parker", "BLOCKED", reason="Used up.")
    before = work.month("dallas")["free"]
    work.to("ripley", "CLOSED", reason="Not worth more.")
    assert work.month("dallas")["free"] == before + 100 and _asked(work)["reservations"] == []
    with refused("the reservation NB-1 is released, with NW-1"):
        work.opened(reservation=rid, title="Another")


def test_no_step_begins_a_turn_that_could_reach_the_protected_share(work):
    """Dallas talks elsewhere, so the item's own reservation is untouched, but the month isn't."""
    work.opened(reservation=work.reserve())
    room = work.month("dallas")
    work.spends("dallas", (room["free"] + room["reserved"]) / 100)
    assert work.to("parker", "INVESTIGATING")["state"] == "INVESTIGATING"
    work.spends("dallas", 0.01)
    with refused(r"Dallas has no room for another turn this month: \$15\.01 of \$25\.00 spent"):
        work.to("parker", "DIAGNOSED")


def test_a_turn_counts_in_full_against_each_item_that_waits_for_the_role(work):
    one, two = work.reserve(parker=4, dallas=1), work.reserve(what="Another", parker=4, dallas=1)
    work.opened(reservation=one)
    work.opened(reservation=two, title="Another")
    work.later()
    work.spends("parker", 1.50)
    assert (work.used(one, "parker"), work.used(two, "parker"), work.month("parker")["spent"]) == (150, 150, 150)


def test_a_reservation_goes_on_into_the_next_month(work):
    rid = work.reserve(parker=8, dallas=2)
    work.opened(reservation=rid)
    work.later()
    work.spends("parker", 3)
    work.clock = at(2027, 2, 1, 0, 0, 1)
    work.read()
    month = work.month("parker")
    assert (month["spent"], month["reserved"], work.used(rid, "parker")) == (0, 500, 300)
    assert _asked(work)["by_class"] == {"planned": 0} and _asked(work)["outside"]["parker"] == 0


def test_an_opening_that_github_refused_holds_no_reservation(work):
    rid = work.reserve()
    work.github.faults[1] = "before", Refused("GitHub refused the writer's request (HTTP 422)")
    with refused("HTTP 422"):
        work.opened(reservation=rid)
    assert work("ripley", "release", reservation=rid, reason="Not now.")["reservation"] == rid


# ---- a change that GitHub hasn't confirmed ----------------------------------------------------------------
def _away(work):
    work.github.down = True
    work.github.faults = {n: ("before", Away("GitHub answered 503")) for n in range(work.github.writes + 1, work.github.writes + 50)}


def _back(work):
    work.github.down, work.github.faults = False, {}


def test_a_closing_that_is_not_confirmed_frees_nothing(work):
    """GitHub is away while the item is closed, and the closing then turns out to be invalid."""
    room = work.month("parker")["free"] / 100
    rid = work.reserve(parker=room, dallas=1)
    work.opened(reservation=rid)
    _away(work)
    assert work.do("ripley", "move", to="CLOSED", reason="Not worth more.")["confirmed"] is False
    assert work.month("parker")["reserved"] == 100 * room and [r["item"] for r in _asked(work)["reservations"]] == ["NW-1"]
    with refused("for Parker don't fit"):
        work.reserve(what="Another", parker=room, dallas=1)
    with refused("NW-1 works on it"):
        work("ripley", "release", reservation=rid, reason="It is closed.")
    _back(work)
    work.issue()["title"] = "Somebody else's words"
    work.writer.settle_all()
    assert (work.now()["state"], work.now()["blocked_by_an_edit"]) == ("FINDING", "title")
    with refused("for Parker don't fit"):
        work.reserve(what="Another", parker=room, dallas=1)
    assert work.month("parker")["reserved"] == 100 * room


def test_a_closing_frees_the_reservation_once_it_is_confirmed(work):
    room = work.month("parker")["free"] / 100
    work.opened(reservation=work.reserve(parker=room, dallas=1))
    _away(work)
    work.do("ripley", "move", to="CLOSED", reason="Not worth more.")
    _back(work)
    work.writer.settle_all()
    assert work.now()["state"] == "CLOSED" and work.month("parker")["reserved"] == 0
    assert work.reserve(what="Another", parker=room, dallas=1) == "NB-2"


def test_a_change_of_reservation_that_is_not_confirmed_holds_both(work):
    one, two = work.reserve(), work.reserve(what="More of it", parker=9, dallas=2)
    work.opened(reservation=one)
    _away(work)
    assert work.do("ripley", "amend", change={"reservation": two}, reason="It grew.")["confirmed"] is False
    assert {r["reservation"]: r["item"] for r in _asked(work)["reservations"]} == {one: "NW-1", two: "NW-1"}
    for rid in (one, two):
        with refused("NW-1 works on it"):
            work("ripley", "release", reservation=rid, reason="Away with it.")
    _back(work)
    work.writer.settle_all()
    assert work.now()["reservation"] == two
    assert work("ripley", "release", reservation=one, reason="Away with it.")["reservation"] == one


# ---- who, and how often -----------------------------------------------------------------------------------
@pytest.mark.parametrize("caller", ["parker", "dallas", "mother", "ash", "brett"])
def test_only_the_planner_and_the_owner_reserve(work, caller):
    rid = work.reserve("owner")
    for command, args in {"reserve": {"what": "x", "class": "planned", "lines": {"dallas": 1}}, "add": {"reservation": rid, "lines": {"dallas": 1}, "reason": "r"},
                          "release": {"reservation": rid, "reason": "r"}}.items():
        with refused("only Ripley or the owner reserves money"):
            work(caller, command, **args)
    with refused("only the owner reads the providers' bills"):
        work(caller, "reconcile", role="ripley", month="2026-12", billed_usd=1)
    assert work.month("dallas")["reserved"] == 200


def test_the_same_request_reserves_once(work):
    args = {"what": "Keep the lease", "class": "planned", "lines": {"parker": 3, "dallas": 1}}
    first = work("ripley", "reserve", "same", **args)
    work.restart()
    again = work("ripley", "reserve", "same", **args)
    assert (first["replayed"], again["replayed"], again["reservation"]) == (False, True, first["reservation"]) and work.month("parker")["reserved"] == 300
    work("ripley", "add", "more", reservation="NB-1", lines={"parker": 1}, reason="r")
    work("ripley", "add", "more", reservation="NB-1", lines={"parker": 1}, reason="r")
    assert work.month("parker")["reserved"] == 400
    with refused("this request id belongs to another request"):
        work("ripley", "reserve", "same", **{**args, "what": "Another"})
    with refused("this request id belongs to another request"):
        work("owner", "reserve", "same", **args)


@pytest.mark.parametrize("lines, said", [
    ({}, "say how much"), ([], "say how much"), ({"dallas": 0}, "above 0"), ({"dallas": -1}, "above 0"), ({"dallas": True}, "above 0"),
    ({"dallas": "2"}, "above 0"), ({"dallas": float("nan")}, "above 0"), ({"dallas": float("inf")}, "above 0"), ({"dallas": 1, "ash": 2}, "nothing is reserved for 'ash'"),
])
def test_an_amount_is_an_amount(work, lines, said):
    with refused(said):
        work("ripley", "reserve", what="x", **{"class": "planned"}, lines=lines)
    assert _asked(work)["reservations"] == []


# ---- discretionary work and the owner's reconciliation ---------------------------------------------------------
def test_discretionary_work_is_the_owners_and_waits_for_last_months_bills(work):
    with refused("only the owner reserves for it"):
        work.reserve(work_class="research")
    assert work.reserve("owner", "research") == "NB-1"  # the ledger began this month: there is nothing to compare yet
    work.clock = at(2027, 2, 3)
    work.read()
    assert work.reserve("owner", "defect", "A regression", dallas=1) == "NB-2"
    with refused("before the owner has reconciled Ripley's 2027-01, Dallas's 2027-01, Parker's 2027-01"):
        work.reserve("owner", "debt", "Tidy up", dallas=1)
    for role in PAID:
        work("owner", "reconcile", role=role, month="2027-01", billed_usd=0)
    assert work.reserve("owner", "debt", "Tidy up", dallas=1) == "NB-3"


def _reconciles(work, *months):
    for month in months:
        for role in PAID:
            work("owner", "reconcile", role=role, month=month, billed_usd=0)


def test_a_discretionary_reservation_does_not_grow_before_the_bills_are_compared(work):
    rid = work.reserve("owner", "research", "What Lune costs", dallas=0.01)
    planned = work.reserve(dallas=1)
    work.clock = at(2027, 2, 3)
    work.read()
    with refused("before the owner has reconciled Ripley's 2027-01, Dallas's 2027-01, Parker's 2027-01"):
        work("owner", "add", reservation=rid, lines={"parker": 60, "dallas": 0.99}, reason="More of it.")
    assert work.month("parker")["reserved"] == 0
    assert work("ripley", "add", reservation=planned, lines={"parker": 1}, reason="Planned work goes on.")["lines"] == {"dallas": 100, "parker": 100}
    _reconciles(work, "2027-01")
    with refused("only the owner reserves for it"):
        work("ripley", "add", reservation=rid, lines={"parker": 1}, reason="More of it.")
    assert work("owner", "add", reservation=rid, lines={"parker": 1}, reason="More of it.")["lines"] == {"dallas": 1, "parker": 100}


def test_no_discretionary_item_is_admitted_before_the_bills_are_compared(work):
    """Neither opened on a reservation from the month before, nor moved onto one."""
    running, waiting = (work.reserve("owner", "research", what, parker=2, dallas=1) for what in ("The first", "The second"))
    work.opened("owner", reservation=running, authorized_by="owner", **{"class": "research"})
    planned = work.opened(reservation=work.reserve(), title="Planned")
    work.clock = at(2027, 2, 3)
    work.read()
    late = "before the owner has reconciled Ripley's 2027-01"
    with refused(late):
        work.opened("owner", reservation=waiting, authorized_by="owner", title="Another", **{"class": "research"})
    with refused(late):
        work.do("owner", "amend", planned, change={"class": "research", "reservation": waiting}, reason="It is research after all.")
    # What was admitted in time goes on, and so does planned work.
    assert work.to("parker", "INVESTIGATING")["state"] == work.to("parker", "INVESTIGATING", item=planned)["state"] == "INVESTIGATING"
    _reconciles(work, "2027-01")
    assert work.opened("owner", reservation=waiting, authorized_by="owner", title="Another", **{"class": "research"}) == "NW-3"


def test_a_month_that_was_never_reconciled_stays_due(work):
    work.clock = at(2027, 3, 2)
    work.read()
    _reconciles(work, "2027-02")
    assert _asked(work)["unreconciled"] == ["Ripley's 2027-01", "Dallas's 2027-01", "Parker's 2027-01"]
    with refused("before the owner has reconciled Ripley's 2027-01, Dallas's 2027-01, Parker's 2027-01"):
        work.reserve("owner", "research")
    _reconciles(work, "2027-01")
    assert _asked(work)["unreconciled"] == [] and work.reserve("owner", "research") == "NB-1"
    work.clock = at(2028, 2, 1)
    work.read()
    assert len(_asked(work)["unreconciled"]) == 3 * 11 and _asked(work)["unreconciled"][0] == "Ripley's 2027-03"


def test_the_bill_is_compared_with_the_record(work):
    work.spends("ripley", 4.10, when=at(2026, 12, 1))
    work.spends("ripley", 1.00, when=at(2026, 12, 31, 23, 59))
    work.spends("ripley", 9.00, when=at(2027, 1, 1))
    done = work("owner", "reconcile", role="ripley", month="2026-12", billed_usd=5.42)
    assert (done["billed"], done["measured"]) == (542, 510)
    assert _asked(work)["reconciled"] == [{"role": "ripley", "month": "2026-12", "billed": 542, "measured": 510}]
    for month, said in {"2027-01": "isn't over yet", "2027-13": "written as", "12-2026": "written as"}.items():
        with refused(said):
            work("owner", "reconcile", role="ripley", month=month, billed_usd=1)
    with refused("paid by use are"):
        work("owner", "reconcile", role="ash", month="2026-12", billed_usd=20)


def test_spending_is_told_by_class_and_what_was_for_no_item(work):
    work.spends("parker", 2)
    work.later()
    work.opened(reservation=work.reserve())
    work.later()
    work.spends("parker", 1.10)
    work.opened(reservation=work.reserve(what="A crash", work_class="defect", dallas=1), holder="brett", title="A crash", lane="a", **{"class": "defect"})
    seen = _asked(work)
    assert seen["by_class"] == {"planned": 110} and seen["outside"] == {"ripley": 0, "dallas": 0, "parker": 200}
    assert "this month by class: planned $1.10; outside any item $2.00" in client.shown(seen)


# ---- the command, and the service around it -----------------------------------------------------------------------
@pytest.fixture
def crew(tmp_path, monkeypatch, capsys):
    real = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda path, **k: real(path, **{"check_same_thread": False, **k}))
    c = Crew(tmp_path / "x", monkeypatch, capsys) if (tmp_path / "x").mkdir() is None else None
    c.work.writer.close()
    c.work = c.server.writer.work = Budget(tmp_path)
    monkeypatch.setattr(client.os, "getuid", lambda: c.caller)

    def budget(caller, *argv):
        c.caller = caller
        code = client.main([str(a) for a in argv])
        out = capsys.readouterr()
        return code, (out.out + out.err).strip()
    c.budget = budget
    yield c
    c.close()
    c.work.writer.close()


def test_from_the_reservation_to_the_item_by_command(crew):
    reserve = ["reserve", "--class", "planned", "--for", "Keep the lease", "parker=8", "dallas=2"]
    assert crew.budget("parker", *reserve) == (1, "crewctl budget: only Ripley or the owner reserves money")
    assert crew.budget("ripley", *reserve) == (0, "NB-1: dallas $2.00, parker $8.00")
    assert crew.budget("ripley", *reserve) == (0, "NB-1: dallas $2.00, parker $8.00; it was done before")
    assert crew("ripley", "open", crew.file({**ITEM, "reservation": "NB-1"})) == (0, "NW-1 (issue 200): FINDING:1, held by parker")
    code, said = crew.budget("mother")
    assert code == 0 and re.search(r"NB-1 +NW-1 +planned +Keep the lease\n +dallas: \$0\.00 of \$2\.00\n +parker: \$0\.00 of \$8\.00", said)
    assert crew.budget("ripley", "add", "NB-1", "parker=1.5", "--reason", "More tests.") == (0, "NB-1: dallas $2.00, parker $9.50")
    assert crew.budget("ripley", "release", "NB-1", "--reason", "r")[0] == 1
    assert crew.budget("owner", "reconcile", "ripley", "2026-12", "--billed", "3.10") == (0, "ripley 2026-12: billed $3.10, recorded $0.00, $3.10 more than the record")
    assert crew.budget("ripley", "add", "NB-1", "parker=1", "parker=2", "--reason", "r") == (1, "crewctl budget: a role is named twice; nothing was asked")


def test_the_service_starts_with_the_ledger(tmp_path, monkeypatch):
    """Without it, everything would be refused; with a stand-in, everything admitted."""
    seen = []

    class Server:
        def __init__(self, path, config, writer):
            seen.append(writer.ledger)
            Path(path).touch()

        def serve_forever(self):
            pass

        def server_close(self):
            pass
    monkeypatch.setattr(service, "Server", Server)
    monkeypatch.setattr(service, "GitHub", lambda config: None)
    config = tmp_path / "work.json"
    config.write_text('{"journal": "%s", "socket": "%s", "callers": {}}' % (tmp_path / "j.sqlite3", tmp_path / "s"))
    service.main(["--config", str(config)])
    assert isinstance(seen[0], Ledger) and str(seen[0].state) == "/opt/nostromo/state/spend"


def test_crewctl_budget_needs_no_yaml():
    """A role's own Python may have none, as for `crewctl work`."""
    import subprocess
    import sys
    code = "import sys; sys.modules['yaml'] = None; sys.path.insert(0, %r); import runtime.budget.client" % str(ROOT)
    subprocess.run([sys.executable, "-I", "-c", code], check=True)
