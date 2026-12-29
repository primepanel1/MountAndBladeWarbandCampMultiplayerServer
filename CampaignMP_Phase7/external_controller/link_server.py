#!/usr/bin/env python3
"""Persistent client link (coop technique #2): one TCP connection per client.

Each client runs a sidecar (start_net_link.py) that keeps this connection open
and bridges it to the game's Lua through two small files. Unlike the HTTP poll,
the link stays up while the game sits in a menu, carries free-form payloads
(events, later NPC snapshots) and lets the server push.

Line protocol, UTF-8, fields split by "|":

  client -> server
    HELLO|slot|proto
    HB|lua_age_ms|game_alive      sidecar heartbeat, once a second
    ST|x|y|n|hours|state|view     player state from the Lua tick (fixed ints)
    EV|id|type|data               event from this client; answered with ACK|id
    EA|id                         this client applied server event <id>

  server -> client
    O|x|y|n|hours|presence        the other player's state, 10 times a second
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
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

LINK_PORT_OFFSET = 1          # link port = HTTP port + 1
PROTO = 1
PUSH_INTERVAL = 0.1
EVENT_RESEND_SEC = 1.0
EVENT_TTL_SEC = 600.0         # give up on an undeliverable event
LINK_FRESH_SEC = 4.0          # heartbeat older than this = link down
SEEN_IDS_MAX = 512
NPC_OWNER_SILENT_SEC = 5.0    # owner sends no state this long -> hand over
NPC_TAGS = ("NP", "NQ", "NC", "NL", "NF")  # NF: kingdom relations (world owner decides)
# NC (2026-12-12): centers - owner faction, lord, prosperity, village state,
# garrison. Changes slowly, so a slower push.
# NL: lord states (faction, held prisoner where) for every lord, with or
# without a party.
NPC_PUSH_INTERVAL = {"NP": 0.25, "NQ": 0.3, "NC": 1.0, "NL": 1.0, "NF": 1.0}   # the second table is far bigger
NPC_SEED_SEC = 2.0            # a new owner gets the stored table this long
# Delta (2026-12-12): to a follower only the rows that changed since what this
# connection last got, as ND|tag|epoch|age|rows_after|row;row|key,key (keys =
# first field of a row: lord troop, network id, center). The sidecar rebuilds
# the full table for Lua. A full table goes every NPC_FULL_SEC, after an
# epoch change, on a new connection, on RESYNC|tag, or when most rows changed.
NPC_DELTA = True
NPC_FULL_SEC = 10.0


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
HOST_SLOT = 2
PLAYER_SLOTS = (0, 1)
ALL_SLOTS = PLAYER_SLOTS + (HOST_SLOT,)
# Persistence (2026-12-12): the world (clock, lord and party tables) and each
# player's state (position, gold, army) live on the server, in this file. On
# a restart the world host seeds from the tables like any new owner, and a
# player whose game starts gets PRESTORE with his saved state.
STATE_FILE = Path(__file__).resolve().parent.parent / "world_state.json"
STATE_SAVE_SEC = 30.0


def _rows(table: str) -> int:
    return table.count(";") + 1 if table else 0


class LinkHub:
    """Connection registry, heartbeat view and reliable event queues."""

    def __init__(self, world, log_ok: Callable[[str], None], log_err: Callable[[str], None]) -> None:
        self.world = world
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
        self.pve_battle_starter = None  # controller.start_pve_battle

    # ---- persistence ----
    def _load_state(self) -> None:
        try:
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.log_ok("STATE no %s - new world" % STATE_FILE.name)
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
        self.log_ok("STATE loaded %s: world hour %d, %d lords + %d other parties, players %s (saved %s)" % (
            STATE_FILE.name, self.world_hours, _rows(self.npc_tables["NP"]["table"]),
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
                "tables": {tag: self.npc_tables[tag]["table"] for tag in NPC_TAGS},
                "players": {str(k): v for k, v in self.player_state.items()},
            }
        if not data["world_hours"] and not data["players"]:
            return  # nothing has run yet: keep the file as it is
        try:
            tmp = STATE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, STATE_FILE)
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
                candidates = PLAYER_SLOTS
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
            live = [h for s, h in self.slot_hours.items() if self._slot_live(s)]
            if live:
                self.world_hours = max(self.world_hours, max(live))
            return "CLK|%d" % self.world_hours if self.world_hours > 0 else ""

    def npc_lines(self, slot: int, conn: "LinkConn") -> List[str]:
        now = time.time()
        with self._lock:
            # 4th field: how many parties the server holds, so a new owner
            # knows whether a seed table is on its way.
            held = sum(_rows(str(t["table"])) for t in self.npc_tables.values())
            lines = ["OWN|%d|%d|%d" % (self.npc_epoch, self.npc_owner, held)]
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
                    "tx": dict(self._conns[slot].tx) if slot in self._conns else None,
                }
            out["npc"] = {"owner": self.npc_owner, "epoch": self.npc_epoch}
            out["host"] = dict(self.host_state)
            out["world_hours"] = self.world_hours
            out["slot_hours"] = {str(k): v for k, v in self.slot_hours.items()}
            out["players"] = {str(k): v[:120] for k, v in self.player_state.items()}
            out["state"] = {"saves": self.state_saves, "age": round(now - self.state_saved_at, 1)}
            for tag, name in (("NP", "lords"), ("NQ", "others"), ("NC", "centers"), ("NL", "lord_states"), ("NF", "diplomacy")):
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
        self.log_ok("EVENT -> slot %s  %s %s %s" % (slot, eid, kind, data[:400]))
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
            if fresh and kind == "PSAVE" and slot in PLAYER_SLOTS:
                # "x|y|gold|stacks" every few seconds: stored, not logged
                self.player_state[slot] = data
                return
        if not fresh:
            return
        self.log_ok("EVENT <- slot %s  %s %s %s" % (slot, eid, kind, data[:400]))
        if kind == "HELLO" and data == "lua" and slot in PLAYER_SLOTS:
            # The player's game (re)started: give it its saved state.
            with self._lock:
                saved = self.player_state.get(slot, "")
            self.send_event(slot, "PRESTORE", saved or "none")
        handler = self._handlers.get(kind)
        if handler is None:
            return
        try:
            handler(slot, kind, data)
        except Exception as exc:  # noqa: BLE001
            self.log_err("event handler %s failed: %s" % (kind, exc))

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
    def _pve_request(self, slot: int, kind: str, data: str) -> None:
        """Player: "mode|kind|id" (mode 2 = send troops, kind L lord tid / Q
        party network id). Sent on to the world host with the player's army
        as the server last stored it (PSAVE), not as the request claims."""
        if slot not in PLAYER_SLOTS:
            return
        parts = data.split("|")
        if len(parts) < 3:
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
            self.pve_pending[req] = {"slot": slot, "at": time.time(), "what": data}
        self.send_event(HOST_SLOT, "PVQ", "%s|%d|%s|%s|%s|%s" % (req, slot, parts[0], parts[1], parts[2], stacks))

    def _lord_released(self, slot: int, kind: str, data: str) -> None:
        """A player no longer holds a captured lord (ransom, release, defeat):
        the world host, which keeps the lord as that player's prisoner,
        checks it is so and lets him go."""
        if slot in PLAYER_SLOTS and data.isdigit():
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
        self.send_event(int(req["slot"]), "PVR", data)

    # ---- connections ----
    def attach(self, slot: int, conn: "LinkConn") -> None:
        with self._lock:
            old = self._conns.get(slot)
            self._conns[slot] = conn
            for ev in self._outbox[slot].values():
                ev["sent"] = 0.0      # resend everything on a fresh connection
        if old is not None and old is not conn:
            old.close()
        self.log_ok("LINK slot %s connected from %s" % (slot, conn.peer))

    def detach(self, slot: int, conn: "LinkConn") -> None:
        with self._lock:
            if self._conns.get(slot) is conn:
                del self._conns[slot]
            else:
                return
        self.log_ok("LINK slot %s disconnected" % slot)


class LinkConn:
    def __init__(self, hub: LinkHub, sock: socket.socket, peer: str) -> None:
        self.hub = hub
        self.sock = sock
        self.peer = peer
        self.slot: Optional[int] = None
        self._send_lock = threading.Lock()
        self._open = True
        self.npc_sent_version: Dict[str, int] = {}
        self.npc_sent_at: Dict[str, float] = {}
        self.npc_seed_epoch: Dict[str, int] = {}
        # delta state: rows this follower has, per table, and when it last
        # got a full one
        self.npc_rows: Dict[str, Dict[str, str]] = {}
        self.npc_rows_epoch: Dict[str, int] = {}
        self.npc_full_at: Dict[str, float] = {}
        self.tx = {"bytes": 0, "full": 0, "delta": 0, "resync": 0}

    def close(self) -> None:
        self._open = False
        try:
            self.sock.close()
        except OSError:
            pass

    def send_lines(self, lines: List[str]) -> bool:
        if not lines:
            return True
        data = ("\n".join(lines) + "\n").encode("utf-8", errors="replace")
        try:
            with self._send_lock:
                self.sock.sendall(data)
                self.tx["bytes"] += len(data)
            return True
        except OSError:
            self.close()
            return False

    def _handle(self, line: str) -> None:
        parts = line.split("|")
        tag = parts[0]
        hub = self.hub
        if tag == "HELLO" and len(parts) >= 2:
            slot = int(parts[1])
            if slot not in ALL_SLOTS:
                raise ValueError("bad slot %r" % parts[1])
            self.slot = slot
            hub.attach(slot, self)
            return
        if self.slot is None:
            return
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
        elif tag == "RESYNC" and len(parts) >= 2:
            # the sidecar's copy did not add up: next push is a full table
            self.npc_rows.pop(parts[1], None)
            self.tx["resync"] += 1
            hub.log_ok("LINK slot %s asked for a full %s table" % (slot, parts[1]))

    def reader(self) -> None:
        buf = b""
        try:
            self.sock.settimeout(LINK_FRESH_SEC * 3)
            while self._open:
                chunk = self.sock.recv(65536)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        self._handle(line)
                    except (ValueError, IndexError) as exc:
                        self.hub.log_err("LINK bad line %r: %s" % (line[:80], exc))
        except OSError:
            pass
        finally:
            self.close()
            if self.slot is not None:
                self.hub.detach(self.slot, self)

    def pusher(self) -> None:
        while self._open:
            if self.slot is not None:
                self.hub.npc_owner_tick()
                self.hub.save_state()
                lines = [] if self.slot == HOST_SLOT else [self.hub.world.link_other_line(self.slot)]
                clk = self.hub.clock_line()
                if clk:
                    lines.append(clk)
                lines.extend(self.hub.npc_lines(self.slot, self))
                lines.extend(self.hub._due_events(self.slot))
                if not self.send_lines(lines):
                    break
            time.sleep(PUSH_INTERVAL)


def start_link_server(hub: LinkHub, port: int, stop_event: threading.Event) -> None:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(8)
    srv.settimeout(0.5)

    def loop() -> None:
        while not stop_event.is_set():
            try:
                client, addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn = LinkConn(hub, client, "%s:%s" % addr)
            threading.Thread(target=conn.reader, daemon=True).start()
            threading.Thread(target=conn.pusher, daemon=True).start()
        srv.close()

    threading.Thread(target=loop, daemon=True).start()
