#!/usr/bin/env python3
"""The game server: accounts, the encrypted client link, battles and world state.

Players only reach the link (link_server.py), and only after logging in. The
game still asks for its map polls and duels over HTTP, but it asks the player's
own net link, which passes them on (api_request). The HTTP port here answers
this machine only and is for the owner's tools: everything but /health needs
the key in secrets/admin.key.

  python controller.py               the server
  python controller.py --open-local  no key needed: the old one-PC test scripts

Do not use getwch(). Do not point this at Phase 4/5 live modules or Phase 6 PoC.
"""

from __future__ import annotations

import argparse
import ctypes
import hmac
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import audit
import battle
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
SECRETS_DIR = PHASE7_ROOT / "secrets"   # certificate, admin and world host keys
ADMIN_KEY = ""                          # set in run_server
OPEN_LOCAL = False
LOCATION_MANAGER = ("127.0.0.1", 8765)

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
        self.poll_count = 0
        self.last_heartbeat_at = 0.0
        self.connected = False
        self.fight = battle.idle()
        self._next_battle_id = 1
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

    def next_battle_id_locked(self) -> int:
        self._next_battle_id += 1
        return self._next_battle_id - 1

    def note_duel(self, slot: int, action: int, n: int) -> None:
        slot = int(slot)
        other = SLOT_B if slot == SLOT_A else SLOT_A
        armies = {s: saved_army(s) for s in (SLOT_A, SLOT_B)}
        accepted = None
        duel_events = []  # (slot, data): tells clients the invite is settled
        with self._lock:
            fight = self.fight
            state = fight["state"]
            if int(action) == DUEL_CHALLENGE:
                if state in (battle.GATHERING, battle.ACCEPTED):
                    msg = "FIGHT challenge from %s ignored: battle %s is on" % (slot_name(slot), fight["battle_id"])
                else:
                    self.fight = battle.new(battle.CHALLENGED, self.next_battle_id_locked(), [slot], [other])
                    msg = "BATTLE %s pending attacker=%s defender=%s n=%s host=%s:%s" % (
                        self.fight["battle_id"], slot_name(slot), slot_name(other), int(n), BATTLE_HOST, BATTLE_PORT)
            elif int(action) == DUEL_ACCEPT:
                if state != battle.CHALLENGED or slot not in fight["sides"][1]:
                    msg = f"FIGHT accept ignored from {slot_name(slot)}"
                elif not all(armies[s] for s in battle.players(fight)):
                    # The armies are the server's own record of each player.
                    self.fight = battle.idle()
                    duel_events += [(SLOT_A, "closed"), (SLOT_B, "closed")]
                    msg = "BATTLE %s cancelled: a player has no troops" % fight["battle_id"]
                else:
                    fight["armies"] = {str(s): armies[s] for s in battle.players(fight)}
                    fight["state"] = battle.ACCEPTED
                    accepted = dict(fight)
                    duel_events.append((slot, "accepted"))
                    msg = "BATTLE %s accepted by %s -> %s:%s" % (
                        fight["battle_id"], slot_name(slot), BATTLE_HOST, BATTLE_PORT)
            elif int(action) == DUEL_DECLINE:
                if state == battle.CHALLENGED and slot in battle.players(fight):
                    self.fight = battle.idle()
                    duel_events += [(SLOT_A, "closed"), (SLOT_B, "closed")]
                    msg = f"BATTLE declined by {slot_name(slot)}"
                else:
                    msg = f"FIGHT decline ignored from {slot_name(slot)}"
            else:
                msg = f"FIGHT unknown action={action} from {slot_name(slot)}"
        log_ok(msg)
        send_duel_events(duel_events)
        if accepted:
            begin_battle(accepted)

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
        if self.fight["state"] == battle.ACCEPTED and slot in battle.players(self.fight):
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
            if fight["state"] == battle.CHALLENGED and int(slot) in fight["sides"][1]:
                body_head = [CMD_FIGHT_INVITE, x_fixed, y_fixed, n]
            elif fight["state"] == battle.ACCEPTED and int(slot) in battle.players(fight):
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
                "SERVE %s -> %s (fight=%s sides=%s)"
                % (
                    slot_name(slot),
                    CMD_NAMES.get(served, served),
                    fight["state"],
                    fight["sides"],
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
            if self.fight["state"] != battle.IDLE:
                extra = "  battle=%s %s %s" % (self.fight["battle_id"], self.fight["state"], self.fight["sides"])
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


def battle_status_json(slot: int | None = None) -> str:
    """slot: the player who asks. Only who fights gets the armies, the result
    and the password of the battle server. None: the owner, who sees all."""
    cache = battle_cache_dir()
    state = "idle"
    state_path = cache / "state.txt"
    if state_path.is_file():
        state = state_path.read_text(encoding="ascii", errors="replace").strip() or "idle"
    with WORLD._lock:
        fight = dict(WORLD.fight)
    bid = int(fight["battle_id"])
    if state == "idle" and fight["state"] != battle.IDLE:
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
    # The fight is over before the last bridge has read its result.
    who = fight if fight["state"] == battle.ACCEPTED else (battle.load(cache) or fight)
    payload = {
        "state": state,
        # Who plays this battle, and on which team.
        "participants": battle.players(who),
        "teams": battle.teams(who),
        "fight_state": fight["state"],
        "battle_id": bid,
        "host": BATTLE_HOST,
        "port": BATTLE_PORT,
        "result": result,
        "last_result": last_result,
        "last_result_at": last_result_at,
        "campaign_state": campaign_state,
    }
    if slot is None or slot in payload["participants"]:
        payload["password"] = str(who.get("password") or "")
    else:
        payload.update(result="", last_result="", campaign_state="")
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


def game_request(slot: int, segs: list, body: bytes = b"") -> str | None:
    """What a player's game may ask, for the player `slot`; None: no such thing."""
    kind = segs[1] if len(segs) >= 2 and segs[0] == "warband" else ""
    if kind == "battle" and segs[2:] == ["status"]:
        return battle_status_json(slot)
    if kind == "stacks":
        store_battle_stack(slot, body)
        return "ok"
    try:
        v = [int(s) for s in segs[3:]]
    except ValueError:
        return None
    if any(abs(n) > 2 ** 31 for n in v):
        return None
    if kind == "poll" and len(v) >= 3:
        v += [0, 0, -1][len(v) - 3:]     # hours, reported, sees
        WORLD.note_poll(slot, v[0] - COORD_BIAS, v[1] - COORD_BIAS, v[2], v[3], v[4], v[5])
        return WORLD.other_body(slot)
    if kind == "duel" and len(v) >= 3:
        WORLD.note_duel(slot, v[0] - COORD_BIAS, v[1] - COORD_BIAS)
        return encode_warband_body([CMD_NONE])
    if kind == "lord" and len(v) >= 3:
        return encode_warband_body([CMD_NONE])      # the link carries the lords now
    return None


def ask_location_manager(msg: dict) -> dict:
    with socket.create_connection(LOCATION_MANAGER, timeout=90.0) as sock:
        sock.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))


def location_request(what: list) -> str | None:
    """Towns: a player may ask for one to be open and which are, nothing else."""
    if what == ["ping"] or what == ["snapshot"]:
        msg = {"cmd": what[0]}
    elif len(what) == 2 and what[0] == "ensure" and re.fullmatch(r"\w{1,64}", what[1], re.ASCII):
        msg = {"cmd": "ensure", "mp_scene": what[1]}
    else:
        return None
    try:
        return json.dumps(ask_location_manager(msg))
    except (OSError, ValueError) as exc:
        return json.dumps({"ok": False, "error": "location manager: %s" % exc})


def api_request(slot: int, method: str, path: str, body: bytes) -> tuple:
    """A request of a logged-in player's game, over the link. The player number
    in the path is ignored: it is always the one he logged in as."""
    segs = [p for p in path.split("?", 1)[0].split("/") if p]
    if segs[:2] == ["warband", "location"]:
        text = location_request(segs[2:])
    else:
        text = game_request(slot, segs, body)
    return (200, text) if text is not None else (403, "")


def allowed_local(addr, headers: Dict[str, str], port: int) -> bool:
    """The owner's tools on this machine. A web page open in a browser here
    must not get through either: it cannot know the key, and it says so in
    Host or Origin."""
    if not str(addr[0]).startswith("127.") or "origin" in headers:
        return False
    if headers.get("host", "127.0.0.1").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
        return False
    return OPEN_LOCAL or bool(ADMIN_KEY) and hmac.compare_digest(
        headers.get("x-wor-key", "").encode("utf-8"), ADMIN_KEY.encode("utf-8"))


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
        headers: Dict[str, str] = {}
        for hl in re.split(rb"\r?\n\r?\n", data, maxsplit=1)[0].split(b"\n")[1:]:
            name, _, value = hl.decode("latin-1").partition(":")
            headers[name.strip().lower()] = value.strip()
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
        segs = [p for p in path.split("/") if p]
        # The world host (slot 2) runs the same module, so it polls too. It is
        # not a player: never let it touch player state (unknown slots used to
        # fall back to A). It talks over the link only.
        if (len(segs) >= 3 and segs[0] == "warband" and segs[2] == "2"
                and segs[1] in ("poll", "duel", "lord", "stacks", "battlestack")):
            _http_reply(client, encode_warband_body([CMD_NONE]))
            return
        if not allowed_local(addr, headers, port):
            log_err("HTTP %s %s refused: no key" % (addr[0], path[:80]))
            client.sendall(b"HTTP/1.0 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return
        if path.rstrip("/") == "/battle":
            _http_reply(client, WORLD.snapshot())
            return
        if len(segs) >= 3 and segs[0] == "warband" and segs[1] == "battle" and segs[2] == "status":
            _http_reply_json(client, battle_status_json())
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
        # The one-PC test scripts let the games ask here directly.
        slot = 1 if len(segs) >= 3 and segs[2] == "1" else 0
        log_get(f":{port}  {addr[0]}  {first}  {slot_name(slot)}")
        status, text = api_request(slot, method, path, body_bytes)
        _http_reply(client, text if status == 200 else encode_warband_body([CMD_NONE]))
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
    from link_server import listen

    sock = listen("127.0.0.1", port, 32)
    sock.settimeout(0.5)
    log(f"HTTP listen 127.0.0.1:{port} (this machine only)")
    thread = threading.Thread(
        target=serve_http_loop, args=(sock, port, stop_event), daemon=True
    )
    thread.start()
    return thread


def try_firewall(port: int) -> None:
    cmd = (
        f'netsh advfirewall firewall add rule name="War Of Realms link {port}" '
        f'dir=in action=allow protocol=TCP localport={port}'
    )
    try:
        os.system(cmd + " >nul 2>&1")
    except OSError:
        pass


def patch_poll_urls() -> None:
    """--open-local: the games on this PC ask the HTTP port directly."""
    base = "http://127.0.0.1/warband/"      # Warband only connects to port 80
    mapping = {}
    for name in ("poll_url", "duel_url", "lord_url"):
        url = base + name.split("_")[0]
        for suffix in ("", "_lan80", "_lan8080", "_lan27100", "_loopback"):
            mapping["str_rp_%s%s" % (name, suffix)] = url + POLL_PATH_SUFFIX
        mapping["str_rp_%s_short" % name] = url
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
            log(f"Patched poll URLs in {mod.name}")
        else:
            log(f"Poll URLs already right in {mod.name}")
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


# PvE: a player attacks a world party. The fight runs on the battle server like
# a duel, with the party's army (from the world host) on the other side. Before
# it starts, a player close by is asked to help (HELP events): he has
# HELP_SECONDS to join, then the battle starts with whoever is in.
HELP_RANGE = 15.0      # map units between the two players
HELP_SECONDS = 20.0


def saved_army(slot: int) -> battle.Stacks:
    """The player's healthy soldiers as the server last stored them."""
    if LINK is None:
        return []
    fields = str(LINK.player_state.get(int(slot), "")).split("|")
    return battle.parse_stacks(fields[3]) if len(fields) > 3 else []


def send_help(slot: int, data: str) -> None:
    if LINK is not None:
        LINK.send_event(int(slot), "HELP", data)


def helper_for(slot: int) -> int:
    """A player who can be asked to join slot's battle, or -1."""
    friend = SLOT_B if int(slot) == SLOT_A else SLOT_A
    if LINK is None or not LINK.link_up(friend) or not saved_army(friend):
        return -1
    with WORLD._lock:
        me, st = WORLD.players[slot_name(slot)], WORLD.players[slot_name(friend)]
        if None in (me["x"], me["y"], st["x"], st["y"]):
            return -1
        if WORLD._presence_locked(slot_name(friend)) != PRESENCE_LIVE:
            return -1
        near = (me["x"] - st["x"]) ** 2 + (me["y"] - st["y"]) ** 2 <= HELP_RANGE ** 2
    return friend if near else -1


def start_pve_battle(slot: int, kind: str, pid: str, npc_stacks: str) -> str:
    """"" when started (or waiting for a helper), else why not."""
    slot = int(slot)
    stacks = battle.parse_stacks(npc_stacks)
    if not stacks:
        return "the enemy has no troops"
    army = saved_army(slot)
    if not army:
        return "you have no troops"
    friend = helper_for(slot)
    with WORLD._lock:
        if WORLD.fight["state"] != battle.IDLE:
            return "another battle is running"
        fight = battle.new(battle.GATHERING if friend >= 0 else battle.ACCEPTED, WORLD.next_battle_id_locked(),
                           [slot], [], {"kind": kind, "id": str(pid), "stacks": stacks})
        fight["armies"][str(slot)] = army
        fight["invited"] = friend
        WORLD.fight = fight
    if friend < 0:
        begin_battle(fight)
        return ""
    bid = fight["battle_id"]
    log_ok("BATTLE %s PvE %s vs %s %s: asking %s to join" % (bid, slot_name(slot), kind, pid, slot_name(friend)))
    send_help(friend, "ask|%d|%d|%d|%d" % (bid, slot, battle.count(stacks), HELP_SECONDS))
    send_help(slot, "wait|%d|%d|%d" % (bid, friend, HELP_SECONDS))
    timer = threading.Timer(HELP_SECONDS, settle_help, (bid, False))
    timer.daemon = True
    timer.start()
    return ""


def settle_help(bid: int, joined: bool) -> None:
    """The invited player answered, or his time is up: start the battle."""
    with WORLD._lock:
        fight = WORLD.fight
        if fight["state"] != battle.GATHERING or int(fight["battle_id"]) != int(bid):
            return
        friend = int(fight["invited"])
        army = saved_army(friend)
        joined = joined and bool(army)
        if joined:
            fight["sides"][0].append(friend)
            fight["armies"][str(friend)] = army
        fight["state"] = battle.ACCEPTED
    send_help(friend, "joined|%d" % bid if joined else "closed|%d" % bid)
    send_help(fight["sides"][0][0], ("joined|%d" if joined else "alone|%d") % bid)
    begin_battle(fight)


def on_help_answer(slot: int, kind: str, data: str) -> None:
    """HLPA "battle id|1 join, 0 stay out" from the invited player."""
    bid, _, answer = str(data).partition("|")
    with WORLD._lock:
        mine = WORLD.fight.get("invited") == int(slot)
    if mine and bid.isdigit():
        settle_help(int(bid), answer == "1")


def attach_link(hub) -> None:
    global LINK
    LINK = hub
    hub.pve_battle_starter = start_pve_battle
    hub.on_event("HLPA", on_help_answer)
    hub.request_handler = api_request


def begin_battle(fight: dict) -> None:
    fight["password"] = secrets.token_hex(8)     # only who fights is told
    with WORLD._lock:
        if WORLD.fight.get("battle_id") == fight["battle_id"]:
            WORLD.fight["password"] = fight["password"]     # fight may be a copy
    if LINK is not None:
        fight["totals"] = {str(s): audit.soldiers(LINK.player_state.get(s, "")) for s in battle.players(fight)}
    battle.save(battle_cache_dir(), fight)
    npc = fight["npc"]
    log_ok("BATTLE %s starts: %s vs %s -> %s:%s" % (
        fight["battle_id"], fight["sides"][0],
        "%s %s (%d troops)" % (npc["kind"], npc["id"], battle.count(npc["stacks"])) if npc else fight["sides"][1],
        BATTLE_HOST, BATTLE_PORT))
    write_battle_connect_files(fight)
    schedule_battle_relaunch()


def note_battle_losses() -> None:
    """The dead of the battle that just ended, for the check of the armies."""
    cache = battle_cache_dir()
    fight = battle.load(cache)
    path = cache / "battle_result.txt"
    if LINK is None or not fight or not path.is_file():
        return
    if path.stat().st_mtime < (cache / battle.FILE_NAME).stat().st_mtime:
        return      # an earlier battle's
    armies = battle.parse_result(path.read_text(encoding="utf-8", errors="replace"))["armies"]
    for slot in battle.players(fight):
        LINK.audit.expect_losses(slot, int((fight.get("totals") or {}).get(str(slot), 0)),
                                 sum(row[1] for row in armies.get(slot, {}).values()))


def end_battle() -> None:
    with WORLD._lock:
        WORLD.fight = battle.idle()
    # Battle over: a still-open invite/wait menu is dead now (Lua closes it).
    send_duel_events([(SLOT_A, "closed"), (SLOT_B, "closed")])


def write_battle_connect_files(fight: Dict[str, object]) -> None:
    addr = "%s:%s\n" % (BATTLE_HOST, BATTLE_PORT)
    bid = str(fight["battle_id"])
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
        _battle_relaunch_started = False
        end_battle()

    threading.Thread(target=run, daemon=True).start()


def new_key(name: str) -> str:
    """A key other programs on this machine read from secrets/, new every start."""
    from wor_tls import write_secret

    key = secrets.token_urlsafe(32)
    write_secret(SECRETS_DIR / name, key.encode("ascii"))
    return key


def server_setting(name: str, default):
    """From config.json next to start_server.bat."""
    try:
        return json.loads((WARBAND_ROOT / "config.json").read_text(encoding="utf-8")).get(name, default)
    except (OSError, ValueError, AttributeError):
        return default


def offer_invites(db, mark: str) -> None:
    """A server nobody can log in to yet: write invite codes for the players."""
    path = SECRETS_DIR / "INVITE_CODES.txt"
    if db.accounts() or (db.open_invites() and path.is_file()):
        return
    codes = [db.new_invite(mark) for _ in (SLOT_A, SLOT_B)]
    path.write_text("Invite codes, one per player. The first player to register gets character A,\n"
                    "the second character B. More codes: accounts.bat invite\n\n%s\n" % "\n".join(codes),
                    encoding="ascii")
    log_ok("No accounts yet. Invite codes for the players: %s" % path)


def run_server(args) -> int:
    global ADMIN_KEY, OPEN_LOCAL
    enable_ansi()
    set_title("War Of Realms server")
    if os.name == "nt":
        os.system("color 0B")
    print(f"{CYAN}{BOLD}War Of Realms{RESET}  {GRAY}server{RESET}")
    os.chdir(HERE)
    OPEN_LOCAL = bool(args.open_local)
    ADMIN_KEY = new_key("admin.key")
    if OPEN_LOCAL:
        log_err("--open-local: programs on this PC need no key. For tests only.")
        patch_poll_urls()

    stop_event = threading.Event()
    threading.Thread(target=nopause_watchdog, args=(stop_event,), daemon=True).start()
    if str(PHASE7_ROOT) not in sys.path:
        sys.path.insert(0, str(PHASE7_ROOT))
    from phase7_clients import window_director_loop

    threading.Thread(target=window_director_loop, args=(stop_event,), daemon=True).start()
    try:
        start_http(args.http_port, stop_event)
        if OPEN_LOCAL:
            start_http(80, stop_event)
    except OSError as exc:
        log_err(f"HTTP port {args.http_port} failed: {exc}. Is a server already running?")
        return 1

    import wor_tls
    from link_server import LINK_PORT_OFFSET, Gate, LinkHub, start_link_server
    from store import Store

    link_port = args.http_port + LINK_PORT_OFFSET
    host_module = PHASE7_ROOT / "runtime" / "Modules" / "LitdumSrcW"
    try:
        db = Store()
        tls = wor_tls.server_context(SECRETS_DIR)
        offer_invites(db, wor_tls.short_fingerprint(wor_tls.certificate_fingerprint(SECRETS_DIR)))
        prices = audit.load_prices(host_module / "item_kinds1.txt")
        hub = LinkHub(WORLD, log_ok, log_err, db, audit.Audit(str(server_setting("cheat_check", "block")), prices),
                      players_simulate=not host_module.is_dir())
        attach_link(hub)
        try_firewall(link_port)
        start_link_server(hub, link_port, stop_event, tls, Gate(db, new_key("world_host.key"), log_ok))
    except Exception as exc:  # noqa: BLE001
        log_err("The client link on port %d did not start: %r" % (link_port, exc))
        return 1
    log_ok("Players connect to TCP %d (encrypted). %d account(s), %d item prices, check: %s" % (
        link_port, len(db.accounts()), len(prices), hub.audit.mode))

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
    parser.add_argument("--open-local", action="store_true")
    parser.add_argument("--http-port", type=int, default=HTTP_PORT)
    parser.add_argument("--tcp-port", type=int, default=TCP_PORT)
    args = parser.parse_args()
    return run_server(args)


if __name__ == "__main__":
    sys.exit(main())
