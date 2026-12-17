#!/usr/bin/env python3
"""The cuttable link between the harness and the rehearsal relay (B0, plan §2.2).

A plain TCP relay, so the WebSocket and its Host header pass through untouched. It runs in its own
container; the harness reaches the relay only through it. Signals change the link, so the relay and
the harness both stay up:

    SIGUSR1  drop       close every connection and refuse new ones: the harness sees the socket end
    SIGHUP   blackhole  hold every connection open and discard its bytes, and refuse new ones: the
                        harness sees nothing until its own ping times out
    SIGUSR2  restore    accept connections again (connections already dropped or blackholed stay so)

    link_proxy.py <listen-port> <target-host> <target-port>
"""
from __future__ import annotations

import asyncio
import signal
import sys
import time


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} link: {msg}", flush=True)


class Link:
    def __init__(self, port: int, host: str, target_port: int) -> None:
        self.port, self.host, self.target_port = port, host, target_port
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
        log(f"connected ({len(self.conns)} live)")
        await asyncio.gather(self.pump(reader, up_w), self.pump(up_r, writer), return_exceptions=True)
        self.conns.discard(pair)

    async def pump(self, src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
        try:
            while data := await src.read(65536):
                if dst in self.blackholed:
                    continue  # the bytes vanish; neither side is told
                dst.write(data)
                await dst.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            if dst not in self.blackholed:
                dst.transport.abort()


async def main() -> None:
    link = Link(int(sys.argv[1]), sys.argv[2], int(sys.argv[3]))
    loop = asyncio.get_running_loop()
    for sig, action in ((signal.SIGUSR1, link.drop), (signal.SIGHUP, link.blackhole),
                        (signal.SIGUSR2, link.open)):
        loop.add_signal_handler(sig, lambda a=action: asyncio.ensure_future(a()))
    await link.open()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
