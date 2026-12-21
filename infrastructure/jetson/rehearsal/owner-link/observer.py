#!/usr/bin/env python3
"""A live subscriber, for what a relay delivers but never stores: NIP-AO kind:24200.

It connects to the relay's websocket, answers the NIP-42 challenge as the given key, subscribes
with the given filters, and appends each EVENT, OK, NOTICE and CLOSED it receives to a log, one JSON
line each, until the duration ends.

    observer.py <ws-url> <sk-file> <filters-json> <seconds> <log>

Needs the `websockets` package (installed offline into the throwaway container by the rehearsal)
and infrastructure/buzz/bin/nostr_keys.py on NOSTR_KEYS_DIR (default /k).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.environ.get("NOSTR_KEYS_DIR", "/k"))
import nostr_keys as nk  # noqa: E402


def auth_event(sk: str, relay: str, challenge: str) -> dict:
    return nk.sign_event(sk, 22242, "", [["relay", relay], ["challenge", challenge]])


def frame_summary(frame: list) -> dict:
    """What the log keeps of a relay frame: kinds and ids, never content or signatures."""
    head = frame[0] if frame else "?"
    if head == "EVENT" and len(frame) >= 3 and isinstance(frame[2], dict):
        e = frame[2]
        return {"type": "EVENT", "sub": frame[1], "kind": e.get("kind"), "id": e.get("id"),
                "pubkey": e.get("pubkey"), "tags": [t[:2] for t in e.get("tags", [])][:6]}
    if head == "OK":
        return {"type": "OK", "id": frame[1] if len(frame) > 1 else None,
                "accepted": frame[2] if len(frame) > 2 else None, "message": frame[3] if len(frame) > 3 else ""}
    return {"type": head, "detail": json.dumps(frame[1:])[:300]}


async def observe(url: str, sk: str, filters: list, seconds: float, log_path: str) -> None:
    import websockets

    def log(record: dict) -> None:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(time.time(), 3), **record}) + "\n")

    deadline = time.time() + seconds
    async with websockets.connect(url, open_timeout=15) as ws:
        authed = False
        while time.time() < deadline:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=max(0.1, deadline - time.time()))
            except asyncio.TimeoutError:
                break
            try:
                frame = json.loads(raw)
            except ValueError:
                continue
            if frame and frame[0] == "AUTH" and not authed:
                await ws.send(json.dumps(["AUTH", auth_event(sk, url, frame[1])]))
                authed = True
                await asyncio.sleep(0.5)
                await ws.send(json.dumps(["REQ", "ol", *filters]))
                log({"type": "SUBSCRIBED", "filters": filters})
                continue
            log(frame_summary(frame))


def main(argv: list[str]) -> int:
    url, sk_file, filters, seconds, log_path = argv
    with open(sk_file, encoding="utf-8") as f:
        sk = f.read().strip()
    asyncio.run(observe(url, sk, json.loads(filters), float(seconds), log_path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
