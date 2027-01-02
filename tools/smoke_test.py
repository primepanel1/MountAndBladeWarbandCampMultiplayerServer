#!/usr/bin/env python3
"""Start the server, the world host and the clients; check they talk; stop them.

    py -3 tools/smoke_test.py              needs server\\, client_a\\ and client_b\\
    py -3 tools/smoke_test.py --watch 60   watch the running game longer
    py -3 tools/smoke_test.py --battle     also a joint battle against bandits, then a duel (~8 min)
    py -3 tools/smoke_test.py --duel       only the duel (~4 min)
    py -3 tools/smoke_test.py --leave      both close their battle window in the middle of a fight (~5 min)
    py -3 tools/smoke_test.py --lord       both beat a lord: one is captured, one escapes (~5 min)
    py -3 tools/smoke_test.py --town       player A visits a town (~3 min)
    py -3 tools/smoke_test.py --social     chat, alliance, two trades (one with the line cut), an ally
                                           joins a running battle (~7 min)
    py -3 tools/smoke_test.py --tavern     the same taverns for both; hiring, a companion, a tournament
    py -3 tools/smoke_test.py --players 3  a third game, needs client_c\\ (setup_dev.py --clients 3)
    py -3 tools/smoke_test.py --players 3 --two    two battles at the same time (~6 min)
    py -3 tools/smoke_test.py --installed D:\\WoR   test installations made with the setup file:
                                           server, player_a and player_b in D:\\WoR
    py -3 tools/smoke_test.py --quests     quests outlive a restart; a freed lord is free for all
    py -3 tools/smoke_test.py --siege      two allies take a castle, man it, and it outlives a restart (~15 min)
    py -3 tools/smoke_test.py --tournament   a tournament together: three rounds and the prize (~6 min)
    py -3 tools/smoke_test.py --kingdom    a kingdom, its wars, gold and lords; no Steam needed (~20 min)
    py -3 tools/smoke_test.py --panel --town --duel   the town and the battle in the Pterodactyl panel
                                           (panel_setup.py first)
    py -3 tools/smoke_test.py --quick --town --battle   straight there: no walking, no cheating, no duel after it
    py -3 tools/smoke_test.py --keep       leave everything running at the end

It tests the bundles, so deploy first (py -3 deploy_dual_to_bundles.py).
Do not use mouse or keyboard while the games open: the start clicks need the
window in front. It plays on a copy of the server's database, with two accounts
made for the test; the player profiles are put back afterwards.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
from datetime import datetime
from pathlib import Path

DEV = Path(__file__).resolve().parent.parent
GAME = DEV.parent
LIT = "game"
P7 = "server/campaign"
RT = P7 + "/runtime"
BATTLE_RT = "server/battle/runtime"
RECRUIT = 46      # Swadian recruit
SERGEANT = 50     # their swords kill, so a surgeon has something to do
KNIGHT = 55
VETERANS = True   # the test accounts have an army, not what a new player has
LORDS = range(261, 381)
STATUS = "http://127.0.0.1:27100/warband/link/status"
NO_WINDOW = 0x08000000
HOST = 100
SLOTS = {0: "client_a", 1: "client_b", HOST: "server"}
NAMES = {0: "client A", 1: "client B", 2: "client C", HOST: "world host"}

procs: list[tuple[str, subprocess.Popen]] = []


def say(msg: str) -> None:
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


def clients() -> list[int]:
    return [s for s in SLOTS if s != HOST]


def test_accounts() -> list[str]:
    """A copy of the world with a test player per client. Their session keys."""
    sys.path.insert(0, str(GAME / SLOTS[HOST] / P7 / "external_controller"))
    import pg_server
    import store

    os.environ.pop("WOR_DB", None)
    live, rows = GAME / SLOTS[HOST] / P7 / "pgdata", {}
    if live.is_dir():
        db = store.Store(pg_server.ensure())
        rows = db.rows()
        db.close()
    folder = LOGS / "test_database"         # without rows the server takes world_state.json over
    pg_server.stop(folder / "pgdata")
    shutil.rmtree(folder, ignore_errors=True)
    os.environ["WOR_DB"] = pg_server.ensure(folder / "pgdata", folder / "database.key", idle=60)
    db = store.Store()
    db.fill(rows)
    for acc in db.accounts():
        db.remove(acc["name"])
    accounts = [db.register(name, secrets.token_urlsafe(12), db.new_invite())
                for name in ("SmokeA", "SmokeB", "SmokeC")[:len(clients())]]
    for acc in accounts:            # not the character of who had this place
        db.save_player(acc["slot"], veteran() if VETERANS else "")
    keys = [db.new_session(acc["id"], remember=False) for acc in accounts]
    db.close()
    return keys


def veteran() -> str:
    """What a new player has is too little for the battles here. It needs a
    place on the map (beside Praven): the server calls a state without one a new
    player's, and nobody is that famous at once."""
    import audit

    f = audit.START_KNOWN.split("|")
    f[0], f[1] = "-96363", "27198"
    f[2], f[3], f[11] = "15000", "%d:24/%d:16/%d:20" % (RECRUIT, SERGEANT, KNIGHT), "2500"
    return "|".join(f)


def trust_the_server() -> None:
    """The clients send their session key only to a server they know."""
    sys.path.append(str(GAME / SLOTS[HOST] / P7 / "external_controller"))
    import wor_tls

    folder = GAME / SLOTS[HOST] / P7 / "secrets"
    wor_tls.ensure_certificate(folder)
    for slot in clients():
        path = GAME / SLOTS[slot] / "game" / "known_servers.json"
        try:
            known = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            known = {}
        known["127.0.0.1:27101"] = wor_tls.certificate_fingerprint(folder)
        path.write_text(json.dumps(known, indent=2), encoding="utf-8")


def spawn(name: str, bundle: str, script: str, *args: str) -> None:
    path = GAME / bundle / script
    log = LOGS / ("%s.log" % name.replace(" ", "_"))
    env = dict(os.environ, WOR_EMBEDDED="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    slot = next(s for s, b in SLOTS.items() if b == bundle)
    if slot != HOST:
        env.pop("WOR_DB", None)
        env["WOR_SESSION_TOKEN"] = SESSIONS[slot]
    python = GAME / bundle / "python" / "python.exe"
    if python.is_file():            # an installed copy: only its own Python, nothing else of this PC
        env["PATH"] = os.path.join(os.environ["SystemRoot"], "System32") + ";" + os.path.join(
            os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0")
        env.pop("PYTHONPATH", None)
    with log.open("wb") as f:
        procs.append((name, subprocess.Popen(
            [str(python) if python.is_file() else sys.executable, str(path), *args], cwd=path.parent, env=env, stdin=subprocess.DEVNULL,
            stdout=f, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)))


def steam_online() -> bool:
    """Without a Steam login a game leaves every battle server at once (net error 8)."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            log = Path(winreg.QueryValueEx(key, "SteamPath")[0]) / "logs" / "connection_log.txt"
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True             # cannot tell
    states = re.findall(r"\] \[(Logged On|Logged Off|Connecting|Logging On|Logging Off|Connected),", text)
    return not states or states[-1] == "Logged On"


def running(image: str) -> bool:
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                         errors="replace", creationflags=NO_WINDOW).stdout
    return image.lower() in out.lower()


def ask_server(url: str) -> dict:
    """As the server's owner: with the key the controller wrote at its start."""
    key = (GAME / SLOTS[HOST] / P7 / "secrets" / "admin.key").read_text(encoding="ascii")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"X-WoR-Key": key}), timeout=3) as r:
        return json.loads(r.read())


def server_runs() -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", 27100)) == 0


def status() -> dict:
    try:
        return ask_server(STATUS)
    except (OSError, ValueError):
        return {}


def live(st: dict, slot: int) -> bool:
    s = st.get(str(slot)) or {}
    return bool(s.get("connected") and s.get("game_alive") and s.get("st_count"))


def wait(cond, seconds: float, what: str) -> dict:
    end = time.time() + seconds
    while time.time() < end:
        st = status()
        if cond(st):
            say("ok    " + what)
            return st
        time.sleep(1)
    raise RuntimeError("%s: not within %d s" % (what, seconds))


def script_errors(since: float) -> list[str]:
    out = []
    for slot, bundle in SLOTS.items():
        for log in (GAME / bundle / RT / "rgl_log.txt", GAME / bundle / BATTLE_RT / "rgl_log.txt",
                    GAME / bundle / BATTLE_RT / "dedicated_rgl_log.txt"):
            if not log.is_file() or log.stat().st_mtime < since:
                continue
            text = log.read_text(encoding="utf-8", errors="replace")
            bad = [ln.strip()[:200] for ln in text.splitlines() if "SCRIPT ERROR" in ln.upper()]
            if bad:         # the next start of the game writes over its log
                name = "script_error_%d_%d_%s_%s" % (since, slot, log.parent.parent.name, log.name)
                (LOGS / name).write_text(text, encoding="utf-8")
            out += ["%s: %s" % (NAMES[slot], ln) for ln in bad]
    return out


PANEL = None       # with --panel: the panel's client


BATTLE_LUA = "Modules/LitdumBattle/lua/"


def panel_battle(server: int = 0):
    return [s for s in PANEL.known if s.kind == "battle"][server]


def panel_town(scene: str) -> str:
    """What the Lua of this place's server in the panel has written down."""
    server = next(s for s in PANEL.known if s.scene == scene and s.kind != "battle")
    return PANEL.read(server, "game/Modules/LocationMP/lua/poc_status.txt") or ""


def battle_file(name: str, server: int = 0) -> str:
    """A file of a battle server's Lua, here or in the panel; "" without one."""
    if PANEL:
        return PANEL.read(panel_battle(server), "game/" + BATTLE_LUA + name) or ""
    path = GAME / SLOTS[HOST] / (BATTLE_RT + str(server or "")) / BATTLE_LUA / name
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def panel_script_errors(since: float) -> list[str]:
    """Of the battles in the panel: each start of a server keeps the log before it."""
    out = []
    for server in (panel_battle(0), panel_battle(1)):
        got = json.loads(PANEL.ask("GET", "/servers/%s/files/list?directory=%%2Flogs" % server.id))
        for row in got["data"]:
            a = row["attributes"]
            if datetime.fromisoformat(a["modified_at"]).timestamp() < since:
                continue
            text = PANEL.read(server, "logs/" + a["name"]) or ""
            (LOGS / ("panel_%s_%s" % (server.port, a["name"]))).write_text(text, encoding="utf-8")
            out += ["panel %s: %s" % (server.port, ln.strip()[:200]) for ln in text.splitlines() if "SCRIPT ERROR" in ln.upper()]
    return out


def lua_dir(slot: int, runtime: str = RT) -> Path:
    return GAME / SLOTS[slot] / runtime / "Modules" / ("LitdumSrcW" if slot == HOST else "LitdumSrcA") / "lua"


def cmd(folder: Path, line: str) -> str:
    """Run one test command inside a running game (native_cmd.txt of its Lua)."""
    cid = str(time.time_ns())
    (folder / "native_cmd.txt").write_text("%s|%s\n" % (cid, line), encoding="ascii")
    out = folder / "native_out.txt"
    end = time.time() + 15
    while time.time() < end:
        time.sleep(0.3)
        try:
            text = out.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if text.startswith(cid):
            return text.split("\n", 2)[2]
    raise RuntimeError("no answer to %r in %s" % (line, folder))


def army(slot: int) -> dict:
    """{troop: healthy soldiers} as the player's own game has it."""
    text = (lua_dir(slot) / "party_stacks.txt").read_text(encoding="utf-8", errors="replace")
    return {int(t): int(n) for t, n in re.findall(r"^stack=(\d+),(\d+)", text, re.M)}


def go_to(party: str | int, *slots: int) -> None:
    """Put players next to a party. The server follows such a jump at a rider's
    speed only (reach.py, Walks): wait until it has them there too."""
    for slot in slots:
        cmd(lua_dir(slot), "op|party_relocate_near_party|0,%s,1" % party)
    began, last = time.time(), None
    while time.time() - began < 120:
        time.sleep(1.5)
        now = [status().get(str(s), {}).get("place") for s in slots]
        if now == last and None not in now:
            say("      the server has them there after %d s" % (time.time() - began))
            return
        last = now
    raise RuntimeError("the server never had players %s at party %s" % (slots, party))


def battle_status() -> dict:
    return ask_server(STATUS.replace("link", "battle"))


last_rows: dict = {}


def result_rows() -> dict:
    """{(owner, troop): (spawned, alive, dead, wounded)} of the last battle."""
    rows = {}
    for ln in battle_status()["last_result"].splitlines():
        say("      " + ln)
        if ln.startswith("army="):
            owner, _team, troop, *n = map(int, ln[5:].split(","))
            rows[owner, troop] = n
    return rows


def run_battle(before: dict, drop: tuple = (), retreat: int | None = None, look=None) -> None:
    """From the server's go to the soldiers each player has left; with drop,
    those players' battle windows are killed once the fight is on (the bridge
    opens them again; if it is everybody, the bridges go first and nobody comes
    back until the result is there); with retreat,
    that player leaves for good if it is still undecided after 75 s (nobody
    plays the two characters, so the last one standing would never fall)."""
    def lua_log() -> str:
        if not PANEL or battle_status()["state"] == "running":      # the panel's server is emptied after the battle
            seen.append(battle_file("poc_status.txt") or seen[-1])
        return seen[-1]

    seen = [""]
    at = battle_status()["last_result_at"]
    wait(lambda _st: battle_status()["state"] == "running", 40, "the battle server runs it")
    wait(lambda _st: "army spawn finished" in lua_log(), 150, "both joined and the soldiers are on the field")
    if look:
        look()
    everyone = len(drop) == len(before)
    if everyone:
        for name, p in procs:
            if name.startswith("battle bridge") and p.poll() is None:
                subprocess.run(["taskkill", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
    for slot in drop:
        log = (LOGS / ("battle_bridge_%d.log" % slot)).read_text(encoding="utf-8", errors="replace")
        pid = re.findall(r"battle client team=\d+ pid=(\d+)", log)[-1]
        subprocess.run(["taskkill", *([] if everyone else ["/F", "/T"]), "/PID", pid], capture_output=True, creationflags=NO_WINDOW)
        say("closed the battle window of " + NAMES[slot])
    if retreat is not None:
        end = time.time() + 75
        while time.time() < end and battle_status()["last_result_at"] <= at:
            time.sleep(1)
        if battle_status()["last_result_at"] <= at:
            flag = GAME / SLOTS[retreat] / BATTLE_RT / "Modules" / "LitdumBattle" / "lua" / "native_cmd.txt"
            flag.write_text("%d|retreat|\n" % time.time_ns(), encoding="ascii")
            say(NAMES[retreat] + " retreats")
    began = time.time()
    wait(lambda _st: battle_status()["last_result_at"] > at, 130 if everyone else 900, "the battle has a result")
    say("      after %d s" % (time.time() - began))
    if everyone:
        battle_helpers()
    for ln in lua_log().splitlines():
        if re.search(r"player \d+ is|now obeys|round over|round \d|siege tower|stands at entry|has no player|is back", ln):
            say("      " + ln)
    rows = result_rows()
    last_rows.clear()
    last_rows.update(rows)
    wait(lambda _st: battle_status()["fight_state"] == "idle", 60, "the battle is closed")
    want = {s: {t: n - rows.get((s, t), [0, 0, 0, 0])[2] for t, n in before[s].items()} for s in before}
    want = {s: {t: n for t, n in w.items() if n} for s, w in want.items()}
    hurt = {s: {t: rows.get((s, t), [0, 0, 0, 0])[3] for t in want[s]} for s in want}

    def fits(slot: int) -> bool:
        """The dead are gone and the wounded cannot fight; the first of them may
        be well again, and a single one is then the whole army's wounded."""
        now = army(slot)
        return all(want[slot].get(t, 0) - hurt[slot].get(t, 0) <= now.get(t, 0) <= want[slot].get(t, 0)
                   for t in {*now, *want[slot]}) and (sum(hurt[slot].values()) <= 1 or now != want[slot])

    try:
        wait(lambda _st: all(fits(s) for s in want), 25, "both players' armies match the result: %s, wounded %s" % (want, hurt))
    except RuntimeError:
        raise RuntimeError("armies %s, expected %s" % ({s: army(s) for s in want}, want)) from None


def battle_helpers() -> None:
    lit = LIT + "/"
    for slot in clients():
        spawn("stack sync %d" % slot, SLOTS[slot], lit + "start_battle_stack_sync.py")
        spawn("battle bridge %d" % slot, SLOTS[slot], lit + "start_battle_bridge.py")


def attack_together(party: str, drop: tuple = (), helper_sees: str = "") -> None:
    """With helper_sees, player B's copy of the party: both go to it first,
    because the server lets nobody attack from afar, and it does not wait."""
    before = {s: army(s) for s in (0, 1)}
    if helper_sees:
        go_to(party, 0)
        go_to(helper_sees, 1)
    for _ in range(6 if helper_sees else 1):
        if helper_sees:
            for slot, copy in ((0, party), (1, helper_sees)):
                cmd(lua_dir(slot), "op|party_relocate_near_party|0,%s,1" % copy)
            time.sleep(2)
        cmd(lua_dir(0), "pve|%s|1" % party)
        time.sleep(2)
        if battle_status()["fight_state"] != "idle":
            break
    wait(lambda _st: battle_status()["fight_state"] == "gathering", 20, "player B is asked to help")
    time.sleep(3)
    say("player B joins: " + cmd(lua_dir(1), "help|1").splitlines()[0])
    wait(lambda _st: battle_status()["participants"] == [0, 1], 15, "both are in the battle")
    run_battle(before, drop=drop)


def renown(slot: int) -> int:
    return int(stored_rows("players")[slot].split("|")[11])


def fight_together(leave: bool = False) -> None:
    """A battle against a world party; player B's window closes in the middle
    of it, with leave both do."""
    for slot, n in ((0, 20), (1, 15)):
        cmd(lua_dir(slot), "op|party_add_members|0,%d,%d" % (RECRUIT, n))
        cmd(lua_dir(slot), "op|party_add_members|0,%d,5" % SERGEANT)
    say("armies given, waiting for the server to store them")
    time.sleep(14)
    parties = [ln.split() for ln in cmd(lua_dir(0), "near").splitlines() if ln.startswith("Q")]
    known = {s: renown(s) for s in (0, 1)}
    # Enough of them to give renown, but not to win: after a defeat both players
    # sit in the captivity menu, where their map stands still.
    target = max((p for p in parties if 8 <= int(p[6]) <= 30), key=lambda p: int(p[6]), default=None)
    if not target:
        raise RuntimeError("no small party near player A: %s" % parties)
    say("player A attacks party %s with %s soldiers" % (target[2], target[6]))
    # The server lets nobody attack from afar: both go to it first, B to his own copy of it.
    seen = [ln.split() for ln in cmd(lua_dir(1), "near").splitlines() if ln.startswith(target[0] + " ")]
    if not seen:
        raise RuntimeError("player B does not see party %s" % target[0])
    attack_together(target[2], drop=(0, 1) if leave else (1,), helper_sees=seen[0][2])

    def outcome(slot: int) -> str:
        log = (lua_dir(slot) / "poc_status.txt").read_text(encoding="utf-8", errors="replace").splitlines()
        return next((ln for ln in reversed(log) if "pve battle:" in ln), "")

    for slot in (0, 1):
        wait(lambda _st, s=slot: outcome(s) != "", 15, NAMES[slot] + " got the battle's outcome")
        say("      " + outcome(slot))
    for slot in (0, 1):
        if "Battle won" in outcome(slot):
            had, more = known[slot], re.search(r"Renown: \+(\d+)", outcome(slot))
            gain = int(more[1]) if more else 0           # weak enemies give none
            wait(lambda _st, s=slot: renown(s) == had + gain, 30,
                 "the server keeps %s's renown: %d + %d" % (NAMES[slot], had, gain))


def holds(slot: int, lord: int) -> int:
    """How many times a player's own game has this lord as his prisoner."""
    return int(cmd(lua_dir(slot), "prisoners|%d" % lord).split()[1])


def lord_of(slot: int, lord: int) -> dict:
    text = cmd(lua_dir(slot), "lordstate|%d" % lord).splitlines()[0]
    return dict(re.findall(r"(\w+)=(-?\w+)", text))


def same_lord(slot: int, lord: int) -> bool:
    """Is his copy in the player's game at the world's place, with the same soldiers?"""
    a, b = lord_of(slot, lord), lord_of(HOST, lord)
    if "x" not in a or "x" not in b:
        return False
    men = [re.search(r"party \S+ (\S+)", cmd(lua_dir(s), "stacks|%d" % lord)).group(1) for s in (slot, HOST)]
    gap = max(abs(int(a[k]) - int(b[k])) for k in "xy")
    return gap < 3000 and sorted(men[0].split("/")) == sorted(men[1].split("/"))


def capture_lord(escapes: bool, skip: set) -> None:
    """Both players beat a lord. Player A attacked, so only he may end up
    with him; a lord who escapes is nobody's prisoner. B brings more men."""
    say("--- a lord who %s" % ("escapes" if escapes else "is captured"))
    cmd(lua_dir(HOST), "capt|%d" % (100 if escapes else 0))
    for slot, n in ((0, 15), (1, 30)):
        cmd(lua_dir(slot), "op|party_add_members|0,%d,%d" % (RECRUIT, n))
    for lord in LORDS:
        here, there = lord_of(HOST, lord), lord_of(0, lord)
        if lord not in skip and here["party"] != "nil" and there["party"] != "nil" and here["prisoner_of"] == "-1":
            break
    else:
        raise RuntimeError("no free lord with a party")
    skip.add(lord)
    # A small army, so that the players' recruits win.
    for op in ("party_clear|%s", "party_add_leader|%s,{0}".format(lord), "party_add_members|%s,{0},6".format(RECRUIT)):
        cmd(lua_dir(HOST), "op|" + op % here["party"])
    time.sleep(15)
    # He was without soldiers for a moment: the players' copies of him may be new.
    wait(lambda _st: lord_of(0, lord)["party"] != "nil" and lord_of(1, lord)["party"] != "nil", 30,
         "both players see lord %d" % lord)
    there, helper_sees = lord_of(0, lord), lord_of(1, lord)
    say("player A attacks lord %d (party %s)" % (lord, there["party"]))
    attack_together(there["party"], helper_sees=helper_sees["party"])
    time.sleep(12)
    state = {NAMES[s]: (lord_of(s, lord), holds(s, lord)) for s in (0, 1, HOST)}
    for name, (st, n) in state.items():
        say("      %-10s holds him %d times, prisoner_of=%s party=%s" % (name, n, st["prisoner_of"], st["party"]))
    want = [0, 0, 0] if escapes else [1, 0, 1]      # the world host keeps a captured lord for A
    if [n for _st, n in state.values()] != want:
        raise RuntimeError("lord %d is held %s times (A, B, world), expected %s" % (
            lord, [n for _st, n in state.values()], want))
    # The world gives him a new party after a while. Until it does, his copy must
    # go from both maps; after that the same copy may stand for the new one, but
    # then it must be where the world has it, with the world's soldiers.
    world = state[NAMES[HOST]][0]
    for s, old in ((0, there["party"]), (1, helper_sees["party"])):
        if state[NAMES[s]][0]["party"] != old:
            continue
        if world["party"] == "nil":
            raise RuntimeError("%s still has the beaten party %s on the map" % (NAMES[s], old))
        wait(lambda _st, s=s: same_lord(s, lord), 30, "%s shows his new party, as the world has it" % NAMES[s])
    say("ok    lord %d is where he belongs, his beaten party is gone from both maps" % lord)
    if not escapes:
        cmd(lua_dir(0), "op|party_remove_prisoners|0,%d,1" % lord)
        wait(lambda _st: lord_of(HOST, lord)["prisoner_of"] == "-1" and holds(HOST, lord) == 0, 25,
             "player A lets him go and the world frees him")


def duel() -> None:
    def act(slot: int, action: int) -> None:
        cmd(lua_dir(slot), "gv|g_rp_duel_action|%d" % action)
        cmd(lua_dir(slot), "gv|g_rp_need_duel_upload|1")
        cmd(lua_dir(slot), "script|remote_player_poll_duel|")

    for slot in (0, 1):
        cmd(lua_dir(slot), "op|party_add_members|0,%d,5" % RECRUIT)
        cmd(lua_dir(slot), "op|party_add_members|0,%d,25" % SERGEANT)
    cmd(lua_dir(0), "op|troop_raise_skill|0,10,8")       # player A is a surgeon, player B is not
    time.sleep(14)
    before = {s: army(s) for s in (0, 1)}
    act(0, 1)
    wait(lambda _st: battle_status()["fight_state"] == "challenged", 15, "player A challenges player B")
    time.sleep(4)
    act(1, 2)
    wait(lambda _st: battle_status()["teams"] == {"0": 0, "1": 1}, 15, "player B accepts, on opposite sides")
    run_battle(before, retreat=1)
    fell = {s: [sum(n[i] for (o, _t), n in last_rows.items() if o == s) for i in (2, 3)] for s in (0, 1)}
    say("fell with a surgeon: %d dead, %d wounded; without: %d dead, %d wounded" % (*fell[0], *fell[1]))


def saved_gold(slot: int) -> int:
    """What the server has stored for this player."""
    state = stored_rows("players").get(slot)
    return int(state.split("|")[2]) if state else -1


def stored_rows(table: str) -> dict:
    """The server's players or quests: number -> state."""
    import psycopg

    with psycopg.connect(os.environ["WOR_DB"], connect_timeout=10) as db:
        return dict(db.execute("SELECT slot, state FROM %s ORDER BY slot" % table).fetchall())


def cheat() -> None:
    """Player A's game suddenly has five million more: the server must refuse
    it and put the game back, after which its reports are fine again."""
    log = lua_dir(0) / "poc_status.txt"
    refused = LOGS / "controller.log"

    def count(path: Path, text: str) -> int:
        return path.read_text(encoding="utf-8", errors="replace").count(text)

    before, done = saved_gold(0), count(log, "put back by the server")
    cmd(lua_dir(0), "op|troop_add_gold|0,5000000")
    wait(lambda _st: count(log, "put back by the server") > done, 40, "the server refuses five million from nowhere")
    time.sleep(3)
    seen = count(refused, "CHECK slot 0 reject")
    time.sleep(15)
    if count(refused, "CHECK slot 0 reject") != seen or saved_gold(0) != before:
        raise RuntimeError("player A's game was not put back (gold %d, was %d)" % (saved_gold(0), before))
    say("ok    player A has his old %d gold again" % before)


def saved_states() -> list:
    return [state for slot, state in stored_rows("players").items() if slot in (0, 1)]


def goods(state: str) -> tuple:
    """Gold, soldiers and items of a player's state, without the wounded, the slots
    and the food (itm_smoked_fish to itm_butter): the party eats while the map runs."""
    f = state.split("|")
    return (int(f[2]), sorted(s.rsplit(":", 1)[0] for s in f[3].split("/")),
            sorted(i.split(":", 1)[1] for i in f[4].split("/") if ":" in i and not 110 <= int(i.split(":")[1]) < 125))


def in_game(slot: int) -> str:
    return re.search(r"^state (.*)$", cmd(lua_dir(slot), "trade|show"), re.M).group(1)


def chat() -> None:
    cmd(lua_dir(0), "chat|*|hello everybody")
    cmd(lua_dir(1), "chat|0|only for you")
    wait(lambda _st: all("SmokeA: hello everybody" in cmd(lua_dir(s), "chatlog") for s in (0, 1))
         and "SmokeB to you: only for you" in cmd(lua_dir(0), "chatlog"), 15, "chat to everybody and to one player")


def answer(slot: int, yes: bool = True) -> None:
    wait(lambda _st: "g_rp_offer_open = 2" in cmd(lua_dir(slot), "gv|g_rp_offer_open"), 15,
         NAMES[slot] + " is asked in a menu")
    cmd(lua_dir(slot), "offer|%d" % (1 if yes else 2))


def become_allies() -> None:
    cmd(lua_dir(0), "social|3|1")
    answer(1)
    seen = lambda s: cmd(lua_dir(s), "allies")            # noqa: E731
    before = seen(0)
    wait(lambda _st: all("code=3" in seen(s) for s in (0, 1)), 15, "player A and B are allies")
    time.sleep(2)
    say("      " + seen(0).splitlines()[0] + "  (was: " + before.splitlines()[0] + ")")
    cmd(lua_dir(0), "gv|g_rp_duel_target|2")
    cmd(lua_dir(0), "gv|g_rp_duel_action|1")
    cmd(lua_dir(0), "script|remote_player_poll_duel|")
    time.sleep(4)
    if battle_status()["fight_state"] != "idle":
        raise RuntimeError("an ally could be attacked")
    say("ok    an ally cannot be attacked")


def swap(cut: bool) -> None:
    """A gives gold, recruits and a sword for B's gold. With cut, A's
    connection is gone at the moment the server makes the swap."""
    cmd(lua_dir(0), "social|1|1")
    answer(1)
    show = lambda s: cmd(lua_dir(s), "trade|show")         # noqa: E731
    wait(lambda _st: all("window=true" in show(s) for s in (0, 1)), 20, "both see the trade window")
    before = [in_game(s) for s in (0, 1)]
    sword = re.search(r"(\d+):625:", before[0].split("|")[4]).group(1)
    for line in ("trade|gold|70", "trade|men|%d,4" % RECRUIT, "trade|item|" + sword):
        cmd(lua_dir(0), line)
    cmd(lua_dir(1), "trade|gold|30")
    wait(lambda _st: "view rev=" in show(1) and re.search(r"mine=30\|-\|- his=70\|%s:625:\S+\|%d:4" % (sword, RECRUIT), show(1)),
         15, "player B sees what he gets")
    cmd(lua_dir(0), "trade|agree")
    wait(lambda _st: "ok=false/true" in show(1), 15, "player B sees that A agreed")
    if cut:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(next(p for n, p in reversed(procs) if n == "net link 0").pid)],
                       capture_output=True, creationflags=NO_WINDOW)
        say("cut player A's connection")
    number = saved_states()[1].split("|")[10]
    cmd(lua_dir(1), "trade|agree")
    wait(lambda _st: saved_states()[1].split("|")[10] != number, 15, "the server makes the swap")
    after = saved_states()
    if cut:
        if goods(in_game(0)) != goods(before[0]):
            raise RuntimeError("player A's game cannot know of the swap yet")
        spawn("net link 0", SLOTS[0], LIT + "/start_net_link.py")
    wait(lambda _st: all(in_game(s).split("|")[10] == after[s].split("|")[10] for s in (0, 1)), 40,
         "both games have taken it over")
    now = [in_game(s) for s in (0, 1)]
    for s in (0, 1):
        say("      %s: gold %s -> %s, army %s -> %s" % (NAMES[s], *(v for k in (2, 3) for v in (
            before[s].split("|")[k], now[s].split("|")[k]))))
        if goods(now[s]) != goods(after[s]):
            raise RuntimeError("%s has %s, the server %s" % (NAMES[s], goods(now[s]), goods(after[s])))
    total = [(sum(int(x.split("|")[2]) for x in both), sum(int(n) for x in both for n in re.findall(
        r"\d+:(\d+):\d+", x.split("|")[3])), sorted(i for x in both for i in goods(x)[2])) for both in (before, now)]
    if total[0] != total[1] or goods(now[0])[0] != goods(before[0])[0] - 40:
        raise RuntimeError("goods were lost or doubled: %s, before %s" % (total[1], total[0]))
    say("ok    nothing is lost or doubled")


def ally_joins_late() -> None:
    """A fights alone at first: B does not answer, then joins the running battle."""
    before = {s: army(s) for s in (0, 1)}
    parties = [ln.split() for ln in cmd(lua_dir(0), "near").splitlines() if ln.startswith("Q")]
    target = min((p for p in parties if 5 <= int(p[6]) <= 40), key=lambda p: int(p[6]), default=None)
    if not target:
        raise RuntimeError("no small party near player A: %s" % parties)
    cmd(lua_dir(0), "pve|%s|1" % target[2])
    wait(lambda _st: battle_status()["fight_state"] == "gathering", 20, "player A attacks party %s, B is asked" % target[2])
    time.sleep(2)
    cmd(lua_dir(1), "help|2")
    wait(lambda _st: battle_status()["state"] == "running", 40, "the battle begins without B")
    if battle_status()["participants"] != [0]:
        raise RuntimeError("player B is in it already")
    cmd(lua_dir(1), "social|6|0")
    wait(lambda _st: battle_status()["participants"] == [0, 1], 10, "player B joins his ally's battle")
    wait(lambda _st: "is here, his army comes" in battle_file("poc_status.txt"), 90,
         "his soldiers come onto the field")
    run_battle(before)
    if not any(owner == 1 for owner, _troop in result_rows()):
        raise RuntimeError("player B's soldiers are not in the result")


def social() -> None:
    cmd(lua_dir(0), "op|party_add_members|0,%d,30" % RECRUIT)
    cmd(lua_dir(1), "op|party_add_members|0,%d,20" % RECRUIT)
    cmd(lua_dir(0), "op|troop_add_item|0,625,0")
    cmd(lua_dir(0), "op|troop_add_item|0,625,0")
    cmd(lua_dir(1), "op|troop_add_item|0,119,0")       # grain
    time.sleep(14)
    chat()
    become_allies()
    swap(cut=False)
    swap(cut=True)
    time.sleep(12)
    ally_joins_late()


def town() -> None:
    """Player A walks into a keep: its server lets him in with the password
    he got over the link, and not with another one."""
    towns = {s: GAME / SLOTS[s] / "server/towns/runtime/Modules/LocationMP/lua" for s in (0, HOST)}
    spawn("location bridge", SLOTS[0], LIT + "/start_location_bridge.py")
    ask = lua_dir(0) / "location_request.txt"
    began = time.time()
    before = panel_town("town_6_castle") if PANEL else ""
    if PANEL:
        say("      the place in the panel: %d lines in its log, the last: %s" % (
            len(before.splitlines()), (before.splitlines() or ["-"])[-1]))

    def inside() -> bool:
        if PANEL:
            text = panel_town("town_6_castle")
            return text != before and any("ded tick" in ln and " p" in ln for ln in text.splitlines()[-3:])
        log = towns[HOST] / "poc_status.txt"
        return log.is_file() and log.stat().st_mtime > began and any(
            "ded tick" in ln and " p" in ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines()[-3:])

    def dialled() -> int:
        log = towns[0] / "poc_status.txt"
        return log.read_text(encoding="utf-8", errors="replace").count("CONNECT result") if log.is_file() else 0

    def go() -> None:
        ask.write_text("active=1\nmp_scene=town_6_castle\nplayer_slot=PlayerA\nkind=castle\nspawn_profile=keep\n"
                       "instance_key=town_6_castle:1\n", encoding="ascii")

    password = towns[0] / "connect_pass.txt"
    try:
        password.unlink(missing_ok=True)
        go()
        wait(lambda _st: password.is_file(), 100, "the town is open and player A got its password")
        right = password.read_text(encoding="ascii").strip()
        say("      it is at " + (towns[0] / "connect_addr.txt").read_text(encoding="ascii").strip())
        if len(right) < 12:
            raise RuntimeError("the town has no password")
        calls, end = dialled(), time.time() + 90
        while dialled() == calls and time.time() < end:       # the bridge writes the right one again
            password.write_text("not-the-password\n", encoding="ascii")
            time.sleep(0.05)
        if dialled() == calls:
            raise RuntimeError("player A's town window never tried to connect")
        text = (towns[0] / "poc_status.txt").read_text(encoding="utf-8", errors="replace")
        asked = re.findall(r"CONNECT #\d+ via \S+ .*?addr=(\S+)", text)[-1]
        if PANEL and asked.split(":")[0] != PANEL.host:
            raise RuntimeError("player A's game looks for the town at %s" % asked)
        end = time.time() + 20
        while time.time() < end:
            if inside():
                raise RuntimeError("the town server took a wrong password")
            time.sleep(1)
        say("ok    a wrong password does not get in")
        ask.unlink(missing_ok=True)
        time.sleep(8)
        password.write_text(right + "\n", encoding="ascii")
        go()
        wait(lambda _st: inside(), 100, "the right one does")
        left = len((LOGS / "location_bridge.log").read_text(encoding="utf-8", errors="replace"))
    finally:
        ask.unlink(missing_ok=True)
    wait(lambda _st: "left location" in (LOGS / "location_bridge.log").read_text(encoding="utf-8", errors="replace")[left:],
         60, "player A left the town")


def tavern_of(slot: int, town: int) -> dict:
    """{row, left, played, mine, owners} of a town as this player's game has it."""
    out = cmd(lua_dir(slot), "town|%d" % town)
    m = re.search(r"town (\S+) left=(\d+) played=(\d+) applied=\d+ mine=(\S*) owners=(\S*)", out)
    if not m:
        raise RuntimeError("no answer about town %d: %s" % (town, out))
    return dict(zip(("row", "left", "played", "mine", "owners"), m.groups()))


def tavern() -> None:
    """The same people in every tavern; mercenaries and companions go to one
    player only; a tournament is over for who took part, not for the others."""
    def towns(slot: int) -> dict:
        rows = re.search(r"^towns (\S+)$", cmd(lua_dir(slot), "town|all"), re.M).group(1)
        return {int(r.split(",")[0]): r for r in rows.split(";")}

    wait(lambda _st: towns(HOST) == towns(0) == towns(1), 40, "both players have the people of the world host's taverns")
    rows = towns(0)
    town = max(rows, key=lambda t: int(rows[t].split(":")[1]))
    men = int(tavern_of(0, town)["left"])
    troop = tavern_of(0, town)["row"].split(",")[2]
    for s in (0, 1):
        cmd(lua_dir(s), "town|%d|hire" % town)
    wait(lambda _st: all(tavern_of(s, town)["left"] == "0" for s in (0, 1)), 15, "the mercenaries of town %d are gone" % town)
    time.sleep(2)
    hired = [re.findall(r"hired (\d+) of troop %s in town %d for" % (troop, town),
                        (lua_dir(s) / "poc_status.txt").read_text(encoding="utf-8", errors="replace"))[-1] for s in (0, 1)]
    if sorted(hired) != ["0", str(men)]:
        raise RuntimeError("%d mercenaries, but the players hired %s" % (men, hired))
    say("ok    both wanted the %d mercenaries, one got them" % men)
    who = 240
    for s in (0, 1):
        cmd(lua_dir(s), "script|recruit_troop_as_companion|%d" % who)
    wait(lambda _st: sorted(str(who) in tavern_of(s, town)["mine"] for s in (0, 1)) == [False, True], 15,
         "both recruited the same companion, one keeps him")
    games = [t for t, r in rows.items() if int(r.split(":")[0].split(",")[-1]) > 0]
    if not games:
        say("--    no tournament anywhere in this world: not tried")
        return
    cmd(lua_dir(0), "town|%d|tour" % games[0])
    wait(lambda _st: [tavern_of(s, games[0])["played"] for s in (0, 1)] == ["1", "0"], 15,
         "player A had his tournament in town %d, player B can still go" % games[0])


def quests_of(slot: int) -> dict:
    """{first word: the rest} of what this player's game tells the server about his quests."""
    text = re.search(r"^quests (.*)$", cmd(lua_dir(slot), "quests"), re.M).group(1)
    return dict(e.split(",", 1) for e in text.split(";") if "," in e)


def quests() -> None:
    """Player A's quests outlive his game; a lord he frees is free for everybody."""
    a = lua_dir(0)

    def prison(slot: int, lord: int) -> int:
        return int(lord_of(slot, lord)["prisoner_of"])

    # A beaten lord: his party is gone and he sits in a town of another faction.
    world = (lua_dir(HOST) / "link_out.txt").read_text(encoding="utf-8", errors="replace")
    owner = {int(m[1]): m[2] for m in re.finditer(r"[|;](\d+),(\d+),", re.search(r"^NC\|.*$", world, re.M).group(0))}
    lord, was = next((t, o) for t, o in ((t, lord_of(HOST, t)) for t in range(300, 340))
                     if o["prisoner_of"] == "-1" and o["party"].isdigit())
    jail = next(c for c in range(22, 44) if owner[c] != was["fac"])
    for step in ("remove_party|%s" % was["party"], "troop_set_slot|%d,10,-1" % lord,
                 "party_add_prisoners|%d,%d,1" % (jail, lord), "troop_set_slot|%d,8,%d" % (lord, jail)):
        cmd(lua_dir(HOST), "op|" + step)
    wait(lambda _st: prison(0, lord) == jail, 25, "lord %d sits in the prison of town %d" % (lord, jail))
    cmd(a, "gv|g_rp_freed_at|%d" % jail)
    cmd(a, "gv|g_rp_freed_lord|%d" % lord)
    wait(lambda _st: all(prison(s, lord) == -1 for s in SLOTS), 15, "player A let him out, and he is free in every game")

    for q, giver in ((3, 300), (34, 40)):
        cmd(a, "script|start_quest|%d,%d" % (q, giver))
    cmd(a, "op|quest_set_slot|3,1,30")
    x, y = others(1)[0]["x"], others(1)[0]["y"]
    cmd(a, "quests|p1,10,%d,%d,120:7:0,2,-1,0,looters" % (x + 9000, y + 9000))
    before = quests_of(0)
    if not {"q3", "q34", "p1"} <= set(before) or not before["p1"].endswith("looters"):
        raise RuntimeError("the quests are not saved whole: %s" % before)

    def stored() -> bool:
        state = stored_rows("quests").get(0, "")
        return "q3," in state and "looters" in state

    wait(lambda _st: stored(), 15, "the server has player A's %d quests" % sum(k[0] == "q" for k in before))
    restart(0)
    wait(lambda _st: {"q3", "q34"} <= set(quests_of(0)), 40, "player A's quests are back after a restart of his game")
    after = quests_of(0)
    quest = {k: before[k] for k in ("q3", "q34")}        # an invitation of the game's own counts its days down
    if {k: after.get(k) for k in quest} != quest or [
            v.split(",")[0:1] + v.split(",")[3:4] for k, v in after.items() if k == "p1"] != [
            v.split(",")[0:1] + v.split(",")[3:4] for k, v in before.items() if k == "p1"]:
        raise RuntimeError("the quests changed: %s\n -> %s" % (before, after))
    say("ok    text, slots and the looters' party are the same as before")


def restart(slot: int) -> None:
    """Close this player's game the way he does and start it again."""
    mine = [(n, p) for n, p in procs if n in ("client %d" % slot, "net link %d" % slot)]
    (lua_dir(slot) / "quit_to_launcher.txt").write_text("1\n", encoding="ascii")
    for _ in range(40):
        if mine[0][1].poll() is not None:
            break
        time.sleep(0.5)
    for item in mine:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(item[1].pid)], capture_output=True, creationflags=NO_WINDOW)
        procs.remove(item)
    wait(lambda st: not live(st, slot), 30, NAMES[slot] + " is gone")
    spawn("client %d" % slot, SLOTS[slot], LIT + "/start_litdum_client.py", "--no-sidecars")
    time.sleep(5)
    spawn("net link %d" % slot, SLOTS[slot], LIT + "/start_net_link.py")

    def answers(st: dict) -> bool:          # the last report of the old game still counts as "live" for a while
        try:
            return live(st, slot) and bool(cmd(lua_dir(slot), "quests"))
        except RuntimeError:
            return False

    wait(answers, 180, NAMES[slot] + " is on the map again")


CENTER = ("faction", "lord", "owner", "siege", "ready", "garrison", "defenders", "distance", "state")
PLAYERS_LAND, KINGDOM = 37, 38


def centers(slot: int) -> dict:
    """{party: {...}} of the towns and castles, as this game has them."""
    out = {}
    for ln in cmd(lua_dir(slot), "siege").splitlines():
        if ln.startswith("C "):
            c, *f = map(int, ln.split()[1:])
            out[c] = dict(zip(CENTER, f))
    return out


def reborn() -> None:
    """The server and the world host are killed and started again."""
    time.sleep(14)
    for name in ("controller", "world host"):
        item = next(i for i in procs if i[0] == name)
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(item[1].pid)], capture_output=True, creationflags=NO_WINDOW)
        procs.remove(item)
    say("the server and the world host start again")
    time.sleep(3)
    spawn("controller", SLOTS[HOST], LIT + "/external_controller/controller.py")
    wait(lambda st: bool(st), 20, "server answers")
    spawn("world host", SLOTS[HOST], LIT + "/start_world_host.py")
    time.sleep(20)
    wait(lambda st: live(st, HOST) and all(live(st, s) for s in (0, 1)), 200, "everybody is back")


def has_tower(center: int) -> bool:
    sys.path.append(str(DEV / P7 / "external_controller"))
    import siege as rules

    return rules.tower(center) > 0


def tournament() -> None:
    """Two players enter one tournament; they win its three rounds, because
    the test leaves one man of the other team in each."""
    town = 22
    if tavern_of(HOST, town)["row"].split(":")[0].split(",")[-1] == "0":
        cmd(lua_dir(HOST), "op|party_set_slot|%d,156,9" % town)
    go_to(town, 0, 1)
    time.sleep(14)
    state = GAME / SLOTS[HOST] / BATTLE_RT / "Modules" / "LitdumBattle" / "lua" / "campaign_state.txt"
    before, had, began = {s: army(s) for s in (0, 1)}, [saved_gold(s) for s in (0, 1)], time.time()
    log = lambda s: (lua_dir(s) / "poc_status.txt").read_text(encoding="utf-8", errors="replace")      # noqa: E731
    cmd(lua_dir(0), "town|%d|arena" % town)
    wait(lambda _st: "enters the tournament of" in log(1), 15, "player B hears that player A waits in the arena")
    cmd(lua_dir(1), "town|%d|arena" % town)
    wait(lambda _st: battle_status()["fight_state"] != "idle", 15, "it begins when both are in")

    def written(_st) -> bool:
        if PANEL:
            return battle_status()["state"] == "running" and "round=3" in battle_file("campaign_state.txt")
        return state.is_file() and state.stat().st_mtime > began and "round=3" in state.read_text(encoding="utf-8")

    wait(written, 60, "the battle server has the three rounds")
    text = re.sub(r"^(round=\d),1,(\d+),\d+\n(?:round=\d,1,.*\n)*", r"\1,1,\2,1\n", battle_file("campaign_state.txt"), flags=re.M)
    text = re.sub(r"^(round=\d,0,\d+),\d+$", r"\1,4", text, flags=re.M)     # nobody plays the two, their side must win alone
    if PANEL:
        for name, data in (("campaign_state.txt", text), ("reload_battle.txt", "1\n")):
            PANEL.write(panel_battle(), "game/" + BATTLE_LUA + name, data.encode("utf-8"))
    else:
        state.write_text(text, encoding="utf-8", newline="\n")
    run_battle(before)
    wait(lambda _st: all("You have won the tournament of" in log(s) for s in (0, 1)), 30, "both have won it")
    wait(lambda _st: [saved_gold(s) - had[s] for s in (0, 1)] == [200, 200], 30, "and have their 200 denars")
    wait(lambda _st: [tavern_of(s, town)["played"] for s in (0, 1)] == ["1", "1"], 15, "nobody enters it twice")


def lords_join(order) -> None:
    """Player A is king: a lord of the game joins him, in every game, and goes
    back when he is sent away."""
    cmd(lua_dir(0), "op|troop_add_gold|0,20000")
    time.sleep(14)
    order(0, "pay,20000")
    wait(lambda _st: king(1)["treasury"] >= 20000, 30, "the treasury is full")
    mine = lambda: re.findall(r"^(\d+) want=(\d+)", cmd(lua_dir(0), "king|lords"), re.M)       # noqa: E731
    asked = 0
    for lord in LORDS:
        here = lord_of(HOST, lord)
        if int(here["fac"]) >= 15 and king(0)["wars"][min(int(here["fac"]), 20) - 15] < 0:
            continue            # he would attack
        if here["party"] == "nil" or here["prisoner_of"] != "-1" or not 15 <= int(here["fac"]) <= 20:
            continue
        there = lord_of(0, lord)
        if there["party"] == "nil":
            continue
        go_to(there["party"], 0)
        order(0, "lord,%d" % lord)
        time.sleep(4)
        asked += 1
        if mine():
            break
        if asked == 15:
            break
    if not mine():
        raise RuntimeError("%d lords were asked, nobody came" % asked)
    say("      lord %d of faction %s came, %d asked" % (lord, here["fac"], asked))
    sides = lambda: [lord_of(s, lord)["fac"] for s in (0, 1, HOST)]       # noqa: E731
    wait(lambda _st: sides() == [str(KINGDOM)] * 3, 40, "he belongs to the kingdom in every game")
    time.sleep(45)
    say("      after a day: %s" % " / ".join(cmd(lua_dir(s), "king|lords").split("\n")[0] for s in (0, 1, HOST)))
    if sides() != [str(KINGDOM)] * 3:
        raise RuntimeError("he did not stay: %s" % sides())
    order(0, "unlord,%d" % lord)
    wait(lambda _st: sides() == [here["fac"]] * 3 and not mine(), 40, "sent away, he serves his old king again")


def tower_rolls(center: int) -> None:
    """The siege tower comes nearer to the wall on both players' screens."""
    import siege as rules

    ways = []
    for _ in range(3):
        row = []
        for slot in (0, 1):
            out = cmd(GAME / SLOTS[slot] / BATTLE_RT / "Modules" / "LitdumBattle" / "lua", "prop|%d|0" % rules.tower(center))
            row.append(int(re.search(r"from_start=(-?\d+)", out).group(1)))
        ways.append(row)
        time.sleep(12)
    say("      the tower is this far from the wall (cm; player A, B): %s" % ways)
    if any(a - b < 100 for one, two in zip(ways, ways[1:]) for a, b in zip(one, two)) or any(abs(a - b) > 100 for a, b in ways):
        raise RuntimeError("the siege tower does not move alike for both")


def siege() -> None:
    """Two allies take a castle; it stays the first one's in every game, also
    after the server, the world host and his own game were started again."""
    for slot, n in ((0, 80), (1, 60)):
        for troop in (50, 55):
            cmd(lua_dir(slot), "op|party_add_members|0,%d,%d" % (troop, n))
    become_allies()
    world = centers(HOST)           # chosen late: a lord's army may besiege it first
    castle = min((c for c, r in world.items() if c >= 44 and 15 <= r["faction"] <= 20 and r["state"] == 0
                  and r["defenders"] >= 10 and has_tower(c)), key=lambda c: world[c]["defenders"])
    say("--- castle %d with %d defenders" % (castle, world[castle]["defenders"]))
    go_to(castle, 0, 1)
    time.sleep(12)
    seen = lambda what, *slots: [centers(s)[castle][what] for s in slots]      # noqa: E731
    cmd(lua_dir(0), "siege|1|%d" % castle)
    wait(lambda _st: seen("siege", 0, 1) == [3, 2] and seen("state", 0, 1, HOST) == [5, 5, 5], 20,
         "player A besieges it and everybody sees that")
    cmd(lua_dir(1), "siege|2|%d" % castle)
    wait(lambda _st: seen("siege", 0, 1) == [3, 3], 15, "player B is in the camp")

    def ready(_st) -> bool:
        hour = int(re.search(r"^hour (\d+)", cmd(lua_dir(0), "siege"), re.M).group(1))
        return hour >= seen("ready", 0)[0]

    wait(ready, 400, "the ladders are ready")
    now = centers(HOST)[castle]
    if now["siege"] != 1:
        raise RuntimeError("the siege did not last: %s" % now)
    say("      %d defenders now, garrison %d" % (now["defenders"], now["garrison"]))
    before = {s: army(s) for s in (0, 1)}
    cmd(lua_dir(0), "pve|%d|1" % castle)
    wait(lambda _st: battle_status()["fight_state"] == "gathering", 20, "player B is asked to come along")
    time.sleep(3)
    cmd(lua_dir(1), "help|1")
    run_battle(before, look=lambda: tower_rolls(castle))
    wait(lambda _st: seen("owner", 0, 1, HOST) == [1, 2, 3], 30, "the castle belongs to player A")

    def everywhere(garrison: int) -> bool:
        return (seen("faction", 0, 1, HOST) == [PLAYERS_LAND] * 3 and seen("lord", 0, 1, HOST) == [0, -1, 0]
                and seen("garrison", 0, 1, HOST) == [garrison] * 3)

    wait(lambda _st: everywhere(0), 30, "in every game, and it is empty")
    had = sum(army(0).values())
    cmd(lua_dir(0), "siege|men|%d,%d,12" % (castle, next(t for t, n in army(0).items() if t in (50, 55) and n > 12)))
    wait(lambda _st: everywhere(12), 40, "his 12 soldiers guard it in every game")
    look = lambda s: tuple(centers(s)[castle][k] for k in ("faction", "garrison", "defenders", "state"))   # noqa: E731
    say("      before the restart (faction, garrison, defenders, state): %s" % (look(HOST),))
    reborn()        # the world host sorts its places some seconds after it is on the map
    wait(lambda _st: look(HOST)[:2] == (PLAYERS_LAND, 12), 30, "the world host has the castle and the garrison back")
    say("      after it: world host %s, player B %s" % (look(HOST), look(1)))
    restart(0)
    # An army of the game may besiege the weak castle by now (state 5) and kill
    # its soldiers: every game must show what the world host has.
    wait(lambda _st: seen("owner", 0, 1) == [1, 2] and seen("faction", 0, 1, HOST) == [PLAYERS_LAND] * 3
         and len(set(seen("garrison", 0, 1, HOST))) == 1, 60, "it is still his, and every game shows the same garrison")
    say("      now: %s" % (look(HOST),))
    if sum(army(0).values()) != had - 12:
        raise RuntimeError("his army has %d soldiers, expected %d" % (sum(army(0).values()), had - 12))


def king(slot: int) -> dict:
    """What this game knows of the first kingdom of the players."""
    out = cmd(lua_dir(slot), "king")
    m = re.search(r"^K 0 (\d+) ([\d,]+) (\d+) (\d+) (\S+) (.+)$", out, re.M)
    if not m:
        return {}
    return {"king": int(m[1]), "members": m[2], "treasury": int(m[3]), "tax": int(m[4]),
            "wars": [int(v) for v in m[5].split(",")], "name": m[6],
            "stand": re.search(r"stand (\S+)", out)[1]}


def take_castle() -> int:
    """Player A's soldiers take the weakest castle while he stays back: the
    world host decides that, so it works without Steam."""
    for troop in (50, 55):
        cmd(lua_dir(0), "op|party_add_members|0,%d,200" % troop)
    world = centers(HOST)
    castle = min((c for c, r in world.items() if c >= 44 and 15 <= r["faction"] <= 20 and r["state"] == 0),
                 key=lambda c: world[c]["defenders"])
    say("--- castle %d with %d defenders" % (castle, world[castle]["defenders"]))
    go_to(castle, 0)
    time.sleep(12)
    cmd(lua_dir(0), "siege|1|%d" % castle)
    wait(lambda _st: centers(0)[castle]["siege"] == 3, 20, "player A besieges it")
    for _ in range(6):
        def ready(_st) -> bool:
            out = cmd(lua_dir(0), "siege")
            return int(re.search(r"^hour (\d+)", out, re.M).group(1)) >= centers(0)[castle]["ready"]
        wait(ready, 200, "the ladders are ready")
        time.sleep(2)
        cmd(lua_dir(0), "pve|%d|2" % castle)
        end = time.time() + 25
        while time.time() < end:
            if centers(0)[castle]["owner"] == 1:
                say("ok    the castle is his")
                return castle
            time.sleep(1)
        now = centers(HOST)[castle]
        say("      not yet: %d defenders left, his army %d" % (now["defenders"], sum(army(0).values())))
        if now["siege"] == 0:
            raise RuntimeError("the siege is over, but he has no castle")
    raise RuntimeError("his soldiers did not take the castle")


def service() -> None:
    """Player B serves a kingdom of the game, by oath and on a contract; his
    new game knows it all again."""
    def stand() -> list:
        out = cmd(lua_dir(1), "king")
        return re.search(r"stand (\S+)", out)[1].split("|")

    say("      before: %s" % "|".join(stand()))
    lord = 17
    cmd(lua_dir(1), "script|player_join_faction|%d" % lord)
    cmd(lua_dir(1), "script|set_player_relation_with_faction|%d,35" % lord)
    cmd(lua_dir(1), "script|set_player_relation_with_faction|15,-20")
    cmd(lua_dir(1), "gv|player_has_homage|1")
    cmd(lua_dir(1), "gv|mercenary_service_next_renew_day|250")
    had = stand()
    if had[1:] != [str(lord), "1", "250"] or had[0].split(",")[0] != "-20" or had[0].split(",")[2] != "35":
        raise RuntimeError("he did not join: %s" % had)
    time.sleep(12)
    restart(1)
    wait(lambda _st: stand() == had, 40, "he still serves faction %d: %s" % (lord, "|".join(had)))
    time.sleep(10)
    if stand() != had:
        raise RuntimeError("it did not last: %s" % stand())


def kingdom() -> None:
    """Two players found a kingdom, make war and peace, share land and gold;
    it is all there after a restart."""
    mine = [c for c, r in centers(0).items() if r["owner"] == 1]
    castle = mine[0] if mine else take_castle()
    order = lambda slot, text: cmd(lua_dir(slot), "king|do|" + text)      # noqa: E731
    order(0, "found,3,Rivendell")
    wait(lambda _st: all(king(s).get("name") == "Rivendell" for s in (0, 1, HOST)), 20, "everybody hears of the new kingdom")
    was = 15 + king(0)["wars"].index(-40)
    say("      it is at war with faction %d, whose castle it was" % was)
    seen = lambda what, *slots: [centers(s)[castle][what] for s in slots]      # noqa: E731
    wait(lambda _st: seen("faction", 0, 1, HOST) == [KINGDOM] * 3, 40, "the castle shows the kingdom's colours")
    time.sleep(4)           # the map names new places every game hour
    names = [cmd(lua_dir(s), "siege|name|%d" % castle).split("\n")[0] for s in (0, 1, HOST)]
    if any(n.count("(Castle)") > 1 for n in names):
        raise RuntimeError("its name was changed: %s" % names)
    say("      its name: %s" % names)
    order(0, "invite,1")
    time.sleep(3)
    order(1, "yes,0")
    wait(lambda _st: all(king(s)["members"] == "0,1" for s in (0, 1, HOST)), 20, "player B is a member")
    wait(lambda _st: seen("owner", 0, 1) == [1, 2], 20, "and an ally")

    other = 15 if was != 15 else 16
    order(0, "war,%d" % other)
    wait(lambda _st: all(king(s)["wars"][other - 15] == -40 for s in (0, 1, HOST)), 20, "war on faction %d" % other)
    wait(lambda _st: all(int(king(s)["stand"].split(",")[other - 15].split("|")[0]) <= -40 for s in (0, 1)), 20,
         "it is hostile to both players")

    had = [saved_gold(s) for s in (0, 1)]
    if had[0] < 4000:
        cmd(lua_dir(0), "op|troop_add_gold|0,4000")
        time.sleep(14)
        had[0] = saved_gold(0)
    order(0, "pay,3000")
    wait(lambda _st: king(1)["treasury"] == 3000 and saved_gold(0) == had[0] - 3000, 30, "3000 denars are in the treasury, not in his purse")
    order(0, "take,500")
    wait(lambda _st: king(1)["treasury"] == 2500 and saved_gold(0) == had[0] - 2500, 30, "500 of them come back")

    had_men = seen("garrison", HOST)[0]
    cmd(lua_dir(0), "siege|men|%d,%d,12" % (castle, next(t for t, n in army(0).items() if t in (50, 55) and n > 12)))
    wait(lambda _st: seen("garrison", 0, 1, HOST) == [had_men + 12] * 3, 40, "12 more soldiers guard it in every game")
    order(0, "give,%d,1" % castle)
    wait(lambda _st: seen("owner", 0, 1) == [2, 1] and seen("lord", 0, 1, HOST) == [-1, 0, 0], 40, "the castle is player B's fief")
    reborn()
    say("      its garrison, %d before the restart: %s" % (had_men + 12, seen("garrison", 0, 1, HOST)))
    if seen("garrison", HOST) == [0]:
        raise RuntimeError("the garrison is gone")
    restart(1)
    wait(lambda _st: all(king(s).get("members") == "0,1" and king(s)["treasury"] >= 2500 for s in (0, 1, HOST)), 40,
         "the kingdom is there after the restart")
    wait(lambda _st: seen("owner", 0, 1) == [2, 1] and seen("faction", 0, 1, HOST) == [KINGDOM] * 3, 60, "with its land")
    wait(lambda _st: int(king(1)["stand"].split(",")[other - 15].split("|")[0]) <= -40, 30, "and its war")
    order(0, "peace,%d" % other)
    time.sleep(3)
    say("      too early for peace: war %s" % (king(0)["wars"][other - 15] == -40))
    lords_join(order)
    # peace is possible after 20 game days (about 12 minutes)
    last = {}

    def peace(_st) -> bool:
        now = king(1)           # player A may stand in a menu by then: nobody plays him
        if now["wars"][other - 15] == 0:
            return True
        last.update(now)
        order(0, "peace,%d" % other)
        time.sleep(5)
        return False

    wait(peace, 900, "faction %d makes peace" % other)
    wait(lambda _st: all(king(s)["wars"][other - 15] == 0 for s in (1, HOST)), 20, "and everybody knows")
    now = king(1)
    say("      treasury %d -> %d (tax comes in every week)" % (last["treasury"], now["treasury"]))
    if last["treasury"] <= 2500 or not 0 <= now["treasury"] - (last["treasury"] - 1000) <= 100:
        raise RuntimeError("no tax came in, or peace did not cost 1000 denars")
    if int(now["stand"].split(",")[other - 15]) < 0:
        raise RuntimeError("faction %d is still hostile to player B" % other)



def others(slot: int) -> dict:
    """{player: {shown, x, y, gap, name}} as this player's game draws them."""
    rows = [ln.split("|") for ln in cmd(lua_dir(slot), "others").splitlines() if ln.startswith("O|")]
    return {int(f[1]): {"shown": f[3] == "1", "x": int(f[4]), "y": int(f[5]), "gap": int(f[6]), "name": f[7]}
            for f in rows}


def everyone_sees_everyone() -> None:
    names = {s: "Smoke" + "ABC"[s] for s in clients()}
    for me in clients():
        seen = others(me)
        want = {s: n for s, n in names.items() if s != me}
        if {s: o["name"] for s, o in seen.items() if o["shown"]} != want:
            raise RuntimeError("%s shows %s, expected %s" % (NAMES[me], seen, want))
    say("ok    every game shows the other %d by name" % (len(names) - 1))


def prisoners() -> None:
    """The party of somebody's prisoner is not on the other's map. Player B
    stays free: in the captivity menu his own map would stand still."""
    for captive, what in ((1, "player A is a prisoner: gone from B's map"), (0, "free again: back on it")):
        cmd(lua_dir(0), "gv|g_player_is_captive|%d" % captive)
        wait(lambda _st, c=captive: others(1)[0]["shown"] != bool(c), 15, what)


def walk_apart(seconds: float = 40.0) -> None:
    """Everyone walks his own way; how far behind are the copies elsewhere?"""
    spots = {s: tuple(int(v) for v in (o["x"], o["y"]))
             for me in clients() for s, o in others(me).items() if s != me}
    for s, (x, y) in spots.items():
        dx, dy = ((15000, 0), (-9000, 12000), (-9000, -12000))[s]
        cmd(lua_dir(s), "walk|%d|%d" % (x + dx, y + dy))
    gaps: list = []
    logs = {me: lua_dir(me) / "link_corr.log" for me in clients()}
    old = {me: p.stat().st_size if p.is_file() else 0 for me, p in logs.items()}
    end = time.time() + seconds
    while time.time() < end:
        for me in clients():
            gaps += [o["gap"] for o in others(me).values() if o["shown"]]
        time.sleep(1)
    now = {s: (o["x"], o["y"]) for me in clients() for s, o in others(me).items()}
    moved = {s: round(((now[s][0] - x) ** 2 + (now[s][1] - y) ** 2) ** 0.5 / 1000, 1) for s, (x, y) in spots.items()}
    gaps.sort()
    say("      walked %s map units; copies are off by %.2f on average, %.2f at most (%d looks)" % (
        moved, sum(gaps) / len(gaps) / 1000, gaps[-1] / 1000, len(gaps)))
    if min(moved.values()) < 1 or gaps[len(gaps) * 9 // 10] > 3000:
        raise RuntimeError("the players' copies do not follow")
    say("ok    the copies follow the walking players")
    for me, p in logs.items():      # two seconds a line; the first and the last hold the start and the stop
        text = p.read_bytes()[old[me]:].decode("ascii", "replace") if p.is_file() else ""
        by: dict = {}
        for who, *nums in re.findall(r"WALK player=(\d+) frames=(\d+) moving=(\d+) speed=\S+ top=(\S+) stops=(\d+) back=(\d+)", text):
            by.setdefault(who, []).append([float(n) for n in nums])
        for who, rows in by.items():
            rows = rows[1:-1]
            if len(rows) < 3:
                raise RuntimeError("%s has too few walk lines for player %s" % (NAMES[me], who))
            frames, moving, _top, stops, back = (sum(c) for c in zip(*rows))
            say("      %s sees player %s move in %.1f%% of %d frames, fastest %.2f, %d stops, %d turns back" % (
                NAMES[me], who, 100 * moving / frames, frames, max(r[2] for r in rows), stops, back))
            if moving < 0.97 * frames or back:
                raise RuntimeError("the copy of player %s does not walk evenly" % who)
        if not by:
            raise RuntimeError("%s does not use the engine's own walk" % NAMES[me])
    say("ok    the copies walk evenly")
    for s, (x, y) in spots.items():             # back: only a player close by is asked to help
        cmd(lua_dir(s), "walk|%d|%d" % (x, y))
    time.sleep(28)


def two_battles() -> None:
    """B and C fight a duel while A fights bandits, each on its own server."""
    for slot in clients():
        cmd(lua_dir(slot), "op|party_add_members|0,%d,%d" % (RECRUIT, 20 if slot == 0 else 6))
    say("armies given, waiting for the server to store them")
    time.sleep(14)
    before = {s: army(s) for s in clients()}
    battles = lambda: battle_status()["battles"]            # noqa: E731
    cache = GAME / SLOTS[HOST] / LIT / "runtime" / "battle_cache"

    def duel_step(slot: int, action: int, target: int) -> None:
        cmd(lua_dir(slot), "gv|g_rp_duel_target|%d" % target)
        cmd(lua_dir(slot), "gv|g_rp_duel_action|%d" % action)
        cmd(lua_dir(slot), "gv|g_rp_need_duel_upload|1")
        cmd(lua_dir(slot), "script|remote_player_poll_duel|")

    duel_step(1, 1, 3)
    wait(lambda _st: [b["sides"] for b in battles()] == [[[1], [2]]], 15, "B challenges C, not the nearer A")
    time.sleep(4)
    duel_step(2, 2, 0)
    wait(lambda _st: battles()[0]["state"] == "accepted", 15, "C accepts")
    parties = [ln.split() for ln in cmd(lua_dir(0), "near").splitlines() if ln.startswith("Q")]
    target = next((p for p in parties if 5 <= int(p[6]) <= 30), None)
    if not target:
        raise RuntimeError("no small party near player A: %s" % parties)
    cmd(lua_dir(0), "pve|%s|1" % target[2])
    st = wait(lambda _st: len(battles()) == 2 and all(b["state"] == "accepted" for b in battles()), 25,
              "player A attacks party %s: a second battle" % target[2])
    del st
    running_now = battles()
    if len({b["server"] for b in running_now}) != 2:
        raise RuntimeError("both battles are on one server: %s" % running_now)
    folder = {b["battle_id"]: cache / ("server%d" % b["server"]) if b["server"] else cache for b in running_now}
    logs = {b["battle_id"]: b["server"] for b in running_now}

    def on_field(bid: int) -> bool:
        return "army spawn finished" in battle_file("poc_status.txt", logs[bid])

    wait(lambda _st: all(on_field(b) for b in logs), 200, "soldiers are on both battlefields")
    if len(battles()) != 2:
        raise RuntimeError("one battle was over before the other began")
    say("ok    two battles at the same time")
    time.sleep(60)
    going = {s for b in battles() for side in b["sides"] for s in side}
    for slot in sorted(going & {0, 1}):
        flag = GAME / SLOTS[slot] / BATTLE_RT / "Modules" / "LitdumBattle" / "lua" / "native_cmd.txt"
        flag.write_text("%d|retreat|\n" % time.time_ns(), encoding="ascii")
        say(NAMES[slot] + " retreats")
    wait(lambda _st: not battles(), 600, "both battles are over")
    want = {s: dict(a) for s, a in before.items()}
    for bid, path in folder.items():
        for ln in (path / "battle_result.txt").read_text(encoding="utf-8", errors="replace").splitlines():
            say("      battle %d  %s" % (bid, ln))
            if ln.startswith("army="):
                owner, _team, troop, _n, _alive, dead, _wounded = map(int, ln[5:].split(","))
                if owner in want and troop in want[owner]:
                    want[owner][troop] -= dead
    want = {s: {t: n for t, n in a.items() if n} for s, a in want.items()}
    try:
        wait(lambda _st: all(army(s) == want[s] for s in want), 40, "all three armies match the results: %s" % want)
    except RuntimeError:
        raise RuntimeError("armies %s, expected %s" % ({s: army(s) for s in want}, want)) from None


def play(watch: float, battle: bool, lord: bool, visit: bool, fight: bool, two: bool, talk: bool,
         inn: bool, tasks: bool, walls: bool, crown: bool, oath: bool, games: bool, quick: bool = False,
         leave: bool = False) -> None:
    say("starting the server")
    spawn("controller", SLOTS[HOST], LIT + "/external_controller/controller.py")
    wait(lambda st: bool(st), 20, "server answers")
    spawn("location manager", SLOTS[HOST], "server/towns/manager/start_location_manager.py")
    spawn("battle daemon", SLOTS[HOST], LIT + "/start_battle_daemon.py")
    spawn("world host", SLOTS[HOST], LIT + "/start_world_host.py")
    wait(lambda st: live(st, HOST), 180, "world host is on the map")
    for slot in clients():
        spawn("client %d" % slot, SLOTS[slot], LIT + "/start_litdum_client.py", "--no-sidecars")
        time.sleep(5)
        spawn("net link %d" % slot, SLOTS[slot], LIT + "/start_net_link.py")
        wait(lambda st: live(st, slot), 180, NAMES[slot] + " is on the map")
    first = wait(lambda st: st["npc"]["owner"] == HOST and st["npc"]["lords"]["parties"] > 50
                 and st["npc"]["centers"]["parties"] > 100, 60, "world host simulates the lords and centers")
    # A new world starts with its bandits only; the rest comes with the hours.
    wait(lambda st: st["npc"]["others"]["parties"] > 50, 40, "bandits, farmers and caravans are on the map")
    say("watching for %d s" % watch)
    time.sleep(0 if quick else watch)
    last = status()
    if not quick:
        for slot in SLOTS:
            if not live(last, slot) or last[str(slot)]["st_count"] <= first[str(slot)]["st_count"]:
                raise RuntimeError(NAMES[slot] + " stopped reporting")
        # Lords of a new world wait in their castles for their first orders; the others never stand still.
        if all(last["npc"][k]["rx"] <= first["npc"][k]["rx"] for k in ("lords", "others")):
            raise RuntimeError("the map parties stopped moving")
        everyone_sees_everyone()
        walk_apart()
        cheat()
    if inn:
        tavern()
    if tasks:
        quests()
    if visit:
        town()
    if battle or lord or fight or two or talk or walls or games or leave:
        battle_helpers()
    if games:
        tournament()
    if walls:
        siege()
    if crown:
        kingdom()
    if oath:
        service()
    if lord:
        used: set = set()
        for escapes in (False, True):
            capture_lord(escapes, used)
    if battle:
        fight_together()
    if battle and any("Battle lost" in (lua_dir(s) / "poc_status.txt").read_text(encoding="utf-8", errors="replace")
                      for s in (0, 1)):
        raise RuntimeError("the players lost the battle and are captives now: no duel possible, run it again")
    if fight or battle and not quick:
        duel()
    if two:
        two_battles()
    if talk:
        time.sleep(25 if battle or lord or fight or two else 0)     # no trade right after a battle
        social()
    if leave:               # last: after it both are captives
        prisoners()
        fight_together(leave=True)
    say("ok    all keep reporting (world hour %s -> %s)" % (first["world_hours"], last["world_hours"]))


def stop() -> None:
    # Let the client launchers close their game themselves: they also put the loading screens back.
    games = [(n, p) for n, p in procs if n.startswith("client") and p.poll() is None]
    for name, _p in games:
        slot = int(name[-1])
        flag = GAME / SLOTS[slot] / RT / "Modules" / "LitdumSrcA" / "lua" / "quit_to_launcher.txt"
        if flag.parent.is_dir():
            flag.write_text("1\n", encoding="ascii")
    end = time.time() + 15
    while time.time() < end and any(p.poll() is None for _n, p in games):
        time.sleep(0.5)
    for _name, p in reversed(procs):
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
    time.sleep(2)


def main() -> int:
    global LOGS, SESSIONS, PANEL
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", type=float, default=30)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--battle", action="store_true")
    ap.add_argument("--duel", action="store_true")
    ap.add_argument("--leave", action="store_true")
    ap.add_argument("--lord", action="store_true")
    ap.add_argument("--town", action="store_true")
    ap.add_argument("--players", type=int, choices=(2, 3), default=2)
    ap.add_argument("--two", action="store_true")
    ap.add_argument("--social", action="store_true")
    ap.add_argument("--tavern", action="store_true")
    ap.add_argument("--quests", action="store_true")
    ap.add_argument("--siege", action="store_true")
    ap.add_argument("--kingdom", action="store_true")
    ap.add_argument("--service", action="store_true")
    ap.add_argument("--tournament", action="store_true")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--panel", action="store_true")
    ap.add_argument("--installed", type=Path)
    args = ap.parse_args()
    if args.installed:
        home = args.installed.resolve()
        SLOTS.update({0: str(home / "player_a"), 1: str(home / "player_b"), HOST: str(home / "server")})
        for slot in clients():      # two on one PC, see server_access.client_copy
            (Path(SLOTS[slot]) / LIT / "client_copy.txt").write_text("%d\n" % slot, encoding="ascii")
    if args.players == 3:
        SLOTS[2] = "client_c"
    elif args.two:
        sys.exit("--two needs --players 3")
    missing = [b for b in SLOTS.values() if not (GAME / b).is_dir()]
    if missing:
        sys.exit("Missing: %s - run tools/setup_dev.py first" % ", ".join(missing))
    if server_runs() or running("mb_warband"):
        sys.exit("A server or a game is already running. Close it first.")
    if not running("steam.exe"):
        sys.exit("Steam is not running. Start it first.")
    if any((args.battle, args.duel, args.leave, args.lord, args.two, args.social, args.siege, args.town, args.tournament)) and not steam_online():
        sys.exit("Steam is not logged on (no connection, or this network blocks it). Games cannot join a battle then.")
    LOGS = DEV / "_smoke"
    LOGS.mkdir(exist_ok=True)

    sys.path.insert(0, str(DEV / "server/campaign"))
    import profiles_util

    config = GAME / SLOTS[HOST] / "config.json"
    settings = config.read_bytes()
    if args.panel:
        import panel_api

        PANEL = panel_api.Panel()
        PANEL.known = PANEL.servers()
    SESSIONS = test_accounts()
    trust_the_server()
    keep = [profiles_util.live_profiles_path()]
    saved = {p: p.read_bytes() if p.is_file() else None for p in keep}
    began = time.time()
    error = ""
    try:
        config.write_text(json.dumps(dict(json.loads(settings), panel=args.panel), indent=2), encoding="utf-8")
        play(args.watch, args.battle, args.lord, args.town, args.duel, args.two, args.social,
             args.tavern, args.quests, args.siege, args.kingdom, args.service, args.tournament, args.quick, args.leave)
    except KeyboardInterrupt:
        error = "stopped by hand"
    except Exception as exc:        # whatever it was: the games must be closed and the files put back
        traceback.print_exc()
        error = "%s: %s" % (type(exc).__name__, exc)
    found = script_errors(began)
    if args.keep and not error:
        say("left running; the save and profiles are NOT put back")
    else:
        stop()
        config.write_bytes(settings)
        found = script_errors(began) or found   # the engine writes the rest on exit
        if PANEL:
            try:
                found = found + panel_script_errors(began)
            except (OSError, ValueError, KeyError) as exc:
                error = error or "the panel's logs: %s" % exc
        for p, data in saved.items():
            if data is not None:
                p.write_bytes(data)
            elif p.is_file():
                p.unlink()
    for ln in found[:20]:
        say("SCRIPT ERROR  " + ln)
    if error:
        say("FAILED  %s  (logs: %s)" % (error, LOGS))
    elif found:
        say("FAILED  %d script errors" % len(found))
    else:
        say("PASSED  0 script errors")
    return 1 if error or found else 0


if __name__ == "__main__":
    raise SystemExit(main())
