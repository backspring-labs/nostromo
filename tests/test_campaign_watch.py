"""The campaign controller's posts: plain English, whose move it is, the owner mentioned only on theirs."""
import sqlite3

import pytest

from runtime.campaigns.watch import Watcher, analysis_to_come, fingerprint, labels, next_actor, notice, report, running_out
from test_campaign_closing import NOTHING

BASE = {"campaign_id": "cmp_a", "project_id": "prj-shelfnote", "created_at": "2026-11-01T15:45:32Z",
        "updated_at": "2026-11-01T16:52:51Z", "objective": {"target_accepted_increments": 3,
        "statement": "work the goals.md backlog"}}


def packet(state, outcome=None, control=None, jobs=(), ledger=(), analysis=None):
    return {"campaign": {**BASE, "state": state, "outcome": outcome}, "ledger": list(ledger), "escalations": [],
            "crew_policy": {"paid_dispatches": 16}, "analysis": analysis,
            "automation": {"control": control or {"state": "active"}, "jobs": list(jobs)}}


def test_a_working_campaign_says_what_the_squad_is_doing_and_whose_move_it_is():
    text, yours = notice(packet("at_proposal"), "ShelfNote campaign 1")
    assert text == ("ShelfNote campaign 1: the squad is proposing the next increment. "
                    "0 of 3 increments accepted; 0 of 16 reviews used. Next: the squad.")
    assert yours is False and "cmp_" not in text and "{" not in text


def test_a_ruling_in_progress_names_the_reviewer_whose_turn_it_is():
    jobs = [{"role": "ripley", "state": "done", "reserved": 1}, {"role": "dallas", "state": "queued", "reserved": 0}]
    text, _ = notice(packet("awaiting_ruling", jobs=jobs), "ShelfNote campaign 1")
    assert text.endswith("1 of 16 reviews used. Next: Dallas.")


def test_a_pause_for_the_owner_is_marked_as_the_owners_move():
    text, yours = notice(packet("paused", control={"state": "parked", "reason": "Ripley requires an owner decision"}),
                         "ShelfNote campaign 1")
    assert text.startswith("ShelfNote campaign 1: paused for you. Ripley requires an owner decision.")
    assert text.endswith("Next: you.") and yours is True


def test_a_pause_mother_made_herself_is_her_move_and_does_not_call_the_owner():
    own = {**packet("paused"), "own_pause": True}
    text, yours = notice(own, "ShelfNote campaign 1")
    assert text == ("ShelfNote campaign 1: Mother has paused it, and resumes it herself. "
                    "0 of 3 increments accepted; 0 of 16 reviews used. Next: Mother.")
    assert yours is False
    # Any other pause is the owner's, and so is hers once the broker stops calling it hers.
    other = {**packet("paused"), "own_pause": False}
    text, yours = notice(other, "ShelfNote campaign 1")
    assert text.startswith("ShelfNote campaign 1: it is paused.") and text.endswith("Next: you.") and yours is True
    assert notice(packet("paused"), "ShelfNote campaign 1") == (text, True)
    # When it changes hands, that is news.
    assert fingerprint(own) != fingerprint(other)
    # A campaign the crew set aside is the owner's, whatever is said of the pause.
    parked = {**packet("paused", control={"state": "parked", "reason": "Ripley requires an owner decision"}), "own_pause": True}
    text, yours = notice(parked, "ShelfNote campaign 1")
    assert text.startswith("ShelfNote campaign 1: paused for you.") and text.endswith("Next: you.") and yours is True


def test_the_watcher_posts_mothers_pause_without_calling_the_owner_and_calls_when_it_changes_hands():
    db = sqlite3.connect(":memory:")
    posts, pages = [], []
    hers = {**packet("paused", control={"state": "active", "deadline": 1793596763.0}), "own_pause": True}
    states = iter([hers, hers, {**hers, "own_pause": False}])
    current = {}

    def rpc(request):
        if request["command"] == "tracked":
            current["p"] = next(states)
            return [{"id": "cmp_a", "channel": "c", "thread": "t"}]
        return current["p"]
    watcher = Watcher(db, rpc, lambda item, text, yours: posts.append((text, yours)), lambda *_: None,
                      lambda channel, page: pages.append(page))
    watcher.poll(); watcher.poll(); watcher.poll()
    assert posts == [
        ("ShelfNote campaign 1: Mother has paused it, and resumes it herself. 0 of 3 increments accepted; "
         "0 of 16 reviews used. Next: Mother.", False),
        ("@jladd ShelfNote campaign 1: it is paused. 0 of 3 increments accepted; 0 of 16 reviews used. Next: you.", True)]
    # The canvas says the same, and asks the owner for nothing while the pause is hers.
    assert len(pages) == 2
    assert "Mother has paused it, and resumes it herself" in pages[0] and "Waiting for you" not in pages[0]
    assert "it is paused" in pages[1] and "Waiting for you" in pages[1]


def test_the_cutoff_warning_is_for_a_campaign_that_waits_for_the_owner():
    soon = {"state": "active", "deadline": 1000 + 600}
    assert running_out({**packet("paused", control=soon), "own_pause": False}, now=1000) is True
    assert running_out({**packet("paused", control=soon), "own_pause": True}, now=1000) is False


def test_naming_mothers_pause_changes_no_other_campaigns_fingerprint():
    # What the watcher computed before it knew of Mother's pause. A change here makes it post about
    # every tracked campaign again, unless FINGERPRINT_FORMAT is raised with it.
    assert fingerprint(packet("at_proposal")) == "1166a40ba0365dd2ca4f5ccfbeb2bf73996f746cc37bf14cc9510cf39cd0e07e"
    assert fingerprint(packet("paused")) == "e67b7b10d4b2af2eaab0c8307d41309d68767bb1f6b8abaee049564d5c488595"
    for state in ("at_proposal", "awaiting_ruling", "paused", "escalated", "completed"):
        assert fingerprint({**packet(state), "own_pause": False}) == fingerprint(packet(state))


ASKED = [{"role": "ripley", "kind": "analysis", "state": "queued"}]
CUTOFF = {"deadline": 10000.0, "reason": "deadline reached"}


@pytest.mark.parametrize("control,jobs,now,comes", [
    # She is asked three minutes after an abort. Until then no job says so.
    ({"state": "active", "deadline": 10000.0}, [], 5000, True),
    ({"state": "active", "deadline": 10000.0}, ASKED, 5000, True),
    # On hold as it closed: she is asked at the cutoff, and at most half an hour later.
    ({"state": "parked", "deadline": 10000.0}, [], 5000, True),
    ({"state": "parked", "deadline": 10000.0}, [], 10000 + 1800 - 900 + 1, False),
    ({"state": "expired", **CUTOFF}, [], 10000 + 1800 - 900, True),
    ({"state": "expired", **CUTOFF}, [], 10000 + 1800 - 900 + 1, False),
    ({"state": "expired", **CUTOFF}, ASKED, 99999, True),
    ({"state": "expired", "deadline": 10000.0, "reason": "something else"}, [], 5000, False),
    # Asked once. An analysis that failed is never asked for again.
    *[({"state": "active", "deadline": 10000.0}, [{**ASKED[0], "state": state}], 5000, False)
      for state in ("failed", "uncertain", "cancelled")],
    # Another review says nothing of it.
    ({"state": "active", "deadline": 10000.0}, [{**ASKED[0], "kind": "decision", "state": "done"}], 5000, True),
    ({"state": "closed", "deadline": 10000.0}, [], 5000, False),
])
def test_the_status_and_the_report_agree_on_whether_an_analysis_is_to_come(monkeypatch, control, jobs, now, comes):
    import time
    from runtime.campaigns.watch import no_analysis
    monkeypatch.setattr(time, "time", lambda: now)
    closed = packet("completed", "aborted", control=control, jobs=jobs)
    assert analysis_to_come(closed) is comes
    assert next_actor(closed) == ("Ripley, for the closing analysis" if comes else "nobody; it has closed, with no closing analysis to come")
    assert no_analysis(closed).startswith("Pending." if comes else "There is none, and none is to come.")


def test_the_report_says_when_an_analysis_waits_for_the_cutoff(monkeypatch):
    import time
    from runtime.campaigns.watch import no_analysis
    monkeypatch.setattr(time, "time", lambda: 1798150000.0)
    assert no_analysis(packet("completed", "aborted", control={"state": "parked", "deadline": 1798152232.0})) == (
        "Pending. The crew's reviews were on hold when it closed, so Ripley is asked at its cutoff, 5:43 pm ET, Thu Dec 24. "
        "Her analysis will be added here.")


def test_a_campaign_without_the_crews_reviews_gets_no_analysis():
    assert analysis_to_come({**packet("completed", "aborted"), "automation": None}) is False


def test_a_closed_campaign_waits_for_ripleys_analysis_then_for_nobody():
    analysing = packet("completed", "aborted", jobs=[{"role": "ripley", "kind": "analysis", "state": "queued"}])
    text, _ = notice(analysing, "ShelfNote campaign 1")
    assert "closed. It was aborted." in text and text.endswith("Next: Ripley, for the closing analysis.")
    without = [{"role": "ripley", "kind": "analysis", "state": "failed"}]
    text, _ = notice(packet("completed", "aborted", jobs=without), "ShelfNote campaign 1")
    assert text.endswith("Next: nobody; it has closed, with no closing analysis to come.")
    text, _ = notice(packet("completed", "aborted", analysis={"analysis": "Done."}), "ShelfNote campaign 1")
    assert text.endswith("Next: nobody; it has closed.")


def test_review_jobs_changing_state_is_not_news():
    queued = packet("awaiting_ruling", jobs=[{"role": "ripley", "state": "queued"}])
    claimed = packet("awaiting_ruling", jobs=[{"role": "ripley", "state": "claimed"}])
    assert fingerprint(queued) == fingerprint(claimed)
    assert fingerprint(queued) != fingerprint(packet("paused", control={"state": "parked", "reason": "x"}))


def test_campaigns_are_numbered_per_product_in_start_order():
    a = packet("completed"); b = packet("at_proposal")
    b["campaign"] = {**b["campaign"], "campaign_id": "cmp_b", "created_at": "2026-11-02T10:00:00Z"}
    other = packet("at_proposal"); other["campaign"] = {**other["campaign"], "project_id": "group_run"}
    names = labels({"cmp_a": a, "cmp_b": b, "cmp_c": other})
    assert names == {"cmp_a": "ShelfNote campaign 1", "cmp_b": "ShelfNote campaign 2", "cmp_c": "Group Run campaign 1"}


def test_the_closing_record_reads_as_a_summary_not_a_dump():
    returned = {"number": 1, "proposal": "prop_a", "version": 1, "cycle": "cyc_a", "submitted_at": "2026-11-01T16:00:00Z", "accepted_gaps": [],
                "ruling": {"decision": "returned_for_revision", "reason": "Revise the acceptance source first. More.", "by": "campaign-supervisor",
                           "cites": [], "answer": None, "at": "2026-11-01T16:02:05Z", "waited_s": 125}}
    text = report(packet("completed", "aborted"), {**NOTHING, "proposals": [returned]}, "ShelfNote campaign 1")
    assert text.startswith("# ShelfNote campaign 1: closed")
    assert "**Ran:** 10:45 am ET, Nov 1 to 11:52 am ET, Nov 1." in text
    assert ("1. **Proposal 1, version 1: returned for revision**, by the crew, 2 min 5 s after it was submitted at 11:00 am ET, Nov 1. "
            "Revise the acceptance source first. More.") in text
    assert "```json" not in text and "{" not in text


def test_the_owner_is_mentioned_only_on_their_move():
    db = sqlite3.connect(":memory:")
    posts = []
    states = iter([packet("at_proposal"), packet("paused", control={"state": "parked", "reason": "Ripley requires an owner decision"})])
    current = {}
    def rpc(request):
        if request["command"] == "tracked":
            current["p"] = next(states)
            return [{"id": "cmp_a", "channel": "c", "thread": "t"}]
        return current["p"]
    watcher = Watcher(db, rpc, lambda item, text, yours: posts.append((text, yours)), lambda *_: None)
    watcher.poll(); watcher.poll()
    assert [yours for _, yours in posts] == [False, True]
    assert not posts[0][0].startswith("@") and posts[1][0].startswith("@jladd ")


def test_the_closing_record_says_why_a_campaign_was_stopped():
    p = packet("completed", "aborted")
    ended = {"seq": 9, "operation": "abort", "reason": "Owner decision: the scope excluded the criterion files."}
    assert "**Why it ended:** Owner decision: the scope excluded the criterion files." in report(p, {**NOTHING, "ended": ended}, "ShelfNote campaign 1")


def test_a_registered_product_keeps_its_own_spelling():
    from runtime.campaigns.watch import product
    assert product("prj-shelfnote") == "ShelfNote" and product("group_run") == "Group Run"


def test_a_new_fingerprint_format_is_adopted_silently_not_announced():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE watched(id TEXT PRIMARY KEY, fingerprint TEXT, failures INTEGER, report TEXT)")
    db.execute("INSERT INTO watched VALUES('cmp_a','old-format-fingerprint',0,'30023:x:closing-cmp_a')")
    db.commit()
    posts, notes = [], []
    rpc = lambda r: [{"id": "cmp_a", "channel": "c", "thread": "t"}] if r["command"] == "tracked" else packet("completed", "aborted")
    Watcher(db, rpc, lambda item, text, yours: posts.append(text), lambda *a: notes.append(a)).poll()
    assert posts == [] and notes == []
    Watcher(db, rpc, lambda item, text, yours: posts.append(text), lambda *a: notes.append(a)).poll()
    assert posts == [] and notes == [], "nothing changed since adoption, so still nothing to say"


def test_a_fresh_watcher_still_announces():
    db = sqlite3.connect(":memory:")
    posts = []
    rpc = lambda r: [{"id": "cmp_a", "channel": "c", "thread": "t"}] if r["command"] == "tracked" else packet("at_proposal")
    Watcher(db, rpc, lambda item, text, yours: posts.append(text), lambda *a: None).poll()
    assert len(posts) == 1


def test_a_refused_launch_is_the_squads_wait_not_the_owners_move():
    # SquadOps retries launch_blocked on its own and escalates if it never launches.
    text, yours = notice(packet("launch_blocked"), "ShelfNote campaign 1")
    assert "retries on its own" in text and text.endswith("Next: the squad.") and yours is False


SHELF = {**BASE, "objective": {"target_accepted_increments": 3,
                               "statement": "Find, track and organise a shelf. In order: Search; Reading status; Tags"}}


def stepped(kind, status, ledger=()):
    p = packet("building", ledger=ledger)
    p["campaign"] = {**SHELF, "state": "building", "outcome": None}
    p["progress"] = {"cycles": [{"runs": [{"workload_type": "proposal", "status": "completed", "started_at": "2026-11-02T02:23:35Z"},
                                          {"workload_type": kind, "status": status, "started_at": "2026-11-02T02:39:26Z"}]}]}
    return p


def test_an_accepted_increment_counts_when_squadops_reports_its_outcome_as_a_record():
    # 2026-11-01: the ledger's outcome is {"verdict": "accepted", ...}; reading only a string counted none.
    row = {"cycle_id": "c1", "run_id": "r1", "ruling": {"decision": "approved"},
           "outcome": {"action": "propose", "ending": "assessed", "verdict": "accepted"}}
    text, _ = notice(packet("building", ledger=[row]), "ShelfNote campaign 4")
    assert "1 of 3 increments accepted" in text


def test_the_squads_step_is_named_with_its_increment():
    text, _ = notice(stepped("implementation", "running"), "ShelfNote campaign 4")
    assert text.startswith("ShelfNote campaign 4: the squad is building Search.")
    text, _ = notice(stepped("framing", "completed"), "ShelfNote campaign 4")
    assert "the squad finished planning how to build Search" in text


def test_a_new_step_is_news():
    assert fingerprint(stepped("framing", "running")) != fingerprint(stepped("implementation", "running"))


def test_the_campaigns_canvas_shows_running_and_recent_and_republishes_only_on_change():
    from runtime.campaigns.watch import canvas
    held = packet("paused", control={"state": "parked", "reason": "evidence_size_hold: x", "deadline": 1793596763.0})
    done = packet("completed", outcome="aborted")
    page = canvas({"cmp_a": held, "cmp_b": done}, {"cmp_a": "ShelfNote campaign 5", "cmp_b": "ShelfNote campaign 4"})
    assert "## Running" in page and "**ShelfNote campaign 5**: paused for you." in page
    assert "Cutoff 12:19 am ET, Mon Nov 2." in page and "Waiting for you" in page
    assert "**ShelfNote campaign 4**, closed" in page and "it was aborted" in page
    assert "cmp_" not in page

    published = []
    db = sqlite3.connect(":memory:")
    rpc_packets = {"cmp_a": held}

    def rpc(request):
        if request["command"] == "tracked":
            return [{"id": "cmp_a", "channel": "chan", "thread": "t" * 64}]
        if request["command"] == "packet":
            return rpc_packets[request["args"]["campaign"]]
        return {}
    watcher = Watcher(db, rpc, lambda *a: None, lambda *a: None, lambda channel, page: published.append((channel, page)))
    watcher.poll()
    watcher.poll()
    assert len(published) == 1 and published[0][0] == "chan"


def test_crew_written_goal_items_cant_put_live_links_on_the_canvas():
    from runtime.campaigns.watch import canvas
    p = stepped("implementation", "running")
    p["campaign"]["objective"] = {**p["campaign"]["objective"], "statement": "x. In order: [Search](https://evil.example); Tags"}
    page = canvas({"cmp_a": p}, {"cmp_a": "ShelfNote campaign 5"})
    assert "[Search](" not in page and "\\[Search\\]" in page


def test_a_repair_says_the_first_build_failed_its_checks():
    p = stepped("implementation", "running")
    p["campaign"]["state"] = "repairing"
    text, _ = notice(p, "ShelfNote campaign 4")
    assert text.startswith("ShelfNote campaign 4: the first build of Search didn't pass its checks; the squad is repairing it.")


def test_a_held_campaign_warns_half_an_hour_before_its_cutoff(monkeypatch):
    import time
    held = packet("paused", control={"state": "parked", "reason": "evidence_size_hold: too big", "deadline": 1793596763.0})
    monkeypatch.setattr(time, "time", lambda: 1793596763.0 - 3600)
    early = fingerprint(held)
    assert "cutoff" not in notice(held, "ShelfNote campaign 4")[0]
    monkeypatch.setattr(time, "time", lambda: 1793596763.0 - 1500)
    assert fingerprint(held) != early, "crossing into the last half hour is news"
    text, yours = notice(held, "ShelfNote campaign 4")
    assert "It stops at its cutoff, 12:19 am ET, Mon Nov 2, in under half an hour" in text and yours
    # The warning asks the owner for an answer. A pause that is Mother's to lift asks them for none,
    # so its post stays as it is, and crossing into the last half hour isn't news.
    hers = {**packet("paused", control={"state": "active", "deadline": 1793596763.0}), "own_pause": True}
    assert notice(hers, "ShelfNote campaign 4") == (
        "ShelfNote campaign 4: Mother has paused it, and resumes it herself. 0 of 3 increments accepted; "
        "0 of 16 reviews used. Next: Mother.", False)
    late = fingerprint(hers)
    monkeypatch.setattr(time, "time", lambda: 1793596763.0 - 3600)
    assert fingerprint(hers) == late


def test_a_hold_reads_in_plain_words_in_the_thread():
    held = packet("paused", control={"state": "parked", "reason": "evidence_size_hold: complete evidence exceeds the limit"})
    text, _ = notice(held, "ShelfNote campaign 4")
    assert "paused for you. Its evidence was too large for a single review call" in text and "evidence_size_hold" not in text


def _squadops(campaigns, away):
    """A watcher over these campaigns, by ID; the ones in the set `away` can't be read. Returns it with its posts."""
    posts = []

    def rpc(request):
        if request["command"] == "tracked":
            return [{"id": cid, "channel": "c", "thread": "t-" + cid, "definition": "crew-" + cid} for cid in campaigns]
        cid = request["args"].get("campaign")
        if cid in away:
            raise OSError("unavailable")
        return campaigns[cid] if request["command"] == "packet" else NOTHING if request["command"] == "closing" else {}
    return Watcher(sqlite3.connect(":memory:"), rpc, lambda item, text, yours: posts.append((item["id"], text, yours)),
                   lambda cid, *_: "30023:x:closing-" + cid), posts


def _begun(cid, day, state):
    made = packet(state, "aborted" if state == "completed" else None)
    made["campaign"] = {**made["campaign"], "campaign_id": cid, "created_at": f"2026-11-0{day}T10:00:00Z"}
    return made


def test_when_squadops_is_away_the_owner_hears_once_which_campaign_it_is_about():
    # 2026-12-27: 15 posts about "this campaign", one for each closed campaign.
    campaigns = {"cmp_a": _begun("cmp_a", 1, "completed"), "cmp_b": _begun("cmp_b", 2, "completed"),
                 "cmp_c": _begun("cmp_c", 3, "at_proposal")}
    away = set()
    watcher, posts = _squadops(campaigns, away)
    watcher.poll()
    posts.clear()
    away.update(campaigns)
    for _ in range(5):
        watcher.poll()
    assert [(cid, yours) for cid, _text, yours in posts] == [("cmp_c", True)]
    assert posts[0][1].startswith("@jladd I couldn't read the state of ShelfNote campaign 3 three times in a row")


def test_a_campaign_keeps_its_number_while_an_earlier_one_cant_be_read():
    campaigns = {"cmp_a": _begun("cmp_a", 1, "completed"), "cmp_b": _begun("cmp_b", 2, "at_proposal")}
    away = set()
    watcher, posts = _squadops(campaigns, away)
    watcher.poll()
    posts.clear()
    away.add("cmp_a")
    campaigns["cmp_b"] = _begun("cmp_b", 2, "completed")
    watcher.poll()
    assert len(posts) == 1 and posts[0][1].startswith("ShelfNote campaign 2: closed.")


def test_a_campaign_never_read_is_named_by_its_definition_and_still_told():
    watcher, posts = _squadops({"cmp_a": _begun("cmp_a", 1, "completed")}, {"cmp_a"})
    for _ in range(4):
        watcher.poll()
    assert len(posts) == 1 and "the state of the campaign crew-cmp_a three times" in posts[0][1]
