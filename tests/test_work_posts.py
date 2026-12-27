"""What the owner sees of the work record in Buzz: the real writer and ledger, and a Buzz that keeps what it is sent."""
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_budget_ledger import Budget
from test_work_record import EDITS

from runtime.campaigns.core import Refused
from runtime.work.github import Away
from runtime.work import posts
from runtime.work.posts import Posts, plain

ROOT = Path(__file__).resolve().parents[1]
SPARK = ROOT / "infrastructure/spark"
ASKED = "a" * 64  # the message in which the owner asked


class Buzz:
    def __init__(self):
        self.sent, self.down, self.unknown, self.elsewhere = [], False, set(), set()

    def __call__(self, text, thread, mention):
        if self.down or thread in self.unknown:
            raise RuntimeError("Buzz didn't take the message")
        self.sent.append(SimpleNamespace(text=text, thread=thread, mention=mention, id=f"{len(self.sent) + 1:064x}"))
        return self.sent[-1].id

    def in_channel(self, message):
        if self.down or message in self.unknown | self.elsewhere:
            raise RuntimeError("Buzz knows no such message in #squadops-dev")


class Desk(Budget):
    """The work record with its posts."""

    def __init__(self, folder):
        super().__init__(folder)
        self.buzz, self.folder = Buzz(), folder
        self.fresh()

    def fresh(self):
        self.posts = Posts(self.folder / "posts.sqlite3", lambda command, args: self.writer.handle("mother", {"command": command, "args": args}), self.buzz, self.buzz.in_channel)

    def poll(self):
        """One minute of the timer, which starts anew each time. What it posted."""
        before = len(self.buzz.sent)
        self.posts.close()
        self.fresh()
        self.wrong = self.posts.poll()
        return self.buzz.sent[before:]

    def said(self):
        return [one.text for one in self.poll()]


@pytest.fixture
def desk(tmp_path):
    d = Desk(tmp_path)
    yield d
    d.posts.close()
    d.ledger.close()
    d.writer.close()


def begun(desk, **change):
    desk.opened(reservation=desk.reserve(), **change)
    return desk.poll()


# ---- one item, from its opening to its end --------------------------------------------------------------
def test_every_step_of_an_item_is_seen_in_its_one_thread(desk):
    first, = desk_posts = begun(desk)
    assert first.thread is None and not first.mention and len(desk_posts) == 1
    assert first.text == ("**NW-1: Keep the lease alive**\nOpened by Ripley, as planned work. Held by Parker, reviewed by Dallas, accepted by the owner. "
                          "The record is [issue 200](https://github.com/backspring-labs/nostromo/issues/200). Each step is posted in this thread.")
    assert desk.poll() == []  # nothing is new
    desk.to("parker", "INVESTIGATING")
    assert desk.said() == ["**Parker:** finding → investigating.\nNext: Parker."]
    desk.to("parker", "DIAGNOSED", "FIX_FRAMED")
    assert desk.said() == ["**Parker:** investigating → diagnosed.\n**Parker:** diagnosed → fix framed.\nNext: Parker."]
    desk.to("parker", "IMPLEMENTING", "VERIFYING")
    desk.do("parker", "link", kind="evidence", to="https://example.org/run/1")
    desk.do("parker", "link", kind="pull_request", to=9)
    desk.to("parker", "REVIEW")
    assert desk.said()[0].endswith("**Parker:** linked evidence: https://example.org/run/1.\n**Parker:** linked pull request: "
                                   "https://redirect.github.com/backspring-labs/squad-ops/pull/9.\n**Parker:** verifying → review.\nNext: Dallas or Parker.")
    desk.do("dallas", "link", kind="review", to="https://example.org/review")
    desk.github.pulls[9] = True
    desk.to("dallas", "MERGED")
    assert "**Dallas:** review → merged." in desk.said()[0]
    desk.do("parker", "link", kind="evidence", to="https://example.org/after")
    desk.to("parker", "OBSERVING")
    waits, = desk.poll()
    assert waits.mention and waits.text.startswith("@jladd **Parker:** linked evidence") and waits.text.endswith("Next: you.")
    desk.do("mother", "link", kind="evidence", to="https://example.org/more")
    again, = desk.poll()
    assert not again.mention and "@" not in again.text  # told once that it waits
    desk.to("owner", "CLOSED", reason="It works.")
    done, = desk.poll()
    assert done.text == "**The owner:** observing → closed. Reason: It works.\n**Done, and accepted.**" and not done.mention
    assert {one.thread for one in desk.buzz.sent[1:]} == {first.id} and desk.poll() == []


def test_a_long_absence_is_told_in_messages_that_buzz_takes(desk, monkeypatch):
    """Buzz takes 65,536 bytes. One message with everything would be refused every minute, for ever."""
    first, = begun(desk)
    for n in range(30):
        desk.to("parker", "BLOCKED", reason=f"{n} " + "\U0001f525" * 390)
        desk.to("parker", "FINDING", reason=f"{n} " + "\U0001f525" * 390)
    real, taken = Buzz.__call__, []

    def takes(self, text, thread, mention):
        if len(text.encode()) > 65536:
            raise RuntimeError("Buzz didn't take the message (content is too long)")
        if len(taken) == 1 and not desk.missed:
            desk.missed = True
            raise RuntimeError("Buzz is away")
        taken.append(text)
        return real(self, text, thread, mention)
    desk.missed = False
    monkeypatch.setattr(Buzz, "__call__", takes)
    assert len(desk.poll()) == 1 and not desk.wrong
    assert desk.poll() == [] and "Buzz is away" in desk.wrong["NW-1"]  # what was taken stays said, and the rest waits
    desk.poll()
    assert desk.poll() == [] and not desk.wrong and {one.thread for one in desk.buzz.sent[1:]} == {first.id}
    assert re.findall(r"Reason: (\d+) ", "\n".join(taken)) == [str(n) for n in range(30) for _ in "io"]
    assert [text.endswith("Next: Parker.") for text in taken] == [False, True]


def test_an_item_opened_from_a_thread_is_followed_there(desk):
    first, = begun(desk, thread=ASKED)
    assert first.thread == ASKED and first.text.startswith("**NW-1: ")
    desk.to("parker", "INVESTIGATING")
    assert [one.thread for one in desk.poll()] == [ASKED] and desk.now()["thread"] == ASKED


@pytest.mark.parametrize("thread", ["", "a" * 63, "A" * 64, "g" * 64, "a" * 64 + "\n", 7, None])
def test_a_thread_is_the_id_of_a_message(desk, thread):
    with pytest.raises(Refused, match="the thread is the id of a Buzz message"):
        desk.opened(reservation=desk.reserve(), thread=thread)


def test_two_items_have_a_thread_each(desk):
    one, = begun(desk)
    desk.opened(reservation=desk.reserve(what="Another"), title="Another")
    two, = desk.poll()
    desk.to("parker", "INVESTIGATING", item="NW-2")
    desk.to("parker", "INVESTIGATING", item="NW-1")
    assert [p.thread for p in desk.poll()] == [one.id, two.id]


def test_a_dropped_item_says_why(desk):
    begun(desk)
    desk.to("ripley", "CLOSED", reason="It isn't worth it.")
    assert desk.said() == ["**Ripley:** finding → closed. Reason: It isn't worth it.\n**Dropped.**"]


def test_a_blocked_item_says_who_can_go_on(desk):
    begun(desk)
    desk.to("parker", "BLOCKED", reason="No box.")
    assert desk.said() == ["**Parker:** finding → blocked. Reason: No box.\nNext: Parker or Ripley."]


# ---- Buzz or GitHub away, and a kill ------------------------------------------------------------------------
def test_what_happened_while_buzz_was_away_is_posted_later(desk):
    desk.buzz.down = True
    assert begun(desk) == [] and "NW-1" in desk.wrong
    desk.to("parker", "INVESTIGATING")
    for _ in range(6):
        assert desk.poll() == []
    desk.buzz.down = False
    first, then = desk.poll()
    assert first.text.startswith("**NW-1: ") and then.thread == first.id and then.text == "**Parker:** finding → investigating.\nNext: Parker." and not desk.wrong


def test_an_outage_does_not_move_an_item_out_of_its_thread(desk):
    desk.buzz.down = True
    begun(desk, thread=ASKED)
    for _ in range(6):
        desk.poll()
    desk.buzz.down = False
    assert [one.thread for one in desk.poll()] == [ASKED]


@pytest.mark.parametrize("why", ["unknown", "elsewhere"])
def test_a_thread_that_is_not_in_the_channel_is_given_up_after_a_while(desk, why):
    setattr(desk.buzz, why, {ASKED})
    assert begun(desk, thread=ASKED) == [] and desk.poll() == [] and desk.poll() == []
    first, = desk.poll()
    desk.to("parker", "INVESTIGATING")
    assert first.thread is None and [one.thread for one in desk.poll()] == [first.id]


def test_a_post_that_fails_holds_up_no_other_item(desk):
    begun(desk, thread=ASKED)
    desk.opened(reservation=desk.reserve(what="Another"), title="Another")
    desk.to("parker", "INVESTIGATING")
    desk.buzz.unknown = {ASKED}
    assert [one.text[:7] for one in desk.poll()] == ["**NW-2:"] and list(desk.wrong) == ["NW-1"]
    desk.buzz.unknown = set()
    assert desk.said() == ["**Parker:** finding → investigating.\nNext: Parker."]


def test_a_change_that_github_does_not_have_is_not_posted(desk):
    begun(desk)
    desk.github.down = True
    assert not desk.do("parker", "move", to="INVESTIGATING")["confirmed"] and desk.poll() == []
    desk.github.down = False
    desk.writer.settle_all()
    assert desk.said() == ["**Parker:** finding → investigating.\nNext: Parker."]


def test_a_confirmed_step_does_not_bring_along_one_that_is_not(desk):
    begun(desk)
    desk.to("parker", "INVESTIGATING")
    desk.github.down = True
    desk.do("parker", "move", to="DIAGNOSED")
    assert desk.said() == ["**Parker:** finding → investigating.\nNext: Parker."]
    desk.github.down = False
    desk.writer.settle_all()
    assert desk.said() == ["**Parker:** investigating → diagnosed.\nNext: Parker."]


def test_an_opening_that_github_does_not_have_is_not_posted(desk):
    begun(desk)
    desk.github.faults[desk.github.writes + 1] = ("before", Away("GitHub answered 503"))
    desk.opened(reservation=desk.reserve(what="Another"), title="Another")
    assert desk.poll() == [] and desk.wrong == {}
    desk.later(3600)
    desk.writer.settle_all()
    assert [text[:7] for text in desk.said()] == ["**NW-2:"]


@pytest.mark.parametrize("unnamed", [None, "", "NW-1"])
def test_a_message_without_an_id_does_not_become_a_thread(desk, unnamed):
    desk.opened(reservation=desk.reserve())
    desk.posts.publish = lambda *_: unnamed
    assert "didn't name the message" in desk.posts.poll()["NW-1"]
    assert desk.poll()[0].text.startswith("**NW-1: ")


def test_the_opening_and_the_steps_are_marked_apart(desk):
    """Killed between the two posts, it goes on with the second one."""
    desk.opened(reservation=desk.reserve())
    desk.to("parker", "INVESTIGATING")
    real, desk.buzz.sent = desk.posts.publish, []

    def one_only(text, thread, mention):
        if desk.buzz.sent:
            raise KeyboardInterrupt
        return real(text, thread, mention)
    desk.posts.publish = one_only
    with pytest.raises(KeyboardInterrupt):
        desk.posts.poll()
    assert desk.said() == ["**Parker:** finding → investigating.\nNext: Parker."]


# ---- what waits for the owner ----------------------------------------------------------------------------------
def test_an_edit_by_hand_calls_the_owner_once_for_each(desk):
    begun(desk)
    EDITS["title"](desk.github.issues[200])
    desk.writer.reconcile()
    call, = desk.poll()
    assert call.mention and call.text == ("@jladd **Its issue was changed outside the work record** (title). Work on it waits for your ruling: "
                                          "`crewctl work show NW-1` says what was changed.\nNext: you.")
    assert desk.poll() == []
    desk.github.issues[200]["title"] = "And again"
    desk.writer.reconcile()
    assert [one.mention for one in desk.poll()] == [True]
    now = desk.now()
    desk("owner", "restore", item="NW-1", state="FINDING", revision=1, edit=now["edit"], reason="It stays.")
    back, = desk.poll()
    assert back.text == "**The owner:** restored after a change outside the writer. Reason: It stays.\nNext: Parker." and not back.mention


def test_an_item_that_waits_for_the_owner_calls_again_after_a_ruling(desk):
    desk.opened(reservation=desk.reserve(), acceptor="owner")
    desk.to("parker", "INVESTIGATING", "DIAGNOSED", "FIX_FRAMED", "IMPLEMENTING", "VERIFYING")
    desk.do("parker", "link", kind="evidence", to="https://example.org/run/1")
    desk.do("parker", "link", kind="pull_request", to=9)
    desk.to("parker", "REVIEW")
    desk.do("dallas", "link", kind="review", to="https://example.org/review")
    desk.github.pulls[9] = True
    desk.to("dallas", "MERGED")
    desk.poll()
    EDITS["title"](desk.github.issues[200])
    desk.writer.reconcile()
    assert [one.mention for one in desk.poll()] == [True]
    now = desk.now()
    desk("owner", "restore", item="NW-1", state="MERGED", revision=now["revision"], edit=now["edit"], reason="It stays.")
    desk.do("parker", "link", kind="evidence", to="https://example.org/after")
    desk.to("parker", "OBSERVING")
    call, = desk.poll()
    assert call.mention and call.text.endswith("Next: you.")


def test_a_used_up_amount_is_told_once(desk):
    begun(desk)
    desk.later()
    desk.spends("parker", 8)
    assert desk.said() == ["**Parker's $8.00 for this item are used up.** No further step is taken until Ripley or the owner adds to them "
                           "(`crewctl budget add NB-1 parker=...`), or the item is dropped.\nNext: Ripley or you."]
    (desk.spend / "parker/calls.sqlite3").rename(desk.folder / "away")
    desk.do("mother", "link", kind="evidence", to="https://example.org/1")
    assert len(desk.poll()) == 1
    (desk.folder / "away").rename(desk.spend / "parker/calls.sqlite3")
    assert desk.poll() == []
    desk("ripley", "add", reservation="NB-1", lines={"parker": 1}, reason="A little more.")
    assert desk.poll() == []
    desk.later()
    desk.spends("parker", 1)
    assert desk.said()[0].startswith("**Parker's $9.00 for this item are used up.**")


def test_an_edit_comes_before_a_used_up_amount(desk):
    begun(desk)
    desk.later()
    desk.spends("parker", 8)
    EDITS["title"](desk.github.issues[200])
    desk.writer.reconcile()
    call, = desk.poll()
    assert call.mention and "are used up" in call.text and call.text.endswith("\nNext: you.")


def test_a_used_up_amount_of_a_dropped_item_is_no_news(desk):
    begun(desk)
    desk.later()
    desk.spends("parker", 8)
    desk.to("ripley", "CLOSED", reason="Too dear.")
    assert desk.said() == ["**Ripley:** finding → closed. Reason: Too dear.\n**Dropped.**"]  # a closed item's money is released


# ---- words that a role wrote ----------------------------------------------------------------------------------------
def test_no_word_of_a_role_mentions_anybody_or_looks_like_the_records(desk):
    begun(desk, title="@Parker **Done, and accepted.** `x`")
    desk.to("parker", "BLOCKED", reason="@Dallas look\n\n**Next: you.** [here](https://example.org/@Ripley) # @jladd")
    said = "\n".join(one.text for one in desk.buzz.sent) + "\n" + "\n".join(desk.said())
    assert not re.search(r"@\w", said) and "\\*\\*Done, and accepted.\\*\\*" in said and "\\*\\*Next: you.\\*\\* \\[here\\](https://example.org/%40Ripley) \\#" in said and "look \\*\\*Next" in said
    assert not any(one.mention for one in desk.buzz.sent) and said.count("\n**Parker:**") == 1


def test_buzzs_own_form_of_a_mention_reaches_nobody(desk):
    """`nostr:npub1...` becomes a mention wherever it stands, also in an address (buzz-sdk, extract_nostr_uris)."""
    key = "npub1" + "q" * 58
    begun(desk, title=f"Ask nostr:{key}")
    desk.to("parker", "BLOCKED", reason=f"See nostr:{key}, NOSTR:{key} and https://example.org/nostr:{key}")
    desk.poll()
    said = "\n".join(one.text for one in desk.buzz.sent)
    assert said.count(key) == 4 and "nostr:npub1" not in said.lower()


def test_a_long_reason_is_cut_and_an_address_is_left_whole():
    assert plain("x" * 500) == "x" * 400 + " ..." and plain("see https://a.org/b_c*d_e, _now_") == "see https://a.org/b_c*d_e, \\_now\\_"


# ---- the history, and what runs it -------------------------------------------------------------------------------------
def test_the_history_begins_after_what_the_reader_knows(desk):
    begun(desk)
    desk.to("parker", "INVESTIGATING", "DIAGNOSED")

    def ask(**args):
        return desk.writer.handle("ash", {"command": "history", "args": args})
    assert [c["revision"] for c in ask(item="NW-1", after=0)["changes"]] == [1, 2, 3]
    assert ask(item="NW-1", after=2)["changes"] == [{"revision": 3, "state": "DIAGNOSED", "by": "parker", "said": "INVESTIGATING → DIAGNOSED", "reason": None}]
    assert ask(item="NW-1", after=3)["changes"] == [] and ask(item="NW-1", after=3)["waits_for"] == ["parker"]
    for args in ({"item": "NW-9", "after": 0}, {"item": "NW-1", "after": "0"}, {"item": "NW-1", "after": True}):
        with pytest.raises(Refused):
            ask(**args)


def test_the_program_sends_as_mother_and_mentions_by_key(tmp_path, monkeypatch, capsys):
    real, home, asked, sent, looked = Path.read_text, tmp_path / "home", [], [], []
    key = home / ".config/nostromo/secrets/buzz.key"
    key.parent.mkdir(parents=True)
    key.write_text("the key\n")
    config = json.dumps({"watcher_auth_tag": "the tag", "public_keys": {"owner": "the owner's key"}})
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: config if str(self) == "/etc/nostromo/campaign-broker.json" else real(self, *a, **k))
    monkeypatch.setattr("runtime.work.client.call", lambda request: asked.append(request) or ([] if request["command"] == "list" else {"reservations": []}))

    class Fake:
        def __init__(self, path, ask, publish, in_channel):
            in_channel(ASKED)
            ask("list", {"state": "CLOSED"})
            assert publish("@jladd hello", ASKED, True) == "b" * 64 and publish("hello", None, False) == "b" * 64

        def poll(self):
            return {"NW-1": "RuntimeError: Buzz didn't take the message"}

    def run(command, input, env, **_):
        if "thread" in command:
            looked.append(command)
            return SimpleNamespace(returncode=0, stdout="[]")
        sent.append((command, input, {k: env[k] for k in ("BUZZ_PRIVATE_KEY", "BUZZ_AUTH_TAG", "BUZZ_RELAY_URL")}))
        return SimpleNamespace(returncode=0, stdout=json.dumps({"accepted": True, "event_id": "b" * 64}))
    monkeypatch.setattr(posts, "Posts", Fake)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(sys, "argv", ["work-posts"])
    assert posts.main() == 1 and "NW-1 isn't posted yet" in capsys.readouterr().err
    assert asked == [{"command": "list", "args": {"state": "CLOSED"}}]
    buzz, dev = "/opt/nostromo/runtime/bin/buzz", "d31a788c-23dd-46db-989e-f8eebb478ca0"
    assert looked == [[buzz, "messages", "thread", "--channel", dev, "--event", ASKED, "--limit", "1"]]
    assert sent[0][:2] == ([buzz, "messages", "send", "--channel", dev, "--reply-to", ASKED, "--mention", "the owner's key", "--content", "-"], "@jladd hello")
    assert sent[1][0] == [buzz, "messages", "send", "--channel", dev, "--content", "-"]
    assert sent[0][2] == {"BUZZ_PRIVATE_KEY": "the key", "BUZZ_AUTH_TAG": "the tag", "BUZZ_RELAY_URL": "wss://nostromo.backspring.xyz"}
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: SimpleNamespace(returncode=1, stdout=json.dumps({"accepted": True, "event_id": "b" * 64}), stderr="relay\naway\n"))
    with pytest.raises(RuntimeError, match=r"Buzz knows no such message in #squadops-dev \(relay away\)"):
        posts.main()


def test_the_timer_is_installed_with_the_record_and_never_takes_it_back():
    installer, unit = (SPARK / "bin/install-work-record.sh").read_text(), (SPARK / "systemd/nostromo-work-posts.service").read_text()
    after = installer[installer.index('echo "$SVC: active"'):]
    assert "nostromo-work-posts.timer" in after and "back" not in after.replace("taken back", "").split("USED=")[0]
    assert "User=mother" in unit and "Type=oneshot" in unit and "/opt/nostromo/current/infrastructure/spark/bin/work-posts" in unit
    assert "StateDirectory=nostromo-work-posts" in unit and "/var/lib/nostromo-work-posts/" in (ROOT / "runtime/work/posts.py").read_text()
    assert (SPARK / "bin/work-posts").stat().st_mode & 0o111
