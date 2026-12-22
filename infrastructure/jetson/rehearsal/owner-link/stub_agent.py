#!/usr/bin/env python3
"""A model-free ACP agent for the owner-link rehearsal.

It works like the B0 stub (rehearsal/b0/stub_agent.py): every `session/prompt` is one turn, logged
with the Buzz event ids it delivers. Two additions, so the relay sees what a real crew turn makes:

- **Usage.** Before ending each turn it sends the `_goose/unstable/session/update` notification
  (`sessionUpdate: "usage_update"`, buzz-acp usage.rs at cc28660) with session-cumulative counts,
  so the harness publishes a NIP-AM kind:44200 turn metric, as it does for every crew turn.
- **Actions.** Commands written into an event's content are carried out with the buzz CLI, as the
  agent: the crew's agents speak only by running `buzz`. Each result, and its exit code, is logged.

      OL:REPLY:<channel>:<token>                a channel message "ol reply <token>"
      OL:THREAD:<channel>:<event>:<token>       a reply in <event>'s thread
      OL:REACT:<event>                          a 👍 reaction to <event>
      OL:MENTION:<channel>:<pubkey>:<token>     a channel message mentioning <pubkey>
      OL:DM:<pubkey>:<token>                    open a DM with <pubkey>, send "ol dm <token>" at once, and
                                                "ol dm-late <token>" 8 s later with <pubkey> mentioned
      OL:SLEEP:<seconds>:<channel>:<token>      a local "tool" step: marks start, sleeps, marks done,
                                                then tries to post "ol slept <token>"
      OL:MEM:<token>                            `buzz mem set ol-<token> ok` (core memory, NIP-AE)

    stub_agent.py <turn-log> <action-log> [<buzz-binary>]
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time

EVENT_ID = re.compile(r"^Event ID: ([0-9a-f]{64})$", re.M)
COMMAND = re.compile(r"OL:(REPLY|THREAD|REACT|MENTION|DM|SLEEP|MEM)((?::[0-9A-Za-z_.-]+)+)")


def prompt_text(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(prompt_text(v) for v in value)
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            return value["text"]
        return "\n".join(prompt_text(v) for v in value.values())
    return ""


def commands(text: str, seen: set | None = None) -> list[tuple[str, list[str]]]:
    """Each OL command in the text not run before, in order: (verb, args).

    `seen` spans the whole process: a command arrives again inside a later prompt as thread
    context, and must not run twice."""
    seen = set() if seen is None else seen
    out = []
    for verb, rest in COMMAND.findall(text):
        key = (verb, rest)
        if key in seen:
            continue
        seen.add(key)
        out.append((verb, rest.lstrip(":").split(":")))
    return out


def usage_notification(session: str, turn: int) -> dict:
    """Session-cumulative counts that grow every turn, in buzz-acp's usage_update shape."""
    inp, out, cached = 1000 * turn, 100 * turn, 400 * turn
    return {
        "jsonrpc": "2.0",
        "method": "_goose/unstable/session/update",
        "params": {
            "sessionId": session,
            "update": {
                "sessionUpdate": "usage_update",
                "used": inp,
                "contextLimit": 200000,
                "accumulatedInputTokens": inp,
                "accumulatedOutputTokens": out,
                "accumulatedCachedInputTokens": cached,
                "accumulatedCacheWriteTokens": 0,
                "accumulatedTotalTokens": inp + out,
                "accumulatedCost": round(0.001 * turn, 6),
                "model": "ol-stub",
            },
        },
    }


def argv_for(verb: str, args: list[str], buzz: str) -> list[list[str]] | None:
    """The buzz CLI calls a command makes; None when its arguments are malformed."""
    try:
        if verb == "REPLY":
            channel, token = args
            return [[buzz, "messages", "send", "--channel", channel, "--content", f"ol reply {token}"]]
        if verb == "THREAD":
            channel, event, token = args
            return [[buzz, "messages", "send", "--channel", channel, "--reply-to", event,
                     "--content", f"ol thread {token}"]]
        if verb == "REACT":
            (event,) = args
            return [[buzz, "reactions", "add", "--event", event, "--emoji", "👍"]]
        if verb == "MENTION":
            channel, pubkey, token = args
            return [[buzz, "messages", "send", "--channel", channel, "--mention", pubkey,
                     "--content", f"ol mention {token}"]]
        if verb == "MEM":
            (token,) = args
            return [[buzz, "mem", "set", f"ol-{token}", "ok"]]
    except ValueError:
        return None
    return None


def run(argv: list[str]) -> dict:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        return {"rc": p.returncode, "out": p.stdout[-300:], "err": p.stderr[-300:]}
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"rc": -1, "err": str(e)[:300]}


def act(verb: str, args: list[str], buzz: str, log) -> None:
    record = {"t": round(time.time(), 3), "verb": verb, "args": args}
    if verb == "SLEEP":
        try:
            seconds, channel, token = int(args[0]), args[1], args[2]
        except (ValueError, IndexError):
            record["error"] = "malformed"
            log(record)
            return
        log({**record, "phase": "tool-start"})
        time.sleep(seconds)
        log({"t": round(time.time(), 3), "verb": verb, "args": args, "phase": "tool-done"})
        record = {"t": round(time.time(), 3), "verb": verb, "args": args, "phase": "post",
                  **run([buzz, "messages", "send", "--channel", channel, "--content", f"ol slept {token}"])}
        log(record)
        return
    if verb == "DM":
        try:
            pubkey, token = args
        except ValueError:
            record["error"] = "malformed"
            log(record)
            return
        opened = run([buzz, "dms", "open", "--pubkey", pubkey])
        record["open"] = opened
        channel = ""
        try:
            d = json.loads(opened.get("out") or "{}")
            channel = d.get("dm_id") or d.get("channel_id") or ""
        except ValueError:
            pass
        if channel:
            # Once at once without a mention, as an agent might, and once 8 s later with one. The two
            # differ in mention as well as timing, so they do NOT isolate a subscription race: the
            # harness acts only on mentioned DMs. A controlled comparison would mention both, in
            # fresh DM channels, between sibling-authorized identities. The 2026-12-20 evidence
            # records the race as suspected only.
            record["send"] = run([buzz, "messages", "send", "--channel", channel, "--content", f"ol dm {token}"])
            time.sleep(8)
            record["send_late"] = run([buzz, "messages", "send", "--channel", channel, "--mention", pubkey,
                                       "--content", f"ol dm-late {token}"])
        log(record)
        return
    calls = argv_for(verb, args, buzz)
    if calls is None:
        record["error"] = "malformed"
    else:
        record["results"] = [run(c) for c in calls]
    log(record)


def reply(msg_id, result=None, error=None) -> None:
    out = {"jsonrpc": "2.0", "id": msg_id}
    if error is not None:
        out["error"] = error
    else:
        out["result"] = result if result is not None else {}
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()


def main(turn_log: str, action_log: str, buzz: str) -> None:
    def log_action(record: dict) -> None:
        with open(action_log, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    sessions, turns, done = 0, {}, set()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        method, msg_id = msg.get("method"), msg.get("id")
        params = msg.get("params") or {}
        if msg_id is None:
            if method == "session/cancel":
                with open(turn_log, "a", encoding="utf-8") as log:
                    log.write(json.dumps({"t": round(time.time(), 3), "cancel": params.get("sessionId")}) + "\n")
            continue
        if method == "initialize":
            reply(msg_id, {"protocolVersion": params.get("protocolVersion", 1),
                           "agentCapabilities": {"loadSession": False, "promptCapabilities": {}},
                           "authMethods": []})
        elif method == "session/new":
            sessions += 1
            reply(msg_id, {"sessionId": f"ol-stub-{sessions}"})
        elif method == "session/prompt":
            session = params.get("sessionId") or "?"
            text = prompt_text(params.get("prompt"))
            ids = EVENT_ID.findall(text)
            with open(turn_log, "a", encoding="utf-8") as log:
                log.write(json.dumps({"t": round(time.time(), 3), "session": session,
                                      "event_ids": ids, "chars": len(text)}) + "\n")
            for verb, args in commands(text, done):
                act(verb, args, buzz, log_action)
            turns[session] = turns.get(session, 0) + 1
            sys.stdout.write(json.dumps(usage_notification(session, turns[session])) + "\n")
            sys.stdout.flush()
            reply(msg_id, {"stopReason": "end_turn"})
        elif method and method.startswith("session/"):
            reply(msg_id, {})
        else:
            reply(msg_id, error={"code": -32601, "message": f"method not found: {method}"})


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else os.environ.get("BUZZ_BIN", "/b/buzz"))
