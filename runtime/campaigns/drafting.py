"""Draft a campaign from a plain-language goal (docs/specs/plain-language-campaigns.md, phase 1).

Deterministic, no model, stores nothing. Ripley supplies the goal: a title, a statement, the backlog
items in order, and optionally how success is measured. The product's registry entry
(campaigns/projects/<project>.yaml) supplies everything else. A size preset sets the increments, the
hours and the review allowance. The result is validated exactly as an approval would validate it,
then returned with the readable card the owner will see.

A ready-made campaign (campaigns/definitions/<name>.yaml) goes the same way. The owner's merge put its
terms there, so nobody supplies a goal: the request names the file, and this adds the dates, the
allowance and a name of its own.
"""
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .core import Refused, exact, identifier

ROOT = Path(__file__).resolve().parents[2]
ET = ZoneInfo("America/New_York")
# Increments and hours. Each fits the $25 / 60-call allowance ceiling.
PRESETS = {"small": (3, 3), "medium": (6, 6), "large": (8, 8)}
# Two reviewers at each of two gates, plus one revision; one more for the closing analysis.
REVIEWS_PER_INCREMENT = 5
# How long the owner has to approve a card before its cutoff starts to bite.
APPROVAL_WINDOW_S = 24 * 3600
# The calibration that takes the product's integrated commit, where others build the product from its PRD.
SOURCE_PROFILE = "campaign-increment-source"
DEFAULT_MEASUREMENT = ("its own tests pass on the product's runner, and everything accepted before it "
                       "still passes")


# What the card shows must be what the owner approves (review B2, 2026-11-01): the goal's fields
# are single lines of visible text, bounded, and the card escapes Markdown so none can hide or forge
# a line.
LIMITS = {"title": 80, "statement": 600, "item": 120, "measurement": 300}
# Inline markers only: no goal text starts a card line, so block markers (#, -, 1.) can't take effect.
MARKDOWN = re.compile(r"([\\`*_\[\]<>~|])")


def plain(value, what, limit):
    import unicodedata
    if not isinstance(value, str) or not value.strip():
        raise Refused(f"{what} is required text")
    if len(value) > limit:
        raise Refused(f"{what} is at most {limit} characters")
    # Combining marks could strike through or hide words; precomposed accents (NFC) are fine.
    if unicodedata.normalize("NFC", value) != value or any(
            unicodedata.category(ch) in {"Cc", "Cf", "Zl", "Zp", "Mn", "Me"} for ch in value):
        raise Refused(f"{what} must be one line of plain visible text")


def shown(text):
    """Text as the owner reads it on the card: Markdown escaped, so it renders as written."""
    return MARKDOWN.sub(r"\\\1", text)


def entry(project):
    """A product's registry entry, by its short name ('shelfnote')."""
    if not isinstance(project, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", project):
        raise Refused("name the product by its registry name, for example shelfnote")
    path = ROOT / "campaigns" / "projects" / (project + ".yaml")
    if not path.is_file():
        raise Refused(f"{project} is not in the project registry yet; add campaigns/projects/{project}.yaml")
    import yaml  # the registry is written for people; only the draft step reads it
    value = yaml.safe_load(path.read_text())
    if not isinstance(value, dict) or not value.get("project_id") or not value.get("allowed_scope"):
        raise Refused(f"{project}'s registry entry needs at least project_id and allowed_scope")
    return value


def ready_made(name):
    """A ready-made campaign's file, by its name ('group-run-app-build')."""
    folder = ROOT / "campaigns" / "definitions"
    path = folder / f"{name}.yaml"
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", name) or not path.is_file():
        raise Refused("no ready-made campaign has that name; these exist: "
                      + (", ".join(sorted(p.stem for p in folder.glob("*.yaml"))) or "none"))
    import yaml
    value = yaml.safe_load(path.read_text())
    if not isinstance(value, dict):
        raise Refused(f"{path.name} holds no definition")
    exact(value, {"title", "project_id", "objective", "policy", "crew"})
    return value


def product_file(broker, project, path):
    """One file of the product at its integrated commit, through SquadOps' read-only source-file route."""
    registered = entry(project)
    if not isinstance(path, str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", path) or ".." in path.split("/") \
            or path.startswith("/"):
        raise Refused("name a file by its path in the product, for example backend/routes.py")
    try:
        found = broker.api("read", "GET", f"/api/v1/projects/{identifier(registered['project_id'])}/source-file",
                           None, query={"path": path})
    except Refused as error:
        raise Refused(f"{path} couldn't be read from SquadOps ({error})") from None
    if not (isinstance(found, dict) and found.get("path") == path and isinstance(found.get("content"), str)):
        raise Refused(f"{path} couldn't be read from SquadOps")
    return {"path": path, "commit": found.get("commit"), "content": found["content"]}


def goals(broker, project):
    """The product's current goals, as SquadOps will run them: the registry's requirements file, read
    from the project's managed clone at its integrated commit. There is no fallback. On 2026-11-01
    every draft rebuilt the list from older campaigns because the file was unreadable, and a stale
    list launched."""
    registered = entry(project)
    name = registered.get("display_name", registered["project_id"])
    match = re.fullmatch(r"repo:file:([A-Za-z0-9._/-]+)@current", str(registered.get("requirements") or ""))
    if not match or ".." in match.group(1).split("/"):
        raise Refused(f"{name}'s registry entry names no goals file (requirements: repo:file:<path>@current)")
    path = match.group(1)
    reason = ""
    try:
        found = broker.api("read", "GET", f"/api/v1/projects/{identifier(registered['project_id'])}/source-file",
                           None, query={"path": path})
    except Refused as error:  # status only; the client never passes error bodies through
        found, reason = None, f" ({error})"
    except Exception:
        found = None
    if not (isinstance(found, dict) and found.get("path") == path and isinstance(found.get("content"), str)
            and re.fullmatch(r"[0-9a-f]{7,64}", str(found.get("commit")))):
        raise Refused(f"I couldn't read {name}'s goals ({path}) from SquadOps{reason}, so there is nothing current "
                      "to draft from. Tell the owner; never draft from an older list.")
    return {"path": path, "commit": found["commit"], "content": found["content"]}


def campaigns_channel():
    import yaml
    for channel in yaml.safe_load((ROOT / "crew" / "channels.yaml").read_text())["channels"]:
        if channel["name"] == "squadops-campaigns":
            return channel["id"]
    raise Refused("crew/channels.yaml has no #squadops-campaigns")


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def et(epoch):
    return datetime.fromtimestamp(epoch, ET).strftime("%-I:%M %p ET, %a %b %-d").replace("AM", "am").replace("PM", "pm")


def free_name(store, project, now):
    """crew-<project>-<date>-<n>: the first n no definition or allowance has used."""
    day = datetime.fromtimestamp(now, ET).strftime("%Y%m%d")
    for number in range(1, 100):
        name = f"crew-{project}-{day}-{number}"
        taken = any(store.db.execute(f"SELECT 1 FROM {table} WHERE {column}=?", (name,)).fetchone()
                    for table, column in (("definitions", "name"), ("review_budgets", "name"), ("proposals", "id")))
        if not taken:
            return name
    raise Refused("no free campaign name today")


# Where accepted work stands when the product doesn't have it, in SquadOps's words (squad-ops #2863), and in ours.
STANDINGS = {
    "not_contributed": "still only on that campaign's branch",
    "contribution_pending": "in a pull request that isn't merged",
    "merged_not_synced": "merged, and SquadOps hasn't synced it yet",
    "contribution_closed": "in a pull request that was closed without a merge",
}


def unmerged_work(broker, project_id):
    """The accepted increments that the product's integrated commit doesn't have, as SquadOps lists them:
    one line for each campaign and standing. Twice (campaigns 5 and 7) a draft assumed accepted work that
    was still only on a campaign's branch. An answer that can't be read says nothing about it, so it
    refuses the draft."""
    unknown = "SquadOps doesn't say whether earlier accepted work is in the product, so nothing is drafted"
    try:
        rows = broker.api("read", "GET", f"/api/v1/projects/{identifier(project_id)}/unintegrated-increments", None)
        counted = {}
        for row in rows if isinstance(rows, list) else [None]:
            link = row["review_url"]
            key = (identifier(row["campaign_id"]), str(row["standing"]),
                   link if re.fullmatch(r"https://[\w./-]{1,200}", link or "") else None)
            counted[key] = counted.get(key, 0) + 1
    except Refused as error:
        raise Refused(f"{unknown} ({error})") from None
    except Exception:
        raise Refused(unknown) from None
    return [f"{campaign} accepted {n} increment{'s' if n != 1 else ''}, {STANDINGS.get(standing, 'not in the product')}"
            + (f": {link}" if link else "") for (campaign, standing, link), n in counted.items()]


def campaign_number(store, project_id):
    """This product's next campaign number, counting the campaigns already created for it."""
    import json
    count = 0
    for (body,) in store.db.execute("SELECT d.body FROM campaigns c JOIN definitions d ON d.name=c.definition"):
        if json.loads(body)["definition"].get("project_id") == project_id:
            count += 1
    return count + 1


def draft(broker, args, now=None):
    now = time.time() if now is None else now
    if "definition" in args:
        return draft_ready_made(broker, args, now)
    exact(args, {"project", "goal", "thread", "goals_commit"}, {"size", "hours"})
    identifier(args["thread"])
    registered = entry(args["project"])
    # The goal must come from the goals as they are now: the commit Ripley read must still be current.
    source = goals(broker, args["project"])
    if args["goals_commit"] != source["commit"]:
        raise Refused(f"{source['path']} has changed since it was read (now at {source['commit'][:7]}); read it again")
    # Never draft past accepted work that isn't in the product yet: the next campaign would build on
    # code without it.
    pending = unmerged_work(broker, registered["project_id"])
    if pending:
        name = registered.get("display_name", registered["project_id"])
        raise Refused(f"{name} at {source['commit'][:7]} doesn't have earlier campaign work yet. {'; '.join(pending)}. "
                      f"Tell the owner it has to be in {name}, and synced, before the next campaign is drafted.")
    goal = args["goal"]
    exact(goal, {"title", "statement"}, {"items", "measurement"})
    for field in ("title", "statement"):
        plain(goal[field], f"the goal's {field}", LIMITS[field])
    items = goal.get("items") or []
    if not isinstance(items, list) or len(items) > 20:
        raise Refused("the goal's items are a list of at most 20 backlog items, in order")
    for item in items:
        plain(item, "each backlog item", LIMITS["item"])
    if goal.get("measurement") is not None:
        plain(goal["measurement"], "the goal's measurement", LIMITS["measurement"])
    size = args.get("size", "medium")
    if size not in PRESETS:
        raise Refused("size is small, medium or large")
    preset_increments, preset_hours = PRESETS[size]
    # The size follows the goal: three items need three increments, whatever was asked.
    increments = min(len(items), preset_increments) if items else preset_increments
    hours = args.get("hours", preset_hours)
    if type(hours) not in (int, float) or not 1 <= hours <= PRESETS["large"][1]:
        raise Refused(f"hours is between 1 and {PRESETS['large'][1]}")
    reviews = REVIEWS_PER_INCREMENT * increments + 1
    statement = goal["statement"].strip().rstrip(".")
    if items:
        statement += ". In order: " + "; ".join(i.strip() for i in items[:increments])
    definition = {
        "project_id": registered["project_id"],
        "objective": {"allowed_scope": list(registered["allowed_scope"]), "statement": statement,
                      "measurement": (goal.get("measurement") or DEFAULT_MEASUREMENT).strip(),
                      "target_accepted_increments": increments,
                      **({"requirements": registered["requirements"]} if registered.get("requirements") else {}),
                      **({"work_class": registered["work_class"]} if registered.get("work_class") else {})},
        "policy": {**(registered.get("policy") or {}), "max_cycles": 2 * increments + 2,
                   "max_elapsed_s": round(hours * 3600), "budget_tokens": 2000000 * increments},
        "crew": {**(registered.get("crew") or {}), "paid_dispatches": reviews},
    }
    return offered(broker, definition, args["project"], args["thread"], registered.get("display_name", registered["project_id"]),
                   goal["title"].strip(), f"- **Goals:** from {shown(source['path'])} at {source['commit'][:7]}.",
                   items[increments:], now)


def draft_ready_made(broker, args, now):
    """The same card for a campaign whose terms the owner has merged. Mother only names the file."""
    exact(args, {"definition", "thread"})
    identifier(args["thread"])
    held = ready_made(args["definition"])
    plain(held["title"], "the title", LIMITS["title"])
    definition = {key: held[key] for key in ("project_id", "objective", "policy", "crew")}
    crew, policy, objective = definition["crew"], definition["policy"], definition["objective"]
    if not all(isinstance(part, dict) for part in (crew, policy, objective)):
        raise Refused(f"{args['definition']}.yaml needs an objective, a policy and a crew block")
    # The card's own words come from these, and a launch without the crew's reviews needs no allowance.
    plain(objective.get("statement"), "the objective's statement", LIMITS["statement"])
    plain(objective.get("measurement"), "the objective's measurement", LIMITS["measurement"])
    exact(crew, {"paid_dispatches"}, {"require_dallas", "inference_mode"})
    if type(crew["paid_dispatches"]) is not int or crew["paid_dispatches"] < 1:
        raise Refused("a campaign on a card has at least one review")
    for field in ("max_elapsed_s", "max_cycles", "budget_tokens"):
        if type(policy.get(field)) is not int or policy[field] < 1:
            raise Refused(f"policy.{field} needs a positive bound")
    # One that starts from the product's own code needs what earlier campaigns added to it, as in draft().
    pending = unmerged_work(broker, definition["project_id"]) if policy.get("calibration_profile") == SOURCE_PROFILE else []
    if pending:
        raise Refused(f"{definition['project_id']} doesn't have earlier campaign work yet. {'; '.join(pending)}. "
                      "Tell the owner it has to be in the product, and synced, before this campaign is launched.")
    source = (f"- **Terms:** campaigns/definitions/{args['definition']}.yaml. At most {policy['max_cycles']} cycles and "
              f"{policy['budget_tokens']:,} tokens of the squad's model.")
    return offered(broker, definition, args["definition"], args["thread"], shown(definition["project_id"]), held["title"].strip(),
                   source, [], now)


def offered(broker, definition, label, thread, product, title, source, left_out, now):
    """What the owner is offered: the definition with its dates and a name of its own, its allowance, and
    the card. Checked as an approval would check it, and nothing is stored."""
    from .automation import MAX_ALLOWANCE_MICROUSD, Automation
    from .review import price_basis, reservation_microusd
    from .share import Share
    reviews, hours = definition["crew"]["paid_dispatches"], definition["policy"]["max_elapsed_s"] / 3600
    # Enough for every review at the largest size, or the most that an allowance may be. Each review
    # reserves for its own size, so a long campaign needs less than the first.
    cap = min(math.ceil(reviews * reservation_microusd(now)), MAX_ALLOWANCE_MICROUSD)
    not_after = now + APPROVAL_WINDOW_S + hours * 3600
    name = free_name(broker.store, label, now)
    allowance = {"name": name, "cap_microusd": cap, "max_dispatches": reviews, "expires_at": iso(not_after + 3600)}
    definition = {**definition, "crew": {**definition["crew"], "automation": {"budget": name, "not_after": iso(not_after)}}}
    approval = {"name": name, "definition": definition, "channel": campaigns_channel(), "thread": thread}
    Automation(broker, now=now).validate_allowance(allowance)
    broker.check_definition(approval, allowance=allowance)
    # SquadOps's own check too, so that the owner is never shown a card that can't be launched.
    broker.squadops_check(name, definition)
    # Nor one that this month's money can't start.
    paid = Share(broker.store.db, now).admits(reviews)
    card = render_card(product, approval, allowance, campaign_number(broker.store, definition["project_id"]),
                       title, hours, left_out, source,
                       covered=cap // reservation_microusd(now), doubled=bool(price_basis(now)), paid=paid)
    return {"card": card, "approval": approval, "allowance": allowance}


def render_card(product, approval, allowance, number, title, hours, left_out, source, covered, doubled, paid):
    """The proposal the owner reads and approves. A pure function of what it describes, so that
    approval-by-reply can re-render it and check the signed card says exactly this. `covered` is how many
    reviews the allowance pays for if each has the largest size, `paid` how many this month's money for
    Campaigns does, `doubled` whether each reserves twice its price, and `source` the line that says where
    the goals or the terms come from."""
    objective = approval["definition"]["objective"]
    cutoff = datetime.strptime(approval["definition"]["crew"]["automation"]["not_after"],
                               "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    increments = objective["target_accepted_increments"]
    # The terms first, before any text the crew wrote, and that text escaped.
    lines = [f"**{product} campaign {number}: {shown(title.rstrip('.'))}**",
             "",
             f"- **Reviews:** at most {allowance['max_dispatches']} reviews, from a "
             f"${allowance['cap_microusd'] / 1e6:.2f} allowance. Ripley rules each gate and Dallas checks each ruling."
             + (f" That is the most an allowance may be, and it's sure to cover only {covered} of them. If it runs out, "
                "no more reviews are made and the campaign stops for you." if covered < allowance["max_dispatches"] else "")
             + (" Each review is held at twice its price, because a model's price is due for a new check." if doubled else ""),
             *([f"- **This month's money for campaigns** is sure to cover {paid} of those reviews. A review usually costs far less "
                "than what is held for it. If the money runs out, no more reviews are made and the campaign stops for you."]
               if paid < min(covered, allowance["max_dispatches"]) else []),
             f"- **Scope:** {shown(', '.join(objective['allowed_scope']))}.",
             source,
             f"- **Time:** runs for up to {hours:g} hours once started. Approve it by {et(cutoff - hours * 3600)}.",
             f"- **Increments:** up to {increments}.",
             f"- **Accepted when:** {shown(objective['measurement'].rstrip('.'))}.",
             "",
             f"**Goal:** {shown(objective['statement'])}."]
    if left_out:
        lines.append(f"- **Left for a later campaign:** {shown('; '.join(left_out))}.")
    lines += ["", "Reply **approve** to this card to launch (go, engage or let's go work too), or tell me what to change."]
    return "\n".join(lines)
