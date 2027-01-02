#!/usr/bin/env python3
"""Persistent client link (coop technique #2): one TCP connection per client.

Each client runs a sidecar (start_net_link.py) that keeps this connection open
and bridges it to the game's Lua through two small files. Unlike the HTTP poll,
the link stays up while the game sits in a menu, carries free-form payloads
(events, later NPC snapshots) and lets the server push.

The connection is TLS 1.3 (wor_tls.py). Nothing is answered or read before the
first line has logged the client in; the server decides which player it is.

Line protocol, UTF-8, fields split by "|":

  client -> server
    AUTH|{json}                   the first line, see Gate; answered with
                                  WELCOME|{json} or DENIED|code|text
    RQ|id|method|path|base64      a request the game used to make over HTTP
                                  (poll, duel, stacks, battle status, towns);
                                  answered with RS|id|status|base64
    HB|lua_age_ms|game_alive      sidecar heartbeat, once a second
    ST|x|y|n|hours|state|view     player state from the Lua tick (fixed ints;
                                  state 5: he is somebody's prisoner)
    EV|id|type|data               event from this client; answered with ACK|id
    EA|id                         this client applied server event <id>

  server -> client
    ME|slot|name                  which player this client is
    O|slot|name|x|y|n|hours|presence   another player's state, a line for each
                                  who has been here, 10 times a second
    OWN|epoch|slot                who simulates the NPC parties (server decides)
    Both tables carry an age field (ms) after the epoch: every hop adds the
    time it held the table, so a follower knows how old the positions are.
    NP|epoch|age|tid,x,y,town;... lord table: to followers, and once to a
                                  new owner as its starting point
    NQ|epoch|nid,tpl,...;...      table of the other map parties (caravans,
                                  bandits, ...), same rules. nid is a network
                                  id the owner makes from the server's epoch.

  owner client -> server
    NP|epoch|tid,x,y,town;...     its lord parties (keyed by leader troop)
    NQ|epoch|nid,tpl,...;...      its other map parties
    EV|id|type|data               event for this client, resent until EA|id
    ACK|id                        client event <id> was accepted
    BYE|reason                    the server ends this connection: replaced (the
                                  same account came in again), kicked, banned
"""
from __future__ import annotations

import base64
import hmac
import json
import os
import re
import secrets
import socket
import ssl
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

import audit
import reach
import realm
import store as store_mod
import trade
import wor_tls
from protocol import HOST_SLOT, PLAYER_SLOTS, fixed_to_map
from store import Denied
from wor_version import VERSION, misfit

LINK_PORT_OFFSET = 1          # link port = HTTP port + 1
PROTO = 3
PUSH_INTERVAL = 0.1
EVENT_RESEND_SEC = 1.0
EVENT_TTL_SEC = 600.0         # give up on an undeliverable event
LINK_FRESH_SEC = 4.0          # heartbeat older than this = link down
SEEN_IDS_MAX = 512
NPC_OWNER_SILENT_SEC = 5.0    # owner sends no state this long -> hand over
NPC_TAGS = ("NP", "NQ", "NC", "NL", "NF", "NT")  # NF: kingdom relations, NT: taverns and tournaments
# NC (2026-12-12): centers - owner faction, lord, prosperity, village state,
# garrison. Changes slowly, so a slower push.
# NL: lord states (faction, held prisoner where) for every lord, with or
# without a party.
NPC_PUSH_INTERVAL = {"NP": 0.25, "NQ": 0.3, "NC": 1.0, "NL": 1.0, "NF": 1.0, "NT": 1.0}   # the second table is far bigger
NPC_SEED_SEC = 2.0            # a new owner gets the stored table this long
# Delta (2026-12-12): to a follower only the rows that changed since what this
# connection last got, as ND|tag|epoch|age|rows_after|row;row|key,key (keys =
# first field of a row: lord troop, network id, center). The sidecar rebuilds
# the full table for Lua. A full table goes every NPC_FULL_SEC, after an
# epoch change, on a new connection, on RESYNC|tag, or when most rows changed.
NPC_DELTA = True
NPC_FULL_SEC = 10.0

# Limits for whoever connects.
AUTH_SEC = 10.0               # TLS and login must be done by then
AUTH_LINE_MAX = 4096
LINE_MAX = 4 * 1024 * 1024    # the world host's tables are the big lines
PLAYER_LINE_MAX = 256 * 1024
TABLE = re.compile(r"[\w,:;/. ~+-]*", re.ASCII)       # what a world table may consist of
PVE_WAIT_SEC = 15.0           # one attack at a time: the world host has this long to answer
PVE_FORGET_SEC = 60.0
MAX_WAITING = 64              # connections that have not logged in yet
MAX_LINES_PER_SEC = 1000
MAX_REQUESTS = 8              # at the same time, per client
TRY_SEC = 600.0               # wrong logins are counted this long:
TRY_LIMITS = {"ip+name": 5, "ip": 20, "name": 50}
SHUT_OUT_CHECK_SEC = 2.0      # how soon a kick or ban by the owner is noticed


def _row_patch(old: str, new: str) -> str:
    """A changed row as key~i=value~j=value (only the fields that differ),
    or the whole row when that is not shorter or the field count changed.
    Moving parties change only x,y: their army list need not go again."""
    a, b = old.split(","), new.split(",")
    if len(a) != len(b):
        return new
    patch = b[0] + "".join("~%d=%s" % (i, v) for i, v in enumerate(b) if i and v != a[i])
    return patch if len(patch) < len(new) else new


def _row_map(table: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for row in table.split(";") if table else ():
        out[row.split(",", 1)[0]] = row
    return out
# World host (2026-12-12): a non-player campaign instance on the server
# machine. While it is live it always simulates the world (NPC owner) and its
# clock is the world clock; the players only follow. Without it the old rule
# applies (one of the players simulates).
ALL_SLOTS = PLAYER_SLOTS + (HOST_SLOT,)
# Persistence (2026-12-12): the world (clock, lord and party tables) and each
# player's state (position, gold, army) live on the server, in its database
# (store.py). On a restart the world host seeds from the tables like any new
# owner, and a player whose game starts gets PRESTORE with his saved state (a new
# one with what he starts with).
# STATE_FILE is the save from before the database: read once, then left alone.
STATE_FILE = Path(__file__).resolve().parent.parent / "world_state.json"
STATE_SAVE_SEC = 30.0
STATE_EVENTS = ("PRESTORE", "PFIX", "TRD", "TOLL", "BEATEN")      # a game that starts again gets them anew
PUT_BACK_SEC = 15.0


def _for_log(kind: str, data: str) -> str:
    """What the players write to each other is not the owner's to read."""
    return "(%d characters)" % len(data) if kind == "CHAT" else data[:400]


def _rows(table: str) -> int:
    return table.count(";") + 1 if table else 0


class Gate:
    """Lets clients in. AUTH json: mode "login" (name, password), "register"
    (name, password, invite), "session" (token), "ticket" (from the main server,
    see realm.py), "info" (nobody, only asks how full it is) or "host" (key: the
    world host, only from this machine); purpose "game" stays connected, "login"
    only checks and gets its answer. "account" and "ticket" are for the main
    server: who the player is, without a character in this world. A login
    answers with a new session token."""

    def __init__(self, store: store_mod.Store, host_key: str = "", log: Callable[[str], None] = print,
                 servers: Optional[realm.Realm] = None) -> None:
        self.servers = servers or realm.Realm()
        self.store = store
        self.host_key = host_key or secrets.token_urlsafe(32)
        self.log = log
        self._lock = threading.Lock()
        self._tries: Dict[tuple, List[float]] = {}

    def _keys(self, ip: str, name: str) -> Dict[tuple, int]:
        keys: Dict[tuple, int] = {("ip", ip): TRY_LIMITS["ip"]}
        if name:
            name = store_mod.name_key(name)
            keys.update({("ip+name", ip, name): TRY_LIMITS["ip+name"], ("name", name): TRY_LIMITS["name"]})
        return keys

    def _count_try(self, ip: str, name: str) -> None:
        """Counted before the check, so parallel guesses are counted too."""
        now = time.time()
        with self._lock:
            self._tries = {k: t for k, v in self._tries.items() if (t := [x for x in v if now - x < TRY_SEC])}
            keys = self._keys(ip, name)
            for key, limit in keys.items():
                old = self._tries.get(key, [])
                if len(old) >= limit:
                    raise Denied("wait", "too many tries, wait %d minutes" % (1 + (old[0] + TRY_SEC - now) // 60))
            for key in keys:
                self._tries.setdefault(key, []).append(now)

    def _forget_try(self, ip: str, name: str) -> None:
        with self._lock:
            for key in self._keys(ip, name):
                if self._tries.get(key):
                    self._tries[key].pop()

    def enter(self, line: str, ip: str) -> Dict[str, object]:
        """Who this is: {"slot", "name", "account", "token", "purpose"}."""
        tag, _, body = line.partition("|")
        if tag != "AUTH":
            raise Denied("old_client", "this client is too old for the server")
        try:
            req = json.loads(body)
            mode, name = str(req.get("mode")), str(req.get("name", ""))[:64]
        except (ValueError, AttributeError):
            raise Denied("bad_request", "not a login") from None
        if mode == "info":
            return {"purpose": "info"}
        theirs = str(req.get("version", ""))[:20]
        wrong = misfit(theirs) or ("old_client" if req.get("proto") != PROTO else "")
        if wrong:
            raise Denied(wrong, "client %s, server %s" % (theirs or "without a version", VERSION))
        purpose = req.get("purpose") if req.get("purpose") in ("game", "account", "ticket") else "login"
        out = {"purpose": purpose, "token": ""}
        if mode == "host":
            if not ip.startswith("127.") or not hmac.compare_digest(
                    str(req.get("key", "")).encode("utf-8"), self.host_key.encode("utf-8")):
                raise Denied("wrong", "not the world host")
            return dict(out, slot=HOST_SLOT, name="world host", account=None)
        if mode == "session":
            self._count_try(ip, "")
            acc = self.store.check_session(str(req.get("token", "")))
            self._forget_try(ip, "")
        elif mode in ("login", "register"):
            password = str(req.get("password", ""))
            self._count_try(ip, name)
            if mode == "register":
                acc = self.store.register(name, password, str(req.get("invite", "")), purpose != "account")
                self.log("ACCOUNT %s made" % acc["name"])
            else:
                acc = self.store.check_password(name, password)
            self._forget_try(ip, name)
            out["token"] = self.store.new_session(acc["id"], bool(req.get("remember")))
        elif mode == "ticket":
            self._count_try(ip, "")
            acc = self.store.member(*self.servers.read(str(req.get("ticket", ""))))
            self._forget_try(ip, "")
            out["token"] = self.store.new_session(acc["id"], False)
        else:
            raise Denied("bad_request", "not a login")
        out.update(name=str(acc["name"]), account=int(acc["id"]), slot=-1)
        if purpose == "account":
            return dict(out, servers=self.servers.listed(), plays=acc["slot"] is not None)
        if purpose == "ticket":
            # A player who came with a ticket himself is not this server's to send on.
            if acc["member"] is not None:
                raise Denied("bad_request", "not an account of this server")
            return dict(out, ticket=self.servers.ticket(str(req.get("server", "")), int(acc["id"]), str(acc["name"])))
        return dict(out, slot=int(self.store.give_place(acc)["slot"]))


class LinkHub:
    """Connection registry, heartbeat view and reliable event queues."""

    def __init__(self, world, log_ok: Callable[[str], None], log_err: Callable[[str], None],
                 store: Optional[store_mod.Store] = None, checks: Optional[audit.Audit] = None,
                 players_simulate: bool = False) -> None:
        self.world = world
        self.store = store or store_mod.Store()
        self.audit = checks or audit.Audit()
        # Only for tests without a world host ("players_simulate" in config.json):
        # a player's computer then decides what happens in the world.
        self.players_simulate = players_simulate
        self.request_handler: Optional[Callable[[int, str, str, bytes], tuple]] = None  # controller.api_request
        self._fixed_at: Dict[int, float] = {}
        self._put_back_at: Dict[int, float] = {}
        self.state_lock = threading.RLock()     # held while a player's stored state changes
        self.tickers: List[Callable[[], None]] = []          # run a few times a second
        self.save_rules: List[Callable[[int, str], str]] = []    # why a state is not kept, or ""
        self.on_hello: List[Callable[[int], None]] = []      # a player's game has (re)started
        self.place_of: Callable[[int], Optional[tuple]] = lambda _slot: None     # where a player is (controller)
        self.log_ok = log_ok
        self.log_err = log_err
        self._lock = threading.Lock()
        self._conns: Dict[int, "LinkConn"] = {}
        self._hb: Dict[int, Dict[str, float]] = {}
        self._outbox: Dict[int, Dict[str, Dict[str, object]]] = {s: {} for s in ALL_SLOTS}
        self._seen: Dict[int, List[str]] = {s: [] for s in ALL_SLOTS}
        self.host_state: Dict[str, int] = {}
        # World clock (campaign hours): the world host's time; a player who
        # got ahead (waiting in a town) pulls it forward. Never goes back, so
        # a restarted host (new game, hour ~7) catches up instead of resetting.
        self.slot_hours: Dict[int, int] = {}
        self.world_hours = 0
        self._next_event = 1
        self._handlers: Dict[str, Callable[[int, str, str], None]] = {}
        self.client_screen: Dict[int, tuple] = {}
        self.st_count: Dict[int, int] = {}
        self.last_st: Dict[int, float] = {}
        # NPC replication. The server picks the owner and keeps the table, so
        # a client can never claim the world and a new owner starts from the
        # server's copy, not from its own stale one.
        self.npc_owner = -1
        self.npc_epoch = 0
        self.npc_tables: Dict[str, Dict[str, object]] = {
            tag: {"table": "", "at": 0.0, "version": 0, "rx": 0, "age": 0, "changed_at": 0.0}
            for tag in NPC_TAGS
        }
        self.npc_owner_since = 0.0
        self.player_state: Dict[int, str] = {}
        self.state_saved_at = time.time()
        self.state_saves = 0
        self._load_state()
        # PvE (12.12.2026): a player's fight against a world party is decided
        # on the world host, never on the player's client.
        self.pve_seq = 0
        self.pve_pending: Dict[str, Dict[str, object]] = {}
        self.on_event("PVE", self._pve_request)
        self.on_event("PVR", self._pve_result)
        self.on_event("PVS", self._pve_stacks)
        self.on_event("PLX", self._lord_released)
        self.take_losses = None         # (slot, dead stacks, wounded stacks, what it was) (toll.py)
        self.on_pve_result = None       # (slot, his request, result fields) of "send troops"
        self.pve_battle_starter = None  # controller.start_pve_battle
        # kind -> why this player cannot attack that one (or send his troops) now, or "" (siege.py)
        self.pve_rules: Dict[str, Callable[[int, int, bool], str]] = {}
        self.tickers.append(self._forget_attacks)

    # ---- persistence ----
    def _load_state(self) -> None:
        world, players = self.store.load_world(), self.store.load_players()
        if world or players:
            data = dict(world, players=players, tables={tag: world.get("table_" + tag, "") for tag in NPC_TAGS})
        else:
            try:
                data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
                # All of it now: with only the players saved, a server closed
                # before its first save would start with an empty world.
                world = {k: data[k] for k in ("saved", "world_hours", "npc_epoch") if k in data}
                world.update({"table_" + tag: data.get("tables", {}).get(tag, "") for tag in NPC_TAGS})
                self.store.take_in(world, {int(k): str(v) for k, v in data.get("players", {}).items()})
                self.log_ok("STATE %s taken over into the database" % STATE_FILE.name)
            except FileNotFoundError:
                self.log_ok("STATE nothing saved - new world")
                return
            except Exception as exc:  # noqa: BLE001
                self.log_err("STATE %s unreadable (%s) - new world" % (STATE_FILE.name, exc))
                return
        self.world_hours = int(data.get("world_hours", 0))
        self.npc_epoch = int(data.get("npc_epoch", 0))
        now = time.time()
        for tag in NPC_TAGS:
            table = str(data.get("tables", {}).get(tag, ""))
            if table:
                t = self.npc_tables[tag]
                t["table"], t["version"], t["changed_at"] = table, 1, now
        self.player_state = {int(k): str(v) for k, v in data.get("players", {}).items()}
        self.log_ok("STATE loaded: world hour %d, %d lords + %d other parties, players %s (saved %s)" % (
            self.world_hours, _rows(self.npc_tables["NP"]["table"]),
            _rows(self.npc_tables["NQ"]["table"]), sorted(self.player_state), data.get("saved", "?")))

    def save_state(self, force: bool = False) -> None:
        now = time.time()
        with self._lock:
            if not force and now - self.state_saved_at < STATE_SAVE_SEC:
                return
            self.state_saved_at = now
            data = {
                "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                "world_hours": self.world_hours,
                "npc_epoch": self.npc_epoch,
            }
            data.update({"table_" + tag: self.npc_tables[tag]["table"] for tag in NPC_TAGS})
        if not data["world_hours"]:
            return  # nothing has run yet: keep what is saved
        try:
            self.store.save_world(data)      # the players are saved as they report
            self.state_saves += 1
        except Exception as exc:  # noqa: BLE001
            self.log_err("STATE save failed: %s" % exc)

    # ---- heartbeat view (read by the controller's presence logic) ----
    def note_hb(self, slot: int, lua_age_ms: int, game_alive: int) -> None:
        with self._lock:
            self._hb[slot] = {
                "at": time.time(),
                "lua_age_ms": float(lua_age_ms),
                "game_alive": float(1 if game_alive else 0),
            }

    def game_alive(self, slot: int) -> bool:
        """True while the sidecar reports a running game, even with Lua stalled."""
        with self._lock:
            hb = self._hb.get(int(slot))
        return bool(hb and time.time() - hb["at"] <= LINK_FRESH_SEC and hb["game_alive"])

    def link_up(self, slot: int) -> bool:
        with self._lock:
            hb = self._hb.get(int(slot))
        return bool(hb and time.time() - hb["at"] <= LINK_FRESH_SEC)

    # ---- NPC ownership ----
    def _slot_live(self, slot: int) -> bool:
        # The link's own state lines, not the HTTP poll: only a client whose
        # Lua tick is running can simulate or follow. (11.12.2026: a client
        # still loading was made owner, the world emptied in the hand-backs.)
        return slot in self._conns and time.time() - self.last_st.get(slot, 0.0) < NPC_OWNER_SILENT_SEC

    def npc_owner_tick(self) -> None:
        msg = None
        with self._lock:
            cur = self.npc_owner
            if cur == HOST_SLOT and self._slot_live(cur):
                return
            # The world host takes the world over from a player as soon as it
            # is live (it seeds from the server's table like any new owner).
            if cur != HOST_SLOT and self._slot_live(HOST_SLOT):
                candidates: tuple = (HOST_SLOT,)
            elif cur >= 0 and self._slot_live(cur):
                return
            else:
                candidates = PLAYER_SLOTS if self.players_simulate else ()
                if not self.players_simulate:
                    self.npc_owner = -1   # the host starts from the saved tables when it is back
            for slot in candidates:
                if slot != cur and self._slot_live(slot):
                    self.npc_owner = slot
                    self.npc_epoch += 1
                    self.npc_owner_since = time.time()
                    msg = "NPC owner -> slot %d (epoch %d, table %d lords + %d other parties%s)" % (
                        slot, self.npc_epoch, _rows(self.npc_tables["NP"]["table"]),
                        _rows(self.npc_tables["NQ"]["table"]),
                        ", previous owner slot %d silent" % cur if cur >= 0 else "")
                    break
        if msg:
            self.log_ok(msg)

    def note_npc(self, tag: str, slot: int, epoch: int, age_ms: int, payload: str) -> None:
        with self._lock:
            if slot != self.npc_owner or epoch != self.npc_epoch:
                return  # not the owner (any more): ignored
            if not TABLE.fullmatch(payload):
                raise ValueError("not a world table")
            t = self.npc_tables[tag]
            if payload != t["table"]:
                t["table"] = payload
                t["version"] = int(t["version"]) + 1
                t["age"] = age_ms
                t["changed_at"] = time.time()
            t["at"] = time.time()
            t["rx"] = int(t["rx"]) + 1

    def clock_line(self) -> str:
        with self._lock:
            # 12.12.2026: the world host alone drives the clock. With the max of
            # all clients a player resting (captivity, waiting) fast-forwarded
            # the whole world (+25 h in 5 s) and the NPCs jumped. Players only
            # when no host is up.
            hh = int(self.slot_hours.get(HOST_SLOT) or 0)
            if self._slot_live(HOST_SLOT) and hh > 0 and hh >= self.world_hours - 24:
                # The host's clock as it is: no max with a value a player
                # pushed up while the host looked silent for a moment. A host
                # a day or more behind has just started: it catches up first.
                self.world_hours = hh
                return "CLK|%d" % self.world_hours
            # A player's clock counts only where the players run the world.
            live = [h for s, h in self.slot_hours.items()
                    if self._slot_live(s) and (s == HOST_SLOT or self.players_simulate)]
            if live:
                self.world_hours = max(self.world_hours, max(live))
            return "CLK|%d" % self.world_hours if self.world_hours > 0 else ""

    def npc_lines(self, slot: int, conn: "LinkConn") -> List[str]:
        now = time.time()
        with self._lock:
            # 4th field: how many parties the server holds, so a new owner
            # knows whether a seed table is on its way.
            held = sum(_rows(str(t["table"])) for t in self.npc_tables.values())
            owner = self.npc_owner if self.npc_owner >= 0 or self.players_simulate else HOST_SLOT
            lines = ["OWN|%d|%d|%d" % (self.npc_epoch, owner, held)]
            for tag in NPC_TAGS:
                t = self.npc_tables[tag]
                if not t["table"]:
                    continue
                if slot == self.npc_owner:
                    # Seed: the table as the previous owner left it.
                    if now - self.npc_owner_since < NPC_SEED_SEC and conn.npc_seed_epoch.get(tag) != self.npc_epoch:
                        conn.npc_seed_epoch[tag] = self.npc_epoch
                        lines.append("%s|%d|0|%s" % (tag, self.npc_epoch - 1, t["table"]))
                elif (conn.npc_sent_version.get(tag) != t["version"]
                        and now - conn.npc_sent_at.get(tag, 0.0) >= NPC_PUSH_INTERVAL[tag]):
                    conn.npc_sent_version[tag] = t["version"]
                    conn.npc_sent_at[tag] = now
                    age = int(t["age"]) + int((now - float(t["changed_at"])) * 1000)
                    lines.append(self._table_line(tag, t, conn, age, now))
        return lines

    def _table_line(self, tag: str, t: Dict[str, object], conn: "LinkConn", age: int, now: float) -> str:
        """Full table or the delta against what this connection already has."""
        if t.get("rows_version") != t["version"]:
            t["rows"], t["rows_version"] = _row_map(str(t["table"])), t["version"]
        cur: Dict[str, str] = t["rows"]  # type: ignore[assignment]
        base = conn.npc_rows.get(tag)
        full = (not NPC_DELTA or base is None or conn.npc_rows_epoch.get(tag) != self.npc_epoch
                or now - conn.npc_full_at.get(tag, 0.0) >= NPC_FULL_SEC)
        delta = ""
        if not full:
            changed = [row if key not in base else _row_patch(base[key], row)
                       for key, row in cur.items() if base.get(key) != row]
            removed = [key for key in base if key not in cur]
            delta = "ND|%s|%d|%d|%d|%s|%s" % (tag, self.npc_epoch, age, len(cur), ";".join(changed), ",".join(removed))
            full = len(delta) > len(str(t["table"])) * 0.8
        conn.npc_rows[tag] = cur
        conn.npc_rows_epoch[tag] = self.npc_epoch
        if full:
            conn.npc_full_at[tag] = now
            conn.tx["full"] += 1
            return "%s|%d|%d|%s" % (tag, self.npc_epoch, age, t["table"])
        conn.tx["delta"] += 1
        return delta

    def status(self) -> Dict[str, object]:
        now = time.time()
        out: Dict[str, object] = {}
        places = {slot: self.place_of(slot) for slot in PLAYER_SLOTS}
        with self._lock:
            for slot in ALL_SLOTS:
                hb = self._hb.get(slot)
                out[str(slot)] = {
                    "connected": slot in self._conns,
                    "hb_age": round(now - hb["at"], 2) if hb else None,
                    "lua_age_ms": int(hb["lua_age_ms"]) if hb else None,
                    "game_alive": bool(hb and hb["game_alive"]),
                    "pending_events": len(self._outbox[slot]),
                    "st_count": self.st_count.get(slot, 0),
                    "screen": self.client_screen.get(slot, ("", 0.0))[0],
                    "place": places.get(slot),
                    "tx": dict(self._conns[slot].tx) if slot in self._conns else None,
                }
            out["npc"] = {"owner": self.npc_owner, "epoch": self.npc_epoch}
            out["host"] = dict(self.host_state)
            out["world_hours"] = self.world_hours
            out["slot_hours"] = {str(k): v for k, v in self.slot_hours.items()}
            out["players"] = {str(k): v[:120] for k, v in self.player_state.items()}
            out["state"] = {"saves": self.state_saves, "age": round(now - self.state_saved_at, 1)}
            for tag, name in (("NP", "lords"), ("NQ", "others"), ("NC", "centers"), ("NL", "lord_states"), ("NF", "diplomacy"), ("NT", "towns")):
                t = self.npc_tables[tag]
                out["npc"][name] = {
                    "parties": _rows(str(t["table"])), "bytes": len(str(t["table"])),
                    "table_age": round(now - float(t["at"]), 2) if t["at"] else None,
                    "version": t["version"], "rx": t["rx"],
                }
        return out

    # ---- events ----
    def on_event(self, kind: str, handler: Callable[[int, str, str], None]) -> None:
        self._handlers[kind] = handler

    def send_event(self, slot: int, kind: str, data: str = "") -> str:
        """Queue an event for one client; it is resent until the client acks."""
        with self._lock:
            eid = "s%d" % self._next_event
            self._next_event += 1
            self._outbox[int(slot)][eid] = {
                "type": kind, "data": data, "born": time.time(), "sent": 0.0,
            }
        self.log_ok("EVENT -> slot %s  %s %s %s" % (slot, eid, kind, _for_log(kind, data)))
        return eid

    def broadcast_event(self, kind: str, data: str = "") -> None:
        for slot in PLAYER_SLOTS:
            self.send_event(slot, kind, data)

    def _client_event(self, slot: int, eid: str, kind: str, data: str) -> None:
        with self._lock:
            if kind == "SCREEN":  # "<index> <name>": what the player has open now
                self.client_screen[slot] = (data, time.time())
            seen = self._seen[slot]
            fresh = eid not in seen
            if fresh:
                seen.append(eid)
                del seen[:-SEEN_IDS_MAX]
        if not fresh:
            return
        if kind == "PSAVE":
            if slot in PLAYER_SLOTS:
                self.player_save(slot, data)   # every few seconds: not logged
            return
        self.log_ok("EVENT <- slot %s  %s %s %s" % (slot, eid, kind, _for_log(kind, data)))
        if kind == "HELLO" and data == "lua" and slot in PLAYER_SLOTS:
            # The player's game (re)started: give it its saved state. What was
            # still on its way to the game before is older than that.
            with self.state_lock:
                with self._lock:
                    box = self._outbox[slot]
                    for old in [i for i, ev in box.items() if ev["type"] in STATE_EVENTS]:
                        del box[old]
                self.send_event(slot, "PRESTORE", self.player_state.get(slot, "") or audit.START)
            for tell in self.on_hello:
                tell(slot)
        handler = self._handlers.get(kind)
        if handler is None:
            return
        try:
            handler(slot, kind, data)
        except Exception as exc:  # noqa: BLE001
            self.log_err("event handler %s failed: %s" % (kind, exc))

    def player_save(self, slot: int, data: str) -> bool:
        """Keep what the player's game reports, unless it cannot be true."""
        with self.state_lock:
            old = self.player_state.get(slot, "")
            if old and not audit.problem(data):
                theirs, ours = trade.trade_no(data), trade.trade_no(old)
                if theirs < ours:       # from before a trade: it would undo it
                    self.put_back(slot)
                    return False
                if theirs > ours:       # an older database was put back here
                    self._fix(slot, old)
                    return False
            verdict, why = self.audit.check(slot, old, data)
            if verdict != audit.OK:
                self.log_err("CHECK slot %s %s: %s" % (slot, verdict, why))
                self.store.note(slot, verdict, why)
            if verdict == audit.REJECT:
                self._fix(slot, old)
                return False
            for rule in self.save_rules:
                why = rule(slot, data)
                if why:                     # his game is about to correct it
                    self.log_err("SAVE slot %s not kept: %s" % (slot, why))
                    return False
            data = self._where_he_is(slot, data)
            self.player_state[slot] = data
            self.store.save_player(slot, data)
            return True

    def _where_he_is(self, slot: int, data: str) -> str:
        """A save keeps the place the server believes (reach.Walks): else a new
        start of the game would be a way to be anywhere."""
        at = self.place_of(slot)
        x, y, rest = data.split("|", 2)
        if at is None or reach.near(at, fixed_to_map(int(x), int(y)), reach.Walks.SPARE):
            return data
        return "%d|%d|%s" % (round(at[0] * 1000), round(at[1] * 1000), rest)

    def _fix(self, slot: int, old: str) -> None:
        """Put the game back to the last good state, once per correction."""
        if old and time.time() - self._fixed_at.get(slot, 0.0) > 30.0:
            self._fixed_at[slot] = time.time()
            self.send_event(slot, "PFIX", old)

    def put_back_state(self, slot: int) -> None:
        """His game shows something that is not so: back to what is stored."""
        self._fix(slot, self.player_state.get(slot, ""))

    def put_back(self, slot: int, now: bool = False) -> None:
        """Give the game its state after a trade. Not again while the last one
        is on its way or being taken over."""
        with self.state_lock:
            if now or time.time() - self._put_back_at.get(slot, 0.0) > PUT_BACK_SEC:
                self._put_back_at[slot] = time.time()
                state = self.player_state.get(slot, "")
                self.send_event(slot, "TRD", "done|%d|%s" % (trade.trade_no(state), state))

    def expect_number(self, slot: int) -> None:
        """His game was told how his state changed: it reports that in a moment."""
        self._put_back_at[slot] = time.time()

    def _client_ack(self, slot: int, eid: str) -> None:
        with self._lock:
            done = self._outbox[slot].pop(eid, None)
        if done is not None:
            self.log_ok("EVENT ok slot %s  %s %s (%.1fs)" % (
                slot, eid, done["type"], time.time() - float(done["born"])))

    def _due_events(self, slot: int) -> List[str]:
        now = time.time()
        lines = []
        with self._lock:
            box = self._outbox[slot]
            for eid in list(box):
                ev = box[eid]
                if now - float(ev["born"]) > EVENT_TTL_SEC:
                    del box[eid]
                    continue
                if now - float(ev["sent"]) >= EVENT_RESEND_SEC:
                    ev["sent"] = now
                    lines.append("EV|%s|%s|%s" % (eid, ev["type"], ev["data"]))
        return lines

    # ---- PvE against world parties ----
    def _forget_attacks(self) -> None:
        """The world host never answered: the player is free again."""
        now = time.time()
        with self._lock:
            for req in [r for r, p in self.pve_pending.items() if now - float(p["at"]) > PVE_FORGET_SEC]:
                del self.pve_pending[req]

    def _pve_request(self, slot: int, kind: str, data: str) -> None:
        """Player: "mode|kind|id" (mode 2 = send troops, kind L lord tid / Q
        party network id / C a besieged center). Sent on to the world host with
        the player's army as the server last stored it (PSAVE), not as the
        request claims."""
        parts = data.split("|")
        if slot not in PLAYER_SLOTS or not re.fullmatch(r"[12]\|[LQC]\|\d{1,9}", "|".join(parts[:3]), re.ASCII):
            return
        with self._lock:
            saved = self.player_state.get(slot, "")
            self.pve_seq += 1
            req = "pv%d" % self.pve_seq
        fields = saved.split("|")
        stacks = fields[3] if len(fields) > 3 and fields[3] else "-"
        if stacks in ("", "-"):
            self.send_event(slot, "PVR", "%s|%d|X|||0|0|0|you have no troops" % (req, slot))
            return
        if not self._slot_live(HOST_SLOT):
            self.send_event(slot, "PVR", "%s|%d|X|||0|0|0|no world server" % (req, slot))
            return
        with self._lock:
            waits = any(p["slot"] == slot and time.time() - float(p["at"]) < PVE_WAIT_SEC
                        for p in self.pve_pending.values())
        rule = self.pve_rules.get(parts[1])       # no rule, no attack
        why = "your last attack is still being decided" if waits else \
            rule(slot, int(parts[2]), parts[0] == "2") if rule else "not possible"
        if why:
            self.send_event(slot, "PVR", "%s|%d|X|||0|0|0|%s" % (req, slot, why))
            return
        with self._lock:
            self.pve_pending[req] = {"slot": slot, "at": time.time(), "what": data}
        self.send_event(HOST_SLOT, "PVQ", "%s|%d|%s|%s|%s|%s" % (req, slot, parts[0], parts[1], parts[2], stacks))

    def _lord_released(self, slot: int, kind: str, data: str) -> None:
        """A player no longer holds a captured lord (ransom, release, defeat):
        the world host, which keeps the lord as that player's prisoner,
        checks it is so and lets him go."""
        if slot in PLAYER_SLOTS and re.fullmatch(r"\d{1,9}", data, re.ASCII):
            self.send_event(HOST_SLOT, "PLX", "%d|%s" % (slot, data))

    def _pve_stacks(self, slot: int, kind: str, data: str) -> None:
        """World host, attack mode: "req|player slot|kind|id|army" -> start the
        battle on the battle server with that army."""
        if slot != HOST_SLOT:
            return
        parts = data.split("|")
        with self._lock:
            req = self.pve_pending.pop(parts[0], None)
        if not req or len(parts) < 5:
            return
        player = int(req["slot"])
        why = "the battle server is not available"
        if self.pve_battle_starter is not None:
            why = self.pve_battle_starter(player, parts[2], parts[3], parts[4])
        if why:
            self.send_event(player, "PVR", "%s|%d|X|||0|0|0|%s" % (parts[0], player, why))

    def _pve_result(self, slot: int, kind: str, data: str) -> None:
        """World host: "req|player slot|winner|killed|wounded|enemy killed|
        enemy wounded|defeated|note" -> to that player."""
        if slot != HOST_SLOT:
            return
        parts = data.split("|")
        with self._lock:
            req = self.pve_pending.pop(parts[0], None)
        if not req:
            self.log_err("PVE result for an unknown request: %s" % data[:120])
            return
        if len(parts) > 4 and parts[2] != "X" and self.take_losses is not None:
            self.take_losses(int(req["slot"]), parts[3], parts[4], "troops sent, " + str(req["what"]))
        self.send_event(int(req["slot"]), "PVR", data)
        if self.on_pve_result is not None:
            self.on_pve_result(int(req["slot"]), str(req["what"]), parts)

    # ---- connections ----
    def attach(self, slot: int, conn: "LinkConn") -> None:
        with self._lock:
            old = self._conns.get(slot)
            self._conns[slot] = conn
            for ev in self._outbox[slot].values():
                ev["sent"] = 0.0      # resend everything on a fresh connection
        if old is not None and old is not conn:
            old.close("replaced")
        if slot in PLAYER_SLOTS:
            self.world.names[slot] = conn.name
        self.log_ok("LINK slot %s (%s) connected from %s" % (slot, conn.name, conn.peer))

    def detach(self, slot: int, conn: "LinkConn") -> None:
        with self._lock:
            if self._conns.get(slot) is conn:
                del self._conns[slot]
            else:
                return
        self.log_ok("LINK slot %s disconnected" % slot)


class LinkConn:
    def __init__(self, hub: LinkHub, gate: Gate, stream: wor_tls.TlsStream, addr: tuple) -> None:
        self.hub = hub
        self.gate = gate
        self.stream = stream
        self.ip = str(addr[0])
        self.peer = "%s:%s" % addr[:2]
        self.slot: Optional[int] = None
        self.name = ""
        self.account: Optional[int] = None
        self.since = 0.0
        self._checked_at = 0.0
        self._buf = b""
        self._requests = threading.BoundedSemaphore(MAX_REQUESTS)
        self._open = True
        self._leaving = False
        self.npc_sent_version: Dict[str, int] = {}
        self.npc_sent_at: Dict[str, float] = {}
        self.npc_seed_epoch: Dict[str, int] = {}
        # delta state: rows this follower has, per table, and when it last
        # got a full one
        self.npc_rows: Dict[str, Dict[str, str]] = {}
        self.npc_rows_epoch: Dict[str, int] = {}
        self.npc_full_at: Dict[str, float] = {}
        self.tx = {"bytes": 0, "full": 0, "delta": 0, "resync": 0}

    def close(self, reason: str = "") -> None:
        if reason and self._open:
            self.send_lines(["BYE|" + reason])
            if self._open:
                self._open, self._leaving = False, True
                threading.Thread(target=self._see_off, daemon=True).start()
        self._open = False
        if not self._leaving:
            self.stream.close()

    def _see_off(self) -> None:
        """Closing with something of the client's still unread resets the
        connection, and the reset can overtake the BYE. So take in what is
        left until the client has closed, but not for long."""
        end = time.monotonic() + 2.0
        try:
            self.stream.sock.shutdown(socket.SHUT_WR)
            self.stream.sock.settimeout(0.5)
            while time.monotonic() < end and self.stream.sock.recv(65536):
                pass
        except OSError:
            pass
        self.stream.close()

    def send_lines(self, lines: List[str]) -> bool:
        if not lines:
            return True
        data = ("\n".join(lines) + "\n").encode("utf-8", errors="replace")
        try:
            self.stream.sendall(data)
            self.tx["bytes"] += len(data)
            return True
        except (OSError, ValueError):
            self.close()
            return False

    def _next_line(self, limit: int) -> Optional[str]:
        """The next line, or None once the connection is over."""
        while b"\n" not in self._buf:
            if len(self._buf) > limit:
                raise ValueError("line too long")
            chunk = self.stream.recv() if self._open else b""
            if chunk == b"":
                return None
            self._buf += chunk or b""
        raw, self._buf = self._buf.split(b"\n", 1)
        return raw.decode("utf-8", errors="replace").strip()

    def login(self) -> bool:
        """TLS and the first line. True when this connection stays."""
        self.stream.handshake(AUTH_SEC)
        # A slow sender must not hold the place longer than a silent one.
        late = threading.Timer(AUTH_SEC, self.stream.close)
        late.daemon = True
        late.start()
        try:
            line = self._next_line(AUTH_LINE_MAX)
        finally:
            late.cancel()
        if line is None:
            return False
        try:
            who = self.gate.enter(line, self.ip)
        except Denied as exc:
            self.hub.log_err("LINK %s refused: %s" % (self.peer, exc))
            self.send_lines(["DENIED|%s|%s" % (exc.code, exc)])
            return False
        if who["purpose"] == "info":
            here = [s for s in list(self.hub._conns) if s != HOST_SLOT]
            self.send_lines(["WELCOME|" + json.dumps({"players": len(here), "max": len(PLAYER_SLOTS), "version": VERSION})])
            return False
        answer = {k: who[k] for k in ("slot", "name", "token", "servers", "plays", "ticket") if k in who}
        if who["slot"] != -1:
            answer["state"] = self.hub.player_state.get(int(who["slot"]), "") if who["purpose"] == "login" else ""
            answer["fresh"] = not self.hub.player_state.get(int(who["slot"]))    # no character kept yet
        self.send_lines(["WELCOME|" + json.dumps(answer)])
        if who["purpose"] != "game":
            return False
        self.name, self.account, self.since = str(who["name"]), who["account"], time.time()
        self.slot = int(who["slot"])
        self.hub.attach(self.slot, self)
        return True

    def _request(self, rid: str, method: str, path: str, body: str) -> None:
        def run() -> None:
            try:
                status, text = self.hub.request_handler(self.slot, method, path, base64.b64decode(body))
            except Exception as exc:  # noqa: BLE001
                self.hub.log_err("LINK request %s %s failed: %r" % (method, path[:120], exc))
                status, text = 500, ""
            finally:
                self._requests.release()
            self.send_lines(["RS|%s|%d|%s" % (rid, status, base64.b64encode(text.encode("utf-8")).decode("ascii"))])

        if self.hub.request_handler is None or not self._requests.acquire(blocking=False):
            self.send_lines(["RS|%s|503|" % rid])
        elif "/location/" in path:      # may take a minute: a town server starts
            threading.Thread(target=run, daemon=True).start()
        else:
            run()

    def _handle(self, line: str) -> None:
        parts = line.split("|")
        tag = parts[0]
        hub = self.hub
        slot = self.slot
        if tag == "HB" and len(parts) >= 3:
            hub.note_hb(slot, int(parts[1]), int(parts[2]))
        elif tag == "ST" and len(parts) >= 7:
            x, y, n, hours, state, view = (int(float(v)) for v in parts[1:7])
            hub.slot_hours[slot] = hours
            if slot == HOST_SLOT:
                # The host is not a player: its line only carries the world clock.
                hub.host_state = {"hours": hours, "at": int(time.time())}
            else:
                hub.world.note_poll(slot, x, y, n, hours, state, view, source="link")
            hub.st_count[slot] = hub.st_count.get(slot, 0) + 1
            hub.last_st[slot] = time.time()
        elif tag == "EV" and len(parts) >= 3:
            eid, kind = parts[1], parts[2]
            data = "|".join(parts[3:])
            self.send_lines(["ACK|%s" % eid])
            hub._client_event(slot, eid, kind, data)
        elif tag == "EA" and len(parts) >= 2:
            hub._client_ack(slot, parts[1])
        elif tag in NPC_TAGS and len(parts) >= 4:
            hub.note_npc(tag, slot, int(parts[1]), int(parts[2]), parts[3])
        elif tag == "RQ" and len(parts) == 5 and slot != HOST_SLOT:
            self._request(*parts[1:])
        elif tag == "RESYNC" and len(parts) >= 2:
            # the sidecar's copy did not add up: next push is a full table
            self.npc_rows.pop(parts[1], None)
            self.tx["resync"] += 1
            hub.log_ok("LINK slot %s asked for a full %s table" % (slot, parts[1]))

    def reader(self) -> None:
        second, lines = 0, 0
        try:
            self.stream.sock.settimeout(LINK_FRESH_SEC * 3)
            while self._open:
                line = self._next_line(LINE_MAX if self.slot == HOST_SLOT or self.hub.players_simulate
                                       else PLAYER_LINE_MAX)
                if line is None:
                    break
                if not line:
                    continue
                if int(time.time()) != second:
                    second, lines = int(time.time()), 0
                lines += 1
                if lines > MAX_LINES_PER_SEC:
                    self.hub.log_err("LINK slot %s sends too much: closed" % self.slot)
                    break
                try:
                    self._handle(line)
                except (ValueError, IndexError, OverflowError) as exc:
                    self.hub.log_err("LINK bad line %r: %s" % (line[:80], exc))
        except (OSError, ValueError):
            pass
        finally:
            self.close()
            if self.slot is not None:
                self.hub.detach(self.slot, self)

    def pusher(self) -> None:
        while self._open:
            now = time.time()
            if self.account is not None and now - self._checked_at >= SHUT_OUT_CHECK_SEC:
                self._checked_at = now
                why = self.hub.store.shut_out(self.account, self.since)
                if why:
                    self.hub.log_ok("LINK slot %s (%s) %s" % (self.slot, self.name, why))
                    self.close(why)
                    break
            self.hub.npc_owner_tick()
            self.hub.save_state()
            for tick in self.hub.tickers:
                tick()
            lines = [] if self.slot == HOST_SLOT else self.hub.world.link_other_lines(self.slot)
            clk = self.hub.clock_line()
            if clk:
                lines.append(clk)
            lines.extend(self.hub.npc_lines(self.slot, self))
            lines.extend(self.hub._due_events(self.slot))
            if not self.send_lines(lines):
                break
            time.sleep(PUSH_INTERVAL)


def listen(host: str, port: int, backlog: int, patience: float = 5.0) -> socket.socket:
    """A listening socket. Windows can hold a port for a moment after its last
    user closed it (a quick restart), so a taken port is tried again."""
    end = time.monotonic() + patience
    while True:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":      # no second program may listen on our port
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            srv.bind((host, port))
            srv.listen(backlog)
            return srv
        except OSError:
            srv.close()
            if time.monotonic() > end:
                raise
            time.sleep(0.1)


def start_link_server(hub: LinkHub, port: int, stop_event: threading.Event, tls: ssl.SSLContext,
                      gate: Gate) -> None:
    srv = listen("0.0.0.0", port, MAX_WAITING)
    srv.settimeout(0.5)

    waiting = threading.BoundedSemaphore(MAX_WAITING)

    def serve(client: socket.socket, addr: tuple) -> None:
        conn = LinkConn(hub, gate, wor_tls.TlsStream(client, tls, server_side=True), addr)
        try:
            stays = conn.login()
        except (OSError, ValueError) as exc:     # ssl errors are OSErrors
            hub.log_err("LINK %s:%s no login: %s" % (addr[0], addr[1], str(exc)[:120]))
            stays = False
        except Exception as exc:  # noqa: BLE001
            hub.log_err("LINK login failed: %r" % exc)
            stays = False
        finally:
            waiting.release()
        if not stays:
            conn.close()
            return
        threading.Thread(target=conn.pusher, daemon=True).start()
        conn.reader()

    def loop() -> None:
        while not stop_event.is_set():
            try:
                client, addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if not waiting.acquire(blocking=False):
                client.close()
                continue
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=serve, args=(client, addr), daemon=True).start()
        srv.close()

    threading.Thread(target=loop, daemon=True).start()
