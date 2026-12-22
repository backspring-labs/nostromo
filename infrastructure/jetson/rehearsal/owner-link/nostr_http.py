#!/usr/bin/env python3
"""Signed Nostr events and queries over the relay's HTTP bridge, for the owner-link rehearsal.

The buzz CLI has no generic publisher, and the rehearsal needs events the CLI doesn't make: the
owner-signed kind:30177 agent record Buzz Desktop 1.0 writes (buzz-app relay-removal.ts,
publishAgentRecord), and raw queries for kind:44200 and kind:24200. This speaks the CLI's wire
format (buzz-cli client.rs at cc28660): POST /events and POST /query with a NIP-98 Authorization
header (kind 27235 with `u`, `method`, `nonce` and `payload` tags), and an optional `x-auth-tag`
header carrying the NIP-OA tag.

Standard library only, plus infrastructure/buzz/bin/nostr_keys.py for BIP-340. Keys are read from
files and never printed.

    nostr_http.py authtag  <owner.sec> <agent_pubkey>                  -> the NIP-OA tag JSON
    nostr_http.py publish  <relay> <sk-file> <kind> <content> [<tag-json> ...] [--auth-tag-file F]
    nostr_http.py record   <relay> <sk-file> <agent_pubkey> <name> <runtime>   -> Desktop's kind:30177
    nostr_http.py query    <relay> <sk-file> <filters-json> [--auth-tag-file F]
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, os.environ.get("NOSTR_KEYS_DIR", "/k"))
import nostr_keys as nk  # noqa: E402


def auth_tag(owner_sk: str, agent_pk: str, conditions: str = "") -> str:
    """NIP-OA: ["auth", owner, conditions, schnorr(sha256("nostr:agent-auth:<agent>:<conditions>"))]."""
    owner_pk = nk.xonly_pubkey(owner_sk)
    if owner_pk == agent_pk:
        raise ValueError("self-attestation is rejected")
    msg = hashlib.sha256(f"nostr:agent-auth:{agent_pk}:{conditions}".encode()).digest()
    sig = nk.schnorr_sign(msg, owner_sk)
    if not nk.schnorr_verify(msg, owner_pk, sig):
        raise ValueError("signature failed self-verification")
    return json.dumps(["auth", owner_pk, conditions, sig], separators=(",", ":"))


def nip98(sk: str, method: str, url: str, body: bytes | None) -> str:
    tags = [["u", url], ["method", method], ["nonce", str(uuid.uuid4())]]
    if body is not None:
        tags.append(["payload", hashlib.sha256(body).hexdigest()])
    event = nk.sign_event(sk, 27235, "", tags)
    return "Nostr " + base64.b64encode(json.dumps(event, separators=(",", ":")).encode()).decode()


def _post(relay: str, path: str, sk: str, payload, auth: str | None = None) -> tuple[int, str]:
    url = relay.rstrip("/") + path
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Authorization", nip98(sk, "POST", url, body))
    req.add_header("Content-Type", "application/json")
    if auth:
        req.add_header("x-auth-tag", auth)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def publish(relay: str, sk: str, kind: int, content: str, tags=None, auth: str | None = None):
    event = nk.sign_event(sk, kind, content, tags or [])
    status, text = _post(relay, "/events", sk, event, auth)
    return status, text, event["id"]


def query(relay: str, sk: str, filters: list, auth: str | None = None):
    return _post(relay, "/query", sk, filters, auth)


def agent_record(pubkey: str, name: str, runtime: str) -> tuple[str, list]:
    """The kind:30177 body and tags Desktop 1.0 writes for a new record (publishAgentRecord)."""
    content = json.dumps({"parallelism": 1, "respond_to": "owner-only", "name": name}, separators=(",", ":"))
    return content, [["d", pubkey], ["runtime", runtime]]


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def main(argv: list[str]) -> int:
    auth = None
    if "--auth-tag-file" in argv:
        i = argv.index("--auth-tag-file")
        auth = _read(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    cmd = argv[0] if argv else ""
    if cmd == "authtag":
        print(auth_tag(_read(argv[1]), argv[2]))
        return 0
    if cmd == "publish":
        relay, sk, kind, content = argv[1], _read(argv[2]), int(argv[3]), argv[4]
        tags = [json.loads(t) for t in argv[5:]]
        status, text, eid = publish(relay, sk, kind, content, tags, auth)
        print(json.dumps({"status": status, "id": eid, "body": text[:400]}))
        return 0 if status < 300 else 1
    if cmd == "record":  # record <relay> <sk-file> <agent_pubkey> <name> <runtime>
        relay, sk, agent_pk, name, runtime = argv[1], _read(argv[2]), argv[3], argv[4], argv[5]
        content, tags = agent_record(agent_pk, name, runtime)
        status, text, eid = publish(relay, sk, 30177, content, tags, auth)
        print(json.dumps({"status": status, "id": eid, "body": text[:400]}))
        return 0 if status < 300 else 1
    if cmd == "query":
        relay, sk, filters = argv[1], _read(argv[2]), json.loads(argv[3])
        status, text = query(relay, sk, filters, auth)
        print(json.dumps({"status": status, "body": json.loads(text) if status < 300 else text[:400]}))
        return 0 if status < 300 else 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
