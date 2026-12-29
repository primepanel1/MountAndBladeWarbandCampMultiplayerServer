#!/usr/bin/env python3
"""Phase 7 shared-world HTTP server (Python 3). Poll protocol identical to Phase 5.

Two WSE2 campaign clients GET-poll this process. Challenge/accept uses /warband/duel/.
After Accept, both clients are told 127.0.0.1:7240 via lua/connect_addr.txt.

  python controller.py           GET log window
  python controller.py --server  same, HTTP only

Do not use getwch(). Do not point this at Phase 4/5 live modules or Phase 6 PoC.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from protocol import (
    BATTLE_HOST,
    BATTLE_PORT,
    CMD_APPLY_REMOTE,
    CMD_FIGHT_INVITE,
    CMD_FIGHT_READY,
    CMD_NAMES,
    CMD_NONE,
    COORD_BIAS,
    DUEL_ACCEPT,
    DUEL_CHALLENGE,
    DUEL_DECLINE,
    HTTP_PORT,
    POLL_PATH_SUFFIX,
    SLOT_A,
    SLOT_B,
    STATUS_ACCEPTED,
    STATUS_DECLINED,
    STATUS_PENDING,
    TCP_PORT,
    encode_warband_body,
    fixed_to_map,
    slot_name,
)

WARBAND_ROOT = HERE.parent.parent
PHASE7_ROOT = HERE.parent
MODULE_DIRS = (
    PHASE7_ROOT / "runtime" / "Modules" / "RemotePlayerPhase7A",
    PHASE7_ROOT / "runtime" / "Modules" / "RemotePlayerPhase7B",
)
BATTLE_CACHE_DIR: Path | None = None

RESET = "\033[0m"
BOLD = "\033[1m"
GRAY = "\033[90m"
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
WHITE = "\033[97m"

_print_lock = threading.Lock()


def enable_ansi() -> None:
    if os.name != "nt":
        return
    handle = ctypes.windll.kernel32.GetStdHandle(-11)
    mode = ctypes.c_uint()
    if ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        ctypes.windll.kernel32.SetConsoleMode(handle, mode.value | 0x0004 | 0x0001)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def set_title(title: str) -> None:
    if os.name == "nt":
        ctypes.windll.kernel32.SetConsoleTitleW(title)


def paint(kind: str, msg: str) -> str:
    stamp = time.strftime("%H:%M:%S")
    colors = {"GET": CYAN, "OK": GREEN + BOLD, "ERR": RED + BOLD, "INFO": WHITE}
    color = colors.get(kind, WHITE)
    return f"{GRAY}{stamp}{RESET} {color}{msg}{RESET}"


CTRL_LOG = HERE / "controller.log"
_log_fh = None


def _log_sink():
    """Console scrollback is not enough to debug a challenge that never lands."""
    global _log_fh
    if _log_fh is None:
        try:
            _log_fh = CTRL_LOG.open("w", encoding="utf-8")
        except OSError:
            _log_fh = False
    return _log_fh or None


def print_line(kind: str, msg: str) -> None:
    with _print_lock:
        # The console hub can close while the controller keeps running; a dead
        # stdout must not turn every poll into an empty reply.
        try:
            if sys.stdout is not None:
                sys.stdout.write(paint(kind, msg) + "\n")
                sys.stdout.flush()
        except (OSError, ValueError):
            pass
        fh = _log_sink()
        if fh is not None:
            try:
                fh.write("%s %-4s %s\n" % (time.strftime("%H:%M:%S"), kind, msg))
                fh.flush()
            except OSError:
                pass


def log_get(msg: str) -> None:
    print_line("GET", msg)


def log(msg: str) -> None:
    print_line("INFO", msg)


def log_ok(msg: str) -> None:
    print_line("OK", msg)


def log_err(msg: str) -> None:
    print_line("ERR", msg)


def _empty() -> Dict[str, object]:
    return {"x": None, "y": None, "troops": 0, "updated": 0.0, "hours": 0,
            "reported": 0, "presence": -1, "sees": -1}


# A client counts toward the world clock only while it is still polling.
WORLD_CLOCK_FRESH_SEC = 10.0

# Player presence, sent to the other client as reply int 6. Server-owned: a
# client only reports "on map" or "entering a location"; silence is judged here.
PRESENCE_LIVE = 0
PRESENCE_AWAY = 1        # no poll for PRESENCE_AWAY_SEC (menu, popup, alt-tab)
PRESENCE_OFFLINE = 2     # no poll for PRESENCE_OFFLINE_SEC: hide the party
PRESENCE_LOCATION = 3    # reported entering a town/castle/village scene
PRESENCE_BATTLE = 4      # in an accepted battle
PRESENCE_NAMES = {0: "live", 1: "away", 2: "offline", 3: "location", 4: "battle"}
PRESENCE_AWAY_SEC = 3.0
PRESENCE_OFFLINE_SEC = 30.0
# A location scene stops the campaign poll for as long as the player stays.
PRESENCE_LOCATION_OFFLINE_SEC = 600.0
REPORTED_LOCATION = 3


class WorldState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.players = {"player_a": _empty(), "player_b": _empty()}
        self.lords: Dict[int, Dict[str, object]] = {}
        self.lord_rr = 0
        self.poll_count = 0
        self.last_heartbeat_at = 0.0
        self.connected = False
        self.fight = {"state": "idle", "attacker": -1, "defender": -1, "battle_id": 0}
        self.battle_requests: Dict[int, Dict[str, object]] = {}
        self._next_battle_id = 1
        self.active_battle_id = 0
        self._last_served: Dict[int, int] = {}
        # Test only: /warband/presence/<slot>/<0..4 | -1 to clear>
        self.presence_override: Dict[str, int] = {}

    def note_poll(self, slot: int, x_fixed: int, y_fixed: int, n: int, hours: int = 0,
                  reported: int = 0, sees: int = -1, source: str = "http") -> None:
        mx, my = fixed_to_map(x_fixed, y_fixed)
        key = slot_name(slot)
        msgs = []
        with self._lock:
            st = self.players[key]
            st["x"] = mx
            st["y"] = my
            st["troops"] = n
            st["updated"] = time.time()
            if hours > 0:
                st["hours"] = int(hours)
            # Only the HTTP poll reports location entry; the link's state line
            # must not wipe that flag on its way into the scene.
            if source == "http":
                st["reported"] = int(reported)
            if sees >= 0:
                prev = st.get("sees", -1)
                st["sees"] = int(sees)
                if prev != sees:
                    msgs.append("VIEW %s shows other player: %s" % (
                        key, {0: "none", 1: "on map", 2: "hidden"}.get(sees, sees)))
            self.poll_count += 1
            now = st["updated"]
            if not self.connected:
                self.connected = True
                self.last_heartbeat_at = now
                msgs.append("Connected - Warband HTTP poll received")
            elif now - self.last_heartbeat_at >= 5.0:
                self.last_heartbeat_at = now
                msgs.append(self._fmt_locked())
        for msg in msgs:
            log_ok(msg)

    def _party_snapshot(self, slot: int) -> Dict[str, object]:
        st = self.players[slot_name(slot)]
        return {
            "slot": int(slot),
            "x": st["x"],
            "y": st["y"],
            "troops": int(st["troops"]),
        }

    def note_duel(self, slot: int, action: int, n: int) -> None:
        other = SLOT_B if int(slot) == SLOT_A else SLOT_A
        connect_req = None
        duel_events = []  # (slot, data): tells clients the invite is settled
        with self._lock:
            if int(action) == DUEL_CHALLENGE:
                bid = int(self._next_battle_id)
                self._next_battle_id += 1
                self.active_battle_id = bid
                attacker = slot_name(slot)
                defender = slot_name(other)
                self.battle_requests[bid] = {
                    "battle_id": bid,
                    "attacker": attacker,
                    "defender": defender,
                    "status": STATUS_PENDING,
                    "server_host": BATTLE_HOST,
                    "server_port": BATTLE_PORT,
                    "attacker_party": self._party_snapshot(int(slot)),
                    "defender_party": self._party_snapshot(int(other)),
                    "attacker_n": int(self.players[attacker]["troops"]),
                    "defender_n": int(n) if int(slot) != int(other) else int(self.players[defender]["troops"]),
                }
                self.fight = {
                    "state": "challenged",
                    "attacker": int(slot),
                    "defender": int(other),
                    "battle_id": bid,
                }
                msg = (
                    "BATTLE %s pending attacker=%s defender=%s n=%s host=%s:%s"
                    % (bid, attacker, defender, int(n), BATTLE_HOST, BATTLE_PORT)
                )
            elif int(action) == DUEL_ACCEPT:
                bid = int(self.active_battle_id)
                req = self.battle_requests.get(bid)
                if (
                    self.fight["state"] == "challenged"
                    and int(slot) == int(self.fight["defender"])
                    and req
                ):
                    req["status"] = STATUS_ACCEPTED
                    req["defender_party"] = self._party_snapshot(int(slot))
                    self.fight["state"] = "accepted"
                    connect_req = dict(req)
                    duel_events.append((int(slot), "accepted"))
                    msg = (
                        "BATTLE %s accepted by %s -> %s:%s"
                        % (bid, slot_name(slot), req["server_host"], req["server_port"])
                    )
                else:
                    msg = f"FIGHT accept ignored from {slot_name(slot)}"
            elif int(action) == DUEL_DECLINE:
                bid = int(self.active_battle_id)
                if bid in self.battle_requests:
                    self.battle_requests[bid]["status"] = STATUS_DECLINED
                self.fight = {"state": "idle", "attacker": -1, "defender": -1, "battle_id": 0}
                self.active_battle_id = 0
                duel_events += [(SLOT_A, "closed"), (SLOT_B, "closed")]
                msg = f"BATTLE declined by {slot_name(slot)}"
            else:
                msg = f"FIGHT unknown action={action} from {slot_name(slot)}"
        log_ok(msg)
        send_duel_events(duel_events)
        if connect_req:
            write_battle_connect_files(connect_req)
            schedule_battle_relaunch()

    def note_lord(self, slot: int, tid: int, x_fixed: int, y_fixed: int) -> None:
        mx, my = fixed_to_map(x_fixed, y_fixed)
        with self._lock:
            self.lords[int(tid)] = {
                "x": mx,
                "y": my,
                "updated": time.time(),
                "slot": int(slot),
            }

    def _world_hours_locked(self) -> int:
        """Latest campaign hour among clients that are still polling."""
        now = time.time()
        best = 0
        for st in self.players.values():
            if st["updated"] and now - float(st["updated"]) <= WORLD_CLOCK_FRESH_SEC:
                best = max(best, int(st.get("hours") or 0))
        return best

    def _presence_locked(self, key: str) -> int:
        st = self.players[key]
        forced = self.presence_override.get(key)
        if forced is not None:
            return forced
        if not st["updated"]:
            return PRESENCE_OFFLINE
        age = time.time() - float(st["updated"])
        slot = SLOT_A if key == "player_a" else SLOT_B
        if self.fight["state"] == "accepted" and slot in (
            int(self.fight["attacker"]), int(self.fight["defender"])
        ):
            return PRESENCE_BATTLE
        if int(st.get("reported") or 0) == REPORTED_LOCATION:
            return PRESENCE_LOCATION if age < PRESENCE_LOCATION_OFFLINE_SEC else PRESENCE_OFFLINE
        if age >= PRESENCE_OFFLINE_SEC:
            # The sidecar link keeps beating while the game sits in a menu, so
            # a silent but running game is "away", never "offline".
            if LINK is not None and LINK.game_alive(slot):
                return PRESENCE_AWAY
            return PRESENCE_OFFLINE
        if age >= PRESENCE_AWAY_SEC:
            return PRESENCE_AWAY
        return PRESENCE_LIVE

    def link_other_line(self, slot: int) -> str:
        """The other player's state as pushed over the persistent link."""
        other = SLOT_B if int(slot) == SLOT_A else SLOT_A
        msgs: list = []
        with self._lock:
            st = self.players[slot_name(other)]
            pres = self._note_presence_locked(slot_name(other), msgs)
            hours = self._world_hours_locked()
            if st["x"] is None:
                line = "O|0|0|0|%d|%d" % (hours, PRESENCE_OFFLINE)
            else:
                line = "O|%d|%d|%d|%d|%d" % (
                    int(round(float(st["x"]) * 1000)), int(round(float(st["y"]) * 1000)),
                    int(st["troops"]), hours, pres)
        for msg in msgs:
            log_ok(msg)
        return line

    def _note_presence_locked(self, key: str, msgs: list) -> int:
        pres = self._presence_locked(key)
        st = self.players[key]
        if pres != st.get("presence"):
            msgs.append("PRESENCE %s %s -> %s" % (
                key, PRESENCE_NAMES.get(st.get("presence"), "-"), PRESENCE_NAMES[pres]))
            st["presence"] = pres
        return pres

    def other_body(self, slot: int) -> str:
        other = SLOT_B if int(slot) == SLOT_A else SLOT_A
        extras = []
        with self._lock:
            st = self.players[slot_name(other)]
            fight = dict(self.fight)
            if st["x"] is None:
                x_fixed = 0
                y_fixed = 0
                n = 0
                body_head = [CMD_NONE, 0, 0, 0]
            else:
                x_fixed = int(round(float(st["x"]) * 1000))
                y_fixed = int(round(float(st["y"]) * 1000))
                n = int(st["troops"])
                body_head = [CMD_APPLY_REMOTE, x_fixed, y_fixed, n]
            if fight["state"] == "challenged" and int(slot) == int(fight["defender"]):
                body_head = [CMD_FIGHT_INVITE, x_fixed, y_fixed, n]
            elif fight["state"] == "accepted":
                # Same 4-int head as Phase 5 so slot-B lord registers stay aligned.
                # host:port is written to lua/connect_addr.txt on accept.
                body_head = [CMD_FIGHT_READY, x_fixed, y_fixed, n]
            # Int 5: world campaign hour (the lord channel that used to follow
            # here was never applied on the client).
            extras.append(self._world_hours_locked())
            # Int 6: the other player's presence (server-owned heartbeat).
            pres_msgs: list = []
            self._note_presence_locked(slot_name(slot), pres_msgs)
            extras.append(self._note_presence_locked(slot_name(other), pres_msgs))
            served = int(body_head[0])
            changed = self._last_served.get(int(slot)) != served
            self._last_served[int(slot)] = served
        if changed and served in (CMD_FIGHT_INVITE, CMD_FIGHT_READY):
            log_ok(
                "SERVE %s -> %s (fight=%s attacker=%s defender=%s)"
                % (
                    slot_name(slot),
                    CMD_NAMES.get(served, served),
                    fight["state"],
                    fight["attacker"],
                    fight["defender"],
                )
            )
        for msg in pres_msgs:
            log_ok(msg)
        return encode_warband_body(body_head + extras)

    def _fmt_locked(self) -> str:
        parts = []
        for key, label in (("player_a", "PLAYER_A"), ("player_b", "PLAYER_B")):
            st = self.players[key]
            if st["x"] is None:
                parts.append(f"[{label}] waiting")
            else:
                age = time.time() - float(st["updated"])
                parts.append(
                    f"[{label}] pos={st['x']:.1f},{st['y']:.1f} troops={st['troops']} h={st.get('hours', 0)} "
                    f"{PRESENCE_NAMES.get(st.get('presence'), '-')} age={age:.1f}s"
                )
        return "  ".join(parts)

    def snapshot(self) -> str:
        with self._lock:
            extra = ""
            bid = int(self.active_battle_id)
            if bid and bid in self.battle_requests:
                req = self.battle_requests[bid]
                extra = "  battle=%s %s->%s %s %s:%s" % (
                    bid,
                    req["attacker"],
                    req["defender"],
                    req["status"],
                    req["server_host"],
                    req["server_port"],
                )
            return f"polls={self.poll_count}  {self._fmt_locked()}{extra}"


WORLD = WorldState()
LINK = None  # LinkHub, set in run_server


def send_duel_events(events) -> None:
    """DUEL link events: the campaign Lua closes an invite menu that is no
    longer valid (accepted without the click, declined, battle over). The
    link reaches the Lua even while the game sits in that menu."""
    if LINK is None:
        return
    for slot, data in events:
        try:
            LINK.send_event(int(slot), "DUEL", data)
        except Exception as exc:  # never let a notice break the duel flow
            log_err("DUEL event to %s failed: %s" % (slot, exc))


def battle_cache_dir() -> Path:
    if BATTLE_CACHE_DIR is not None:
        path = BATTLE_CACHE_DIR
    else:
        path = PHASE7_ROOT / "runtime" / "battle_cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def store_battle_stack(slot: int, body: bytes) -> None:
    key = "a" if int(slot) == SLOT_A else "b"
    cache = battle_cache_dir()
    text = body.decode("utf-8", errors="replace")
    stacks_path = cache / ("party_stacks_%s.txt" % key)
    terrain_path = cache / ("terrain_%s.txt" % key)
    stacks_lines: list[str] = []
    terrain_val = ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("stack=") or line.startswith("terrain="):
            if line.startswith("stack="):
                stacks_lines.append(line)
            elif line.startswith("terrain="):
                terrain_val = line
    if stacks_lines:
        stacks_path.write_text("\n".join(stacks_lines) + "\n", encoding="utf-8")
    if terrain_val:
        terrain_path.write_text(terrain_val + "\n", encoding="utf-8")


def battle_status_json() -> str:
    cache = battle_cache_dir()
    state = "idle"
    state_path = cache / "state.txt"
    if state_path.is_file():
        state = state_path.read_text(encoding="ascii", errors="replace").strip() or "idle"
    with WORLD._lock:
        fight = dict(WORLD.fight)
        bid = int(WORLD.active_battle_id)
    if state == "idle" and fight.get("state") in ("challenged", "accepted"):
        state = str(fight["state"])
    result = ""
    result_path = cache / "battle_result.txt"
    if state == "done" and result_path.is_file():
        result = result_path.read_text(encoding="utf-8", errors="replace")
    # The daemon shows "done" for only ~2 s. A battle bridge busy relaunching
    # its client misses it, so the last result is always published with the
    # file's mtime (server clock; bridges compare it only with earlier values).
    last_result = ""
    last_result_at = 0.0
    if result_path.is_file():
        try:
            last_result_at = result_path.stat().st_mtime
            last_result = result_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    campaign_state = ""
    cs = WARBAND_ROOT / "CampaignMP_Phase_Lityum" / "campaign_state.txt"
    if not cs.is_file():
        cs = cache / "campaign_state.txt"
    if cs.is_file():
        campaign_state = cs.read_text(encoding="utf-8", errors="replace")
    pve = fight.get("pve")
    if not pve and (cache / PVE_FILE_NAME).is_file():
        # The fight state is reset before the bridges read the result.
        try:
            for ln in (cache / PVE_FILE_NAME).read_text(encoding="utf-8").splitlines():
                if ln.startswith("slot="):
                    pve = {"slot": int(ln[5:])}
        except (OSError, ValueError):
            pve = None
    payload = {
        "state": state,
        # Who plays this battle: both players, or only the one fighting a
        # world party (PvE).
        "participants": [int(pve["slot"])] if pve else [SLOT_A, SLOT_B],
        "fight_state": fight.get("state", "idle"),
        "battle_id": bid,
        "host": BATTLE_HOST,
        "port": BATTLE_PORT,
        "result": result,
        "last_result": last_result,
        "last_result_at": last_result_at,
        "campaign_state": campaign_state,
    }
    return json.dumps(payload)


def _http_reply_json(client: socket.socket, payload: str) -> None:
    body = payload.encode("utf-8", errors="replace")
    header = (
        "HTTP/1.0 200 OK\r\n"
        "Content-Type: application/json\r\n"
        "Content-Length: {0}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).format(len(body)).encode("ascii")
    client.sendall(header + body)


def _http_reply(client: socket.socket, body: str) -> None:
    payload = body.encode("ascii", errors="replace")
    header = (
        "HTTP/1.0 200 OK\r\n"
        "Content-Type: text/plain\r\n"
        "Content-Length: {0}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).format(len(payload)).encode("ascii")
    client.sendall(header + payload)


def handle_http_client(client: socket.socket, addr, port: int) -> None:
    try:
        client.settimeout(3)
        data = b""
        while len(data) < 8192:
            try:
                chunk = client.recv(1024)
            except socket.timeout:
                break
            if not chunk:
                break
            data += chunk
            if b"\r\n\r\n" in data or b"\n\n" in data:
                break
            if data.startswith(b"GET ") and b"HTTP/" not in data and data.endswith((b"\n", b"\r\n")):
                break
        first = data.split(b"\n", 1)[0].decode("latin-1", errors="replace").strip("\r")
        method = "GET"
        path = "/"
        parts = first.split(" ")
        if len(parts) >= 2:
            method = parts[0].upper()
            path = parts[1].split("?", 1)[0]
        body_bytes = b""
        sep = b"\r\n\r\n" if b"\r\n\r\n" in data else (b"\n\n" if b"\n\n" in data else None)
        if sep:
            head, body_bytes = data.split(sep, 1)
            # The body may come in a later packet (12.12.2026: a stack upload was
            # stored as 0 bytes): read up to Content-Length.
            want = 0
            for hl in head.split(b"\n"):
                if hl.lower().startswith(b"content-length:"):
                    try:
                        want = min(int(hl.split(b":", 1)[1].strip()), 65536)
                    except ValueError:
                        want = 0
            while len(body_bytes) < want:
                try:
                    chunk = client.recv(4096)
                except socket.timeout:
                    break
                if not chunk:
                    break
                body_bytes += chunk
        if path.rstrip("/") == "/health":
            _http_reply(client, "ok")
            return
        if path.rstrip("/") == "/battle":
            _http_reply(client, WORLD.snapshot())
            return
        segs = [p for p in path.split("/") if p]
        # The world host (slot 2) runs the same module, so it polls too. It is
        # not a player: never let it touch player state (unknown slots used to
        # fall back to A). It talks over the link only.
        if (len(segs) >= 3 and segs[0] == "warband" and segs[2] == "2"
                and segs[1] in ("poll", "duel", "lord", "stacks", "battlestack")):
            _http_reply(client, encode_warband_body([CMD_NONE]))
            return
        if len(segs) >= 3 and segs[0] == "warband" and segs[1] == "battle" and segs[2] == "status":
            _http_reply_json(client, battle_status_json())
            return
        if method == "POST" and len(segs) >= 3 and segs[0] == "warband" and segs[1] == "stacks":
            try:
                slot = int(segs[2])
                if slot not in (SLOT_A, SLOT_B):
                    slot = SLOT_A
            except ValueError:
                slot = SLOT_A
            store_battle_stack(slot, body_bytes)
            log_ok("stored battle stacks slot=%s bytes=%d" % (slot_name(slot), len(body_bytes)))
            _http_reply(client, "ok")
            return
        if len(segs) >= 4 and segs[0] == "warband" and segs[1] == "event":
            # Test/admin: /warband/event/<slot|all>/<type>/<data...>
            if LINK is None:
                _http_reply(client, "link off")
                return
            from urllib.parse import unquote

            data = unquote("/".join(segs[4:]))
            if segs[2] == "all":
                LINK.broadcast_event(segs[3], data)
            else:
                # 2 = the world host (LinkHub.HOST_SLOT)
                LINK.send_event({"1": 1, "2": 2}.get(segs[2], 0), segs[3], data)
            _http_reply(client, "queued")
            return
        if len(segs) >= 4 and segs[0] == "warband" and segs[1] == "presence":
            key = slot_name(1 if segs[2] == "1" else 0)
            try:
                val = int(segs[3])
            except ValueError:
                val = -1
            with WORLD._lock:
                if val in PRESENCE_NAMES:
                    WORLD.presence_override[key] = val
                else:
                    WORLD.presence_override.pop(key, None)
            log_ok("TEST presence override %s -> %s" % (key, PRESENCE_NAMES.get(val, "cleared")))
            _http_reply(client, "ok")
            return
        if len(segs) >= 3 and segs[0] == "warband" and segs[1] == "link" and segs[2] == "status":
            if LINK is None:
                _http_reply(client, "{}")
            else:
                _http_reply(client, json.dumps(LINK.status()))
            return
        x_fixed = y_fixed = n = slot = tid = 0
        parsed = False
        hours = 0
        reported = 0
        sees = -1
        parsed_lord = False
        parsed_duel = False
        duel_action = 0
        if len(segs) >= 2 and segs[0] == "warband" and segs[1] == "duel":
            try:
                if len(segs) >= 6:
                    slot = int(segs[2])
                    if slot not in (SLOT_A, SLOT_B):
                        slot = SLOT_A
                    duel_action = int(segs[3]) - COORD_BIAS
                    n = int(segs[4]) - COORD_BIAS
                    parsed_duel = True
            except ValueError:
                pass
        elif len(segs) >= 2 and segs[0] == "warband" and segs[1] == "lord":
            try:
                if len(segs) >= 6:
                    slot = int(segs[2])
                    if slot not in (SLOT_A, SLOT_B):
                        slot = SLOT_A
                    tid = int(segs[3]) - COORD_BIAS
                    x_fixed = int(segs[4]) - COORD_BIAS
                    y_fixed = int(segs[5]) - COORD_BIAS
                    parsed_lord = True
            except ValueError:
                pass
        elif len(segs) >= 2 and segs[0] == "warband" and segs[1] == "poll":
            try:
                if len(segs) >= 6:
                    slot = int(segs[2])
                    if slot not in (SLOT_A, SLOT_B):
                        slot = SLOT_A
                    x_fixed = int(segs[3]) - COORD_BIAS
                    y_fixed = int(segs[4]) - COORD_BIAS
                    n = int(segs[5])
                    if len(segs) >= 7:
                        hours = int(segs[6])
                    if len(segs) >= 8:
                        reported = int(segs[7])
                    if len(segs) >= 9:
                        sees = int(segs[8])
                    parsed = True
            except ValueError:
                pass
        log_get(f":{port}  {addr[0]}  {first}  {slot_name(slot)}  200")
        if parsed:
            WORLD.note_poll(slot, x_fixed, y_fixed, n, hours, reported, sees)
            _http_reply(client, WORLD.other_body(slot))
        elif parsed_duel:
            WORLD.note_duel(slot, duel_action, n)
            _http_reply(client, encode_warband_body([CMD_NONE]))
        elif parsed_lord:
            WORLD.note_lord(slot, tid, x_fixed, y_fixed)
            _http_reply(client, encode_warband_body([CMD_NONE]))
        else:
            _http_reply(client, encode_warband_body([CMD_NONE]))
    except Exception as exc:
        log_err(f"HTTP :{port} handler error {addr}: {exc}")
    finally:
        try:
            client.close()
        except OSError:
            pass


def serve_http_loop(sock: socket.socket, port: int, stop_event: threading.Event) -> None:
    try:
        while not stop_event.is_set():
            try:
                client, addr = sock.accept()
            except socket.timeout:
                continue
            threading.Thread(
                target=handle_http_client, args=(client, addr, port), daemon=True
            ).start()
    finally:
        sock.close()


def start_http(port: int, stop_event: threading.Event) -> threading.Thread:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("0.0.0.0", port))
    sock.listen(32)
    sock.settimeout(0.5)
    log(f"HTTP listen 0.0.0.0:{port}")
    thread = threading.Thread(
        target=serve_http_loop, args=(sock, port, stop_event), daemon=True
    )
    thread.start()
    return thread


def lan_ipv4() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def self_test_http(ports, lan_ip: str) -> None:
    import urllib.request

    for port in ports:
        for host in ("127.0.0.1", lan_ip):
            url = f"http://{host}:{port}/health"
            try:
                with urllib.request.urlopen(url, timeout=2) as resp:
                    body = resp.read().decode("ascii", errors="replace")
                log(f"Self-test OK {url} -> {body!r}")
            except Exception as exc:
                log(f"Self-test FAIL {url}: {exc}")


def try_firewall(port: int) -> None:
    cmd = (
        f'netsh advfirewall firewall add rule name="Warband Phase7 HTTP {port}" '
        f'dir=in action=allow protocol=TCP localport={port}'
    )
    try:
        os.system(cmd + " >nul 2>&1")
    except OSError:
        pass


def patch_poll_urls(lan_ip: str) -> None:
    mapping = {
        "str_rp_poll_url": f"http://{lan_ip}/warband/poll{POLL_PATH_SUFFIX}",
        "str_rp_poll_url_short": f"http://{lan_ip}/warband/poll",
        "str_rp_poll_url_lan80": f"http://{lan_ip}/warband/poll{POLL_PATH_SUFFIX}",
        "str_rp_poll_url_lan8080": f"http://{lan_ip}:8080/warband/poll{POLL_PATH_SUFFIX}",
        "str_rp_poll_url_lan27100": f"http://{lan_ip}:27100/warband/poll{POLL_PATH_SUFFIX}",
        "str_rp_poll_url_loopback": f"http://127.0.0.1:27100/warband/poll{POLL_PATH_SUFFIX}",
        "str_rp_lord_url": f"http://{lan_ip}/warband/lord{POLL_PATH_SUFFIX}",
        "str_rp_duel_url": f"http://{lan_ip}/warband/duel{POLL_PATH_SUFFIX}",
        "str_rp_duel_url_short": f"http://{lan_ip}/warband/duel",
        "str_rp_duel_url_lan80": f"http://{lan_ip}/warband/duel{POLL_PATH_SUFFIX}",
        "str_rp_duel_url_lan8080": f"http://{lan_ip}:8080/warband/duel{POLL_PATH_SUFFIX}",
        "str_rp_duel_url_loopback": f"http://127.0.0.1:27100/warband/duel{POLL_PATH_SUFFIX}",
    }
    skipped = 0
    for mod in MODULE_DIRS:
        path = mod / "strings.txt"
        if not path.is_file():
            skipped += 1
            continue
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        changed = False
        out = []
        for line in lines:
            parts = line.split(" ", 1)
            key = parts[0] if parts else ""
            if key in mapping:
                new_line = f"{key} {mapping[key]}"
                if new_line != line:
                    changed = True
                    line = new_line
            out.append(line)
        if changed:
            path.write_text("\n".join(out) + "\n", encoding="utf-8")
            log(f"Patched poll URLs in {mod.name} to {lan_ip}")
        else:
            log(f"Poll URLs already use {lan_ip} in {mod.name}")
    if skipped:
        log(f"Skipped {skipped} module(s) without strings.txt (headless server stubs OK)")


def _load_nopause():
    path = WARBAND_ROOT / "LAUNCHER_PRIME" / "mount_launcher" / "services" / "warband_nopause.py"
    if not path.is_file():
        return None
    import importlib.util

    spec = importlib.util.spec_from_file_location("warband_nopause", path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def nopause_watchdog(stop_event: threading.Event) -> None:
    log("nopause OFF — WndProc subclass was closing the games (black screen)")
    while not stop_event.wait(60):
        pass


_battle_relaunch_started = False


# PvE (12.12.2026): a player attacks a world party. The fight runs on the
# battle server like a duel, with the party's army (from the world host) on
# the other side and no second human. pve.txt in the battle cache carries the
# player slot, the party and its army for join_battle.py and the battle end.
PVE_FILE_NAME = "pve.txt"


def start_pve_battle(slot: int, kind: str, pid: str, npc_stacks: str) -> str:
    """"" when started, else why not."""
    stacks = []
    for part in str(npc_stacks).split("/"):
        bits = part.split(":")
        if len(bits) >= 2 and bits[0].isdigit() and bits[1].isdigit() and int(bits[1]) > 0:
            stacks.append((int(bits[0]), int(bits[1])))
    if not stacks:
        return "the enemy has no troops"
    with WORLD._lock:
        if WORLD.fight.get("state") != "idle":
            return "another battle is running"
        bid = int(WORLD._next_battle_id)
        WORLD._next_battle_id += 1
        WORLD.active_battle_id = bid
        req = {
            "battle_id": bid, "attacker": slot_name(slot), "defender": "npc",
            "status": STATUS_ACCEPTED, "server_host": BATTLE_HOST, "server_port": BATTLE_PORT,
            "pve": {"slot": int(slot), "kind": kind, "id": pid},
        }
        WORLD.battle_requests[bid] = req
        WORLD.fight = {"state": "accepted", "attacker": int(slot), "defender": -1,
                       "battle_id": bid, "pve": {"slot": int(slot), "kind": kind, "id": pid}}
    cache = battle_cache_dir()
    lines = ["slot=%d" % int(slot), "kind=%s" % kind, "id=%s" % pid]
    lines += ["stack=%d,%d" % s for s in stacks]
    (cache / PVE_FILE_NAME).write_text("\n".join(lines) + "\n", encoding="utf-8")
    log_ok("BATTLE %s PvE %s vs %s %s (%d troops) -> %s:%s" % (
        bid, slot_name(slot), kind, pid, sum(n for _, n in stacks), BATTLE_HOST, BATTLE_PORT))
    write_battle_connect_files(req)
    schedule_battle_relaunch()
    return ""


def write_battle_connect_files(req: Dict[str, object]) -> None:
    addr = "%s:%s\n" % (req.get("server_host") or BATTLE_HOST, req.get("server_port") or BATTLE_PORT)
    bid = str(req.get("battle_id") or 0)
    for mod in MODULE_DIRS:
        lua = mod / "lua"
        lua.mkdir(parents=True, exist_ok=True)
        (lua / "connect_addr.txt").write_text(addr, encoding="ascii")
        (lua / "battle_id.txt").write_text(bid + "\n", encoding="ascii")
        log_ok("wrote %s connect_addr=%s battle_id=%s" % (mod.name, addr.strip(), bid))


def schedule_battle_relaunch() -> None:
    """Hide campaign and run Phase 8 Native Battle, then restore campaign."""
    global _battle_relaunch_started
    if _battle_relaunch_started:
        log("battle relaunch already started")
        return
    _battle_relaunch_started = True

    def run() -> None:
        global _battle_relaunch_started
        time.sleep(2.5)
        script = PHASE7_ROOT / "join_battle.py"
        log("Accept: hide campaign, start Phase 8 Native Battle")
        rc = subprocess.call([sys.executable, str(script)], cwd=str(PHASE7_ROOT))
        if rc:
            log_err("join_battle.py exited %s" % rc)
        else:
            log_ok("Phase 8 finished, campaign restored")
        with WORLD._lock:
            WORLD.fight = {"state": "idle", "attacker": -1, "defender": -1, "battle_id": 0}
            WORLD.active_battle_id = 0
        _battle_relaunch_started = False
        send_duel_events([(SLOT_A, "closed"), (SLOT_B, "closed")])

    threading.Thread(target=run, daemon=True).start()


def run_server(args) -> int:
    enable_ansi()
    set_title("Warband Phase7 GET log")
    if os.name == "nt":
        os.system("color 0B")
    print(f"{CYAN}{BOLD}Phase 7 GET{RESET}  {GRAY}campaign challenge -> WSE2 Native Battle connect{RESET}")
    os.chdir(HERE)
    ip = lan_ipv4()
    log(f"LAN IPv4 {ip}  (WinINet often cannot use 127.0.0.1)")
    patch_poll_urls(ip)

    stop_event = threading.Event()
    threading.Thread(target=nopause_watchdog, args=(stop_event,), daemon=True).start()
    if str(PHASE7_ROOT) not in sys.path:
        sys.path.insert(0, str(PHASE7_ROOT))
    from phase7_clients import window_director_loop

    threading.Thread(target=window_director_loop, args=(stop_event,), daemon=True).start()
    bound_ports = []
    for port in (args.http_port, 8080, 80):
        try_firewall(port)
        try:
            start_http(port, stop_event)
            bound_ports.append(port)
        except OSError as exc:
            log_err(f"HTTP port {port} failed: {exc}")

    if not bound_ports:
        log_err("No HTTP port could bind. Aborting.")
        return 1

    global LINK
    from link_server import LINK_PORT_OFFSET, LinkHub, start_link_server

    link_port = args.http_port + LINK_PORT_OFFSET
    try:
        hub = LinkHub(WORLD, log_ok, log_err)
        hub.pve_battle_starter = start_pve_battle
        try_firewall(link_port)
        start_link_server(hub, link_port, stop_event)
        LINK = hub
        log_ok("Persistent client link listening on TCP %d" % link_port)
    except OSError as exc:
        log_err("Link port %d failed: %s (HTTP poll still works)" % (link_port, exc))

    self_test_http(bound_ports, ip)
    log(f"Warband A/B should GET http://{ip}/warband/poll/{{slot}}/{{x}}/{{y}}/{{n}}")
    log_ok("GET rain here. Launch Remote Player Phase7 A/B (WSE2).")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print()
    log("Shutting down")
    stop_event.set()
    time.sleep(0.4)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 7 campaign-to-battle controller")
    parser.add_argument("--server", action="store_true")
    parser.add_argument("--http-port", type=int, default=HTTP_PORT)
    parser.add_argument("--tcp-port", type=int, default=TCP_PORT)
    args = parser.parse_args()
    return run_server(args)


if __name__ == "__main__":
    sys.exit(main())
