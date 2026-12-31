"""A message of the owner's that a role read and never answered (#146): comms-watch's own tick, with only its
reads and posts replaced. The messages have the shape that `buzz messages get` prints (buzz-cli, cc28660)."""
import json
import re

import pytest
from test_comms_watch import REQUEUE, T0, cw, ping, progress

OWNER, KEYS, _, _ = cw.crew()
CHANNELS = cw.readable_channels()
HOME = cw.channel("nostromo")
DEV = cw.channel("squadops-dev")
ELSEWHERE = "99999999-9999-4999-8999-999999999999"


def comes(ts, root, waits=0):
    """A message comes in while a turn runs: with `waits` it queues, and without it goes into that turn."""
    return [(ts, f"DEBUG buzz_acp: admitted event — resolved session scope channel_id={HOME} scope=thread:{root[:8]} thread_scoped=true", f"{ts}a"),
            (ts, f"DEBUG buzz_acp: dispatch_pending dispatched=0 queue_depth={waits}", f"{ts}w")]


def claims(ts, root):
    return [(ts, f"DEBUG buzz_acp: agent_claimed agent=0 channel={HOME} scope=thread:{root[:8]} affinity_hit=true", f"{ts}c"),
            (ts, "DEBUG buzz_acp: dispatch_pending dispatched=1 queue_depth=0", f"{ts}d")]


def begins(ts, root="e" * 8):
    return [*comes(ts, root)[:1], *claims(ts, root)]


def ends(ts, how="ok"):
    return [(ts, f'DEBUG buzz_acp: agent_returned agent=0 outcome="{how}"', f"{ts}r"),
            (ts, "DEBUG buzz_acp: dispatch_pending dispatched=0 queue_depth=0", f"{ts}e")]


def fails(ts, again):
    """A turn that ends in an error. The harness tries its messages again, or gives them up."""
    return [*([(ts, REQUEUE, f"{ts}q")] if again else []), (ts, 'DEBUG buzz_acp: agent_returned agent=0 outcome="error"', f"{ts}r"),
            (ts, f"DEBUG buzz_acp: dispatch_pending dispatched=0 queue_depth={int(again)}", f"{ts}e")]


def stops(ts, command, root=None):
    """What the harness says of `!cancel` and `!rotate`, which it acts on itself and never admits. No root: nothing ran there."""
    where = f"channel_id={HOME} scope=thread:{(root or 'f' * 8)[:8]}"
    signal = f"INFO buzz_acp: control signal sent to in-flight task (scope-exact) {where.replace('channel_id', 'channel')} mode={command[1:].title()}"
    said = {"!cancel": f"WARN buzz_acp: !cancel received but no in-flight task — no-op {where}" if not root else None,
            "!rotate": f"INFO buzz_acp: !rotate received — {'cancelling in-flight turn and rotating' if root else 'invalidated idle'} session {where}"}
    return [(ts, line, f"{ts}s{n}") for n, line in enumerate([signal if root else None, said[command]]) if line]


class Crew:
    def __init__(self, monkeypatch, folder):
        self.events, self.rows, self.lines, self.buzz_up, self.asked_for = [], [], {}, True, []
        self.units = {role: ({"enabled": True, "active": True, "paused": None}, T0, "inv") for role in KEYS}
        self.posted, self.now, self.path = [], T0, folder / "watch.json"
        monkeypatch.setattr(cw, "STATE", folder)
        monkeypatch.setattr(cw, "UNSAVED", {"state": None, "error": None})
        monkeypatch.setattr(cw, "unit_status", lambda role, local: self.units[role])
        monkeypatch.setattr(cw, "relay_rows", lambda keys: [r for r in self.rows if r["received"] <= self.now and r["recipient"] in keys])
        monkeypatch.setattr(cw, "read_journal", self.journal)
        monkeypatch.setattr(cw, "buzz", self.buzz)
        monkeypatch.setattr(cw, "post_ntfy", lambda text: None)

    def journal(self, role, tracker, started, invocation):
        after = tracker["heard"] if tracker and "heard" in tracker else 0
        lines = [ping(self.now), *self.lines.get(role, [])]
        return sorted((line for line in lines if after < line[0] <= self.now), key=lambda line: line[0])

    def buzz(self, arguments, text=None):
        if not self.buzz_up:
            raise RuntimeError("Buzz answered 2: relay unreachable")
        if arguments[0] == "send":
            assert arguments[1:] == ["--channel", HOME, "--mention", OWNER, "--content", "-"]
            self.posted.append(text)
            return json.dumps({"accepted": True, "event_id": "f" * 64})
        assert arguments[0] == "get" and arguments[1] == "--channel" and arguments[3] == "--since" and arguments[5:] == ["--limit", "200"]
        self.asked_for.append(arguments[2])
        return json.dumps([e for e in self.events if e["channel"] == arguments[2] and int(arguments[4]) <= e["created_at"] <= self.now])

    def until(self, at):
        """One tick a minute. What was posted meanwhile."""
        before = len(self.posted)
        while self.now + 60 <= T0 + at:
            self.now += 60
            state = cw.tick(self.now, write=True)
            for rec in state["roles"].values():  # as the journal's cursor does
                if rec["tracker"]:
                    rec["tracker"]["heard"] = self.now
            cw.save(self.path, state)
        return self.posted[before:]

    def says(self, author, at, content="Fine.", thread=None, channel=HOME, to=(), clock=0):
        number = f"{len(self.events) + 1:08x}{'e' * 56}"
        self.events.append({"id": number, "pubkey": author, "kind": 9, "content": content, "created_at": int(T0 + at + clock), "channel": channel,
                            "tags": [["h", channel], *([["e", thread, "", "reply"]] if thread else []), *[["p", KEYS[r]] for r in to], ["auth", OWNER]]})
        self.rows += [{"recipient": KEYS[r], "author": author, "id": number, "received": T0 + at + 0.2, "channel": channel} for r in to]
        return number

    def works(self, role, start, end, how="ok"):
        """A turn, in the conversation of the last message that the role had by then."""
        had = [r["id"] for r in self.rows if r["recipient"] == KEYS[role] and r["received"] < T0 + start + 1]
        roots = [next((tag[1] for tag in e["tags"] if tag[0] == "e"), e["id"]) for e in self.events if e["id"] in had[-1:]]
        self.lines.setdefault(role, []).extend([*begins(T0 + start, *roots), *ends(T0 + end, how)])


@pytest.fixture
def crew(monkeypatch, tmp_path):
    c = Crew(monkeypatch, tmp_path)
    c.until(60)  # the first run
    return c


# ---- what happened on 2026-12-26 ---------------------------------------------------------------------------------
def test_two_roles_that_end_with_an_empty_answer_are_told_of_once_in_one_notice(crew):
    first = crew.says(OWNER, 70, "Roll call.", to=("ripley", "parker", "dallas"))
    for role, end in (("ripley", 75), ("parker", 75), ("dallas", 77)):
        crew.works(role, 70, end)
        crew.says(KEYS[role], end - 1, "I'm here.", thread=first)
    assert crew.until(420) == []
    again = crew.says(OWNER, 430, "Roll call. Please reply once in this thread.", thread=first, to=("ripley", "parker", "dallas"))
    crew.works("ripley", 430, 434)
    crew.works("parker", 430, 432)
    crew.works("dallas", 430, 437)
    crew.says(KEYS["dallas"], 435, "My earlier line is the same answer.", thread=first)
    assert crew.until(600) == []  # not before three minutes have gone by
    told, = crew.until(660)
    assert told == (f"[comms-watch, automated] Ripley and Parker posted nothing in answer to your message of {cw.et(T0 + 430.2)} in #nostromo, and nothing "
                    f"of theirs is running or waiting. If it needs an answer, ask again there: buzz://message?channel={HOME}&id={again}&thread={first}")
    assert crew.until(9000) == [] and cw.load(crew.path)["roles"]["ripley"]["incident"] is None


def test_an_answer_that_was_written_and_never_sent_is_told_of(crew):
    asked = crew.says(OWNER, 70, "Use no tools.", to=("ash",))
    crew.works("ash", 70, 75)
    told, = crew.until(300)
    assert told.startswith("[comms-watch, automated] Ash posted nothing") and told.endswith(f"&id={asked}&thread={asked}")


# ---- what is an answer -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("where", ["in the thread", "at the top of the channel"])
def test_a_post_of_the_roles_own_is_an_answer(crew, where):
    asked = crew.says(OWNER, 70, to=("ripley",))
    crew.works("ripley", 70, 80)
    crew.says(KEYS["ripley"], 78, thread=asked if where == "in the thread" else None)
    assert crew.until(1200) == []


def test_an_answer_to_the_threads_root_answers_a_message_inside_it(crew):
    root = crew.says(OWNER, 20)
    crew.says(OWNER, 70, thread=root, to=("ripley",))
    crew.works("ripley", 70, 80)
    crew.says(KEYS["ripley"], 78, thread=root)
    assert crew.until(1200) == []


@pytest.mark.parametrize("wrong", ["another thread", "another role", "before", "another channel"])
def test_other_posts_are_no_answer(crew, wrong):
    other = crew.says(OWNER, 65)
    crew.works("ripley", 66, 75)
    if wrong == "before":
        root = other
        crew.says(KEYS["ripley"], 74, thread=root)
        crew.says(OWNER, 90, thread=root, to=("ripley",))
    else:
        root = crew.says(OWNER, 90, to=("ripley",))
        crew.says(KEYS["dallas" if wrong == "another role" else "ripley"], 98, thread=other if wrong == "another thread" else root,
                  channel=DEV if wrong == "another channel" else HOME)
    crew.works("ripley", 90, 100)
    assert len(crew.until(1200)) == 1


# ---- which message a post answers -------------------------------------------------------------------------------------
def test_an_answer_to_the_question_before_does_not_answer_the_next_one(crew):
    first = crew.says(OWNER, 70, "What waits?", to=("ripley",))
    crew.works("ripley", 70, 80)
    crew.says(KEYS["ripley"], 78, "Two items.", thread=first)
    again = crew.says(OWNER, 82, "And who holds them?", thread=first, to=("ripley",))
    crew.works("ripley", 82, 86)
    told, = crew.until(1200)
    assert cw.et(T0 + 82.2) in told and f"&id={again}&" in told


@pytest.mark.parametrize("clocks", [-1, 1])
def test_a_quick_follow_up_is_judged_right_with_clocks_a_second_apart(crew, clocks):
    """The relay's clock says when a message came, and the Spark's when a turn had it."""
    first = crew.says(OWNER, 70, to=("ripley",))
    crew.says(KEYS["ripley"], 78, thread=first, clock=clocks)
    crew.says(OWNER, 80, thread=first, to=("ripley",))
    crew.says(KEYS["ripley"], 84, "Parker does.", thread=first, clock=clocks)
    crew.lines["ripley"] = [(ts + clocks, *rest) for ts, *rest in [*begins(T0 + 70.3, first), *ends(T0 + 79.5), *begins(T0 + 80.3, first), *ends(T0 + 86)]]
    assert crew.until(1200) == []


@pytest.mark.parametrize("second", ["answers", "says nothing"])
def test_a_message_that_waited_is_answered_by_its_own_turn(crew, second):
    """It came a second after the one before it, whose answer was being written, and a turn of its own had it."""
    first = crew.says(OWNER, 70, to=("mother",))
    crew.says(OWNER, 71, thread=first, to=("mother",))
    crew.says(KEYS["mother"], 85, "To the first.", thread=first)
    crew.lines["mother"] = [*begins(T0 + 70, first), *comes(T0 + 71.3, first, waits=1), *ends(T0 + 88.4)[:1], *claims(T0 + 88.4, first), *ends(T0 + 95)]
    if second == "answers":
        crew.says(KEYS["mother"], 93, "To the second.", thread=first)
    told = crew.until(1200)
    assert [cw.et(T0 + 71.2) in one for one in told] == ([] if second == "answers" else [True])


def in_the_channel(crew, role):
    """The role has one session for the whole channel: the harness's default, and Brett's until 2026-12-30."""
    crew.lines[role] = [(ts, re.sub(r"scope=thread:\w+ thread_scoped=true|scope=thread:\w+", "scope=conversation", line), c) for ts, line, c in crew.lines[role]]


@pytest.mark.parametrize("second", ["is answered", "is met with silence too"])
@pytest.mark.parametrize("role", ["ripley", "brett"])
def test_an_answer_to_a_later_question_does_not_answer_the_one_before(crew, role, second):
    """Each was its own turn's (outside review, 27 December 2026)."""
    first = crew.says(OWNER, 70, "Did the migration complete?", to=(role,))
    crew.says(OWNER, 93, "Who is on call?", thread=first, to=(role,))
    if second == "is answered":
        crew.says(KEYS[role], 104, "Dallas is on call.", thread=first)
    crew.lines[role] = [*begins(T0 + 71, first), *ends(T0 + 80), *begins(T0 + 94, first), *ends(T0 + 107)]
    if role == "brett":
        in_the_channel(crew, role)
    silent = [70.2] if second == "is answered" else [70.2, 93.2]
    told = crew.until(1200)
    assert len(told) == len(silent) and all(cw.et(T0 + at) in one for at, one in zip(silent, told))


def test_a_turn_that_fails_and_is_tried_again_had_the_message_both_times(crew):
    first = crew.says(OWNER, 70, "Did the migration complete?", to=("ripley",))
    crew.lines["ripley"] = [*begins(T0 + 71, first), *fails(T0 + 75, again=True), *claims(T0 + 79, first), *fails(T0 + 82, again=True),
                            *claims(T0 + 91, first), *ends(T0 + 99), *begins(T0 + 110, first), *ends(T0 + 120)]
    crew.says(KEYS["ripley"], 97, "It did.", thread=first)
    crew.says(OWNER, 109, "Who is on call?", thread=first, to=("ripley",))
    told, = crew.until(1200)
    assert cw.et(T0 + 109.2) in told


@pytest.mark.parametrize("how", ["was tried again in silence", "was given up"])
def test_the_turn_after_the_last_try_did_not_have_the_message(crew, how):
    first = crew.says(OWNER, 70, "Did the migration complete?", to=("ripley",))
    tried = [*fails(T0 + 75, again=True), *claims(T0 + 79, first), *ends(T0 + 88)] if how == "was tried again in silence" else fails(T0 + 75, again=False)
    crew.says(OWNER, 93, "Who is on call?", thread=first, to=("ripley",))
    crew.says(KEYS["ripley"], 104, "Dallas is on call.", thread=first)
    crew.lines["ripley"] = [*begins(T0 + 71, first), *tried, *begins(T0 + 94, first), *ends(T0 + 107)]
    told, = crew.until(1200)
    assert cw.et(T0 + 70.2) in told


def test_a_turn_that_a_new_message_replaced_hands_on_what_it_had(crew):
    first = crew.says(OWNER, 70, "Did the migration complete?", to=("ripley",))
    crew.says(OWNER, 80, "And who is on call?", thread=first, to=("ripley",))
    crew.says(KEYS["ripley"], 95, "It did, and Dallas is.", thread=first)
    crew.lines["ripley"] = [*begins(T0 + 71, first), *comes(T0 + 80.2, first, waits=1), *ends(T0 + 80.4, "cancelled")[:1], *claims(T0 + 80.4, first), *ends(T0 + 99)]
    assert crew.until(1200) == []


def test_a_message_that_went_into_the_running_turn_is_answered_by_it(crew):
    """codex-acp and claude-agent-acp take a message during a turn. A later turn in the thread doesn't change that."""
    first = crew.says(OWNER, 70, to=("ripley",))
    crew.says(OWNER, 75, thread=first, to=("ripley",))
    crew.says(KEYS["ripley"], 85, "To both.", thread=first)
    crew.says(OWNER, 95, "Thanks. Anything else?", thread=first, to=("ripley",))
    crew.lines["ripley"] = [*begins(T0 + 70, first), *comes(T0 + 75.2, first), *ends(T0 + 88), *begins(T0 + 95.2, first), *ends(T0 + 97)]
    told, = crew.until(1200)
    assert cw.et(T0 + 95.2) in told


@pytest.mark.parametrize("answers", [True, False])
def test_a_message_whose_conversation_the_journal_does_not_name_is_answered_by_any_turn(crew, answers):
    """The state was saved by the release before, or a later Buzz words its lines in another way."""
    asked = crew.says(OWNER, 70, to=("ripley",))
    crew.works("ripley", 70, 80)
    crew.lines["ripley"] = [(ts, line.replace(" scope=thread:", " session="), c) for ts, line, c in crew.lines["ripley"]]
    if answers:
        crew.says(KEYS["ripley"], 78, thread=asked)
    assert len(crew.until(1200)) == (0 if answers else 1)


def test_a_post_at_the_top_from_another_conversations_turn_is_no_answer(crew):
    crew.says(OWNER, 70, to=("ripley",))
    crew.works("ripley", 70, 80)
    crew.says(OWNER, 90, to=("ripley",))
    crew.works("ripley", 90, 99)
    crew.says(KEYS["ripley"], 97)
    told, = crew.until(1200)
    assert cw.et(T0 + 70.2) in told


def test_a_programs_post_with_mothers_key_is_not_her_answer(crew):
    asked = crew.says(OWNER, 70, to=("mother",))
    crew.works("mother", 70, 80)
    crew.says(KEYS["mother"], 100, "Campaign 2: the squad is building.", thread=asked)
    told, = crew.until(1200)
    assert "Mother posted nothing" in told


@pytest.mark.parametrize("answers", [True, False])
@pytest.mark.parametrize("ahead", [-200, 200])
def test_the_owners_clock_does_not_matter(crew, ahead, answers):
    asked = crew.says(OWNER, 300, to=("ripley",), clock=ahead)
    crew.works("ripley", 300, 310)
    if answers:
        crew.says(KEYS["ripley"], 308, thread=asked)
    assert len(crew.until(1200)) == (0 if answers else 1)


def test_each_of_two_messages_far_apart_is_judged(crew):
    first = crew.says(OWNER, 70, "First.", to=("ripley",))
    crew.lines["ripley"] = [*begins(T0 + 70, first), *[progress(T0 + at) for at in range(100, 900, 60)], *ends(T0 + 910)[:1]]
    second = crew.says(OWNER, 800, "Second.", to=("ripley",))
    crew.lines["ripley"] += [*comes(T0 + 800, second, waits=1), *claims(T0 + 910, second), *ends(T0 + 920)]
    first, = crew.until(960)
    second, = crew.until(1020)
    assert cw.et(T0 + 70.2) in first and cw.et(T0 + 800.2) in second


# ---- when nothing is told ---------------------------------------------------------------------------------------------------
def test_a_role_that_still_works_is_left_alone_until_it_is_idle(crew):
    asked = crew.says(OWNER, 70, to=("ripley",))
    crew.lines["ripley"] = [*begins(T0 + 70, asked), *[progress(T0 + at) for at in range(100, 1500, 60)], *ends(T0 + 1510)]
    assert crew.until(1500) == [] and len(crew.until(1560)) == 1


def test_a_role_that_is_down_is_told_of_as_down_and_not_as_silent(crew):
    crew.says(OWNER, 70, to=("ripley",))
    crew.until(120)
    crew.units["ripley"] = ({"enabled": True, "active": False, "paused": None}, None, "")
    told = crew.until(600)
    assert len(told) == 1 and "Ripley" not in told[0] and "ripley is unreachable" in told[0]


def test_a_role_that_never_got_it_is_told_of_as_not_receiving_only(crew):
    crew.says(OWNER, 70, to=("ripley",))
    told = crew.until(900)
    assert len(told) == 1 and "ripley is not receiving events" in told[0]


def test_while_a_roles_journal_cannot_be_read_nothing_is_said_of_it(crew, monkeypatch):
    crew.says(OWNER, 70, to=("ripley",))
    crew.works("ripley", 70, 90)
    crew.until(120)
    crew.says(OWNER, 125, to=("ripley",))
    monkeypatch.setattr(cw, "read_journal", lambda role, *rest: None if role == "ripley" else crew.journal(role, *rest))
    assert crew.until(600) == []


def test_a_message_lost_in_a_restart_is_told_of(crew):
    crew.lines["ripley"] = begins(T0 + 70, crew.says(OWNER, 70, to=("ripley",)))
    crew.until(120)
    crew.units["ripley"] = ({"enabled": True, "active": True, "paused": None}, T0 + 130, "inv-2")
    crew.lines["ripley"] = []
    assert len(crew.until(900)) == 1


def test_an_answer_given_before_a_restart_still_counts(crew):
    crew.says(OWNER, 70, to=("ripley",))
    crew.works("ripley", 70, 115)
    crew.says(KEYS["ripley"], 114)
    crew.units["ripley"] = ({"enabled": True, "active": True, "paused": None}, T0 + 117, "inv-2")
    crew.lines["ripley"] = []
    assert crew.until(900) == []


def _restarts(crew, role, at):
    crew.units[role] = ({"enabled": True, "active": True, "paused": None}, T0 + at, "inv-2")
    crew.lines[role] = []


def _automated():
    """What each program that posts with Mother's key says, in its own words."""
    from runtime.campaigns.decision_cards import card_text
    from runtime.campaigns.watch import notice
    packet = {"campaign": {"state": "building", "objective": {"target_accepted_increments": 3}}}
    return {"this watch": cw.full_text("dallas", "failure", "unreachable", "no relay ping", T0, T0),
            "campaign-watch": notice(packet, "ShelfNote campaign 2")[0],
            "a decision card": card_text("shelfnote campaign", 2, "Go on.", True),
            "a launch": "The campaign has started. I'll post here whenever something changes. Next: the squad.",
            "a hint": "I didn't take that as an answer to the card. Reply to the card with just **approve** (or go) to go ahead."}


@pytest.mark.parametrize("when", ["before the restart", "after it"])
@pytest.mark.parametrize("who", list(_automated()))
def test_an_automated_post_around_a_restart_is_no_answer(crew, who, when):
    asked = crew.says(OWNER, 70, to=("mother",))
    crew.works("mother", 70, 80)
    crew.says(KEYS["mother"], 90 if when == "before the restart" else 150, _automated()[who], thread=None if who == "this watch" else asked)
    _restarts(crew, "mother", 100)
    told, = crew.until(1200)
    assert "Mother posted nothing" in told


def test_a_post_after_a_restart_is_an_answer_only_from_a_turn(crew):
    asked = crew.says(OWNER, 70, to=("ripley",))
    _restarts(crew, "ripley", 100)
    crew.says(KEYS["ripley"], 130, thread=asked)  # nobody's turn: the review worker posts with her key
    assert len(crew.until(1200)) == 1


def test_an_answer_from_before_the_question_does_not_answer_it_after_a_restart_either(crew):
    first = crew.says(OWNER, 70, to=("ripley",))
    crew.says(KEYS["ripley"], 78, thread=first)
    crew.says(OWNER, 82, thread=first, to=("ripley",))
    _restarts(crew, "ripley", 90)
    told, = crew.until(1200)
    assert cw.et(T0 + 82.2) in told


@pytest.mark.parametrize("command", ["!cancel", "!rotate", "!shutdown"])
def test_what_the_owner_stopped_is_not_told_of(crew, command):
    asked = crew.says(OWNER, 70, to=("ripley", "parker"))
    crew.says(OWNER, 90, command, thread=asked, to=("ripley",))
    crew.works("ripley", 70, 91, "cancelled")
    crew.works("parker", 70, 80)
    if command == "!shutdown":
        _restarts(crew, "ripley", 95)
    else:
        crew.lines["ripley"] += stops(T0 + 90.3, command, asked)
    told, = crew.until(900)
    assert "Parker posted nothing" in told  # and Ripley isn't named


@pytest.mark.parametrize("command", ["!cancel", "!rotate"])
@pytest.mark.parametrize("where", ["another thread", "the top of the channel"])
def test_stopping_one_conversation_says_nothing_of_another(crew, command, where):
    """Each thread is a conversation of its own, and Buzz stops only that one."""
    asked = crew.says(OWNER, 70, to=("ripley",))
    crew.works("ripley", 70, 80)
    other = crew.says(OWNER, 90, "Something long.", to=("ripley",))
    crew.works("ripley", 90, 101, "cancelled")
    crew.says(OWNER, 100, command, thread=other if where == "another thread" else None, to=("ripley",))
    crew.lines["ripley"] += stops(T0 + 100.3, command, other if where == "another thread" else None)
    if where != "another thread":
        crew.says(KEYS["ripley"], 98, thread=other)
    told, = crew.until(1200)
    assert f"&id={asked}&" in told


def test_a_role_that_was_shut_down_is_stopped_in_every_thread(crew):
    crew.says(OWNER, 70, to=("ripley",))
    crew.works("ripley", 70, 80)
    crew.says(OWNER, 90, "!shutdown", to=("ripley",))
    _restarts(crew, "ripley", 95)
    assert crew.until(1200) == []


def test_a_role_with_one_session_for_the_channel_is_stopped_in_all_of_it(crew):
    """Without `session_policy: thread`, a stop anywhere in the channel is the role's."""
    crew.says(OWNER, 70, to=("brett",))
    crew.says(OWNER, 90, "!cancel", to=("brett",))
    crew.works("brett", 70, 91, "cancelled")
    crew.lines["brett"] += stops(T0 + 90.3, "!cancel", "e" * 8)
    in_the_channel(crew, "brett")
    assert crew.until(1200) == []


def test_messages_by_the_crew_or_from_before_the_first_run_are_not_judged(monkeypatch, tmp_path):
    c = Crew(monkeypatch, tmp_path)
    c.says(OWNER, 20, to=("ripley",))
    c.works("ripley", 20, 30)
    c.until(60)
    c.says(KEYS["mother"], 70, to=("dallas",))
    c.works("dallas", 70, 80)
    assert c.until(1200) == [] and c.asked_for == []


def test_a_channel_that_mother_cannot_read_is_not_judged(crew):
    crew.says(OWNER, 70, to=("ripley",), channel=ELSEWHERE)
    crew.works("ripley", 70, 80)
    crew.lines["ripley"][0] = (T0 + 70, crew.lines["ripley"][0][1].replace(HOME, ELSEWHERE), "x")
    assert crew.until(1200) == [] and crew.asked_for == []


def test_only_the_channels_of_mothers_are_read(monkeypatch, tmp_path):
    (tmp_path / "crew").mkdir()
    (tmp_path / "crew/channels.yaml").write_text("channels: [{name: a, id: 1, members: [owner, mother]}, {name: b, id: 2, members: [owner, ripley]}]")
    monkeypatch.setattr(cw, "ROOT", tmp_path)
    assert cw.readable_channels() == {1: "a"}


def test_a_message_that_is_not_found_is_not_judged(crew):
    crew.says(OWNER, 70, to=("ripley",))
    crew.works("ripley", 70, 80)
    crew.events.clear()
    assert crew.until(1200) == [] and cw.load(crew.path)["settled"] == {}


# ---- when Buzz can't be read ----------------------------------------------------------------------------------------------------
def test_while_the_messages_cannot_be_read_nothing_is_said_of_the_role_and_the_watch_says_it_is_blind(crew):
    crew.says(OWNER, 70, to=("ripley",))
    crew.works("ripley", 70, 80)
    crew.buzz_up = False
    assert crew.until(1200) == []
    crew.buzz_up = True
    told = crew.until(1320)
    assert len(told) == 3 and "is blind: the channels' messages unreadable" in told[0]
    assert "comms-watch has recovered" in "".join(told) and sum("Ripley posted nothing" in one for one in told) == 1


def test_what_is_settled_is_not_read_again_and_not_kept_for_ever(crew):
    asked = crew.says(OWNER, 70, to=("ripley",))
    crew.works("ripley", 70, 80)
    crew.says(KEYS["ripley"], 78, thread=asked)
    crew.until(600)
    assert crew.asked_for == [HOME] and list(cw.load(crew.path)["settled"]) == [f"ripley {asked}"]
    crew.rows.clear()
    crew.now += 3 * 86400
    crew.until(crew.now - T0 + 60)
    assert cw.load(crew.path)["settled"] == {}


def test_a_state_saved_by_the_release_before_goes_on(crew):
    saved = cw.load(crew.path)
    for one in ("answers_since", "settled"):
        del saved[one]
    for rec in saved["roles"].values():
        del rec["tracker"]["spans"]
    cw.save(crew.path, saved)
    crew.until(120)
    crew.says(OWNER, 130, to=("ripley",))
    crew.works("ripley", 130, 140)
    assert len(crew.until(600)) == 1
