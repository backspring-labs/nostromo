#!/usr/bin/env python3
"""The cuttable link between the harness and the rehearsal relay (B0, plan §2.2).

A plain TCP relay, so the WebSocket and its Host header pass through untouched. It runs in its own
container; the harness reaches the relay only through it. Signals change the link, so the relay and
the harness both stay up:

    SIGUSR1  drop       close every connection and refuse new ones: the harness sees the socket end
    SIGHUP   blackhole  hold every connection open and discard its bytes, and refuse new ones: the
                        harness sees nothing until its own ping times out
    SIGUSR2  restore    accept connections again (connections already dropped or blackholed stay so)

    link_proxy.py <listen-port> <target-host> <target-port> [<wire-log>]

With <wire-log>, every Nostr EVENT the relay sends the harness over a WebSocket, and actually
forwarded (not swallowed by a blackhole), is appended as {"t", "conn", "sub", "id", "kind"}; each
connection's upgrade as {"t", "conn", "ws": true, "deflate"}; and a stream it couldn't follow as
{"t", "conn", "error"}. That is condition 2's evidence that a replay happened (wire_tap.py).
"""
from __future__ import annotations

import asyncio
import json
import signal
import sys
import time

from wire_tap import WsTap, relay_events


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} link: {msg}", flush=True)


class Link:
    def __init__(self, port: int, host: str, target_port: int, wire_log: str | None = None) -> None:
        self.port, self.host, self.target_port = port, host, target_port
        self.wire_log = wire_log
        self.conn_count = 0
        self.server: asyncio.base_events.Server | None = None
        self.conns: set[tuple[asyncio.StreamWriter, asyncio.StreamWriter]] = set()
        self.blackholed: set[asyncio.StreamWriter] = set()

    async def open(self) -> None:
        if self.server is None:
            self.server = await asyncio.start_server(self.accept, "0.0.0.0", self.port)
            log(f"open on :{self.port} -> {self.host}:{self.target_port}")

    async def close_listener(self) -> None:
        if self.server is not None:
            self.server.close()
            self.server = None

    async def drop(self) -> None:
        await self.close_listener()
        n = len(self.conns)
        for a, b in list(self.conns):
            for w in (a, b):
                w.transport.abort()  # RST, as a lost route or a killed peer would leave it
        self.conns.clear()
        log(f"dropped {n} connection(s); refusing new ones")

    async def blackhole(self) -> None:
        await self.close_listener()
        n = len(self.conns)
        for a, b in self.conns:
            self.blackholed.update((a, b))
        self.conns.clear()
        log(f"blackholed {n} connection(s); refusing new ones")

    async def accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            up_r, up_w = await asyncio.open_connection(self.host, self.target_port)
        except OSError as e:
            log(f"upstream refused: {e}")
            writer.transport.abort()
            return
        pair = (writer, up_w)
        self.conns.add(pair)
        self.conn_count += 1
        log(f"connected ({len(self.conns)} live)")
        tap = (self.conn_count, WsTap()) if self.wire_log else None
        await asyncio.gather(self.pump(reader, up_w), self.pump(up_r, writer, tap), return_exceptions=True)
        self.conns.discard(pair)

    def record(self, tap: tuple[int, WsTap], data: bytes) -> None:
        conn, ws = tap
        was = ws.mode
        rows = []
        for message in ws.feed(data):
            ev = relay_events(message)
            if ev:
                rows.append({"sub": ev[0], "id": ev[1], "kind": ev[2]})
        if was == "http" and ws.mode == "ws":
            rows.insert(0, {"ws": True, "deflate": ws.deflate})
        if ws.error and was != "broken":
            rows.append({"error": ws.error})
        if rows:
            t = round(time.time(), 3)
            with open(self.wire_log, "a", encoding="utf-8") as f:
                for r in rows:
                    f.write(json.dumps({"t": t, "conn": conn, **r}) + "\n")

    async def pump(self, src: asyncio.StreamReader, dst: asyncio.StreamWriter,
                   tap: tuple[int, WsTap] | None = None) -> None:
        try:
            while data := await src.read(65536):
                if dst in self.blackholed:
                    continue  # the bytes vanish; neither side is told
                if tap:
                    self.record(tap, data)
                dst.write(data)
                await dst.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            if dst not in self.blackholed:
                dst.transport.abort()


async def main() -> None:
    link = Link(int(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4] if len(sys.argv) > 4 else None)
    loop = asyncio.get_running_loop()
    for sig, action in ((signal.SIGUSR1, link.drop), (signal.SIGHUP, link.blackhole),
                        (signal.SIGUSR2, link.open)):
        loop.add_signal_handler(sig, lambda a=action: asyncio.ensure_future(a()))
    await link.open()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
