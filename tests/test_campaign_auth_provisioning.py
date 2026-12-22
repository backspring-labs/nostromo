"""The SquadOps roles the broker's three clients are provisioned with (prepare-campaign-auth.py)."""
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "infrastructure" / "spark" / "bin" / "prepare-campaign-auth.py"
spec = importlib.util.spec_from_file_location("prepare_campaign_auth", SCRIPT)
provisioning = importlib.util.module_from_spec(spec)
spec.loader.exec_module(provisioning)


def test_no_client_holds_more_than_its_one_campaign_role():
    # `operator` on the review client let it answer an escalated plan gate the campaign never delegated.
    assert provisioning.CLIENTS == {"control": ("campaign-operations", ["campaign-supervisor"]),
                                    "review": ("campaign-review", ["campaign-supervisor"]),
                                    "read": ("campaign-evidence", ["campaign-triage"])}
