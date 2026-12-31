"""Who a role names when it reports: whoever acts next, Mother for progress, and Ripley only for a decision.

In batch 2 (2026-12-30) every prompt said to name whoever had handed out the work. That was always Ripley, so each
"PR is up" and "approved" was a paid turn: about $6.60 of her $13.37, and another $4.60 went into following stuck work.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONSTITUTION = " ".join((ROOT / "instructions.md").read_text().split())
PROMPTS = {path.stem.removeprefix("base-"): " ".join(path.read_text().split()) for path in (ROOT / "crew/prompts").glob("base-*.md")}
REPORTING = {role: text for role, text in PROMPTS.items() if "## Replying and mentions" in text}


def test_the_constitution_says_it_for_everybody():
    assert "**Name Ripley only when there is something to decide:**" in CONSTITUTION
    assert "**Progress goes to Mother,**" in CONSTITUTION
    assert "**Report a result once**, to whoever acts on it next" in CONSTITUTION


def test_every_role_that_reports_is_covered():
    assert set(REPORTING) == {"ash", "brett", "dallas", "lambert", "parker", "ripley"}


@pytest.mark.parametrize("role", sorted(REPORTING))
def test_a_result_goes_to_whoever_acts_next_and_not_back_to_whoever_handed_out_the_work(role):
    text = REPORTING[role]
    assert "`@mention` whoever acts next in the message that reports a result, and Mother if nobody has to act" in text
    assert ("Name Ripley only for something to decide." in text) == (role != "ripley")
    assert not re.search(r"@?mention`? the person who handed you", text)


def test_mother_knows_that_progress_comes_to_her_and_ripley_doesnt_watch():
    mother, ripley = (" ".join((ROOT / f"crew/personas/{role}.md").read_text().split()) for role in ("mother", "ripley"))
    assert "The crew reports progress to you and not to Ripley" in mother
    assert "naming them again starts a second turn" in mother
    assert "**Don't watch what you handed out:**" in ripley
