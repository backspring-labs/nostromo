"""What the relay actually sent the harness, read off the link (B0, plan §2.2, condition 2).

The harness logs "dropping duplicate event for channel <id>" when its dedup suppresses a replayed
event, but it never names the event. So the evidence that a replay happened, and of which events,
comes from the wire: the link sees every byte the relay sends the harness. WsTap follows one
connection's relay-to-harness direction: the HTTP response, then, if it was a WebSocket upgrade, the
frames, inflating permessage-deflate when it was negotiated. relay_events() picks the
["EVENT", <subscription>, {...}] messages out of what it yields.

Pure: no I/O, so the tests can feed it bytes.
"""
from __future__ import annotations

import json
import zlib

_TAIL = b"\x00\x00\xff\xff"  # RFC 7692 §7.2.2: appended before inflating each message


class WsTap:
    """Feed it the relay-to-harness bytes of one TCP connection, in order; it returns each complete
    text message. A plain HTTP connection (no 101) yields nothing. `error` is set, and nothing more
    is yielded, if the stream can't be followed, so the absence of evidence is never silent."""

    def __init__(self) -> None:
        self.buf = b""
        self.mode = "http"  # http -> ws | other | broken
        self.deflate = False
        self.reset_context = False
        self.inflater = None
        self.parts: list[bytes] = []
        self.compressed = False
        self.error: str | None = None

    def feed(self, data: bytes) -> list[str]:
        if self.mode in ("other", "broken"):
            return []
        self.buf += data
        if self.mode == "http":
            end = self.buf.find(b"\r\n\r\n")
            if end < 0:
                return []
            head, self.buf = self.buf[:end].decode("latin-1"), self.buf[end + 4:]
            lines = head.split("\r\n")
            if len(lines[0].split()) < 2 or lines[0].split()[1] != "101":
                self.mode, self.buf = "other", b""
                return []
            self.mode = "ws"
            for line in lines[1:]:
                name, _, value = line.partition(":")
                if name.strip().lower() == "sec-websocket-extensions" and "permessage-deflate" in value:
                    self.deflate = True
                    self.reset_context = "server_no_context_takeover" in value
                    self.inflater = zlib.decompressobj(-15)
        return self._frames()

    def _frames(self) -> list[str]:
        out: list[str] = []
        while True:
            b = self.buf
            if len(b) < 2:
                return out
            fin, rsv1, opcode = b[0] & 0x80, b[0] & 0x40, b[0] & 0x0F
            masked, n, i = b[1] & 0x80, b[1] & 0x7F, 2
            if n == 126:
                if len(b) < 4:
                    return out
                n, i = int.from_bytes(b[2:4], "big"), 4
            elif n == 127:
                if len(b) < 10:
                    return out
                n, i = int.from_bytes(b[2:10], "big"), 10
            key = b""
            if masked:
                if len(b) < i + 4:
                    return out
                key, i = b[i:i + 4], i + 4
            if len(b) < i + n:
                return out
            payload, self.buf = b[i:i + n], b[i + n:]
            if key:
                payload = bytes(c ^ key[j % 4] for j, c in enumerate(payload))
            if opcode >= 8:  # close, ping, pong: control frames, never part of a message
                continue
            if opcode in (1, 2):  # a new message; RSV1 on its first frame marks it compressed
                self.parts, self.compressed = [], bool(rsv1)
            self.parts.append(payload)  # opcode 0 continues the message begun
            if not fin:
                continue
            data, self.parts = b"".join(self.parts), []
            if self.compressed:
                if not self.deflate:
                    self.mode, self.error = "broken", "a compressed frame without permessage-deflate"
                    return out
                try:
                    if self.reset_context:
                        self.inflater = zlib.decompressobj(-15)
                    data = self.inflater.decompress(data + _TAIL)
                except zlib.error as e:
                    self.mode, self.error = "broken", f"inflate failed: {e}"
                    return out
            try:
                out.append(data.decode("utf-8"))
            except UnicodeDecodeError:
                continue  # a binary message: not Nostr


def relay_events(message: str) -> tuple[str, str, int] | None:
    """(subscription, event id, kind) for a relay ["EVENT", sub, event] message, else None."""
    try:
        m = json.loads(message)
    except ValueError:
        return None
    if (isinstance(m, list) and len(m) == 3 and m[0] == "EVENT" and isinstance(m[2], dict)
            and isinstance(m[2].get("id"), str)):
        return str(m[1]), m[2]["id"], int(m[2].get("kind", -1))
    return None


class FrameFilter:
    """Forward one connection's relay-to-harness bytes, frame by frame, dropping Nostr EVENT messages
    while `deaf` is set (the comms-watch rehearsal's not_receiving seed). Everything else passes whole:
    the HTTP response, control frames (ping, pong, close) and every other message (AUTH, OK, EOSE,
    NOTICE, CLOSED). So the harness stays connected and keeps its ping going, but hears no events.

    A message is held until its last fragment, then forwarded or dropped as a whole; control frames
    interleaved with its fragments pass at once. A compressed (permessage-deflate) message can't be
    read without inflating, so a deflate connection is forwarded unfiltered and `unfilterable` is set:
    the rehearsal must then say deafening didn't happen, not pretend it did.

    Pure: no I/O. `dropped` counts the EVENT messages swallowed."""

    def __init__(self) -> None:
        self.buf = b""
        self.mode = "http"  # http -> ws | other
        self.deaf = False
        self.unfilterable = False
        self.held: list[bytes] = []
        self.held_payload: list[bytes] = []
        self.dropped = 0

    def feed(self, data: bytes) -> bytes:
        if self.mode == "other" or self.unfilterable:
            return data
        self.buf += data
        out = b""
        if self.mode == "http":
            end = self.buf.find(b"\r\n\r\n")
            if end < 0:
                return b""
            head, self.buf = self.buf[:end + 4], self.buf[end + 4:]
            status = head.split(b"\r\n", 1)[0].split()
            if len(status) < 2 or status[1] != b"101":
                self.mode = "other"
                rest, self.buf = self.buf, b""
                return head + rest
            self.mode = "ws"
            if b"permessage-deflate" in head.lower():
                self.unfilterable = True
                rest, self.buf = self.buf, b""
                return head + rest
            out += head
        while True:
            frame = self._frame()
            if frame is None:
                return out
            raw, fin, opcode, payload = frame
            if opcode >= 8:
                out += raw
                continue
            self.held.append(raw)
            self.held_payload.append(payload)
            if not fin:
                continue
            message, raws = b"".join(self.held_payload), b"".join(self.held)
            self.held, self.held_payload = [], []
            if self.deaf and _is_event(message):
                self.dropped += 1
                continue
            out += raws

    def _frame(self):
        b = self.buf
        if len(b) < 2:
            return None
        fin, opcode = bool(b[0] & 0x80), b[0] & 0x0F
        masked, n, i = b[1] & 0x80, b[1] & 0x7F, 2
        if n == 126:
            if len(b) < 4:
                return None
            n, i = int.from_bytes(b[2:4], "big"), 4
        elif n == 127:
            if len(b) < 10:
                return None
            n, i = int.from_bytes(b[2:10], "big"), 10
        key = b""
        if masked:
            if len(b) < i + 4:
                return None
            key, i = b[i:i + 4], i + 4
        if len(b) < i + n:
            return None
        raw, payload, self.buf = b[:i + n], b[i:i + n], b[i + n:]
        if key:
            payload = bytes(c ^ key[j % 4] for j, c in enumerate(payload))
        return raw, fin, opcode, payload


def _is_event(message: bytes) -> bool:
    try:
        return relay_events(message.decode("utf-8")) is not None
    except UnicodeDecodeError:
        return False
