"""The crew's durable work record (plan §2.1): the seven negative tests that the plan names, each beside an
allowed case, and an interruption at every step. GitHub is a stand-in that keeps issues as GitHub does."""
import copy
import json
from pathlib import Path

import pytest
import yaml

from runtime.campaigns.core import Refused
from runtime.work.github import Away
from runtime.work.writer import CREATE_AGAIN_S, LABEL, NoLedger, Writer, quiet, rendered

CREW = Path(__file__).resolve().parents[1] / "crew"
ITEM = {"title": "Keep the lease alive", "lane": "b", "squadops_issue": 3541, "authorized_by": "N4", "accountable": "ripley",
        "holder": "parker", "objective": "The lease outlives a slow gate.", "scope": "The lease's renewal.", "excluded": "The gate itself.",
        "acceptance": ["A gate of ten minutes keeps its lease."], "validation": ["The unit regression."], "evidence_required": ["The run's log."],
        "escalate_when": ["The lease's owner would change."], "reviewers": ["dallas"], "acceptor": "owner", "class": "planned", "reservation": "res_1"}
PROOF = "https://github.com/backspring-labs/squad-ops/actions/runs/1"


class Killed(BaseException):
    """The writer's process ends here."""


class GitHub:
    """Issues as GitHub keeps them. `faults` go wrong at the n-th write: before it arrives, or after it did."""

    def __init__(self):
        self.issues, self.said, self.writes, self.reads, self.faults = {}, {}, 0, 0, {}
        self.squadops, self.pulls, self.down, self.shut = {3541, 3542}, {9: False, 10: False}, False, False

    def write(self, act):
        self.writes += 1
        when, error = self.faults.pop(self.writes, (None, None))
        if when == "before":
            raise error
        result = act()
        if when == "after":
            raise error
        return result

    def read(self, value):
        self.reads += 1
        if self.down:
            raise Away("GitHub answered 503")
        if self.shut:
            raise Refused("GitHub refused the writer's request (HTTP 403)")
        return copy.deepcopy(value)

    def issue(self, number):
        return self.read(self.issues.get(number))

    def items(self, label):
        return self.read([i for i in self.issues.values() if label in [x["name"] for x in i["labels"]]])

    def comments(self, number):
        return self.read([{"body": b} for b in self.said[number]])

    def create(self, issue):
        def act():
            number = 200 + len(self.issues)
            self.issues[number], self.said[number] = {**self.kept(issue), "number": number, "state": "open"}, []
            return number
        return self.write(act)

    def update(self, number, issue):
        self.write(lambda: self.issues[number].update({**self.kept(issue), "state": issue["state"]}))

    def comment(self, number, body):
        self.write(lambda: self.said[number].append(body))

    @staticmethod
    def kept(issue):
        return {"title": issue["title"], "body": issue["body"], "labels": [{"name": x} for x in issue["labels"]]}

    def squadops_issue(self, number):
        return self.read({"number": number} if number in self.squadops else None)

    def merged(self, number):
        return self.read(self.pulls.get(number))


class Ledger:
    def __init__(self):
        self.good = {"res_1", "res_2"}

    def refusal(self, reservation, item):
        return None if reservation in self.good else f"the reservation {reservation} is not in the ledger, or it is used up"


class Work:
    def __init__(self, folder):
        self.path, self.github, self.ledger, self.clock, self.n = folder / "work.sqlite3", GitHub(), Ledger(), 1_800_000_000, 0
        self.start()

    def start(self):
        self.writer = Writer(self.path, self.github, self.ledger, now=lambda: self.clock)

    def restart(self):
        self.writer.close()
        self.start()

    def __call__(self, caller, command, rid=None, **args):
        self.n += 1
        return self.writer.handle(caller, {"command": command, "args": args, "request_id": rid or f"r{self.n}"})

    def opened(self, caller="ripley", **change):
        return self(caller, "open", **{**copy.deepcopy(ITEM), **change})["item"]

    def now(self, item="NW-1"):
        return self.writer.handle("anyone", {"command": "show", "args": {"item": item}})

    def do(self, caller, command, item="NW-1", rid=None, **args):
        now = self.now(item)
        return self(caller, command, rid, item=item, state=now["state"], revision=now["revision"], **args)

    def to(self, caller, *states, item="NW-1", reason=None):
        for state in states:
            self.do(caller, "move", item, to=state, **({"reason": reason} if reason else {}))
        return self.now(item)

    def reviewed(self, item="NW-1"):
        """In review, with its evidence, its pull request and Dallas's review."""
        self.to("parker", "INVESTIGATING", "DIAGNOSED", "FIX_FRAMED", "IMPLEMENTING", "VERIFYING", item=item)
        self.do("parker", "link", item, kind="evidence", to=PROOF)
        self.do("parker", "link", item, kind="pull_request", to=9)
        self.to("parker", "REVIEW", item=item)
        self.do("dallas", "link", item, kind="review", to="https://github.com/backspring-labs/squad-ops/pull/9#pullrequestreview-1")

    def issue(self, number=200):
        return self.github.issues[number]

    def agrees(self, item="NW-1"):
        """The issue says what the journal says, and its history has every change once."""
        now, live = json.loads(self.writer.db.execute("SELECT body FROM items WHERE id=?", (item,)).fetchone()[0]), self.issue(self.now(item)["issue"])
        meant = rendered(now)
        assert (live["title"], live["body"], live["state"]) == (meant["title"], meant["body"], meant["state"])
        assert sorted(x["name"] for x in live["labels"]) == meant["labels"]
        marks = [b.rsplit("<!-- ", 1)[1] for b in self.github.said[self.now(item)["issue"]] if "<!-- nostromo-request: " in b]
        assert len(marks) == len(set(marks)) == self.writer.db.execute("SELECT count(*) FROM journal WHERE item=? AND state='done'", (item,)).fetchone()[0]
        return True


@pytest.fixture
def work(tmp_path):
    w = Work(tmp_path)
    yield w
    w.writer.close()


# ---- an item's whole way ----------------------------------------------------------------------------

def test_a_finding_goes_from_its_opening_to_the_owners_acceptance(work):
    assert work("ripley", "open", **ITEM) == {"item": "NW-1", "issue": 200, "state": "FINDING", "holder": "parker", "revision": 1,
                                              "confirmed": True, "replayed": False}
    work.reviewed()
    work.github.pulls[9] = True
    work.to("parker", "MERGED", "OBSERVING")
    assert work.to("owner", "CLOSED")["outcome"] == "accepted"
    assert work.issue()["state"] == "closed" and work.agrees()
    assert [b.split("\n")[0] for b in work.github.said[200]][-3:] == [
        "**Parker:** REVIEW → MERGED", "**Parker:** MERGED → OBSERVING", "**The owner:** OBSERVING → CLOSED"]


def test_a_design_goes_through_the_challenge_and_the_owner_to_the_same_end(work):
    work.opened(lane="a", holder="ripley")
    work.to("ripley", "CONVERGING", "DESIGN_DRAFTING", "DALLAS_CHALLENGE")
    work.to("dallas", "REVISION")
    work.to("ripley", "PROPOSED", "OWNER_ACCEPTANCE")
    with pytest.raises(Refused, match="for its owner, not for Ripley"):
        work.to("ripley", "ACCEPTED")
    work.to("owner", "ACCEPTED")
    work.to("ripley", "PLANNING")
    with pytest.raises(Refused, match="Ripley doesn't hold an item of this lane in IMPLEMENTING"):
        work.to("ripley", "IMPLEMENTING")
    work.do("ripley", "assign", holder="parker", reason="The design is accepted.")
    work.to("parker", "IMPLEMENTING", "VERIFYING")
    work.do("parker", "link", kind="evidence", to=PROOF)
    work.do("parker", "link", kind="pull_request", to=9)
    work.to("parker", "REVIEW")
    work.do("dallas", "link", kind="review", to=PROOF + "/review")
    work.to("dallas", "READY_TO_MERGE")
    work.github.pulls[9] = True
    work.to("parker", "MERGED", "OBSERVING")
    assert work.to("owner", "CLOSED")["state"] == "CLOSED" and work.agrees()


def test_the_issue_alone_says_all_that_a_role_needs_after_a_restart(work):
    work.opened()
    body = work.issue()["body"]
    for said in ("| **FINDING** | **Parker** | B | 1 |", "/squad-ops/issues/3541", "plan step N4", "**Accountable:** Ripley", "**Work class:** planned",
                 "**Reservation:** res_1", "**Reviewed by:** Dallas", "**Accepted by:** the owner", *(v if isinstance(v, str) else v[0] for v in (
                     ITEM[k] for k in ("objective", "scope", "excluded", "acceptance", "validation", "evidence_required", "escalate_when")))):
        assert said in body
    assert {x["name"] for x in work.issue()["labels"]} == {LABEL, "lane-b", "state:FINDING"}
    assert json.loads(body.split("<!-- nostromo-work: NW-1 r1 ")[1].removesuffix(" -->"))["acceptance"] == ITEM["acceptance"]


# ---- 1. an unauthorized admission -------------------------------------------------------------------

@pytest.mark.parametrize("caller", ["mother", "parker", "brett", "dallas", "ash", "lambert", "watcher"])
def test_only_ripley_or_the_owner_opens_an_item(work, caller):
    with pytest.raises(Refused, match="only ripley or the owner opens an item"):
        work(caller, "open", **ITEM)
    assert work.github.writes == 0 and work.opened()


@pytest.mark.parametrize("change, why", [
    ({"authorized_by": "N99"}, "name the step of the adopted plan"), ({"authorized_by": "owner"}, "name the step of the adopted plan"),
    ({"class": "debt"}, "discretionary work isn't admitted yet"), ({"class": "research"}, "discretionary"), ({"class": "anything"}, "the work class is one of"),
    ({"squadops_issue": 9999}, "SquadOps has no such issue"), ({"squadops_issue": True}, "by its number"),
    ({"accountable": "parker"}, "the accountable owner"), ({"holder": "mother"}, "held by one of"), ({"holder": "dallas"}, "held by one of"),
    ({"holder": "owner"}, "held by one of"), ({"acceptor": "ripley"}, "the acceptor is owner"), ({"reviewers": []}, "the reviewers are dallas"),
    ({"reviewers": ["dallas", "parker"]}, "Parker would review or accept work that they hold"), ({"reviewers": ["parker"]}, "the reviewers are dallas"),
    ({"holder": "lambert"}, "also reviewed by Parker"), ({"holder": "brett"}, "Brett doesn't hold an item of this lane in FINDING"),
    ({"lane": "c"}, "the lane is a"), ({"acceptance": []}, "acceptance is a list"), ({"scope": " "}, "scope is a text"), ({"title": "a\nb"}, "can't be shown")])
def test_what_an_item_has_to_be_before_it_is_opened(work, change, why):
    with pytest.raises(Refused, match=why):
        work("ripley", "open", **{**ITEM, **change})
    assert work.github.writes == 0 and work.writer.db.execute("SELECT count(*) FROM journal").fetchone()[0] == 0


@pytest.mark.parametrize("field", sorted(ITEM))
def test_no_field_can_be_left_out(work, field):
    with pytest.raises(Refused, match=f"missing: {field}"):
        work("ripley", "open", **{k: v for k, v in ITEM.items() if k != field})


def test_the_owner_opens_what_no_plan_has_and_discretionary_work(work):
    assert work.opened("owner", authorized_by="owner", **{"class": "debt"}) == "NW-1"
    assert "**Authorized by:** the owner" in work.issue()["body"]


def test_lamberts_work_is_opened_with_both_reviewers(work):
    work.opened(holder="lambert", reviewers=["dallas", "parker"])


# ---- 2. an unauthorized transition ------------------------------------------------------------------

@pytest.mark.parametrize("caller", ["mother", "ripley", "dallas", "brett", "ash", "lambert"])
def test_only_the_holder_works_on_an_item(work, caller):
    work.opened()
    with pytest.raises(Refused, match="is for its holder"):
        work.to(caller, "INVESTIGATING")
    assert work.to("parker", "INVESTIGATING")["state"] == "INVESTIGATING"


@pytest.mark.parametrize("lane", "ab")
def test_a_move_that_is_not_in_the_lifecycle_is_refused_for_everybody(work, lane):
    states = yaml.safe_load((CREW / "lifecycle.yaml").read_text())["lanes"][lane]["states"]
    work.opened(lane=lane)
    allowed = set(work.now()["next"])
    for state in {*states, "ANYTHING"} - allowed:
        for caller in ("parker", "owner"):
            with pytest.raises(Refused, match="can go to"):
                work.to(caller, state, reason="Because.")
    assert "BLOCKED" in allowed and work.now()["revision"] == 1


def test_a_reviewer_and_not_the_holder_ends_the_review(work):
    work.opened()
    work.reviewed()
    with pytest.raises(Refused, match="is for its reviewer"):
        work.to("parker", "IMPLEMENTING", reason="I know better.")
    assert work.to("dallas", "IMPLEMENTING", reason="The wiring test is missing.")["state"] == "IMPLEMENTING"


def test_only_the_acceptor_accepts(work):
    work.opened()
    work.reviewed()
    work.github.pulls[9] = True
    work.to("parker", "MERGED", "OBSERVING")
    for caller in ("parker", "ripley", "dallas", "mother"):
        with pytest.raises(Refused, match="is for its acceptor"):
            work.to(caller, "CLOSED", reason="Done.")
    work.to("ripley", "BLOCKED", reason="Waiting for the deploy.")
    with pytest.raises(Refused, match="can go to OBSERVING"):
        work.to("ripley", "CLOSED", reason="Done.")
    work.to("ripley", "OBSERVING", reason="It is deployed.")
    assert work.to("owner", "CLOSED")["outcome"] == "accepted"


def test_nothing_goes_on_without_what_it_needs(work):
    work.opened()
    work.to("parker", "INVESTIGATING")
    work.do("parker", "link", kind="evidence", to=PROOF)  # of the diagnosis
    work.to("parker", "DIAGNOSED", "FIX_FRAMED", "IMPLEMENTING", "VERIFYING")
    with pytest.raises(Refused, match="no evidence linked since the last change"):
        work.to("parker", "REVIEW")
    work.do("parker", "link", kind="evidence", to=PROOF)
    work.to("parker", "REVIEW")
    with pytest.raises(Refused, match="no review is linked since the last change by Dallas"):
        work.to("parker", "MERGED")
    for other in ("parker", "ripley", "mother", "owner"):
        with pytest.raises(Refused, match="a review is linked by Dallas"):
            work.do(other, "link", kind="review", to=PROOF)
    work.do("dallas", "link", kind="review", to=PROOF)
    with pytest.raises(Refused, match="no SquadOps pull request is linked"):
        work.to("parker", "MERGED")
    # Another pull request than the one that was reviewed takes the review and the evidence back.
    work.do("parker", "link", kind="pull_request", to=9)
    with pytest.raises(Refused, match="no evidence linked"):
        work.to("parker", "MERGED")
    work.do("parker", "link", kind="evidence", to=PROOF)
    work.do("dallas", "link", kind="review", to=PROOF)
    with pytest.raises(Refused, match="pull request 9 isn't merged"):
        work.to("parker", "MERGED")
    work.github.pulls[9] = True
    assert work.to("parker", "MERGED")["state"] == "MERGED"


def test_after_a_change_the_review_and_the_evidence_are_done_again(work):
    work.opened()
    work.reviewed()
    work.to("dallas", "IMPLEMENTING", reason="A case is missing.")
    assert work.issue()["body"].count("no longer counts as proof") == 2
    work.to("parker", "VERIFYING")
    with pytest.raises(Refused, match="no evidence"):
        work.to("parker", "REVIEW")


def test_the_review_is_of_the_work_as_it_is_now(work):
    work.opened()
    work.reviewed()
    work.to("dallas", "IMPLEMENTING", reason="A case is missing.")
    work.to("parker", "VERIFYING")
    work.do("parker", "link", kind="evidence", to=PROOF)
    work.to("parker", "REVIEW")
    work.github.pulls[9] = True
    with pytest.raises(Refused, match="no review is linked since the last change by Dallas"):
        work.to("parker", "MERGED")


def test_every_reviewer_has_to_have_reviewed(work):
    work.opened(holder="lambert", reviewers=["dallas", "parker"])
    work.to("lambert", "INVESTIGATING", "DIAGNOSED", "FIX_FRAMED", "IMPLEMENTING", "VERIFYING")
    work.do("lambert", "link", kind="evidence", to=PROOF)
    work.do("lambert", "link", kind="pull_request", to=9)
    work.to("lambert", "REVIEW")
    work.github.pulls[9] = True
    work.do("dallas", "link", kind="review", to=PROOF + "/1")
    with pytest.raises(Refused, match="since the last change by Parker"):
        work.to("lambert", "MERGED")
    work.do("parker", "link", kind="review", to=PROOF + "/2")
    assert work.to("lambert", "MERGED")["state"] == "MERGED"


@pytest.mark.parametrize("to, by", [("ESCALATED", "parker"), ("BLOCKED", "parker"), ("BLOCKED", "mother"), ("CLOSED", "ripley"), ("DESIGN_DRAFTING", "ripley")])
def test_a_stop_and_a_crossing_need_a_reason(work, to, by):
    work.opened()
    work.to("parker", "INVESTIGATING", "DIAGNOSED", "FIX_FRAMED", "IMPLEMENTING")
    with pytest.raises(Refused, match="needs a reason"):
        work.to(by, to)
    now = work.to(by, to, reason="The premise was wrong.")
    assert now["state"] == to and "> The premise was wrong." in work.github.said[200][-1]
    assert now.get("outcome") == ("dropped" if to == "CLOSED" else None) and now["lane"] == ("a" if to == "DESIGN_DRAFTING" else "b")


def test_a_blocked_item_goes_back_to_where_it_was_and_nowhere_else(work):
    work.opened()
    work.to("parker", "INVESTIGATING")
    work.to("mother", "BLOCKED", reason="The box is taken.")
    assert set(work.now()["next"]) == {"INVESTIGATING", "CLOSED"} and "**BLOCKED** (from INVESTIGATING)" in work.issue()["body"]
    now = work.to("parker", "INVESTIGATING", reason="It is free.")
    assert now["state"] == "INVESTIGATING" and "blocked_from" not in now


# ---- 3. the holder changing what is asked of it -----------------------------------------------------

CHANGES = {"scope": "Everything.", "excluded": "Nothing.", "acceptance": ["It compiles."], "validation": ["None."], "reviewers": ["dallas", "parker"],
           "class": "defect", "reservation": "res_2"}


@pytest.mark.parametrize("field", sorted(CHANGES))
def test_no_holder_changes_a_protected_field_and_the_planner_does(work, field):
    work.opened(holder="brett", lane="a")
    for caller in ("brett", "mother", "dallas", "parker"):
        with pytest.raises(Refused, match="only ripley or the owner changes what is asked"):
            work.do(caller, "amend", change={field: CHANGES[field]}, reason="Easier.")
    work.do("ripley", "amend", change={field: CHANGES[field]}, reason="The plan changed.")
    old = ITEM[field] if isinstance(ITEM[field], str) else ITEM[field][0]
    assert work.now()[field] == CHANGES[field] and f"**{field} before:**" in work.github.said[200][-1] and old in work.github.said[200][-1]


def test_the_acceptor_is_nobody_elses_to_set(work):
    work.opened()
    for caller in ("ripley", "owner"):
        with pytest.raises(Refused, match="the acceptor is owner"):
            work.do(caller, "amend", change={"acceptor": "ripley"}, reason="Faster.")


@pytest.mark.parametrize("way", ["holds it", "held it once", "took it after"])
def test_ripley_does_not_change_what_is_asked_of_work_that_she_holds_or_held(work, way):
    work.opened(lane="a", holder="parker" if way == "took it after" else "ripley")
    if way == "took it after":
        work.do("ripley", "assign", holder="ripley", reason="I draft it.")
    if way != "holds it":
        work.do("ripley", "assign", holder="parker", reason="Handed over.")
    with pytest.raises(Refused, match="Ripley holds this item, or has held it"):
        work.do("ripley", "amend", change={"acceptance": ["It is there."]}, reason="Easier.")
    work.do("owner", "amend", change={"acceptance": ["It is there."]}, reason="Ruled.")
    assert work.now()["acceptance"] == ["It is there."]


@pytest.mark.parametrize("change", [{"objective": "Else."}, {"holder": "ash"}, {"held_by": []}, {"state": "CLOSED"}, {"links": []}, {}, {"scope": ITEM["scope"]}])
def test_an_amendment_reaches_the_protected_fields_and_nothing_else(work, change):
    work.opened()
    with pytest.raises(Refused, match="unexpected|changes nothing"):
        work.do("owner", "amend", change=change, reason="Ruled.")


def test_an_amendment_takes_back_the_evidence_and_the_review(work):
    work.opened()
    work.reviewed()
    work.github.pulls[9] = True
    work.do("ripley", "amend", change={"acceptance": ["A gate of an hour keeps its lease."]}, reason="Ten minutes was too short.")
    with pytest.raises(Refused, match="no evidence linked since the last change"):
        work.to("parker", "MERGED")


# ---- 4. an invalid or exhausted reservation ---------------------------------------------------------

def test_without_a_ledger_nothing_is_admitted(work):
    work.writer.ledger = NoLedger()
    for caller in ("ripley", "owner"):
        with pytest.raises(Refused, match="there is no budget ledger yet"):
            work(caller, "open", **ITEM)
    assert work.github.writes == 0


def test_an_unknown_reservation_admits_nothing_and_a_used_up_one_stops_the_work(work):
    with pytest.raises(Refused, match="res_9 is not in the ledger"):
        work("ripley", "open", **{**ITEM, "reservation": "res_9"})
    work.opened()
    work.to("parker", "INVESTIGATING", "DIAGNOSED", "FIX_FRAMED", "IMPLEMENTING")
    work.ledger.good.remove("res_1")
    with pytest.raises(Refused, match="res_1 is not in the ledger, or it is used up"):
        work.to("parker", "VERIFYING")
    # It can stop, and it doesn't start again by being unblocked.
    work.to("parker", "BLOCKED", reason="The reservation is used up.")
    with pytest.raises(Refused, match="used up"):
        work.to("parker", "IMPLEMENTING", reason="Going on.")
    with pytest.raises(Refused, match="res_9"):
        work.do("ripley", "amend", change={"reservation": "res_9"}, reason="More.")
    work.do("ripley", "amend", change={"reservation": "res_2"}, reason="A second reservation.")
    assert work.to("parker", "IMPLEMENTING", reason="Going on.")["state"] == "IMPLEMENTING"


def test_a_merge_is_recorded_whatever_the_reservation_says(work):
    work.opened()
    work.reviewed()
    work.github.pulls[9] = True
    work.ledger.good.clear()
    assert work.to("parker", "MERGED")["state"] == "MERGED"


# ---- 5. an unauthorized reviewer or holder ----------------------------------------------------------

@pytest.mark.parametrize("caller", ["parker", "mother", "dallas", "brett"])
def test_nobody_gives_the_item_to_somebody_else_but_the_planner(work, caller):
    work.opened(lane="a")
    with pytest.raises(Refused, match="only ripley or the owner changes who holds"):
        work.do(caller, "assign", holder="ash", reason="Busy.")
    assert work.do("ripley", "assign", holder="ash", reason="It needs a reading first.")["holder"] == "ash"


def test_whoever_worked_on_it_never_reviews_it(work):
    work.opened(lane="a", holder="lambert", reviewers=["dallas", "parker"])
    with pytest.raises(Refused, match="Parker would review or accept"):
        work.do("ripley", "assign", holder="parker", reason="Handed over.")
    with pytest.raises(Refused, match="also reviewed by Parker"):
        work.do("ripley", "amend", change={"reviewers": ["dallas"]}, reason="Faster.")
    # Also when it has been handed on since.
    work.do("ripley", "assign", holder="ash", reason="Handed over.")
    with pytest.raises(Refused, match="also reviewed by Parker"):
        work.do("ripley", "amend", change={"reviewers": ["dallas"]}, reason="Faster.")


def test_somebody_who_held_it_is_not_made_its_reviewer_later(work):
    work.opened(lane="a")
    work.do("ripley", "assign", holder="ash", reason="Handed over.")
    with pytest.raises(Refused, match="Parker would review or accept work that they hold, or have held"):
        work.do("ripley", "amend", change={"reviewers": ["dallas", "parker"]}, reason="A second reading.")


@pytest.mark.parametrize("reviewers", [[], ["parker"], ["ripley"], ["dallas", "ash"], ["dallas", "dallas"], "dallas", [["dallas"]]])
def test_dallas_stays_a_reviewer(work, reviewers):
    work.opened()
    with pytest.raises(Refused, match="the reviewers are dallas"):
        work.do("owner", "amend", change={"reviewers": reviewers}, reason="Ruled.")


def test_a_finding_keeps_its_holder_until_it_is_proved(work):
    work.opened()
    work.to("parker", "INVESTIGATING")
    for state in ("INVESTIGATING", "BLOCKED"):
        if state == "BLOCKED":
            work.to("parker", "BLOCKED", reason="Waiting.")
        with pytest.raises(Refused, match="an item keeps its holder"):
            work.do("ripley", "assign", holder="ash", reason="Faster.")
    with pytest.raises(Refused, match="Brett doesn't hold"):
        work.to("parker", "INVESTIGATING", reason="Back.") and work.do("owner", "assign", holder="brett", reason="Ruled.")
    assert work.do("owner", "assign", holder="ash", reason="Ruled.")["holder"] == "ash"


# ---- 6. a duplicate or replayed request, and two at once --------------------------------------------

def test_the_same_request_twice_is_done_once(work):
    first = work("ripley", "open", "same", **ITEM)
    writes = work.github.writes
    assert work("ripley", "open", "same", **ITEM) == {**first, "replayed": True}
    work.restart()
    assert work("ripley", "open", "same", **ITEM) == {**first, "replayed": True} and work.github.writes == writes and len(work.github.issues) == 1


@pytest.mark.parametrize("caller, change", [("ripley", {"title": "Another"}), ("owner", {})])
def test_a_request_id_is_nobody_elses(work, caller, change):
    work("ripley", "open", "same", **ITEM)
    with pytest.raises(Refused, match="belongs to another request"):
        work(caller, "open", "same", **{**ITEM, **change})


@pytest.mark.parametrize("command, caller, args", [("move", "parker", {"to": "INVESTIGATING"}), ("link", "parker", {"kind": "evidence", "to": PROOF}),
                                                   ("assign", "ripley", {"holder": "ash", "reason": "r"}), ("amend", "ripley", {"change": {"scope": "s"}, "reason": "r"})])
@pytest.mark.parametrize("state, revision", [("INVESTIGATING", 1), ("FINDING", 2), ("FINDING", 0), ("FINDING", True), ("FINDING", "1")])
def test_a_change_to_an_item_that_has_moved_is_refused(work, command, caller, args, state, revision):
    work.opened()
    with pytest.raises(Refused, match="is in FINDING at revision 1 now"):
        work(caller, command, item="NW-1", state=state, revision=revision, **args)
    assert work(caller, command, item="NW-1", state="FINDING", revision=1, **args)["revision"] == 2


def test_a_second_writer_does_not_start(work):
    with pytest.raises(Refused, match="another work writer is running"):
        Writer(work.path, work.github, work.ledger)


# ---- 7. an edit outside the writer ------------------------------------------------------------------

EDITS = {"title": lambda i: i.update(title="Something else"), "body": lambda i: i.update(body=i["body"].replace("ten minutes", "one minute")),
         "state": lambda i: i.update(state="closed"), "labels": lambda i: i["labels"].append({"name": "state:CLOSED"})}


@pytest.mark.parametrize("field", EDITS)
def test_an_edit_outside_the_writer_stops_the_item_until_the_owner_rules(work, field):
    work.opened()
    work.opened()
    EDITS[field](work.issue())
    edited = copy.deepcopy(work.issue())
    assert work.writer.reconcile() == [{"item": "NW-1", "issue": 200, "changed_outside": field}]
    assert f"changed outside the work record** ({field})" in work.github.said[200][-1] and work.issue() == edited
    said = len(work.github.said[200])
    assert work.writer.reconcile() and len(work.github.said[200]) == said  # told once
    for caller in ("parker", "owner"):
        with pytest.raises(Refused, match="changed outside the writer"):
            work.to(caller, "INVESTIGATING")
    with pytest.raises(Refused, match="only the owner rules"):
        work("ripley", "restore", item="NW-1", reason="It was me.")
    work("owner", "restore", item="NW-1", reason="It stays as it was.")
    assert work.agrees() and work.writer.reconcile() == []
    assert work.to("parker", "INVESTIGATING")["state"] == "INVESTIGATING"
    assert work.to("parker", "INVESTIGATING", item="NW-2")["state"] == "INVESTIGATING"  # the other item never waited


def test_an_edit_that_the_next_change_finds_is_never_written_over(work):
    work.opened()
    EDITS["body"](work.issue())
    with pytest.raises(Refused, match="changed outside the writer"):
        work.to("parker", "INVESTIGATING")
    assert "one minute" in work.issue()["body"] and work.now()["state"] == "FINDING" and work.now()["blocked_by_an_edit"] == "body"
    assert "one minute" in work.writer.db.execute("SELECT found FROM journal WHERE state='refused'").fetchone()[0]
    assert work.writer.reconcile()[0]["changed_outside"] == "body" and "changed outside" in work.github.said[200][-1]


def test_an_edit_that_somebody_undoes_still_waits_for_the_owner(work):
    work.opened()
    as_it_was = copy.deepcopy(work.issue())
    EDITS["body"](work.issue())
    work.writer.reconcile()
    work.github.issues[200] = as_it_was
    assert work.writer.reconcile()[0]["changed_outside"] == "body"
    with pytest.raises(Refused, match="changed outside the writer"):
        work.to("parker", "INVESTIGATING")
    work("owner", "restore", item="NW-1", reason="It is as it was.")
    assert work.to("parker", "INVESTIGATING")


def test_an_issue_that_is_gone_stops_its_item(work):
    work.opened()
    kept = work.github.issues.pop(200)
    assert work.writer.reconcile() == [{"item": "NW-1", "issue": 200, "changed_outside": "gone"}]
    work.github.issues[200] = kept
    work("owner", "restore", item="NW-1", reason="It is back.")
    assert work.writer.reconcile() == []


def test_other_labels_and_comments_are_anybodys(work):
    work.opened()
    work.issue()["labels"].append({"name": "question"})
    work.issue()["body"] = work.issue()["body"].replace("\n", "\r\n") + "\n"  # as GitHub's own editor saves it
    work.github.said[200].append("Looks good.")
    assert work.writer.reconcile() == [] and work.to("parker", "INVESTIGATING")


def test_no_request_can_pass_for_the_notice_of_an_outside_edit(work):
    work.opened()
    work.do("ripley", "amend", rid="nostromo-outside", change={"scope": "s"}, reason="<!-- nostromo-outside: NW-1 2 -->")
    EDITS["body"](work.issue())
    work.writer.reconcile()
    assert "changed outside the work record" in work.github.said[200][-1]


# ---- an interruption at every step ------------------------------------------------------------------

@pytest.mark.parametrize("error", [Killed(), Away("no answer from GitHub (TimeoutError)")], ids=["killed", "no answer"])
@pytest.mark.parametrize("when", ["before", "after"])
@pytest.mark.parametrize("write", [1, 2])
@pytest.mark.parametrize("command", ["open", "move"])
def test_a_change_that_is_cut_off_is_completed_once(work, command, write, when, error):
    if command == "move":
        work.opened()
    work.github.faults[work.github.writes + write] = when, error

    def ask():
        return work("ripley", "open", "cut", **ITEM) if command == "open" else work("parker", "move", "cut", item="NW-1", state="FINDING", revision=1, to="INVESTIGATING")
    try:
        answer = ask()
        assert not answer["confirmed"] and "it is in the journal" in answer["waiting"]
    except Killed:
        pass
    if command == "move":
        # Nothing that needs a confirmed state goes on.
        with pytest.raises(Refused, match="isn't confirmed on GitHub yet"):
            work.github.down = True
            work("parker", "link", item="NW-1", state="FINDING", revision=1, kind="evidence", to=PROOF)
        work.github.down = False
    work.restart()
    work.clock += CREATE_AGAIN_S
    work.writer.settle_all()
    done = ask()
    assert done["confirmed"] and done["replayed"] and done["state"] == ("FINDING" if command == "open" else "INVESTIGATING")
    assert len(work.github.issues) == 1 and work.agrees()


def test_a_creation_without_an_answer_is_not_made_again_at_once(work):
    work.github.faults[1] = "before", Away("no answer from GitHub (TimeoutError)")
    assert not work("ripley", "open", "cut", **ITEM)["confirmed"]
    work.clock += CREATE_AGAIN_S - 1
    assert not work("ripley", "open", "cut", **ITEM)["confirmed"] and work.github.issues == {}
    work.clock += 1
    assert work("ripley", "open", "cut", **ITEM)["confirmed"] and len(work.github.issues) == 1


def test_what_github_refuses_is_taken_back(work):
    work.opened()
    work.github.faults[work.github.writes + 1] = "before", Refused("GitHub refused the writer's request (HTTP 422)")
    for _ in range(2):
        with pytest.raises(Refused, match="HTTP 422"):
            work("parker", "move", "no", item="NW-1", state="FINDING", revision=1, to="INVESTIGATING")
    assert work.now()["state"] == "FINDING" and work.agrees() and work.to("parker", "INVESTIGATING")


@pytest.mark.parametrize("command", ["open", "move"])
def test_a_change_that_may_have_arrived_is_not_given_up_because_a_read_is_refused(work, command):
    """The App is suspended right after a write whose answer was lost."""
    if command == "move":
        work.opened()
    work.github.faults[work.github.writes + 1] = "after", Away("no answer from GitHub (TimeoutError)")
    if command == "open":
        work("ripley", "open", **ITEM)
    else:
        work.to("parker", "INVESTIGATING")
    work.github.shut = True
    work.writer.settle_all()
    assert work.writer.db.execute("SELECT count(*) FROM journal WHERE state='pending'").fetchone()[0] == 1
    work.github.shut = False
    assert work.writer.reconcile() == [] and work.agrees() and len(work.github.issues) == 1


def test_with_github_away_changes_wait_and_checks_refuse(work):
    work.opened()
    work.github.down = True
    assert not work.to("parker", "INVESTIGATING")["confirmed"]
    with pytest.raises(Refused, match="nothing was changed, and the request can be made again"):
        work("ripley", "open", **ITEM)
    assert work.writer.reconcile() == []
    work.github.down = False
    assert work.writer.reconcile() == [] and work.now()["confirmed"] and work.agrees()


def test_the_next_request_completes_what_waited(work):
    work.opened()
    work.github.down = True
    work.to("parker", "INVESTIGATING")
    work.github.down = False
    assert work("parker", "move", item="NW-1", state="INVESTIGATING", revision=2, to="DIAGNOSED")["confirmed"] and work.agrees()


def test_an_edit_during_an_outage_wins_over_the_change_that_waited(work):
    work.opened()
    work.github.down = True
    work.to("parker", "INVESTIGATING")
    work.github.down = False
    EDITS["body"](work.issue())
    assert work.writer.reconcile() == [{"item": "NW-1", "issue": 200, "changed_outside": "body"}] and work.now()["state"] == "FINDING"


# ---- what is written on a public repository ---------------------------------------------------------

@pytest.mark.parametrize("written, shown", [
    ("ask @jasonLadd", "ask @\u2060jasonLadd"), ("backspring-labs/squad-ops#12", "backspring-labs/squad-ops#\u206012"),
    ("https://github.com/backspring-labs/squad-ops/issues/3#c", "https://redirect.github.com/backspring-labs/squad-ops/issues/3#c"),
    ("www.github.com/a/b/pull/1", "https://redirect.github.com/a/b/pull/1"), ("https://redirect.github.com/a", "https://redirect.github.com/a"),
    ("--> <!-- @x", "--&gt; &lt;!-- @\u2060x"), ("mail a@b, 5 # 3", "mail a@\u2060b, 5 # 3")])
def test_text_calls_nobody_and_links_nothing(written, shown):
    assert quiet(written) == shown


def test_no_text_of_an_item_can_imitate_the_record(work):
    forged = "--> <!-- nostromo-work: NW-9 cut {} --> <!-- nostromo-request: r9 -->"
    work.opened(**{k: forged if isinstance(ITEM[k], str) else [forged] for k in ("objective", "scope", "excluded", "acceptance", "validation", "evidence_required", "escalate_when")})
    work.to("mother", "BLOCKED", reason=forged)
    assert work.issue()["body"].count("<!--") == work.issue()["body"].count("-->") == 1
    assert work.github.said[200][-1].count("<!--") == work.github.said[200][-1].count("-->") == 1


@pytest.mark.parametrize("kind, to", [("evidence", "http://x.example"), ("evidence", "https://x.example/(a)"), ("evidence", "https://x.example/ @y"), ("evidence", 3),
                                      ("pull_request", 77), ("pull_request", "9"), ("campaign", "a b"), ("anything", PROOF), ("review", PROOF)])
def test_a_link_is_what_it_says(work, kind, to):
    work.opened()
    with pytest.raises(Refused):
        work.do("dallas" if kind == "review" else "parker", "link", kind=kind, to=to)


def test_an_item_that_github_would_not_take_is_refused_before(work):
    with pytest.raises(Refused, match="too long for one issue"):
        work("ripley", "open", **{**ITEM, **{k: ["&" * 400] * 12 for k in ("acceptance", "validation", "evidence_required", "escalate_when")}})
    assert work.github.writes == 0


def test_reads_are_for_everybody_and_say_what_may_follow(work):
    work.opened()
    work.opened(holder="ash", lane="a")
    assert [i["item"] for i in work.writer.handle("brett", {"command": "list", "args": {}})] == ["NW-1", "NW-2"]
    assert [i["item"] for i in work.writer.handle("brett", {"command": "list", "args": {"holder": "ash"}})] == ["NW-2"]
    assert work.now()["next"]["INVESTIGATING"] == ["holder"]
    with pytest.raises(Refused, match="unknown command"):
        work("owner", "delete", item="NW-1")


# ---- the two files that hold the rules --------------------------------------------------------------

def test_every_state_is_reached_and_every_name_is_known():
    lanes = yaml.safe_load((CREW / "lifecycle.yaml").read_text())["lanes"]
    rules = yaml.safe_load((CREW / "work.yaml").read_text())
    roster = set(yaml.safe_load((CREW / "manifest.yaml").read_text())["agents"])
    assert {rules["planner"], *rules["holders"], *rules["reviewers"], *rules["also_reviewed"]} <= roster
    assert not set(rules["reviewers"]) & set(rules["holders"]) and rules["acceptors"] == ["owner"]
    steps = (CREW.parent / "docs/specs/nostromo-1-0-commissioning-plan.md").read_text()
    assert all(f"\n| {step} | " in steps for step in rules["plan_items"])
    for lane in lanes.values():
        reached, new = set(), {lane["initial"]}
        while new:
            reached |= new
            new = {to for state in new for to in lane["states"][state]} - reached
        assert reached == set(lane["states"]) and lane["states"]["CLOSED"] == {}
        assert set(lane.get("one_holder", [])) <= reached and all(set(s) <= reached for s in lane["never_held_by"].values())
        for moves in lane["states"].values():
            for move in moves.values():
                assert set(move) <= {"by", "needs"} and set(move["by"]) <= {"holder", "reviewer", "acceptor", "planner", "owner"}
                assert set(move.get("needs", ())) <= {"evidence", "reviews", "merged", "reason"}
