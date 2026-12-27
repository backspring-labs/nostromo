"""What the spend record holds, for whoever reads it: `crewctl spend` and the budget ledger (ledger.py).

spend-record writes it, as each metered role, every five minutes. Nothing here writes.
"""
import datetime
import os
import sqlite3
from pathlib import Path

STATE = Path(os.environ.get("NOSTROMO_SPEND_STATE", "/opt/nostromo/state/spend"))
METERED = {"codex-acp": "openai", "claude-agent-acp": "anthropic"}
OLD_AFTER_S = 900  # three missed readings


def metered(manifest):
    """The roles whose calls cost money. A flat-rate subscription (Ash) and local roles don't."""
    return {role: agent for role, agent in manifest["agents"].items()
            if METERED.get(agent.get("harness")) == agent.get("provider", "?")}


def month_start(now):
    """The start of the providers' billing month, which is a calendar month in UTC."""
    return datetime.datetime.fromtimestamp(now, datetime.timezone.utc).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()


def spent(role, now, state=None, reviews=False):
    """The role's month so far, as one moment's reading. With `reviews`, also what the record has of each
    Campaign review: its dollars, and whether its answer said all that it used."""
    path = (state or STATE) / role / "calls.sqlite3"
    row = {"role": role, "usd": None, "calls": None, "unpriced": None, "read_at": None, "failed": None, "current": False}
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            db.execute("BEGIN")  # what spend-record writes meanwhile is in all of it or in none
            row["usd"], row["calls"], row["unpriced"] = db.execute(
                "SELECT COALESCE(SUM(usd),0), COUNT(*), COUNT(*)-COUNT(usd) FROM calls WHERE at>=?", (month_start(now),)).fetchone()
            reading = db.execute("SELECT at FROM reading").fetchone()
            failure = db.execute("SELECT at, why FROM failure").fetchone()
            if reviews:
                row["reviews"] = {key.partition(":")[2]: (usd, bool(whole)) for key, usd, whole in db.execute(
                    "SELECT key, COALESCE(usd,0), input>0 AND output>0 FROM calls WHERE kind='review'")}
        finally:
            db.close()
    except sqlite3.Error as error:
        return {**row, "usd": None, "calls": None, "unpriced": None, "problem": f"no readable record ({error})"}
    row["read_at"] = reading[0] if reading else None
    row["failed"] = {"at": failure[0], "why": failure[1]} if failure else None
    row["current"] = bool(reading) and 0 <= now - reading[0] <= OLD_AFTER_S and not row["unpriced"] and not failure
    return row


def dollars(amount):
    return f"${amount / 100:.2f}"


def told(month):
    return (f"{dollars(month['spent'])} of {dollars(month['budget'])} spent, {dollars(month['protected'])} kept for Campaigns and recovery, "
            f"{dollars(month['reserved'])} reserved, and {dollars(month['turn'])} for a turn that goes to its limit")
