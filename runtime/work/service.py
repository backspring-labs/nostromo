"""The work record's service: one Unix socket, where the kernel says who is calling, not the request.

It is the only process that opens the journal and the App's key. It takes one request at a time. In between it
completes what waits for GitHub, every minute, and compares the open items' issues with the journal, every ten.
"""
import argparse
import json
import os
import socket
import socketserver
import struct
import time
import traceback
from pathlib import Path

from ..budget.ledger import Ledger
from ..campaigns.core import Refused, canonical
from .github import Away, GitHub
from .writer import Writer

MAX_REQUEST = 131072
SETTLE_S, COMPARE_EVERY = 60, 10


def caller_uid(connection):
    _pid, uid, _gid = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return uid


def told(error):
    """Where it went wrong and what kind of error it is, never its text: that can hold what a caller sent."""
    at = traceback.extract_tb(error.__traceback__)[-1]
    return f"{type(error).__name__} in {Path(at.filename).name}:{at.lineno}"


class Server(socketserver.UnixStreamServer):
    request_queue_size = 32

    def __init__(self, path, config, writer):
        self.config, self.writer, self.next, self.turn, self.seen, self.up = config, writer, 0, 0, None, []
        super().__init__(path, Handler)

    def service_actions(self):
        """Called by serve_forever twice a second, between requests."""
        if time.monotonic() < self.next:
            return
        try:
            if self.turn % COMPARE_EVERY == 0:
                found = self.writer.reconcile()
                if found != self.seen and (found or self.seen):
                    print("compared with GitHub: " + (canonical(found) if found else "all as in the journal"), flush=True)
                self.seen = found
                if (up := self.writer.ledger.used_up()) != self.up:
                    print("reservations used up: " + (canonical(up) if up else "none"), flush=True)
                self.up = up
            else:
                self.writer.settle_all()
        except Exception as error:
            self.broken(error)
        self.turn, self.next = self.turn + 1, time.monotonic() + SETTLE_S

    def broken(self, error):
        if self.writer.db.in_transaction:
            self.writer.db.rollback()
        print("failed: " + told(error), flush=True)

    def handle_error(self, request, client_address):
        print("a caller went away before its answer", flush=True)


class Handler(socketserver.StreamRequestHandler):
    timeout = 5  # one request at a time, so nobody holds the line

    def handle(self):
        try:
            caller = self.server.config["callers"].get(str(caller_uid(self.request)))
            if caller is None:
                raise Refused("Unix caller is not admitted")
            line = self.rfile.readline(MAX_REQUEST)
            if not line.endswith(b"\n"):
                raise Refused("request is incomplete or too large")
            try:
                request = json.loads(line)
            except ValueError:
                raise Refused("the request isn't JSON") from None
            result = {"ok": True, "result": self.server.writer.handle(caller, request)}
        except Refused as error:
            result = {"ok": False, "error": str(error)}
        except TimeoutError:
            result = {"ok": False, "error": "request is incomplete or too large"}
        except Exception as error:
            self.server.broken(error)
            result = {"ok": False, "error": "the work record failed on this request; read the item before you ask again, and tell the owner"}
        self.wfile.write(canonical(result).encode() + b"\n")


def main(argv=None):
    p = argparse.ArgumentParser(prog="work-service")
    p.add_argument("--config", default="/etc/nostromo/work.json")
    p.add_argument("--check", action="store_true", help="ask GitHub what the App can do, and say whether that is right")
    args = p.parse_args(argv)
    config = json.loads(Path(args.config).read_text())
    github = GitHub(config)
    if args.check:
        try:
            wrong = github.limits()
        except Away as error:
            print(f"NOT CHECKED: {error}")
            return 75
        except Refused as error:
            wrong = [str(error)]
        print("\n".join("WRONG: " + one for one in wrong) or f"right: {github.login} can write issues in {config['repository']}, and nothing else")
        return 1 if wrong else 0
    os.umask(0o077)  # only the socket is shared
    writer = Writer(config["journal"], github, Ledger(config["journal"]))
    path = Path(config["socket"])
    path.unlink(missing_ok=True)  # the journal's lock says that no other service is behind it
    server = Server(str(path), config, writer)
    path.chmod(0o660)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        path.unlink(missing_ok=True)
        writer.close()


if __name__ == "__main__":
    raise SystemExit(main())
