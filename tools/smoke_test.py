#!/usr/bin/env python3
"""Start the server, the world host and both clients; check they talk; stop them.

    py -3 tools/smoke_test.py              needs server\\, client_a\\ and client_b\\
    py -3 tools/smoke_test.py --watch 60   watch the running game longer
    py -3 tools/smoke_test.py --battle     also a joint battle against bandits, then a duel (~8 min)
    py -3 tools/smoke_test.py --lord       both beat a lord: one is captured, one escapes (~5 min)
    py -3 tools/smoke_test.py --keep       leave everything running at the end

It tests the bundles, so deploy first (py -3 deploy_dual_to_bundles.py).
Do not use mouse or keyboard while the games open: the start clicks need the
window in front. The world save and the player profiles are put back afterwards.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

DEV = Path(__file__).resolve().parent.parent
GAME = DEV.parent
LIT = "CampaignMP_Phase_Lityum"
RT = "CampaignMP_Phase7/runtime"
BATTLE_RT = "CampaignMP_Phase8/runtime"
RECRUIT = 46      # Swadian recruit
LORDS = range(261, 381)
STATUS = "http://127.0.0.1:27100/warband/link/status"
NO_WINDOW = 0x08000000
SLOTS = {0: "client_a", 1: "client_b", 2: "server"}
NAMES = {0: "client A", 1: "client B", 2: "world host"}

procs: list[tuple[str, subprocess.Popen]] = []


def say(msg: str) -> None:
    print(time.strftime("%H:%M:%S ") + msg, flush=True)


def spawn(name: str, bundle: str, script: str, *args: str) -> None:
    path = GAME / bundle / script
    log = LOGS / ("%s.log" % name.replace(" ", "_"))
    env = dict(os.environ, WOR_EMBEDDED="1", PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    with log.open("wb") as f:
        procs.append((name, subprocess.Popen(
            [sys.executable, str(path), *args], cwd=path.parent, env=env, stdin=subprocess.DEVNULL,
            stdout=f, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)))


def running(image: str) -> bool:
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                         errors="replace", creationflags=NO_WINDOW).stdout
    return image.lower() in out.lower()


def status() -> dict:
    try:
        with urllib.request.urlopen(STATUS, timeout=3) as r:
            return json.loads(r.read())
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
            for ln in log.read_text(encoding="utf-8", errors="replace").splitlines():
                if "SCRIPT ERROR" in ln.upper():
                    out.append("%s: %s" % (NAMES[slot], ln.strip()[:200]))
    return out


def lua_dir(slot: int, runtime: str = RT) -> Path:
    return GAME / SLOTS[slot] / runtime / "Modules" / ("LitdumSrcA", "LitdumSrcB", "LitdumSrcW")[slot] / "lua"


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


def battle_status() -> dict:
    with urllib.request.urlopen(STATUS.replace("link", "battle"), timeout=3) as r:
        return json.loads(r.read())


def result_rows() -> dict:
    """{(owner, troop): (spawned, alive, dead, wounded)} of the last battle."""
    rows = {}
    for ln in battle_status()["last_result"].splitlines():
        say("      " + ln)
        if ln.startswith("army="):
            owner, _team, troop, *n = map(int, ln[5:].split(","))
            rows[owner, troop] = n
    return rows


def run_battle(before: dict, drop: int | None = None, retreat: int | None = None) -> None:
    """From the server's go to the soldiers each player has left; with drop,
    that player's battle window is killed once the fight is on; with retreat,
    that player leaves for good if it is still undecided after 75 s (nobody
    plays the two characters, so the last one standing would never fall)."""
    battle_lua = GAME / "server" / BATTLE_RT / "Modules" / "LitdumBattle" / "lua" / "poc_status.txt"

    def lua_log() -> str:
        return battle_lua.read_text(encoding="utf-8", errors="replace")

    at = battle_status()["last_result_at"]
    wait(lambda _st: battle_status()["state"] == "running", 40, "the battle server runs it")
    wait(lambda _st: "army spawn finished" in lua_log(), 150, "both joined and the soldiers are on the field")
    if drop is not None:
        log = (LOGS / ("battle_bridge_%d.log" % drop)).read_text(encoding="utf-8", errors="replace")
        pid = re.findall(r"battle client team=\d+ pid=(\d+)", log)[-1]
        subprocess.run(["taskkill", "/F", "/T", "/PID", pid], capture_output=True, creationflags=NO_WINDOW)
        say("closed the battle window of " + NAMES[drop])
    if retreat is not None:
        end = time.time() + 75
        while time.time() < end and battle_status()["last_result_at"] <= at:
            time.sleep(1)
        if battle_status()["last_result_at"] <= at:
            flag = GAME / SLOTS[retreat] / BATTLE_RT / "Modules" / "LitdumBattle" / "lua" / "native_cmd.txt"
            flag.write_text("%d|retreat|\n" % time.time_ns(), encoding="ascii")
            say(NAMES[retreat] + " retreats")
    wait(lambda _st: battle_status()["last_result_at"] > at, 900, "the battle has a result")
    for ln in lua_log().splitlines():
        if re.search(r"player \d+ is|now obeys|round over|has no player|is back", ln):
            say("      " + ln)
    rows = result_rows()
    wait(lambda _st: battle_status()["fight_state"] == "idle", 60, "the battle is closed")
    want = {s: {t: n - rows.get((s, t), [0, 0, 0, 0])[2] for t, n in before[s].items()} for s in before}
    want = {s: {t: n for t, n in w.items() if n} for s, w in want.items()}
    try:
        wait(lambda _st: all(army(s) == want[s] for s in want), 25, "both players' armies match the result: %s" % want)
    except RuntimeError:
        raise RuntimeError("armies %s, expected %s" % ({s: army(s) for s in want}, want)) from None


def battle_helpers() -> None:
    lit = LIT + "/"
    for slot in (0, 1):
        spawn("stack sync %d" % slot, SLOTS[slot], lit + "start_battle_stack_sync.py", str(slot))
        spawn("battle bridge %d" % slot, SLOTS[slot], lit + "start_battle_bridge.py", str(slot))


def attack_together(party: str, drop: int | None = None) -> None:
    before = {s: army(s) for s in (0, 1)}
    cmd(lua_dir(0), "pve|%s|1" % party)
    wait(lambda _st: battle_status()["fight_state"] == "gathering", 20, "player B is asked to help")
    time.sleep(3)
    say("player B joins: " + cmd(lua_dir(1), "help|1").splitlines()[0])
    wait(lambda _st: battle_status()["participants"] == [0, 1], 15, "both are in the battle")
    run_battle(before, drop=drop)


def fight_together() -> None:
    for slot, n in ((0, 20), (1, 15)):
        cmd(lua_dir(slot), "op|party_add_members|0,%d,%d" % (RECRUIT, n))
    say("armies given, waiting for the server to store them")
    time.sleep(14)
    parties = [ln.split() for ln in cmd(lua_dir(0), "near").splitlines() if ln.startswith("Q")]
    target = next((p for p in parties if 8 <= int(p[6]) <= 30), None)
    if not target:
        raise RuntimeError("no small party near player A: %s" % parties)
    say("player A attacks party %s with %s soldiers" % (target[2], target[6]))
    attack_together(target[2], drop=1)
    for slot in (0, 1):
        log = (lua_dir(slot) / "poc_status.txt").read_text(encoding="utf-8", errors="replace").splitlines()
        text = next((ln for ln in reversed(log) if "pve battle:" in ln), None)
        if not text:
            raise RuntimeError(NAMES[slot] + " never got the battle's outcome")
        say("ok    %s: %s" % (NAMES[slot], text))


def holds(slot: int, lord: int) -> int:
    """How many times a player's own game has this lord as his prisoner."""
    return int(cmd(lua_dir(slot), "prisoners|%d" % lord).split()[1])


def lord_of(slot: int, lord: int) -> dict:
    text = cmd(lua_dir(slot), "lordstate|%d" % lord).splitlines()[0]
    return dict(re.findall(r"(\w+)=(-?\w+)", text))


def capture_lord(escapes: bool, skip: set) -> None:
    """Both players beat a lord. Player A attacked, so only he may end up
    with him; a lord who escapes is nobody's prisoner. B brings more men."""
    say("--- a lord who %s" % ("escapes" if escapes else "is captured"))
    cmd(lua_dir(2), "capt|%d" % (100 if escapes else 0))
    for slot, n in ((0, 15), (1, 30)):
        cmd(lua_dir(slot), "op|party_add_members|0,%d,%d" % (RECRUIT, n))
    for lord in LORDS:
        here, there = lord_of(2, lord), lord_of(0, lord)
        if lord not in skip and here["party"] != "nil" and there["party"] != "nil" and here["prisoner_of"] == "-1":
            break
    else:
        raise RuntimeError("no free lord with a party")
    skip.add(lord)
    helper_sees = lord_of(1, lord)
    # A small army, so that the players' recruits win.
    for op in ("party_clear|%s", "party_add_leader|%s,{0}".format(lord), "party_add_members|%s,{0},6".format(RECRUIT)):
        cmd(lua_dir(2), "op|" + op % here["party"])
    time.sleep(15)
    say("player A attacks lord %d (party %s)" % (lord, there["party"]))
    attack_together(there["party"])
    time.sleep(12)
    state = {NAMES[s]: (lord_of(s, lord), holds(s, lord)) for s in (0, 1, 2)}
    for name, (st, n) in state.items():
        say("      %-10s holds him %d times, prisoner_of=%s party=%s" % (name, n, st["prisoner_of"], st["party"]))
    want = [0, 0, 0] if escapes else [1, 0, 1]      # the world host keeps a captured lord for A
    if [n for _st, n in state.values()] != want:
        raise RuntimeError("lord %d is held %s times (A, B, world), expected %s" % (
            lord, [n for _st, n in state.values()], want))
    # (a new party of his has another id: the game raises one after a while)
    for s, old in ((0, there["party"]), (1, helper_sees["party"])):
        if state[NAMES[s]][0]["party"] == old:
            raise RuntimeError("%s still has the beaten party %s on the map" % (NAMES[s], old))
    say("ok    lord %d is where he belongs, his party is gone from both maps" % lord)
    if not escapes:
        cmd(lua_dir(0), "op|party_remove_prisoners|0,%d,1" % lord)
        wait(lambda _st: lord_of(2, lord)["prisoner_of"] == "-1" and holds(2, lord) == 0, 25,
             "player A lets him go and the world frees him")


def duel() -> None:
    def act(slot: int, action: int) -> None:
        cmd(lua_dir(slot), "gv|g_rp_duel_action|%d" % action)
        cmd(lua_dir(slot), "gv|g_rp_need_duel_upload|1")
        cmd(lua_dir(slot), "script|remote_player_poll_duel|")

    for slot in (0, 1):
        cmd(lua_dir(slot), "op|party_add_members|0,%d,5" % RECRUIT)
    time.sleep(14)
    before = {s: army(s) for s in (0, 1)}
    act(0, 1)
    wait(lambda _st: battle_status()["fight_state"] == "challenged", 15, "player A challenges player B")
    time.sleep(4)
    act(1, 2)
    wait(lambda _st: battle_status()["teams"] == {"0": 0, "1": 1}, 15, "player B accepts, on opposite sides")
    run_battle(before, retreat=1)


def play(watch: float, battle: bool, lord: bool) -> None:
    say("starting the server")
    spawn("controller", "server", LIT + "/external_controller/controller.py")
    wait(lambda st: bool(st), 20, "server answers")
    spawn("location manager", "server", "CampaignMP_Phase11/start_location_manager.py")
    spawn("battle daemon", "server", LIT + "/start_battle_daemon.py")
    spawn("world host", "server", LIT + "/start_world_host.py")
    wait(lambda st: live(st, 2), 180, "world host is on the map")
    for slot in (0, 1):
        spawn("client %d" % slot, SLOTS[slot], LIT + "/start_litdum_client.py", "--no-sidecars", str(slot))
        time.sleep(5)
        spawn("net link %d" % slot, SLOTS[slot], LIT + "/start_net_link.py", str(slot))
        wait(lambda st: live(st, slot), 180, NAMES[slot] + " is on the map")
    first = wait(lambda st: st["npc"]["owner"] == 2 and st["npc"]["lords"]["parties"] > 50
                 and st["npc"]["centers"]["parties"] > 100, 60, "world host simulates the lords and centers")
    say("watching for %d s" % watch)
    time.sleep(watch)
    last = status()
    for slot in SLOTS:
        if not live(last, slot) or last[str(slot)]["st_count"] <= first[str(slot)]["st_count"]:
            raise RuntimeError(NAMES[slot] + " stopped reporting")
    if last["npc"]["lords"]["rx"] <= first["npc"]["lords"]["rx"]:
        raise RuntimeError("the lord table stopped changing")
    if battle or lord:
        battle_helpers()
    if lord:
        used: set = set()
        for escapes in (False, True):
            capture_lord(escapes, used)
    if battle:
        fight_together()
        duel()
    say("ok    all three keep reporting (world hour %s -> %s)" % (first["world_hours"], last["world_hours"]))


def stop() -> None:
    # Let the client launchers close their game themselves: they also put the loading screens back.
    clients = [(n, p) for n, p in procs if n.startswith("client") and p.poll() is None]
    for name, _p in clients:
        slot = int(name[-1])
        flag = GAME / SLOTS[slot] / RT / "Modules" / ("LitdumSrcA", "LitdumSrcB")[slot] / "lua" / "quit_to_launcher.txt"
        if flag.parent.is_dir():
            flag.write_text("1\n", encoding="ascii")
    end = time.time() + 15
    while time.time() < end and any(p.poll() is None for _n, p in clients):
        time.sleep(0.5)
    for _name, p in reversed(procs):
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
    time.sleep(2)
    for name, _p in clients:     # losses not taken off yet would hit the restored army
        (lua_dir(int(name[-1])) / "apply_casualties.txt").unlink(missing_ok=True)


def main() -> int:
    global LOGS
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", type=float, default=30)
    ap.add_argument("--battle", action="store_true")
    ap.add_argument("--lord", action="store_true")
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    missing = [b for b in ("server", "client_a", "client_b") if not (GAME / b).is_dir()]
    if missing:
        sys.exit("Missing: %s - run tools/setup_dev.py first" % ", ".join(missing))
    if status() or running("mb_warband"):
        sys.exit("A server or a game is already running. Close it first.")
    if not running("steam.exe"):
        sys.exit("Steam is not running. Start it first.")
    LOGS = DEV / "_smoke"
    LOGS.mkdir(exist_ok=True)

    sys.path.insert(0, str(DEV / "CampaignMP_Phase7"))
    import profiles_util

    keep = [GAME / "server" / "CampaignMP_Phase7" / "world_state.json", profiles_util.live_profiles_path()]
    saved = {p: p.read_bytes() if p.is_file() else None for p in keep}
    began = time.time()
    error = ""
    try:
        play(args.watch, args.battle, args.lord)
    except (RuntimeError, KeyError) as exc:
        error = str(exc) or "failed"
    except KeyboardInterrupt:
        error = "stopped by hand"
    found = script_errors(began)
    if args.keep and not error:
        say("left running; the save and profiles are NOT put back")
    else:
        stop()
        found = script_errors(began) or found   # the engine writes the rest on exit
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
