"""Each work item's steps in Buzz, in one thread of #squadops-dev, for the owner and the crew to follow.

work-posts runs it once a minute, as Mother, without a model. The work record stays the record (plan §2.1): this
asks it what is new since the last post, so whatever happened while Buzz or this was away is posted later. A step
is marked as posted after Buzz has taken it. If it is killed in between, that post comes twice.

Nobody of the crew is mentioned, because a mention starts a paid turn. That is why every word that a role wrote is
made harmless here. The owner is mentioned when the item begins to wait for them.
"""
import itertools
import json
import re
import sqlite3
import sys

THREAD = re.compile(r"[0-9a-f]{64}")
OTHER_THREAD_AFTER = 3  # polls that the item's own thread took nothing
LONGEST = 60_000  # bytes of one message. Buzz takes 65,536
OWNER = "@jladd "  # the name that Buzz shows; the mention itself goes by the key


def name(role):
    return "the owner" if role == "owner" else role.capitalize()


def names(roles, last):
    listed = ["you" if r == "owner" else name(r) for r in roles]
    return listed[0] if len(listed) == 1 else ", ".join(listed[:-1]) + f" {last} {listed[-1]}"


def plain(text, most=400):
    """A role's words as they are, on one line: no formatting, and neither form that Buzz takes for a mention
    (`@name`, and `nostr:npub1...` anywhere, also in an address)."""
    text = " ".join(text.split())
    text = text if len(text) <= most else text[:most].rstrip() + " ..."

    def one(found):
        if found[1]:
            return found[1].replace("@", "%40")
        return "\\" + found[2] if found[2] else "@\u2060"
    return re.sub(r"(?i)nostr:(?=npub)", "nostr\u2060:", re.sub(r"(https?://[^\s<>()\[\]]+)|([\\`*_\[\]<>~|#])|@", one, text))


def opening(item, issue, by, repository):
    return (f"**{item['id']}: {plain(item['title'])}**\n"
            f"Opened by {name(by)}, as {item['class']} work. Held by {name(item['holder'])}, reviewed by {' and '.join(map(name, item['reviewers']))}, "
            f"accepted by {name(item['acceptor'])}. The record is [issue {issue}](https://github.com/{repository}/issues/{issue}). "
            "Each step is posted in this thread.")


def told(change):
    said = change["said"]
    if re.fullmatch(r"[A-Z_]+ → [A-Z_]+", said):
        said = said.replace("_", " ").lower()
    who = name(change["by"])
    reason = f" Reason: {plain(change['reason'])}" if change.get("reason") else ""
    return f"**{who[0].upper() + who[1:]}:** {plain(said.replace("`", ""), 600)}.{reason}"


class Posts:
    def __init__(self, path, ask, publish, in_channel, repository="backspring-labs/nostromo"):
        self.ask, self.publish, self.in_channel, self.repository = ask, publish, in_channel, repository
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS posted(item TEXT PRIMARY KEY, thread TEXT, revision INTEGER NOT NULL DEFAULT 0,
            waits TEXT NOT NULL DEFAULT '[]', edit TEXT, used TEXT NOT NULL DEFAULT '[]', failures INTEGER NOT NULL DEFAULT 0)""")

    def close(self):
        self.db.close()

    def poll(self):
        """Post what is new. What went wrong, by item: the others don't wait for it."""
        items = {i["item"]: i for state in ({}, {"state": "CLOSED"}) for i in self.ask("list", state) if i["issue"]}
        used_up, wrong = self.used_up(), {}
        for item in sorted(items, key=lambda i: items[i]["issue"]):
            self.db.execute("INSERT OR IGNORE INTO posted(item) VALUES(?)", (item,))
            try:
                self.item(items[item], used_up.get(item, {}))
            except Exception as error:
                wrong[item] = f"{type(error).__name__}: {error}"
        return wrong

    def used_up(self):
        """{item: {key: text}} for each amount of a reservation that is used up."""
        found = {}
        for r in self.ask("budget", {})["reservations"]:
            for role, line in r["lines"].items():
                if r["item"] and line["used"] is not None and line["used"] >= line["reserved"]:
                    found.setdefault(r["item"], {})[f"{r['reservation']}:{role}:{line['reserved']}"] = (
                        f"**{name(role)}'s ${line['reserved'] / 100:.2f} for this item are used up.** No further step is taken until Ripley or "
                        f"the owner adds to them (`crewctl budget add {r['reservation']} {role}=...`), or the item is dropped.")
        return found

    def item(self, listed, used_up):
        item = listed["item"]
        was = self.db.execute("SELECT * FROM posted WHERE item=?", (item,)).fetchone()
        spent = [text for key, text in used_up.items() if key not in json.loads(was["used"])]
        if listed["revision"] == was["revision"] and not listed["blocked_by_an_edit"] and not was["edit"] and not spent:
            return
        now = self.ask("history", {"item": item, "after": was["revision"]})
        changes, thread, edit = now["changes"], was["thread"], now["edit"]
        if thread is None:
            thread = self.begin(now, was, changes[0])
            changes = changes[1:]
        lines = [told(change) for change in changes]
        fit = sum(size <= LONGEST for size in itertools.accumulate(len(line.encode()) + 1 for line in lines))
        if fit < len(lines):  # after a long absence. The next poll goes on from here
            self.publish("\n".join(lines[:fit]), thread, False)
            self.db.execute("UPDATE posted SET revision=?,failures=0 WHERE item=?", (changes[fit - 1]["revision"], item))
            return
        if edit and edit != was["edit"]:
            lines.append(f"**Its issue was changed outside the work record** ({plain(now['blocked_by_an_edit'])}). Work on it waits for your ruling: "
                         f"`crewctl work show {item}` says what was changed.")
        lines += spent
        waits = ["owner"] if edit else now["waits_for"]
        newly = "owner" in waits and (edit != was["edit"] if edit else "owner" not in json.loads(was["waits"]) or bool(was["edit"]))
        if lines or newly:
            outcome = now["item"].get("outcome")
            last = {"accepted": "**Done, and accepted.**", "dropped": "**Dropped.**"}.get(outcome) or f"Next: {names(waits, 'or')}."
            if spent and not edit:
                last = "Next: Ripley or you."
            self.publish(("" if not newly else OWNER) + "\n".join([*lines, last]), thread, newly)
        self.db.execute("UPDATE posted SET revision=?,waits=?,edit=?,used=?,failures=0 WHERE item=?",
                        (now["item"]["revision"], json.dumps(waits), edit, json.dumps(sorted({*json.loads(was["used"]), *used_up})), item))

    def begin(self, now, was, first):
        """The item's first post: in the thread that it was opened from, or as the start of its own."""
        item, own = now["item"], now["item"].get("thread")
        text = opening(item, now["issue"], first["by"], self.repository)
        thread = own
        try:
            if own:
                self.in_channel(own)  # Buzz would take an answer to a message of any channel, and nobody would see it
                self.publish(text, own, False)
        except Exception:
            self.db.execute("UPDATE posted SET failures=failures+1 WHERE item=?", (item["id"],))
            if was["failures"] < OTHER_THREAD_AFTER:
                raise
            thread = None  # there may be no such message. If Buzz itself is away, the next try fails as well
        if not thread:
            thread = self.publish(text, None, False)
            if not isinstance(thread, str) or not THREAD.fullmatch(thread):
                raise RuntimeError("Buzz didn't name the message that it took")
        self.db.execute("UPDATE posted SET thread=?,revision=?,failures=0 WHERE item=?", (thread, first["revision"], item["id"]))
        return thread


def main():
    import argparse
    import os
    import subprocess
    from pathlib import Path

    import yaml

    from ..campaigns.watch import publication_result
    from .client import call
    p = argparse.ArgumentParser(prog="work-posts", description="Post what is new in the crew's work record, once.")
    p.add_argument("--state", default="/var/lib/nostromo-work-posts/posts.sqlite3")
    args = p.parse_args()
    root = Path(__file__).resolve().parents[2]
    channel = next(c["id"] for c in yaml.safe_load((root / "crew/channels.yaml").read_text())["channels"] if c["name"] == "squadops-dev")
    config = json.loads(Path("/etc/nostromo/campaign-broker.json").read_text())
    env = {**os.environ, "BUZZ_RELAY_URL": "wss://nostromo.backspring.xyz", "BUZZ_AUTH_TAG": config["watcher_auth_tag"],
           "BUZZ_PRIVATE_KEY": (Path.home() / ".config/nostromo/secrets/buzz.key").read_text().strip()}

    def buzz(command, text=None):
        result = subprocess.run(["/opt/nostromo/runtime/bin/buzz", *command], input=text, text=True, capture_output=True, env=env, timeout=30)
        if result.returncode:
            why = " ".join(result.stderr.split())[-300:]
            raise RuntimeError(("Buzz didn't take the message" if text else "Buzz knows no such message in #squadops-dev") + f" ({why})")
        return result.stdout

    def publish(text, thread, mention_owner):
        command = ["messages", "send", "--channel", channel, *(["--reply-to", thread] if thread else []),
                   *(["--mention", config["public_keys"]["owner"]] if mention_owner else [])]
        return publication_result(command, buzz([*command, "--content", "-"], text)).get("event_id")

    def in_channel(message):
        buzz(["messages", "thread", "--channel", channel, "--event", message, "--limit", "1"])
    wrong = Posts(args.state, lambda command, given: call({"command": command, "args": given}), publish, in_channel).poll()
    for item, what in wrong.items():
        print(f"{item} isn't posted yet, and is tried again in a minute: {what}", file=sys.stderr)
    return 1 if wrong else 0
