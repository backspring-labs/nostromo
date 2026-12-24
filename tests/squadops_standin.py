"""How SquadOps answers, for the stand-ins that the broker's tests talk to.

Read from its CampaignObjectiveDTO and CampaignPolicyDTO at 2.10.0 (5e7b0a4ae) and at aa331c29, on
2026-12-24. An answer holds every optional field: null, or an empty list, where the request left it
out. A real one is kept in tests/fixtures/squadops-campaign-creation.json.
"""
import copy

from runtime.campaigns.core import RefusedBySquadOps

LEFT_OUT = {"objective": {"work_class": None, "requirements": None, "goals": None, "stop_when": None},
            "policy": {"stack": None, "unattended_resume": [], "llm_scripts": [], "development_profile": None}}
# Its check of a creation, which stores nothing (squad-ops #3704). It takes the creation's own request.
CHECK = "/api/v1/campaigns/validate"


def rendered(part, sent):
    """An objective or a policy as SquadOps renders it."""
    return {**copy.deepcopy(LEFT_OUT[part]), **copy.deepcopy(sent)}


def checked(body):
    """Its answer to a check of a creation it would take: the definition as it reads it."""
    return {"project_id": body["project_id"], "objective": rendered("objective", body["objective"]),
            "policy": rendered("policy", body["policy"])}


def refuses(message, *fields):
    """Its refusal of a creation or of a check, as the broker's client hands it on (HTTP 422)."""
    return RefusedBySquadOps(422, {"code": "VALIDATION_ERROR", "message": message, "fields": list(fields)})


def has_no_check():
    """2.10.0 has no such route: the path only matches the reading of a campaign, so it answers 405."""
    return RefusedBySquadOps(405)
