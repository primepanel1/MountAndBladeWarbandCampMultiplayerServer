"""A player without the game: speaks the link protocol like start_net_link.py,
over the real encrypted link and with a real login.

Sends its state ten times a second, acknowledges events and rebuilds nothing:
the raw lines are kept in .lines for the tests to look at.
"""
from __future__ import annotations

import base64
import json
import socket
import threading
import time

import wor_tls
from wor_version import VERSION


def wait_for(cond, timeout: float = 5.0, what: str = "condition"):
    """Poll cond() until it is true; fail with a readable message."""
    end = time.time() + timeout
    while time.time() < end:
        try:
            got = cond()
        except IndexError:          # the newest of what has not arrived yet
            got = None
        if got:
            return got
        time.sleep(0.02)
    raise AssertionError("timed out waiting for " + what)


def open_link(port: int) -> wor_tls.TlsStream:
    """An encrypted connection that has not logged in."""
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    stream = wor_tls.TlsStream(sock, wor_tls.client_context(), server_side=False)
    stream.handshake(5)
    return stream


def read_line(stream, buf: bytes = b"") -> tuple:
    """(next line, rest); ("", b"") when the server closed the connection."""
    while b"\n" not in buf:
        try:
            chunk = stream.recv()
        except ConnectionError:
            chunk = b""
        if chunk == b"":
            return "", b""
        buf += chunk or b""
    raw, rest = buf.split(b"\n", 1)
    return raw.decode(), rest


def log_in(port: int, **auth) -> str:
    """The server's answer to one login try."""
    stream = open_link(port)
    try:
        stream.sendall(("AUTH|" + json.dumps(dict({"proto": 3, "version": VERSION, "purpose": "login"}, **auth)) + "\n").encode())
        return read_line(stream)[0]
    finally:
        stream.close()


class FakePlayer:
    def __init__(self, port: int, slot: int, auth: dict, x: int = 0, y: int = 0, n: int = 10,
                 hours: int = 10, ack: bool = True, live: bool = True) -> None:
        self.slot, self.x, self.y, self.n, self.hours = slot, x, y, n, hours
        self.ack = ack
        self.live = live              # False: connected, but the game sends no state
        self.state = 0                # 5: somebody's prisoner
        self.lines: list[str] = []
        self.events: list[tuple[str, str, str]] = []   # every delivery: (id, type, data)
        self._next = 1
        self._open = True
        self._lock = threading.Lock()
        self.stream = open_link(port)
        self.send("AUTH|" + json.dumps(dict({"proto": 3, "version": VERSION, "purpose": "game"}, **auth)))
        self.welcome, self._rest = read_line(self.stream)
        assert self.welcome.startswith("WELCOME|"), self.welcome
        self.stream.sock.settimeout(0.2)
        self.send("HB|50|1")
        for loop in (self._read, self._tick):
            threading.Thread(target=loop, daemon=True).start()

    def send(self, line: str) -> None:
        with self._lock:
            self.stream.sendall((line + "\n").encode())

    def event(self, kind: str, data: str = "", eid: str | None = None) -> str:
        if eid is None:
            eid, self._next = "c%d" % self._next, self._next + 1
        self.send("EV|%s|%s|%s" % (eid, kind, data))
        return eid

    def table(self, tag: str, epoch: int, rows: str) -> None:
        self.send("%s|%d|0|%s" % (tag, epoch, rows))

    def ask(self, path: str, body: bytes = b"", method: str = "GET") -> tuple:
        """(status, text) of a game request over the link."""
        rid, self._next = "q%d" % self._next, self._next + 1
        self.send("RQ|%s|%s|%s|%s" % (rid, method, path, base64.b64encode(body).decode()))
        f = self.wait_line("RS", lambda s: s.split("|")[1] == rid).split("|")
        return int(f[2]), base64.b64decode(f[3]).decode()

    def got(self, tag: str) -> list[str]:
        return [ln for ln in list(self.lines) if ln.split("|", 1)[0] == tag]

    def heard(self, kind: str) -> list[str]:
        """Data of the events of this type. What the server sent again because
        an answer was late counts once, as in the game (others.lua)."""
        return [data for _id, what, data in {e[0]: e for e in list(self.events)}.values() if what == kind]

    def wait_line(self, tag: str, match=lambda ln: True, timeout: float = 5.0) -> str:
        return wait_for(lambda: next((ln for ln in reversed(self.got(tag)) if match(ln)), None),
                        timeout, "%s line on slot %d" % (tag, self.slot))

    def wait_event(self, kind: str, timeout: float = 5.0) -> str:
        """Data of the first event of this type."""
        ev = wait_for(lambda: next((e for e in list(self.events) if e[1] == kind), None),
                      timeout, "%s event on slot %d" % (kind, self.slot))
        return ev[2]

    def wait_owner(self, slot: int, timeout: float = 5.0) -> int:
        """Wait until this slot simulates the world; returns the epoch."""
        ln = self.wait_line("OWN", lambda s: s.split("|")[2] == str(slot), timeout)
        return int(ln.split("|")[1])

    def _tick(self) -> None:
        beat = time.time()
        while self._open:
            if time.time() - beat > 1.0:
                beat = time.time()
                try:
                    self.send("HB|50|1")
                except OSError:
                    return
            if self.live:
                try:
                    self.send("ST|%d|%d|%d|%d|%d|0" % (self.x, self.y, self.n, self.hours, self.state))
                except OSError:
                    return
            time.sleep(0.1)

    def _read(self) -> None:
        buf = self._rest
        while self._open:
            try:
                chunk = self.stream.recv()
            except socket.timeout:
                continue
            except OSError:
                return
            if chunk == b"":
                return
            buf += chunk or b""
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                line = raw.decode()
                if line.startswith("EV|"):
                    _, eid, kind, data = line.split("|", 3)
                    self.events.append((eid, kind, data))
                    if self.ack:
                        try:
                            self.send("EA|" + eid)
                        except OSError:
                            return
                self.lines.append(line)

    def close(self) -> None:
        self._open = False
        self.stream.close()
