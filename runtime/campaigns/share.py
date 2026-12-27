"""What is left this month of the money that is kept for Campaigns (plan §2.10, issue #115).

`protected_usd` in crew/budgets.yaml is the part of Ripley's and of Dallas's month that no engineering item can have
(runtime/budget/ledger.py). This is its other side: Campaigns get that much and no more, so they can't use up what
items have reserved, or what is kept for a safe stop.

The broker lets every one of these calls go, so its own jobs say what the month has used:
- a call whose answer came back counts at what its tokens cost, at crew/prices.yaml;
- any other that was let go counts at its whole reservation, because nobody can say what it cost.

The role's whole month bounds them as well: its conversations count in it, no reservation holds those back, and the
recovery allowance isn't a Campaign's. Of that the spend record tells. Of each call that was let go and that it doesn't
have yet, or has without all that it used, these jobs do.

An allowance is something else. It bounds one Campaign, and it counts reservations alone.
"""
import functools
import json
import math
import sys
from pathlib import Path

from .core import Refused
from .drafting import REVIEWS_PER_INCREMENT
from .review import MODELS, PRICES, reservation_microusd
from .usage import observed

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))  # the installed programs load this package alone, from /usr/local/lib/nostromo
from runtime.budget.calls import checked, cost  # noqa: E402
from runtime.budget.spent import month_start, spent  # noqa: E402

FIRST = REVIEWS_PER_INCREMENT + 1  # one increment's reviews and the closing analysis


@functools.cache
def budgets():
    import yaml
    agents = yaml.safe_load((ROOT / "crew" / "manifest.yaml").read_text())["agents"]
    profiles = yaml.safe_load((ROOT / "crew" / "budgets.yaml").read_text())["profiles"]
    return {role: profiles[agents[role]["budget_profile"]] for role in MODELS}


def micro(usd):
    return round(usd * 1_000_000)


def down(amount):
    return f"${math.floor(max(amount, 0) / 10_000) / 100:.2f}"


def up(amount):
    return f"${math.ceil(amount / 10_000) / 100:.2f}"


def split(calls):
    """Who makes how many of them: Dallas checks each ruling, and the closing analysis is Ripley's."""
    checks = (calls - 1) // 2
    return {"ripley": calls - checks, "dallas": checks}


def told(role, job):
    """What the call cost, if its answer said all that it used."""
    try:
        usage = json.loads(job["usage"])
        call = checked(observed({"model": MODELS[role], "usage": usage}))
        if {"input_tokens", "output_tokens"} <= set(usage) and call["input"] and call["output"]:
            return math.ceil(cost(call, PRICES[MODELS[role]]) * 1_000_000)
    except (Refused, TypeError, ValueError, KeyError, AttributeError):
        pass
    return None


def came_to(role, job):
    """What one call that was let go counts for."""
    known = told(role, job)
    return job["reserved"] if known is None else known


class Unknown(Refused):
    """The spend record can't say what a role has spent."""


class Share:
    def __init__(self, db, now):
        self.db, self.now = db, now

    def jobs(self, role):
        """The month's calls that were let go."""
        return self.db.execute("SELECT id,reserved,usage FROM review_jobs WHERE role=? AND reserved>0 AND claimed>=?",
                               (role, month_start(self.now))).fetchall()

    def left(self, role):
        """Of the share."""
        return micro(budgets()[role].get("protected_usd", 0)) - sum(came_to(role, job) for job in self.jobs(role))

    def month(self, role):
        """Of the role's whole month, without the recovery allowance: less all that the spend record has, and what the
        calls that were let go can still add to that. Each counts once."""
        recorded, its = spent(role, self.now, reviews=True), budgets()[role]
        if not recorded["current"]:
            raise Unknown(f"what {role.capitalize()} has spent this month isn't known")
        coming = 0
        for job in self.jobs(role):
            usd, whole = recorded["reviews"].get(job["id"], (0, False))
            if not whole or job["usage"] and told(role, job) is None:  # not recorded yet, or without all that it used
                coming += max(came_to(role, job) - micro(usd), 0)
        return micro(its["amount_usd"] - its.get("recovery_usd", 0) - recorded["usd"]) - coming

    def admits(self, calls):
        """Refuse a Campaign whose first increment and closing analysis aren't sure to be paid for. For any other,
        how many of its `calls` are, if each has the largest size. A usual one costs far less."""
        each = reservation_microusd(self.now)
        try:
            room = {role: min(self.left(role), self.month(role)) for role in MODELS}
        except Unknown as error:
            raise Refused(f"{error}, so no new campaign is started. `crewctl spend` says why") from None
        for role, need in split(min(calls, FIRST)).items():
            if need * each > room[role]:
                raise Refused(f"{role.capitalize()} has {down(room[role])} left for campaigns this month, and the reviews "
                              f"of one increment and the closing analysis can need {up(need * each)}")
        return max(n for n in range(1, calls + 1) if all(need * each <= room[role] for role, need in split(n).items()))

    def short(self, kind, reserve, closing):
        """Why this call may not be made, or None. No ruling is begun that Dallas couldn't check, and the closing
        analysis stays possible. Both the share and the whole month have to hold what is needed."""
        for role, need in {"decision": {"ripley": reserve + closing, "dallas": reservation_microusd(self.now)},
                           "review": {"dallas": reserve, "ripley": closing},
                           "analysis": {"ripley": reserve}}[kind].items():
            left, month = self.left(role), self.month(role)
            if need > min(left, month):
                return (f"this month's money for campaigns is used up: {role.capitalize()} has {down(min(left, month))} left"
                        f"{' of the whole month' if month < left else ''} and the next step can need {up(need)}, so no review was made")
        return None
