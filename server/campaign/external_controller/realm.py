"""One account for several servers.

One server is the main one. Players log in there; it has the list of the
servers (secrets/servers.json) and gives a player a ticket for the one he
picks. That server lets him in with the ticket and keeps a character of his
own for him: his password never gets there, and what he owns in one world has
nothing to do with another.

A ticket is good for one server, once, for a minute. It is signed with a key
only that server (secrets/main_server.key) and the main one know; the owner
carries it over once, as the server's "card".
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import wor_tls
from store import Denied

TICKET_SEC = 60.0
CLOCKS_SEC = 60.0             # the two machines' clocks may differ this much
ADDRESS = re.compile(r"[A-Za-z0-9.-]{1,253}(:\d{1,5})?", re.ASCII)
MARK = re.compile(r"[0-9a-f]{64}")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _number(key: bytes) -> str:
    """What the two sides call the server."""
    return hashlib.sha256(b"server " + key).hexdigest()[:16]


class Realm:
    def __init__(self, folder: Optional[Path] = None, name: str = "") -> None:
        self.folder, self.name = folder, name or "War Of Realms"
        self._lock = threading.Lock()
        self._used: Dict[str, float] = {}

    # ---- the main server ----
    def _servers(self) -> List[dict]:
        """Read every time: accounts.bat is another program."""
        try:
            rows = json.loads((self.folder / "servers.json").read_text(encoding="utf-8")) if self.folder else []
        except (OSError, ValueError):
            return []
        return [r for r in rows if isinstance(r, dict)]

    def _keep(self, rows: List[dict]) -> None:
        wor_tls.write_secret(self.folder / "servers.json", json.dumps(rows, ensure_ascii=False, indent=2).encode("utf-8"))

    def listed(self) -> List[dict]:
        """For the players, without the keys. This server itself comes first."""
        return [{"id": "main", "name": self.name, "address": "", "mark": ""}] + [
            {k: str(r.get(k, "")) for k in ("id", "name", "address", "mark")} for r in self._servers()]

    def add(self, card: str, address: str, name: str) -> None:
        try:
            mark, key = card.strip().split(".")
            raw = _unb64(key)
        except ValueError:
            raise ValueError("this is not a server's card (accounts.bat card, on that server)") from None
        if not MARK.fullmatch(mark) or len(raw) != 32:
            raise ValueError("this is not a server's card (accounts.bat card, on that server)")
        if not ADDRESS.fullmatch(address):
            raise ValueError("the address is missing or wrong, for example play.example.com or play.example.com:27100")
        new = {"id": _number(raw), "name": (name.strip() or address)[:40], "address": address, "mark": mark, "key": key}
        self._keep([r for r in self._servers() if r.get("id") != new["id"] and r.get("address") != address] + [new])

    def remove(self, address: str) -> bool:
        rows = self._servers()
        left = [r for r in rows if r.get("address") != address]
        if len(left) != len(rows):
            self._keep(left)
        return len(left) != len(rows)

    def ticket(self, server: str, account: int, name: str) -> str:
        row = next((r for r in self._servers() if r.get("id") == server), None)
        if not row:
            raise Denied("no_server", "this server is not on the list")
        key = _unb64(row["key"])
        body = _b64(json.dumps([server, account, name, time.time() + TICKET_SEC, secrets.token_hex(8)]).encode("utf-8"))
        return body + "." + _b64(hmac.digest(key, body.encode("ascii"), "sha256"))

    # ---- a server on its list ----
    def _key(self) -> bytes:
        try:
            return _unb64((self.folder / "main_server.key").read_text(encoding="ascii").strip()) if self.folder else b""
        except (OSError, ValueError):
            return b""

    def card(self, mark: str) -> str:
        """The same every time, so that one already handed over stays good."""
        key = self._key()
        if len(key) != 32:
            key = secrets.token_bytes(32)
            wor_tls.write_secret(self.folder / "main_server.key", _b64(key).encode("ascii"))
        return mark + "." + _b64(key)

    def read(self, ticket: str) -> Tuple[int, str]:
        """(number of the account at the main server, name) of a good ticket."""
        key = self._key()
        body, _, seal = ticket.partition(".")
        right = _b64(hmac.digest(key, body.encode("utf-8"), "sha256")) if len(key) == 32 else ""
        if not right or not hmac.compare_digest(right.encode("ascii"), seal.encode("utf-8")):
            raise Denied("ticket", "this ticket is not from the main server")
        server, account, name, until, once = json.loads(_unb64(body))
        now = time.time()
        if server != _number(key) or not now - CLOCKS_SEC < until < now + TICKET_SEC + CLOCKS_SEC:
            raise Denied("ticket", "this ticket is too old or for another server")
        with self._lock:
            self._used = {k: t for k, t in self._used.items() if t > now - CLOCKS_SEC}
            if once in self._used:
                raise Denied("ticket", "this ticket was used before")
            self._used[once] = until
        return int(account), str(name)
