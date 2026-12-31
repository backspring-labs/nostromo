"""Who a role names when it reports: whoever acts next, Mother for progress, and Ripley only for a technical decision.

In batch 2 (2026-12-30) every prompt said to name whoever had handed out the work. That was always Ripley, so each
"PR is up" and "approved" was a paid turn: about $6.60 of her $13.37, and another $4.60 went into following stuck work.
"""
import re
from pathlib import Path

import pytest
from test_work_posts import begun, desk  # noqa: F401  (desk is a fixture)

from runtime.campaigns.core import Refused

ROOT = Path(__file__).resolve().parents[1]


def one_line(path):
    return " ".join((ROOT / path).read_text().split())


CONSTITUTION = one_line("instructions.md")
MOTHER = one_line("crew/personas/mother.md")
RIPLEY = one_line("crew/personas/ripley.md")
PROMPTS = {path.stem.removeprefix("base-"): " ".join(path.read_text().split()) for path in (ROOT / "crew/prompts").glob("base-*.md")}
REPORTING = {role: text for role, text in PROMPTS.items() if "## Replying and mentions" in text}


def rule(text, begins):
    """One bolded rule, from its first words to the next one."""
    assert text.count(begins) == 1, begins
    return re.split(r" (?:- |\d\. )?\*\*| ## ", text[text.index(begins) + len(begins):])[0]


def test_every_role_that_reports_is_covered():
    assert set(REPORTING) == {"ash", "brett", "dallas", "lambert", "parker", "ripley"}


@pytest.mark.parametrize("role", sorted(REPORTING))
def test_a_result_goes_to_whoever_acts_next_and_not_back_to_whoever_handed_out_the_work(role):
    text = REPORTING[role]
    assert "`@mention` whoever acts next in the message that reports a result, and Mother if nobody has to act" in text
    assert ("Name Ripley only for a technical decision." in text) == (role != "ripley")
    assert not re.search(r"@?mention`? the person who handed you", text)


# ---- the three that something in the way can go to (the outside review of #174) ----------------------------------
WHOSE = {"mother": ["evidence", "missing", "stalled"],
         "ripley": ["technical decision", "design", "order of the work"],
         "owner": ["larger scope", "reservation", "used up", "security boundary", "exception to a rule", "disagreement that stays"]}


@pytest.mark.parametrize("text, begins", [
    (CONSTITUTION, {"mother": "**Progress and coordination go to Mother,**", "ripley": "**Name Ripley only for a", "owner": "**What is the owner's goes straight to the owner,**"}),
    (MOTHER, {"mother": "3. **Yours,**", "ripley": "2. **Ripley's,**", "owner": "1. **The owner's,**"}),
], ids=["constitution", "mother"])
def test_what_is_in_the_way_goes_to_the_one_who_can_settle_it(text, begins):
    said = {whom: rule(text, first) for whom, first in begins.items()}
    for whom, whose in WHOSE.items():
        for what in whose:
            assert [one for one in said if what in said[one]] == [whom], what


def test_nothing_of_the_owners_passes_through_ripley():
    assert "It doesn't pass through Ripley first" in CONSTITUTION
    assert "Bring it to the owner yourself, never by way of Ripley, and mention nobody else." in MOTHER
    # Her model sent a larger scope to Ripley, and a dispute back to Ripley's own ruling, until the owner's came first.
    assert MOTHER.index("1. **The owner's,**") < MOTHER.index("2. **Ripley's,**") and "don't ask Ripley a second time" in MOTHER
    assert "what is reserved to the owner goes to the owner without you" in RIPLEY
    # Work that is merely blocked, or too large, was sent to Ripley in the first version.
    assert not re.search(r"blocked|scope", rule(CONSTITUTION, "**Name Ripley only for a") + rule(MOTHER, "2. **Ripley's,**"))


# ---- after a merge ---------------------------------------------------------------------------------------------
def test_after_a_merge_the_record_waits_for_its_holder_and_tells_nobody(desk):  # noqa: F811
    """Why Mother looks it up: the item isn't done, the post in Buzz notifies nobody, she can't take the step herself,
    and no later post comes."""
    begun(desk)
    desk.to("parker", "INVESTIGATING", "DIAGNOSED", "FIX_FRAMED", "IMPLEMENTING", "VERIFYING")
    desk.do("parker", "link", kind="evidence", to="https://example.org/run/1")
    desk.do("parker", "link", kind="pull_request", to=9)
    desk.to("parker", "REVIEW")
    desk.do("dallas", "link", kind="review", to="https://example.org/review")
    desk.github.pulls[9] = True
    desk.to("dallas", "MERGED")
    post = desk.poll()[-1]
    assert post.text.endswith("Next: Parker.") and "@" not in post.text and not post.mention
    seen = desk.writer.handle("mother", {"command": "show", "args": {"item": "NW-1"}})
    assert (seen["state"], seen["holder"], seen["next"]["OBSERVING"]) == ("MERGED", "parker", ["holder"])
    with pytest.raises(Refused):
        desk.to("mother", "OBSERVING")
    desk.later(3600)
    assert desk.poll() == []

    assert "run `crewctl work show NW-3`" in MOTHER and "After `MERGED`, for example, the holder still has to show that it works." in MOTHER
    assert "It has no such number, or the record isn't reachable:** go by the thread" in MOTHER
    assert MOTHER.index("**First find out who acts next.**") < MOTHER.index("**Nobody in the crew acts next,**")
    assert not re.search(r"Nobody in the crew acts next,\*\*[^*]*after a merge|as after an approval or a merge", MOTHER)


def test_whoever_waits_for_a_merge_watches_for_it_and_ripley_doesnt():
    assert "**Nobody announces a merge.** If your next step waits for one, or for anything else on GitHub, you wait for it yourself" in CONSTITUTION
    assert "**Don't watch what you handed out:**" in RIPLEY and "Its builder waits for that merge, not you." in RIPLEY


def test_a_reviewer_doesnt_wait_for_a_check():
    """The constitution wins over a prompt, so without this its rule on waiting undid Dallas's (outside review of #174)."""
    waiting = rule(CONSTITUTION, "**Nobody announces a merge.**")
    assert "That is for whoever makes the change, not for a reviewer: Dallas never waits for a check" in waiting
    dallas = PROMPTS["dallas"]
    assert "**Never wait for a check on GitHub.**" in dallas
    assert "**Your approval depends on evidence that is pending, missing, skipped or inconclusive:** do not approve." in dallas


def test_a_result_is_reported_once_and_to_whoever_acts_on_it():
    assert "**Report a result once**, to whoever acts on it next" in CONSTITUTION
    assert "The crew reports progress to you and not to Ripley" in MOTHER and "naming them again starts a second turn" in MOTHER
