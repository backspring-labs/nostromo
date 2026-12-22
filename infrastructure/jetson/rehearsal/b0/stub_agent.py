#!/usr/bin/env python3
"""A model-free ACP agent for the B0 rehearsal (plan §2.2, conditions 1 and 2).

buzz-acp starts this in place of codex-acp, claude-agent-acp or buzz-agent. It answers the ACP
handshake, and every `session/prompt` is one turn: it appends one JSON line to the turn log naming
the Buzz event ids the harness framed as events to act on, then ends the turn at once. No provider,
no network, no spending.

    stub_agent.py <turn-log>     (the harness passes it as --agent-command python3 --agent-args ...)

A `session/cancel` is logged too, as {"cancel": <session>}: buzz-acp's steer mode cancels a turn
when a new event arrives for it and re-sends the old events with the new, so the verdict must tell a
steered re-dispatch from a duplicate.

Only the `Event ID: <hex>` lines count. buzz-acp writes one per event it is delivering
(queue.rs, format_event_block); thread context it fetches is framed differently, so an event seen
again as context is not a second delivery.
"""
from __future__ import annotations

import json
import re
import sys
import time

EVENT_ID = re.compile(r"^Event ID: ([0-9a-f]{64})$", re.M)


def prompt_text(value) -> str:
    """Every text string inside a prompt's content blocks, in order."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(prompt_text(v) for v in value)
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            return value["text"]
        return "\n".join(prompt_text(v) for v in value.values())
    return ""


def event_ids(text: str) -> list[str]:
    return EVENT_ID.findall(text)


def reply(msg_id, result=None, error=None) -> None:
    out = {"jsonrpc": "2.0", "id": msg_id}
    if error is not None:
        out["error"] = error
    else:
        out["result"] = result if result is not None else {}
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()


def main(log_path: str) -> None:
    sessions = 0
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
        if msg_id is None:  # a notification
            if method == "session/cancel":  # the harness abandoned this session's turn (steer)
                with open(log_path, "a", encoding="utf-8") as log:
                    log.write(json.dumps({"t": round(time.time(), 3), "cancel": params.get("sessionId")}) + "\n")
            continue
        if method == "initialize":
            reply(msg_id, {
                "protocolVersion": params.get("protocolVersion", 1),
                "agentCapabilities": {"loadSession": False, "promptCapabilities": {}},
                "authMethods": [],
            })
        elif method == "session/new":
            sessions += 1
            reply(msg_id, {"sessionId": f"b0-stub-{sessions}"})
        elif method == "session/prompt":
            text = prompt_text(params.get("prompt"))
            with open(log_path, "a", encoding="utf-8") as log:
                log.write(json.dumps({
                    "t": round(time.time(), 3),
                    "session": params.get("sessionId"),
                    "event_ids": event_ids(text),
                    "chars": len(text),
                }) + "\n")
            reply(msg_id, {"stopReason": "end_turn"})
        elif method and method.startswith("session/"):
            reply(msg_id, {})  # set_model, set_config_option: accept and ignore
        else:
            reply(msg_id, error={"code": -32601, "message": f"method not found: {method}"})


if __name__ == "__main__":
    main(sys.argv[1])
