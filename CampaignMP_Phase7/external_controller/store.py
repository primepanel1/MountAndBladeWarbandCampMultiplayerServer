"""The server's database (SQLite): accounts, invites, sessions, players, world.

One file next to the server, no database program to install. Passwords are
kept only as salted scrypt hashes, session keys and invite codes only as
SHA-256, so the file alone lets nobody log in.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from pathlib import Path
from typing import Callable, Dict, List, Optional

from protocol import PLAYER_SLOTS

PHASE7_ROOT = Path(__file__).resolve().parent.parent
SESSION_SEC = 30 * 86400.0
INVITE_SEC = 30 * 86400.0
INVITE_CHARS = 16             # 80 random bits, then the server's fingerprint
AUDIT_KEEP = 5000
NAME_RE = re.compile(r"[\w][\w .\-]{1,22}[\w]")
PASSWORD_MIN, PASSWORD_MAX = 8, 128
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 3, "maxmem": 64 * 1024 * 1024, "dklen": 32}
_hashing = threading.BoundedSemaphore(2)      # each one takes 32 MB

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE,
  salt BLOB NOT NULL, hash BLOB NOT NULL, slot INTEGER NOT NULL UNIQUE,
  created REAL NOT NULL, last_login REAL, banned TEXT, kicked_at REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS invites(
  code_hash TEXT PRIMARY KEY, created REAL NOT NULL, used_by TEXT, used_at REAL);
CREATE TABLE IF NOT EXISTS sessions(
  token_hash TEXT PRIMARY KEY, account INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  created REAL NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS players(slot INTEGER PRIMARY KEY, state TEXT NOT NULL, saved REAL NOT NULL);
CREATE TABLE IF NOT EXISTS quests(slot INTEGER PRIMARY KEY, state TEXT NOT NULL, saved REAL NOT NULL);
CREATE TABLE IF NOT EXISTS world(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS trades(
  id INTEGER PRIMARY KEY, at REAL NOT NULL, a INTEGER NOT NULL, b INTEGER NOT NULL,
  a_gave TEXT NOT NULL, b_gave TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS alliances(
  a INTEGER NOT NULL, b INTEGER NOT NULL, state TEXT NOT NULL, who INTEGER NOT NULL, hour INTEGER NOT NULL,
  PRIMARY KEY(a, b));
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY, at REAL NOT NULL, slot INTEGER, kind TEXT NOT NULL, detail TEXT NOT NULL);
"""


class Denied(Exception):
    """A login that was refused: a short code for the client, and a text."""

    def __init__(self, code: str, text: str) -> None:
        super().__init__(text)
        self.code = code


def default_path() -> Path:
    return Path(os.environ.get("WOR_DB") or PHASE7_ROOT / "wor.db")


def name_key(name: str) -> str:
    return unicodedata.normalize("NFKC", name).casefold()


def hash_password(password: str, salt: bytes) -> bytes:
    with _hashing:
        return hashlib.scrypt(unicodedata.normalize("NFKC", password).encode("utf-8"), salt=salt, **SCRYPT)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def clean_code(code: str) -> str:
    return re.sub(r"[^A-Z2-7]", "", str(code).upper())


class Store:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path or default_path())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _run(self, sql: str, *args) -> sqlite3.Cursor:
        with self._lock:
            return self._db.execute(sql, args)

    def _one(self, sql: str, *args) -> Optional[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchone()

    def _all(self, sql: str, *args) -> List[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    # ---- invites ----
    def new_invite(self, server_mark: str = "") -> str:
        """server_mark: the start of the certificate's fingerprint."""
        code = base64.b32encode(secrets.token_bytes(10)).decode("ascii")
        self._run("INSERT INTO invites(code_hash, created) VALUES(?,?)", _digest(code), time.time())
        full = code + server_mark
        return "-".join(full[i:i + 4] for i in range(0, len(full), 4))

    def open_invites(self) -> int:
        return self._one("SELECT COUNT(*) FROM invites WHERE used_by IS NULL AND created>?",
                         time.time() - INVITE_SEC)[0]

    # ---- accounts ----
    def register(self, name: str, password: str, code: str) -> sqlite3.Row:
        """A new account. It takes the first free place, so the first two get
        the characters that existed before there were accounts."""
        name = unicodedata.normalize("NFKC", str(name)).strip()
        if not NAME_RE.fullmatch(name):
            raise Denied("bad_name", "the name needs 3 to 24 letters or digits")
        self.check_password_rules(password)
        code_hash = _digest(clean_code(code)[:INVITE_CHARS])
        invite_ok = ("SELECT 1 FROM invites WHERE code_hash=? AND used_by IS NULL AND created>?",
                     code_hash, time.time() - INVITE_SEC)
        if not self._one(*invite_ok):
            raise Denied("bad_invite", "this invite code is not valid")
        salt = secrets.token_bytes(16)
        hashed = hash_password(password, salt)
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                if not self._one(*invite_ok):
                    raise Denied("bad_invite", "this invite code is not valid")
                if self._one("SELECT 1 FROM accounts WHERE name_key=?", name_key(name)):
                    raise Denied("name_taken", "this name is taken")
                used = {r["slot"] for r in self._all("SELECT slot FROM accounts")}
                free = [s for s in PLAYER_SLOTS if s not in used]
                if not free:
                    raise Denied("full", "the server has no free place")
                self._run("INSERT INTO accounts(name, name_key, salt, hash, slot, created) VALUES(?,?,?,?,?,?)",
                          name, name_key(name), salt, hashed, free[0], time.time())
                self._run("UPDATE invites SET used_by=?, used_at=? WHERE code_hash=?", name, time.time(), code_hash)
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return self.account(name)

    @staticmethod
    def check_password_rules(password: str) -> None:
        if not PASSWORD_MIN <= len(str(password)) <= PASSWORD_MAX:
            raise Denied("weak_password", "the password needs at least %d characters" % PASSWORD_MIN)

    def account(self, name: str) -> Optional[sqlite3.Row]:
        return self._one("SELECT * FROM accounts WHERE name_key=?", name_key(str(name).strip()))

    def accounts(self) -> List[sqlite3.Row]:
        return self._all("SELECT * FROM accounts ORDER BY slot")

    def check_password(self, name: str, password: str) -> sqlite3.Row:
        acc = self.account(name)
        # An unknown name takes as long as a wrong password.
        hashed = hash_password(str(password)[:PASSWORD_MAX], acc["salt"] if acc else b"\0" * 16)
        if not acc or not hmac.compare_digest(hashed, acc["hash"]):
            raise Denied("wrong", "wrong name or password")
        self._refuse_banned(acc)
        return acc

    @staticmethod
    def _refuse_banned(acc: sqlite3.Row) -> None:
        if acc["banned"] is not None:
            raise Denied("banned", "this account is banned: %s" % (acc["banned"] or "-"))

    def set_password(self, name: str, password: str) -> bool:
        self.check_password_rules(password)
        salt = secrets.token_bytes(16)
        done = self._run("UPDATE accounts SET salt=?, hash=? WHERE name_key=?",
                         salt, hash_password(password, salt), name_key(name)).rowcount
        return bool(done) and self.kick(name)

    def kick(self, name: str) -> bool:
        """Ends the player's connection and his sessions: he must log in again."""
        acc = self.account(name)
        if not acc:
            return False
        self._run("UPDATE accounts SET kicked_at=? WHERE id=?", time.time(), acc["id"])
        self._run("DELETE FROM sessions WHERE account=?", acc["id"])
        return True

    def ban(self, name: str, reason: str) -> bool:
        self._run("UPDATE accounts SET banned=? WHERE name_key=?", reason, name_key(name))
        return self.kick(name)

    def unban(self, name: str) -> bool:
        return bool(self._run("UPDATE accounts SET banned=NULL WHERE name_key=?", name_key(name)).rowcount)

    def remove(self, name: str) -> bool:
        """The account goes, the character stays for whoever takes the place.
        His alliances were made by the one who goes."""
        acc = self.account(name)
        if acc:
            self._run("DELETE FROM alliances WHERE a=? OR b=?", acc["slot"], acc["slot"])
        return bool(self._run("DELETE FROM accounts WHERE name_key=?", name_key(name)).rowcount)

    # ---- sessions ----
    def new_session(self, account_id: int, remember: bool = True) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        self._run("DELETE FROM sessions WHERE expires<?", now)
        self._run("INSERT INTO sessions VALUES(?,?,?,?)", _digest(token), account_id, now,
                  now + (SESSION_SEC if remember else 86400.0))
        self._run("UPDATE accounts SET last_login=? WHERE id=?", now, account_id)
        return token

    def check_session(self, token: str) -> sqlite3.Row:
        acc = self._one("SELECT a.* FROM accounts a JOIN sessions s ON s.account=a.id"
                        " WHERE s.token_hash=? AND s.expires>?", _digest(str(token)), time.time())
        if not acc:
            raise Denied("session", "log in again")
        self._refuse_banned(acc)
        return acc

    def end_session(self, token: str) -> None:
        self._run("DELETE FROM sessions WHERE token_hash=?", _digest(str(token)))

    def shut_out(self, account_id: int, since: float) -> str:
        """Why a connection made at `since` must end now, or ""."""
        acc = self._one("SELECT * FROM accounts WHERE id=?", account_id)
        if not acc:
            return "removed"
        if acc["banned"] is not None:
            return "banned"
        return "kicked" if acc["kicked_at"] >= since else ""

    # ---- players and world ----
    def save_player(self, slot: int, state: str) -> None:
        self._run("INSERT INTO players VALUES(?,?,?) ON CONFLICT(slot) DO UPDATE SET state=excluded.state,"
                  " saved=excluded.saved", int(slot), state, time.time())

    def load_players(self) -> Dict[int, str]:
        return {r["slot"]: r["state"] for r in self._all("SELECT slot, state FROM players")}

    def save_quests(self, slot: int, state: str) -> None:
        self._run("INSERT INTO quests VALUES(?,?,?) ON CONFLICT(slot) DO UPDATE SET state=excluded.state,"
                  " saved=excluded.saved", int(slot), state, time.time())

    def load_quests(self, slot: int) -> str:
        row = self._one("SELECT state FROM quests WHERE slot=?", int(slot))
        return row["state"] if row else ""

    def swap(self, a: int, b: int, a_gave: str, b_gave: str, states: Callable[[int], Dict[int, str]],
             world: Optional[Dict[str, str]] = None) -> tuple:
        """A trade: (its number, the new states), both players' or neither's.
        states(number) makes them; what it raises undoes everything. Numbers
        only grow, also after an older copy of the database was put back.
        world: rows of the world table that belong to it."""
        with self._lock:
            # On the disk before anybody is told, also if the power fails.
            self._db.execute("PRAGMA synchronous=FULL")
            try:
                self._db.execute("BEGIN IMMEDIATE")
                try:
                    now = time.time()
                    number = max(int(now), (self._one("SELECT MAX(id) FROM trades")[0] or 0) + 1)
                    new = states(number)
                    self._run("INSERT INTO trades VALUES(?,?,?,?,?,?)", number, now, int(a), int(b), a_gave, b_gave)
                    for slot, state in new.items():
                        self.save_player(slot, state)
                    for key, value in (world or {}).items():
                        self._run("INSERT INTO world VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                  key, value)
                    self._db.execute("COMMIT")
                except BaseException:
                    self._db.execute("ROLLBACK")
                    raise
            finally:
                self._db.execute("PRAGMA synchronous=NORMAL")
        return number, new

    # ---- alliances ----
    def has_player(self, slot: int) -> bool:
        return self._one("SELECT 1 FROM accounts WHERE slot=?", int(slot)) is not None

    def alliance(self, one: int, other: int) -> Optional[sqlite3.Row]:
        """state asked (by who), allied or ended (at this campaign hour)."""
        return self._one("SELECT * FROM alliances WHERE a=? AND b=?", *sorted((int(one), int(other))))

    def set_alliance(self, one: int, other: int, state: str, who: int, hour: int) -> None:
        a, b = sorted((int(one), int(other)))
        self._run("INSERT INTO alliances VALUES(?,?,?,?,?) ON CONFLICT(a, b) DO UPDATE SET state=excluded.state,"
                  " who=excluded.who, hour=excluded.hour", a, b, state, int(who), int(hour))

    def end_alliance(self, one: int, other: int) -> None:
        self._run("DELETE FROM alliances WHERE a=? AND b=?", *sorted((int(one), int(other))))

    def save_world(self, values: Dict[str, object]) -> None:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                self._db.executemany("INSERT INTO world VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                     [(k, str(v)) for k, v in values.items()])
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise

    def load_world(self) -> Dict[str, str]:
        return {r["key"]: r["value"] for r in self._all("SELECT key, value FROM world")}

    # ---- what the owner should know about ----
    def note(self, slot: Optional[int], kind: str, detail: str) -> None:
        self._run("INSERT INTO audit(at, slot, kind, detail) VALUES(?,?,?,?)", time.time(), slot, kind, detail[:2000])
        self._run("DELETE FROM audit WHERE id <= (SELECT MAX(id) FROM audit) - ?", AUDIT_KEEP)

    def notes(self, limit: int = 50) -> List[sqlite3.Row]:
        return self._all("SELECT * FROM audit ORDER BY id DESC LIMIT ?", limit)
