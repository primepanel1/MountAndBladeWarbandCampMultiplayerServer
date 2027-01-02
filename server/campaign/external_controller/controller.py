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

import arena
import audit
import battle
import kingdom
import reach
import siege
import social
import toll
import towns
import trade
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
    HOST_SLOT,
    HTTP_PORT,
    PLAYER_SLOTS,
    POLL_PATH_SUFFIX,
    TCP_PORT,
    encode_warband_body,
    fixed_to_map,
    letter,
    slot_name,
)

WARBAND_ROOT = HERE.parents[2]
PHASE7_ROOT = HERE.parent
HOST_MODULE = PHASE7_ROOT / "runtime" / "Modules" / "LitdumSrcW"      # the world host's
MODULE_DIRS = (
    PHASE7_ROOT / "runtime" / "Modules" / "RemotePlayerPhase7A",
    PHASE7_ROOT / "runtime" / "Modules" / "RemotePlayerPhase7B",
)
BATTLE_CACHE_DIR: Path | None = None
SECRETS_DIR = PHASE7_ROOT / "secrets"   # certificate, admin and world host keys
ADMIN_KEY = ""                          # set in run_server
OPEN_LOCAL = False
LOCATION_MANAGER = ("127.0.0.1", 8765)
LOCATION_CONFIG = WARBAND_ROOT / "server/towns/manager" / "location_manager_config.json"
TIDY_SEC = 60.0                         # how often unused town servers are looked for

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
            "reported": 0, "captive": False, "presence": -1, "sees": -1}


# A client counts toward the world clock only while it is still polling.
WORLD_CLOCK_FRESH_SEC = 10.0

# Player presence, sent to the other client as reply int 6. Server-owned: a
# client only reports "on map" or "entering a location"; silence is judged here.
PRESENCE_LIVE = 0
PRESENCE_AWAY = 1        # no poll for PRESENCE_AWAY_SEC (menu, popup, alt-tab)
PRESENCE_OFFLINE = 2     # no poll for PRESENCE_OFFLINE_SEC: hide the party
PRESENCE_LOCATION = 3    # reported entering a town/castle/village scene
PRESENCE_BATTLE = 4      # in an accepted battle
PRESENCE_CAPTIVE = 5     # somebody's prisoner: no party of his own on the map
PRESENCE_NAMES = {0: "live", 1: "away", 2: "offline", 3: "location", 4: "battle", 5: "captive"}
PRESENCE_AWAY_SEC = 3.0
PRESENCE_OFFLINE_SEC = 30.0
# A location scene stops the campaign poll for as long as the player stays.
PRESENCE_LOCATION_OFFLINE_SEC = 600.0
REPORTED_LOCATION = 3
REPORTED_CAPTIVE = 5


class WorldState:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.players = {slot_name(s): _empty() for s in PLAYER_SLOTS}
        self.names: Dict[int, str] = {}          # account names, by player
        self.poll_count = 0
        self.last_heartbeat_at = 0.0
        self.connected = False
        # Every battle that is on, by its id. A player is in one at a time.
        self.fights: Dict[int, dict] = {}
        self.busy_servers: set = set()           # battle servers in use
        self.last_fight: Dict[int, dict] = {}    # player -> {fight, result, at}
        self._next_battle_id = 1
        self._last_served: Dict[int, int] = {}
        self.walks = reach.Walks(lambda slot: saved_place(slot))
        # Test only: /warband/presence/<slot>/<0..5 | -1 to clear>
        self.presence_override: Dict[str, int] = {}

    def note_poll(self, slot: int, x_fixed: int, y_fixed: int, n: int, hours: int = 0,
                  reported: int = 0, sees: int = -1, source: str = "http") -> None:
        mx, my = fixed_to_map(x_fixed, y_fixed)
        key = slot_name(slot)
        msgs = []
        with self._lock:
            st = self.players[key]
            (st["x"], st["y"]), jump = self.walks.step(int(slot), (mx, my))
            if jump:
                msgs.append("POSITION %s: his game says he is %.0f map units from where he can be; "
                            "he is followed at a rider's speed" % (key, jump))
            st["troops"] = n
            st["updated"] = time.time()
            if hours > 0:
                st["hours"] = int(hours)
            # Only the HTTP poll reports location entry; the link's state line
            # must not wipe that flag on its way into the scene. Captivity is
            # on that line only.
            if source == "http":
                st["reported"] = int(reported)
            else:
                st["captive"] = int(reported) == REPORTED_CAPTIVE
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

    def starts_again(self, slot: int) -> None:
        with self._lock:
            self.walks.start(int(slot))

    def next_battle_id_locked(self) -> int:
        self._next_battle_id += 1
        return self._next_battle_id - 1

    def name_of(self, slot: int) -> str:
        return self.names.get(int(slot)) or "Player %s" % letter(slot).upper()

    def fight_of(self, slot: int) -> dict | None:
        """The battle this player is in, or was challenged to."""
        for fight in self.fights.values():
            if int(slot) in battle.players(fight):
                return fight
        return None

    def take_server_locked(self) -> int:
        """A free battle server, or -1."""
        for k in range(battle_servers()):
            if k not in self.busy_servers:
                self.busy_servers.add(k)
                return k
        return -1

    def _drop_challenge_locked(self, fight: dict) -> list:
        self.fights.pop(int(fight["battle_id"]), None)
        return [(s, "closed") for s in battle.players(fight)]

    def _old_challenges_locked(self) -> list:
        """Nobody can block another player with a challenge he never answers."""
        events = []
        for fight in list(self.fights.values()):
            if fight["state"] == battle.CHALLENGED and time.time() - fight["made"] > CHALLENGE_SEC:
                events += self._drop_challenge_locked(fight)
        return events

    def leave_challenge_locked(self, slot: int) -> tuple:
        """(events, still busy): his open challenge ends, a real battle not."""
        events = self._old_challenges_locked()
        fight = self.fight_of(slot)
        if fight and fight["state"] == battle.CHALLENGED:
            events += self._drop_challenge_locked(fight)
            fight = None
        return events, fight is not None

    def nearest_locked(self, slot: int) -> int:
        me = self.players[slot_name(slot)]
        best, best_d = -1, 0.0
        for s in PLAYER_SLOTS:
            st = self.players[slot_name(s)]
            if s == int(slot) or st["x"] is None or self._presence_locked(slot_name(s)) in (PRESENCE_OFFLINE, PRESENCE_CAPTIVE):
                continue
            d = 0.0 if me["x"] is None else (me["x"] - st["x"]) ** 2 + (me["y"] - st["y"]) ** 2
            if best < 0 or d < best_d:
                best, best_d = s, d
        return best

    def note_duel(self, slot: int, action: int, n: int, target: int = -1) -> None:
        """target: who is challenged; -1 the nearest player."""
        slot = int(slot)
        me = slot_name(slot)
        armies = {s: saved_army(s) for s in PLAYER_SLOTS}
        accepted = None
        duel_events = []  # (slot, data): tells clients the invite is settled
        tell = ""
        no_attack = {s: ALLIES.why_no_attack(slot, s) for s in PLAYER_SLOTS if s != slot} if ALLIES else {}
        trading = {s for s in PLAYER_SLOTS if TRADES and TRADES.busy(s)}
        with self._lock:
            duel_events += self._old_challenges_locked()
            fight = self.fight_of(slot)
            if int(action) == DUEL_CHALLENGE:
                if target not in PLAYER_SLOTS:
                    target = self.nearest_locked(slot)
                theirs = self.fight_of(target)
                again = fight and theirs is fight and fight["sides"] == [[slot], [target]]
                if fight and fight["state"] != battle.CHALLENGED:
                    msg = "FIGHT challenge from %s ignored: battle %s is on" % (me, fight["battle_id"])
                elif target < 0 or target == slot:
                    msg = "FIGHT challenge from %s ignored: nobody to fight" % me
                elif no_attack.get(target):
                    tell = "[WoR] " + no_attack[target]
                    msg = "FIGHT challenge from %s ignored: allied with %s" % (me, slot_name(target))
                elif {slot, target} & trading:
                    tell = "[WoR] %s is trading." % self.name_of(target if target in trading else slot)
                    msg = "FIGHT challenge from %s ignored: a trade is on" % me
                elif again:
                    msg = "FIGHT challenge from %s to %s repeated" % (me, slot_name(target))
                    fight["made"] = time.time()
                elif theirs and theirs is not fight:
                    tell = "[WoR] %s is busy with another battle." % self.name_of(target)
                    msg = "FIGHT challenge from %s ignored: %s is busy" % (me, slot_name(target))
                else:
                    if fight:
                        duel_events += [e for e in self._drop_challenge_locked(fight) if e[0] not in (slot, target)]
                    new = battle.new(battle.CHALLENGED, self.next_battle_id_locked(), [slot], [target])
                    self.fights[new["battle_id"]] = new
                    msg = "BATTLE %s pending attacker=%s defender=%s n=%s" % (
                        new["battle_id"], me, slot_name(target), int(n))
            elif int(action) == DUEL_ACCEPT:
                if not fight or fight["state"] != battle.CHALLENGED or slot not in fight["sides"][1]:
                    msg = f"FIGHT accept ignored from {me}"
                    if not fight:
                        duel_events.append((slot, "closed"))
                elif no_attack.get(fight["sides"][0][0]):
                    duel_events += self._drop_challenge_locked(fight)
                    msg = "BATTLE %s cancelled: they are allies now" % fight["battle_id"]
                elif not all(armies[s] for s in battle.players(fight)):
                    # The armies are the server's own record of each player.
                    duel_events += self._drop_challenge_locked(fight)
                    msg = "BATTLE %s cancelled: a player has no troops" % fight["battle_id"]
                else:
                    server = self.take_server_locked()
                    if server < 0:
                        duel_events += self._drop_challenge_locked(fight)
                        tell = "[WoR] All battle servers are busy. Try again in a few minutes."
                        msg = "BATTLE %s cancelled: no free battle server" % fight["battle_id"]
                    else:
                        fight["armies"] = {str(s): armies[s] for s in battle.players(fight)}
                        fight["server"] = server
                        fight["state"] = battle.ACCEPTED
                        accepted = fight
                        duel_events.append((slot, "accepted"))
                        msg = "BATTLE %s accepted by %s" % (fight["battle_id"], me)
            elif int(action) == DUEL_DECLINE:
                if fight and fight["state"] == battle.CHALLENGED:
                    duel_events += self._drop_challenge_locked(fight)
                    msg = f"BATTLE declined by {me}"
                else:
                    msg = f"FIGHT decline ignored from {me}"
            else:
                msg = f"FIGHT unknown action={action} from {me}"
        log_ok(msg)
        if tell and LINK is not None:
            LINK.send_event(slot, "MSG", tell)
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
        slot = next(s for s in PLAYER_SLOTS if slot_name(s) == key)
        fight = self.fight_of(slot)
        if fight and fight["state"] == battle.ACCEPTED:
            return PRESENCE_BATTLE
        if int(st.get("reported") or 0) == REPORTED_LOCATION:
            return PRESENCE_LOCATION if age < PRESENCE_LOCATION_OFFLINE_SEC else PRESENCE_OFFLINE
        if age >= PRESENCE_OFFLINE_SEC:
            # The sidecar link keeps beating while the game sits in a menu, so
            # a silent but running game is "away", never "offline".
            if LINK is not None and LINK.game_alive(slot):
                return PRESENCE_CAPTIVE if st.get("captive") else PRESENCE_AWAY
            return PRESENCE_OFFLINE
        if st.get("captive"):
            return PRESENCE_CAPTIVE
        if age >= PRESENCE_AWAY_SEC:
            return PRESENCE_AWAY
        return PRESENCE_LIVE

    def link_other_lines(self, slot: int) -> list:
        """Who this player is, and the state of everyone else who has been
        here, as pushed over the persistent link."""
        msgs: list = []
        lines = ["ME|%d|%s" % (slot, self.name_of(slot))]
        with self._lock:
            hours = self._world_hours_locked()
            for s in PLAYER_SLOTS:
                st = self.players[slot_name(s)]
                if s == int(slot) or st["x"] is None:
                    continue
                pres = self._note_presence_locked(slot_name(s), msgs)
                lines.append("O|%d|%s|%d|%d|%d|%d|%d" % (
                    s, self.name_of(s), int(round(float(st["x"]) * 1000)), int(round(float(st["y"]) * 1000)),
                    int(st["troops"]), hours, pres))
        for msg in msgs:
            log_ok(msg)
        return lines

    def _note_presence_locked(self, key: str, msgs: list) -> int:
        pres = self._presence_locked(key)
        st = self.players[key]
        if pres != st.get("presence"):
            msgs.append("PRESENCE %s %s -> %s" % (
                key, PRESENCE_NAMES.get(st.get("presence"), "-"), PRESENCE_NAMES[pres]))
            st["presence"] = pres
        return pres

    def other_body(self, slot: int) -> str:
        """Head, x, y, soldiers of one other player: his opponent, or whoever
        is nearest."""
        extras = []
        with self._lock:
            fight = self.fight_of(slot) or battle.idle()
            foes = [s for side in fight["sides"] if int(slot) not in side for s in side]
            other = foes[0] if foes else self.nearest_locked(slot)
            st = self.players[slot_name(other)] if other >= 0 else _empty()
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
            elif fight["state"] == battle.ACCEPTED:
                body_head = [CMD_FIGHT_READY, x_fixed, y_fixed, n]
            # Int 5: world campaign hour (the lord channel that used to follow
            # here was never applied on the client).
            extras.append(self._world_hours_locked())
            # Int 6: the other player's presence (server-owned heartbeat).
            pres_msgs: list = []
            self._note_presence_locked(slot_name(slot), pres_msgs)
            extras.append(self._note_presence_locked(slot_name(other), pres_msgs) if other >= 0 else PRESENCE_OFFLINE)
            extras.append(other)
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
        for s in PLAYER_SLOTS:
            st, label = self.players[slot_name(s)], self.name_of(s)
            if st["x"] is not None:
                age = time.time() - float(st["updated"])
                parts.append(
                    f"[{label}] pos={st['x']:.1f},{st['y']:.1f} troops={st['troops']} h={st.get('hours', 0)} "
                    f"{PRESENCE_NAMES.get(st.get('presence'), '-')} age={age:.1f}s"
                )
        return "  ".join(parts) or "nobody has been here yet"

    def snapshot(self) -> str:
        with self._lock:
            extra = "".join("  battle=%s %s %s" % (f["battle_id"], f["state"], f["sides"])
                            for f in self.fights.values())
            return f"polls={self.poll_count}  {self._fmt_locked()}{extra}"


WORLD = WorldState()
LINK = None  # LinkHub, set in run_server
ARENA = None      # arena.Arena
DOORS = None      # reach.Doors
TRADES = TOLLS = ALLIES = SIEGES = KINGDOMS = None  # trade.Trades, toll.Tolls and so on, set with it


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


def battle_servers() -> int:
    """How many battles can run at the same time."""
    try:
        return max(1, min(MAX_BATTLE_SERVERS, int(server_setting("battle_servers", 4))))
    except (TypeError, ValueError):
        return 4


def battle_port(server: int) -> int:
    return BATTLE_PORT - int(server)      # the towns are above it


def battle_cache_dir(server: int = 0) -> Path:
    """What a battle server and the controller tell each other. Server 0's is
    also where the players' terrain reports are kept."""
    base = BATTLE_CACHE_DIR if BATTLE_CACHE_DIR is not None else PHASE7_ROOT / "runtime" / "battle_cache"
    path = base / ("server%d" % server) if server else base
    path.mkdir(parents=True, exist_ok=True)
    return path


def store_battle_stack(slot: int, body: bytes) -> None:
    key = letter(slot)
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


def fight_result(fight: dict) -> tuple:
    """(text, time) of this battle's result, ("", 0.0) while there is none."""
    cache = battle_cache_dir(fight.get("server", 0))
    try:
        path = cache / "battle_result.txt"
        at = path.stat().st_mtime
        if at >= (cache / battle.FILE_NAME).stat().st_mtime:
            return battle.surgery(fight, path.read_text(encoding="utf-8", errors="replace")), at
    except OSError:
        pass
    return "", 0.0


def battle_place(fight: dict) -> dict:
    """Where a battle that runs in the panel is, {} for one on this PC."""
    try:
        got = json.loads((battle_cache_dir(fight.get("server", 0)) / battle.WHERE_NAME).read_text(encoding="utf-8"))
        return {"address": str(got["host"]), "port": int(got["port"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def battle_status_json(slot: int | None = None) -> str:
    """slot: the player who asks; he is told about his own battle only. None:
    the owner, who sees the first one and a list of all."""
    with WORLD._lock:
        if slot is None:
            fight = next(iter(WORLD.fights.values()), None)
            last = max(WORLD.last_fight.values(), key=lambda v: v["at"], default=None)
        else:
            fight, last = WORLD.fight_of(slot), WORLD.last_fight.get(int(slot))
        fight = dict(fight) if fight else None
        running = [{k: f.get(k) for k in ("battle_id", "state", "sides", "server")} for f in WORLD.fights.values()]
    last = last or {"fight": battle.idle(), "result": "", "at": 0.0}
    who = fight or last["fight"]
    state = who["state"] if fight else battle.IDLE
    result, at, campaign_state = last["result"], last["at"], ""
    if fight and fight["state"] == battle.ACCEPTED:
        cache = battle_cache_dir(fight["server"])
        for name in ("state.txt", "campaign_state.txt"):
            try:
                text = (cache / name).read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if name == "campaign_state.txt":
                campaign_state = text
            elif text.strip() not in ("", "idle"):
                state = text.strip()
        now, now_at = fight_result(fight)
        if now:
            result, at = now, now_at
    payload = {
        "you": slot,
        "state": state,
        # Who plays this battle, and on which team.
        "participants": battle.players(who),
        "teams": battle.teams(who),
        "fight_state": fight["state"] if fight else battle.IDLE,
        "battle_id": int(who["battle_id"]),
        "host": BATTLE_HOST,
        "port": battle_port(who.get("server", 0)),
        # The daemon shows "done" for only ~2 s and a battle bridge busy
        # relaunching its client misses it, so the last result stays here with
        # its time (server clock; bridges compare it only with earlier values).
        "result": result if state == "done" else "",
        "last_result": result,
        "last_result_at": at,
        "campaign_state": campaign_state,
    }
    if slot is not None:
        # The name he joins with is his ticket. The others' are not for him.
        payload["name"] = battle.name(who, slot)
        payload["campaign_state"] = re.sub(
            r"(?m)^(human=(\d+),\d+),.*$",
            lambda m: "%s,%s" % (m[1], payload["name"] if int(m[2]) == slot else "Player"), campaign_state)
    if who.get("password"):
        payload["password"] = who["password"]
    if state == "running":
        payload.update(battle_place(who))
    if slot is None:
        payload["battles"] = running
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
        # The third number: 1 + the player who is challenged, 0 the nearest.
        WORLD.note_duel(slot, v[0] - COORD_BIAS, v[1] - COORD_BIAS, v[2] - COORD_BIAS - 1)
        return encode_warband_body([CMD_NONE])
    if kind == "lord" and len(v) >= 3:
        return encode_warband_body([CMD_NONE])      # the link carries the lords now
    return None


def ask_location_manager(msg: dict) -> dict:
    key = (SECRETS_DIR / "location_manager.key").read_text(encoding="ascii")
    msg = dict(msg, key=key)
    with socket.create_connection(LOCATION_MANAGER, timeout=90.0) as sock:
        sock.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = sock.recv(65536)
            if not chunk:
                break
            buf += chunk
    return json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))


def always_open() -> list:
    """The town servers the location manager opens at its start."""
    try:
        return list(json.loads(LOCATION_CONFIG.read_text(encoding="utf-8")).get("prewarm_mp_scenes") or [])
    except (OSError, ValueError, AttributeError, TypeError):
        return []


def location_request(slot: int, what: list) -> str | None:
    """Towns: a player may ask for the one he stands in front of to be open
    and which are, nothing else."""
    if what == ["ping"] or what == ["snapshot"]:
        try:
            return json.dumps(ask_location_manager({"cmd": what[0]}))
        except (OSError, ValueError) as exc:
            return json.dumps({"ok": False, "error": "location manager: %s" % exc})
    if len(what) != 2 or what[0] != "ensure" or not re.fullmatch(r"\w{1,64}", what[1], re.ASCII):
        return None
    scene = what[1]
    why = DOORS.why_not(slot, scene) if DOORS else "not ready"
    if not why and not DOORS.begin(slot):
        why = "one after the other"
    if why:
        log_err("TOWN %s refused for %s: %s" % (scene, slot_name(slot), why))
        return json.dumps({"ok": False, "error": why})
    opened = ""
    try:
        got = ask_location_manager({"cmd": "ensure", "mp_scene": scene, "who": slot, "keep": towns_in_use()})
        opened = scene if got.get("ok") else ""
        return json.dumps(got)
    except (OSError, ValueError) as exc:
        return json.dumps({"ok": False, "error": "location manager: %s" % exc})
    finally:
        DOORS.end(slot, opened)


def towns_in_use() -> list:
    return DOORS.in_use(lambda s: LINK is not None and LINK.link_up(s)) if DOORS else []


def tidy_towns() -> bool:
    """Close the town servers nobody has been in for a while. Not while there
    is a player of whom only his game knows where he is (this server was
    started again while he was in a town)."""
    if LINK is None or DOORS is None:
        return False
    with WORLD._lock:
        quiet = [s for s in PLAYER_SLOTS if s not in DOORS.inside and WORLD._presence_locked(slot_name(s)) != PRESENCE_LIVE]
    if any(LINK.link_up(s) for s in quiet):
        return False
    ask_location_manager({"cmd": "tidy", "keep": towns_in_use()})
    return True


def tidy_loop(stop_event: threading.Event) -> None:
    while not stop_event.wait(TIDY_SEC):
        try:
            tidy_towns()
        except (OSError, ValueError):
            pass                         # no location manager yet


# What a player's game may ask, and how. The engine itself can only GET.
METHODS = {"poll": "GET", "duel": "GET", "lord": "GET", "battle": "GET", "location": "GET", "stacks": "POST"}


def api_request(slot: int, method: str, path: str, body: bytes) -> tuple:
    """A request of a logged-in player's game, over the link. The player number
    in the path is ignored: it is always the one he logged in as."""
    segs = [p for p in path.split("?", 1)[0].split("/") if p]
    if len(segs) < 2 or segs[0] != "warband" or METHODS.get(segs[1]) != method:
        return 403, ""
    if segs[1] == "location":
        text = location_request(slot, segs[2:])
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


def player_number(text: str) -> int:
    return int(text) if text.isdigit() and int(text) in PLAYER_SLOTS else 0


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
        # The world host runs the same module, so it polls too. It is
        # not a player: never let it touch player state (unknown slots used to
        # fall back to A). It talks over the link only.
        if (len(segs) >= 3 and segs[0] == "warband" and segs[2] == str(HOST_SLOT)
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
                LINK.send_event(HOST_SLOT if segs[2] == str(HOST_SLOT) else player_number(segs[2]), segs[3], data)
            _http_reply(client, "queued")
            return
        if len(segs) >= 4 and segs[0] == "warband" and segs[1] == "presence":
            key = slot_name(player_number(segs[2]))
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
        slot = player_number(segs[2]) if len(segs) >= 3 else 0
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
    path = WARBAND_ROOT / "launcher" / "mount_launcher" / "services" / "warband_nopause.py"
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



# PvE: a player attacks a world party. The fight runs on the battle server like
# a duel, with the party's army (from the world host) on the other side. Before
# it starts, a player close by is asked to help (HELP events): he has
# HELP_SECONDS to join, then the battle starts with whoever is in.
HELP_RANGE = 15.0      # map units between the two players
HELP_SECONDS = 20.0
TRADE_RANGE = 15.0
AFTER_BATTLE_SEC = 20.0   # until then the dead may not be off the army yet
CHALLENGE_SEC = 120.0  # a duel nobody answers ends
MAX_BATTLE_SERVERS = 8


def saved_army(slot: int) -> battle.Stacks:
    """The player's healthy soldiers as the server last stored them."""
    if LINK is None:
        return []
    fields = str(LINK.player_state.get(int(slot), "")).split("|")
    return battle.parse_stacks(fields[3]) if len(fields) > 3 else []


def surgeon(slot: int) -> int:
    """His party's surgery skill, as the server last stored it."""
    return audit.party_skill(LINK.player_state.get(int(slot), ""), battle.SKILL_SURGERY) if LINK is not None else 0


def send_help(slot: int, data: str) -> None:
    if LINK is not None:
        LINK.send_event(int(slot), "HELP", data)


def helpers_for(slot: int) -> list:
    """The players close by who can be asked to join slot's battle, the nearest first."""
    if LINK is None:
        return []
    ready = [s for s in PLAYER_SLOTS if s != int(slot) and LINK.link_up(s) and saved_army(s)]
    trading = {s for s in PLAYER_SLOTS if TRADES and TRADES.busy(s)}
    with WORLD._lock:
        me = WORLD.players[slot_name(slot)]
        asked = {s for f in WORLD.fights.values() for s in f.get("invited", {})
                 if f["state"] == battle.GATHERING}
        out = []
        for s in ready:
            st = WORLD.players[slot_name(s)]
            if None in (me["x"], me["y"], st["x"], st["y"]) or s in asked or WORLD.fight_of(s):
                continue
            if WORLD._presence_locked(slot_name(s)) != PRESENCE_LIVE or s in trading:
                continue
            if near_locked(slot, s, HELP_RANGE):
                out.append(((st["x"] - me["x"]) ** 2 + (st["y"] - me["y"]) ** 2, s))
    return [s for _far, s in sorted(out)]


def near_locked(one: int, other: int, distance: float) -> bool:
    a, b = WORLD.players[slot_name(one)], WORLD.players[slot_name(other)]
    if None in (a["x"], a["y"], b["x"], b["y"]):
        return False
    return (a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2 <= distance ** 2


def why_no_trade(slot: int, other: int) -> str:
    """"" when these two can trade now. A battle or a report that is still on
    its way would change what they own behind the trade's back."""
    if other not in PLAYER_SLOTS or other == slot or LINK is None:
        return "There is nobody to trade with."
    fighting = {int(p["slot"]) for p in list(LINK.pve_pending.values())}
    with WORLD._lock:
        for s in (slot, other):
            name = WORLD.name_of(s)
            if not LINK.link_up(s) or WORLD._presence_locked(slot_name(s)) not in (PRESENCE_LIVE, PRESENCE_AWAY):
                return "%s cannot trade now." % name
            ended = WORLD.last_fight.get(s, {}).get("ended", 0.0)
            if WORLD.fight_of(s) or s in fighting or time.time() - ended < AFTER_BATTLE_SEC:
                return "%s is still busy with a battle." % name
        if not near_locked(slot, other, TRADE_RANGE):
            return "%s is too far away to trade." % WORLD.name_of(other)
    return ""


def start_pve_battle(slot: int, kind: str, pid: str, npc_stacks: str) -> str:
    """"" when started (or waiting for helpers), else why not."""
    slot = int(slot)
    stacks = battle.parse_stacks(npc_stacks)
    army = saved_army(slot)
    if not army:
        return "you have no troops"
    if TRADES and TRADES.busy(slot):
        return "you are trading"
    # A siege: the camp is asked to join, who went into the castle defends it.
    friends, inside = SIEGES.sides(slot, int(pid)) if kind == "C" else (helpers_for(slot), [])
    friends, inside = battle.fair(friends, inside)
    armies = {s: saved_army(s) for s in inside}
    if not stacks and not inside:
        if kind != "C":
            return "the enemy has no troops"
        # Nobody on the walls: the gates are open.
        LINK.send_event(HOST_SLOT, "PVA", "C|%s||1|0||%d" % (pid, slot))
        LINK.send_event(slot, "PVM", "1||0||C|%s|0|100" % pid)
        SIEGES.assault_over(int(pid), 1, [slot], [])
        return ""
    with WORLD._lock:
        inside = [s for s in inside if armies[s] and WORLD.fight_of(s) is None]
        events, busy = WORLD.leave_challenge_locked(slot)
        why = "you are already in a battle" if busy else ""
        for f in WORLD.fights.values():
            if f["npc"] and (f["npc"]["kind"], f["npc"]["id"]) == (kind, str(pid)):
                why = "another player is fighting them"
        server = -1 if why else WORLD.take_server_locked()
        if server < 0:
            why = why or "all battle servers are busy, try again in a few minutes"
        else:
            fight = battle.new(battle.GATHERING if friends else battle.ACCEPTED, WORLD.next_battle_id_locked(),
                               [slot], inside, {"kind": kind, "id": str(pid), "stacks": stacks})
            fight["armies"].update({str(slot): army}, **{str(s): armies[s] for s in inside})
            if kind == "C":
                fight["scene"] = siege.scene(int(pid))
                fight["breach"] = int(pid) in siege.NO_LADDERS
                fight["tower"] = siege.tower(int(pid))
            fight["invited"] = {s: None for s in friends}     # None: no answer yet
            fight["server"] = server
            WORLD.fights[fight["battle_id"]] = fight
    send_duel_events(events)
    if why:
        return why
    for s in inside:
        LINK.send_event(s, "MSG", "[WoR] They attack the walls! You fight with the garrison.")
    for s in PLAYER_SLOTS if kind != "C" else ():       # an ally may come without being asked
        if ALLIES and s != slot and s not in friends and LINK.link_up(s) and ALLIES.allied(slot, s):
            LINK.send_event(s, "MSG", "[WoR] Your ally %s is in a battle. Ride there to join it." % WORLD.name_of(slot))
    if not friends:
        begin_battle(fight)
        return ""
    bid = fight["battle_id"]
    log_ok("BATTLE %s PvE %s vs %s %s: asking %s to join" % (
        bid, slot_name(slot), kind, pid, ", ".join(slot_name(s) for s in friends)))
    for s in friends:
        send_help(s, "ask|%d|%d|%d|%d|%s" % (bid, slot, battle.count(stacks), HELP_SECONDS, WORLD.name_of(slot)))
    send_help(slot, "wait|%d|%d|%d|%s" % (bid, len(friends), HELP_SECONDS,
                                          ", ".join(WORLD.name_of(s) for s in friends)))
    timer = threading.Timer(HELP_SECONDS, settle_help, (bid,))
    timer.daemon = True
    timer.start()
    return ""


def start_tournament(town: int, slots: list) -> str:
    """These players fight in the arena of this town. "" or why not."""
    events = []
    with WORLD._lock:
        why = ""
        for s in slots:
            closed, busy = WORLD.leave_challenge_locked(s)
            events += closed
            why = "%s is in a battle." % WORLD.name_of(s) if busy else why
        server = -1 if why else WORLD.take_server_locked()
        if server >= 0:
            fight = battle.new(battle.ACCEPTED, WORLD.next_battle_id_locked(), slots, [])
            fight["server"] = server
            fight["scene"] = arena.scene(town)
            fight["tournament"] = {"center": town, "town": town - arena.TOWNS.start + 1,
                                   "rounds": arena.rounds(len(slots))}
            WORLD.fights[fight["battle_id"]] = fight
    send_duel_events(events)
    if server < 0:
        return why or "All battle servers are busy, try again in a few minutes."
    begin_battle(fight)
    return ""


def tournament_over(fight: dict) -> None:
    text, _at = fight_result(fight)
    if ARENA is not None:
        ARENA.over(fight["tournament"]["center"], battle.players(fight), battle.parse_result(text) if text else None)


def settle_help(bid: int) -> None:
    """Everyone asked has answered, or the time is up: start the battle."""
    with WORLD._lock:
        fight = WORLD.fights.get(int(bid))
        if not fight or fight["state"] != battle.GATHERING:
            return
        joined, out = [], []
        for s, answer in fight["invited"].items():
            army = saved_army(s) if answer and WORLD.fight_of(s) is None else []
            (joined if army else out).append(s)
            if army:
                fight["armies"][str(s)] = army
        fight["sides"][0] += joined
        fight["state"] = battle.ACCEPTED
        first = fight["sides"][0][0]
    for s in out:
        send_help(s, "closed|%d" % bid)
    for s in joined:
        send_help(s, "joined|%d" % bid)
    send_help(first, ("joined|%d" if joined else "alone|%d") % bid)
    begin_battle(fight)


def on_help_answer(slot: int, kind: str, data: str) -> None:
    """HLPA "battle id|1 join, 0 stay out" from an invited player."""
    bid, _, answer = str(data).partition("|")
    if not bid.isdigit():
        return
    with WORLD._lock:
        fight = WORLD.fights.get(int(bid))
        if not fight or fight["state"] != battle.GATHERING or int(slot) not in fight["invited"]:
            return
        fight["invited"][int(slot)] = answer == "1"
        waiting = None in fight["invited"].values()
    if not waiting:
        settle_help(int(bid))


def on_join(slot: int, kind: str, data: str) -> None:
    """JOIN "<player>": into his ally's battle against a world party, asked or
    not, also when it has begun already."""
    ally = int(data) if data.isdigit() and int(data) in PLAYER_SLOTS else -1
    if slot not in PLAYER_SLOTS or ally < 0 or ally == slot:
        return
    army = saved_army(slot)
    allied = ALLIES.allied(slot, ally)
    trading = TRADES.busy(slot)
    settle, name = 0, WORLD.name_of(ally)
    with WORLD._lock:
        fight = WORLD.fight_of(ally)
        if not allied:
            why = "%s is not your ally." % name
        elif not fight or not fight["npc"] or fight["state"] == battle.CHALLENGED or ally in fight["sides"][1]:
            why = "%s is not in a battle you can join." % name
        elif not army:
            why = "You have no soldiers who can fight."
        elif trading or WORLD.fight_of(slot):
            why = "You are busy yourself."
        elif not near_locked(slot, ally, HELP_RANGE):
            why = "You are too far away from the battle."
        elif not battle.room(fight, slot):
            why = "The battle is full."
        elif fight["state"] == battle.GATHERING:
            why = ""
            fight["invited"][slot] = True
            settle = 0 if None in fight["invited"].values() else int(fight["battle_id"])
        else:
            cache = battle_cache_dir(fight["server"])
            try:
                state = (cache / "state.txt").read_text(encoding="ascii", errors="replace").strip()
            except OSError:
                state = ""
            why = "" if state == "running" else "The battle is just starting or ending. Try again in a moment."
            if not why:
                fight["sides"][0].append(slot)
                fight["armies"][str(slot)] = army
                fight.setdefault("late", []).append(slot)
                battle.give_name(fight, slot)
                fight.setdefault("surgery", {})[str(slot)] = surgeon(slot)
                battle.save_helper(cache, fight, slot, army, audit.worn(LINK.player_state.get(slot, "")))
    if why:
        LINK.send_event(slot, "MSG", "[WoR] " + why)
        return
    log_ok("BATTLE %s: %s joins his ally %s" % (fight["battle_id"], slot_name(slot), slot_name(ally)))
    if settle:
        settle_help(settle)
    elif fight["state"] == battle.ACCEPTED:
        send_help(slot, "joined|%d" % fight["battle_id"])
        for s in fight["sides"][0]:
            if s != slot:
                LINK.send_event(s, "MSG", "[WoR] %s is coming to help you." % WORLD.name_of(slot))


def saved_place(slot: int):
    """(x, y) in a player's last save, or None: a new player."""
    fields = str(LINK.player_state.get(int(slot), "")).split("|", 2) if LINK is not None else []
    try:
        return fixed_to_map(int(fields[0]), int(fields[1]))
    except (ValueError, IndexError):
        return None


def place_of(slot: int):
    """(x, y) of a player on the map, or None."""
    with WORLD._lock:
        st = WORLD.players[slot_name(slot)]
        return None if None in (st["x"], st["y"]) else (st["x"], st["y"])


def captive(slot: int) -> bool:
    """His game says that he is a prisoner."""
    with WORLD._lock:
        return bool(WORLD.players[slot_name(slot)].get("captive"))


def in_battle(slot: int) -> bool:
    """Fighting, or his troops are on their way to a fight."""
    if LINK is not None and any(int(p["slot"]) == int(slot) for p in list(LINK.pve_pending.values())):
        return True
    with WORLD._lock:
        return WORLD.fight_of(slot) is not None


def siege_sent_troops(slot: int, request: str, result: list) -> None:
    """An assault without the player, decided by the world host."""
    _mode, kind, target = request.split("|")[:3]
    if kind == "C" and result[2] in ("P", "E"):
        SIEGES.assault_over(int(target), 1 if result[2] == "P" and result[7] == "1" else 2, [slot], [])


def faction_name(faction: int) -> str:
    names = ("Swadia", "the Vaegirs", "the Khergits", "the Nords", "the Rhodoks", "the Sarranids")
    return names[faction - 15] if 15 <= faction < 21 else "the free lands"


def attach_link(hub) -> None:
    global LINK, TRADES, TOLLS, ALLIES, SIEGES, KINGDOMS, ARENA, DOORS
    LINK = hub
    hub.place_of = place_of
    hub.on_hello.append(WORLD.starts_again)
    reach.Encounters(hub, place_of)
    DOORS = reach.Doors(place_of, reach.load_centers(HOST_MODULE / "parties.txt"), always_open())
    TRADES = trade.Trades(hub, lambda s: WORLD.name_of(s), why_no_trade)
    TOLLS = toll.Tolls(hub, lambda s: WORLD.name_of(s), captive)
    hub.take_losses = TOLLS.sent
    ALLIES = social.Alliances(hub, lambda s: WORLD.name_of(s))
    social.Chat(hub, lambda s: WORLD.name_of(s))
    hub.towns = towns.Towns(hub)
    ARENA = arena.Arena(hub, hub.towns, lambda s: WORLD.name_of(s), place_of,
                        lambda s: in_battle(s) or TRADES.busy(s), start_tournament)
    SIEGES = siege.Sieges(hub, lambda s: WORLD.name_of(s), ALLIES.allied, place_of, in_battle)
    SIEGES.upgrades = siege.load_upgrades(HOST_MODULE / "troops.txt")
    KINGDOMS = kingdom.Kingdoms(hub, lambda s: WORLD.name_of(s), SIEGES, ALLIES, faction_name,
                                lambda s: in_battle(s) or TRADES.busy(s))
    hub.on_pve_result = siege_sent_troops
    hub.on_event("JOIN", on_join)
    hub.pve_battle_starter = start_pve_battle
    hub.on_event("HLPA", on_help_answer)
    hub.request_handler = api_request


def begin_battle(fight: dict) -> None:
    fight["password"] = secrets.token_hex(8)     # only who fights is told
    for s in battle.players(fight):
        battle.give_name(fight, s)
    if LINK is not None:
        if not fight.get("tournament"):
            fight["surgery"] = {str(s): surgeon(s) for s in battle.players(fight)}
            fight["gear"] = {str(s): audit.worn(LINK.player_state.get(s, "")) for s in battle.players(fight)}
    battle.save(battle_cache_dir(fight["server"]), fight)
    npc = fight["npc"]
    log_ok("BATTLE %s starts: %s vs %s -> %s:%s" % (
        fight["battle_id"], fight["sides"][0],
        "%s %s (%d troops)" % (npc["kind"], npc["id"], battle.count(npc["stacks"])) if npc else fight["sides"][1],
        BATTLE_HOST, battle_port(fight["server"])))
    write_battle_connect_files(fight)
    schedule_battle_relaunch(fight)


def settle_battle(fight: dict) -> None:
    """What the battle that just ended costs its players."""
    text, _at = fight_result(fight)
    if TOLLS is not None and text and not fight.get("tournament"):
        TOLLS.battle(fight, battle.parse_result(text))


def end_battle(fight: dict) -> None:
    text, at = fight_result(fight)
    with WORLD._lock:
        WORLD.fights.pop(int(fight["battle_id"]), None)
        for s in battle.players(fight):
            old = WORLD.last_fight.get(s, {"result": "", "at": 0.0})
            WORLD.last_fight[s] = {"fight": fight, "result": text or old["result"], "at": at or old["at"],
                                   "ended": time.time()}
    # Battle over: a still-open invite/wait menu is dead now (Lua closes it).
    send_duel_events([(s, "closed") for s in battle.players(fight)])


def free_battle_server(fight: dict) -> None:
    """The next battle may have this server once it has tidied up."""
    server = fight["server"]
    state = battle_cache_dir(server) / "state.txt"
    end = time.time() + 15.0
    while time.time() < end:
        try:
            if state.read_text(encoding="ascii", errors="replace").strip() in ("", "idle"):
                break
        except OSError:
            break
        time.sleep(0.25)
    with WORLD._lock:
        WORLD.busy_servers.discard(server)


def write_battle_connect_files(fight: Dict[str, object]) -> None:
    addr = "%s:%s\n" % (BATTLE_HOST, battle_port(fight["server"]))
    bid = str(fight["battle_id"])
    for mod in MODULE_DIRS:
        lua = mod / "lua"
        lua.mkdir(parents=True, exist_ok=True)
        (lua / "connect_addr.txt").write_text(addr, encoding="ascii")
        (lua / "battle_id.txt").write_text(bid + "\n", encoding="ascii")
        log_ok("wrote %s connect_addr=%s battle_id=%s" % (mod.name, addr.strip(), bid))


def run_battle(fight: dict, script: Path, finish=lambda fight: None) -> None:
    """The battle from here to its end, then everything is free again."""
    try:
        time.sleep(2.5)
        rc = subprocess.call([sys.executable, str(script)], cwd=str(script.parent),
                             env=dict(os.environ, WOR_BATTLE_SERVER=str(fight["server"])))
        (log_err if rc else log_ok)("BATTLE %s: %s ended with %s" % (fight["battle_id"], script.name, rc))
        settle_battle(fight)
        finish(fight)
    except Exception as exc:  # noqa: BLE001  the next battle must still be able to start
        log_err("BATTLE %s failed: %r" % (fight["battle_id"], exc))
    finally:
        end_battle(fight)
        free_battle_server(fight)


def schedule_battle_relaunch(fight: dict) -> None:
    """Hide campaign and run Phase 8 Native Battle, then restore campaign."""
    threading.Thread(target=run_battle, args=(fight, PHASE7_ROOT / "join_battle.py"), daemon=True).start()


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
    codes = [db.new_invite(mark) for _ in PLAYER_SLOTS]
    path.write_text("Invite codes, one per player. Characters from before there were accounts go\n"
                    "to the first players who register. More codes: accounts.bat invite\n\n%s\n" % "\n".join(codes),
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
    from realm import Realm
    from store import Store

    link_port = args.http_port + LINK_PORT_OFFSET
    try:
        db = Store()
        tls = wor_tls.server_context(SECRETS_DIR)
        mark = wor_tls.certificate_fingerprint(SECRETS_DIR)
        offer_invites(db, wor_tls.short_fingerprint(mark))
        prices, amounts = audit.load_items(HOST_MODULE / "item_kinds1.txt")
        simulate = server_setting("players_simulate", False) is True
        if simulate:
            log_err("players_simulate: a player's PC decides what happens in the world. For tests only.")
        elif not HOST_MODULE.is_dir():
            log_err("There is no world host here (setup_world_host.py): the world will stand still.")
        hub = LinkHub(WORLD, log_ok, log_err, db,
                      audit.Audit(str(server_setting("cheat_check", "block")), prices, amounts),
                      players_simulate=simulate)
        attach_link(hub)
        WORLD.names.update({int(a["slot"]): str(a["name"]) for a in db.accounts() if a["slot"] is not None})
        try_firewall(link_port)
        start_link_server(hub, link_port, stop_event, tls, Gate(db, new_key("world_host.key"), log_ok,
                                                                       Realm(SECRETS_DIR, str(server_setting("server_name", "")))))
    except Exception as exc:  # noqa: BLE001
        log_err("The client link on port %d did not start: %r" % (link_port, exc))
        return 1
    threading.Thread(target=tidy_loop, args=(stop_event,), daemon=True).start()
    log_ok("This server's code, for players who ask if it is the right one: %s" % wor_tls.server_code(mark))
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
