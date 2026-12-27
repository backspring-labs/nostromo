"""The three forms of engineering work (docs/contracts/, plan §2.5), and what points to them."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FORMS = {
    "finding-record": ["What happened", "Why", "Reproduced", "What it is not", "What is needed", "Done when", "Not in this"],
    "task-card": ["Objective", "Proof", "Cause", "Allowed", "Prohibited", "Stop and hand back if", "Delivered means",
                  "Who reads it", "Removed", "Control"],
    # squad-ops's own form (.github/PULL_REQUEST_TEMPLATE.md) has these three headings, and its check reads the second.
    "change-evidence": ["What", "Closes", "Evidence"],
}


def templates(name):
    return "\n".join(re.findall(r"^```markdown\n(.*?)^```", (ROOT / "docs/contracts" / f"{name}.md").read_text(), re.S | re.M))


@pytest.mark.parametrize("name", FORMS)
def test_each_form_has_its_parts_in_order(name):
    assert re.findall(r"^## (.+)$", templates(name), re.M) == FORMS[name]


@pytest.mark.parametrize("name", FORMS)
def test_what_is_pasted_into_squad_ops_names_nothing_of_ours(name):
    assert not re.search(r"nostromo|crew|mother|ripley|dallas|parker|brett|lambert|buzz", templates(name), re.I)


@pytest.mark.parametrize("name", ["task-card", "change-evidence"])
def test_done_is_read_back_from_where_it_lives(name):
    """On 2026-12-16 two roles reported a document as done that an edit had replaced with a single "-"."""
    assert re.search(r"read\s+back", templates(name), re.I)
    assert "read back, not remembered" in (ROOT / "docs/contracts" / f"{name}.md").read_text()


@pytest.mark.parametrize("role", ["parker", "ripley", "brett", "dallas"])
def test_each_role_that_writes_or_reviews_one_is_told_where_they_are(role):
    assert "/opt/nostromo/nostromo-src/docs/contracts/" in (ROOT / f"crew/prompts/base-{role}.md").read_text()
