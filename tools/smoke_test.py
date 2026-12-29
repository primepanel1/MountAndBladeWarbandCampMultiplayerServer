#!/usr/bin/env python3
"""Start the server, the world host and the clients; check they talk; stop them.

    py -3 tools/smoke_test.py              needs server\\, client_a\\ and client_b\\
    py -3 tools/smoke_test.py --watch 60   watch the running game longer
    py -3 tools/smoke_test.py --battle     also a joint battle against bandits, then a duel (~8 min)
    py -3 tools/smoke_test.py --duel       only the duel (~4 min)
    py -3 tools/smoke_test.py --lord       both beat a lord: one is captured, one escapes (~5 min)
    py -3 tools/smoke_test.py --town       player A visits a town (~3 min)
    py -3 tools/smoke_test.py --social     chat, alliance, two trades (one with the line cut), an ally
                                           joins a running battle (~7 min)
    py -3 tools/smoke_test.py --players 3  a third game, needs client_c\\ (setup_dev.py --clients 3)
    py -3 tools/smoke_test.py --players 3 --two    two battles at the same time (~6 min)
    py -3 tools/smoke_test.py --installed D:\\WoR   test installations made with the setup file:
                                           server, player_a and player_b in D:\\WoR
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
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

DEV = Path(__file__).resolve().parent.parent
GAME = DEV.parent
LIT = "CampaignMP_Phase_Lityum"
P7 = "CampaignMP_Phase7"
RT = P7 + "/runtime"
BATTLE_RT = "CampaignMP_Phase8/runtime"
RECRUIT = 46      # Swadian recruit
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
    import store

    live_db = GAME / SLOTS[HOST] / P7 / "wor.db"
    for old in LOGS.glob("test.db*"):
        old.unlink()
    path = LOGS / "test.db"
    if live_db.is_file():
        src, dst = sqlite3.connect(live_db.as_uri() + "?mode=ro", uri=True), sqlite3.connect(path)
        src.backup(dst)
        src.close()
        dst.close()
    os.environ["WOR_DB"] = str(path)       # without a database the server takes world_state.json over
    db = store.Store(path)
    for acc in db.accounts():
        db.remove(acc["name"])
    keys = [db.new_session(db.register(name, secrets.token_urlsafe(12), db.new_invite())["id"], remember=False)
            for name in ("SmokeA", "SmokeB", "SmokeC")[:len(clients())]]
    db.close()
    return keys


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
            for ln in log.read_text(encoding="utf-8", errors="replace").splitlines():
                if "SCRIPT ERROR" in ln.upper():
                    out.append("%s: %s" % (NAMES[slot], ln.strip()[:200]))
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


def battle_status() -> dict:
    return ask_server(STATUS.replace("link", "battle"))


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
    battle_lua = GAME / SLOTS[HOST] / BATTLE_RT / "Modules" / "LitdumBattle" / "lua" / "poc_status.txt"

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
    for slot in clients():
        spawn("stack sync %d" % slot, SLOTS[slot], lit + "start_battle_stack_sync.py")
        spawn("battle bridge %d" % slot, SLOTS[slot], lit + "start_battle_bridge.py")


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
    # The smallest: after a defeat both players sit in the captivity menu, where their map stands still.
    target = min((p for p in parties if 8 <= int(p[6]) <= 30), key=lambda p: int(p[6]), default=None)
    if not target:
        raise RuntimeError("no small party near player A: %s" % parties)
    say("player A attacks party %s with %s soldiers" % (target[2], target[6]))
    attack_together(target[2], drop=1)
    def outcome(slot: int) -> str:
        log = (lua_dir(slot) / "poc_status.txt").read_text(encoding="utf-8", errors="replace").splitlines()
        return next((ln for ln in reversed(log) if "pve battle:" in ln), "")

    for slot in (0, 1):
        wait(lambda _st, s=slot: outcome(s) != "", 15, NAMES[slot] + " got the battle's outcome")
        say("      " + outcome(slot))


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
    attack_together(there["party"])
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
    time.sleep(14)
    before = {s: army(s) for s in (0, 1)}
    act(0, 1)
    wait(lambda _st: battle_status()["fight_state"] == "challenged", 15, "player A challenges player B")
    time.sleep(4)
    act(1, 2)
    wait(lambda _st: battle_status()["teams"] == {"0": 0, "1": 1}, 15, "player B accepts, on opposite sides")
    run_battle(before, retreat=1)


def saved_gold(slot: int) -> int:
    """What the server has stored for this player."""
    db = sqlite3.connect(os.environ["WOR_DB"], timeout=10)
    row = db.execute("SELECT state FROM players WHERE slot=?", (slot,)).fetchone()
    db.close()
    return int(row[0].split("|")[2]) if row else -1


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
    db = sqlite3.connect(os.environ["WOR_DB"], timeout=10)
    rows = db.execute("SELECT state FROM players WHERE slot IN (0, 1) ORDER BY slot").fetchall()
    db.close()
    return [r[0] for r in rows]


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
    log = GAME / SLOTS[HOST] / BATTLE_RT / "Modules" / "LitdumBattle" / "lua" / "poc_status.txt"
    wait(lambda _st: "is here, his army comes" in log.read_text(encoding="utf-8", errors="replace"), 90,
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
    towns = {s: GAME / SLOTS[s] / "CampaignMP_Phase10/runtime/Modules/LocationMP/lua" for s in (0, HOST)}
    spawn("location bridge", SLOTS[0], LIT + "/start_location_bridge.py")
    ask = lua_dir(0) / "location_request.txt"
    began = time.time()

    def inside() -> bool:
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
        if len(right) < 12:
            raise RuntimeError("the town has no password")
        calls, end = dialled(), time.time() + 90
        while dialled() == calls and time.time() < end:       # the bridge writes the right one again
            password.write_text("not-the-password\n", encoding="ascii")
            time.sleep(0.05)
        if dialled() == calls:
            raise RuntimeError("player A's town window never tried to connect")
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


def walk_apart(seconds: float = 40.0) -> None:
    """Everyone walks his own way; how far behind are the copies elsewhere?"""
    spots = {s: tuple(int(v) for v in (o["x"], o["y"]))
             for me in clients() for s, o in others(me).items() if s != me}
    for s, (x, y) in spots.items():
        dx, dy = ((15000, 0), (-9000, 12000), (-9000, -12000))[s]
        cmd(lua_dir(s), "walk|%d|%d" % (x + dx, y + dy))
    gaps: list = []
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
    logs = {b["battle_id"]: GAME / SLOTS[HOST] / (BATTLE_RT + str(b["server"] or "")) / "Modules" / "LitdumBattle" / "lua" / "poc_status.txt"
            for b in running_now}

    def on_field(bid: int) -> bool:
        return logs[bid].is_file() and "army spawn finished" in logs[bid].read_text(encoding="utf-8", errors="replace")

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


def play(watch: float, battle: bool, lord: bool, visit: bool, fight: bool, two: bool, talk: bool) -> None:
    say("starting the server")
    spawn("controller", SLOTS[HOST], LIT + "/external_controller/controller.py")
    wait(lambda st: bool(st), 20, "server answers")
    spawn("location manager", SLOTS[HOST], "CampaignMP_Phase11/start_location_manager.py")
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
    time.sleep(watch)
    last = status()
    for slot in SLOTS:
        if not live(last, slot) or last[str(slot)]["st_count"] <= first[str(slot)]["st_count"]:
            raise RuntimeError(NAMES[slot] + " stopped reporting")
    # Lords of a new world wait in their castles for their first orders; the others never stand still.
    if all(last["npc"][k]["rx"] <= first["npc"][k]["rx"] for k in ("lords", "others")):
        raise RuntimeError("the map parties stopped moving")
    everyone_sees_everyone()
    walk_apart()
    cheat()
    if visit:
        town()
    if battle or lord or fight or two or talk:
        battle_helpers()
    if lord:
        used: set = set()
        for escapes in (False, True):
            capture_lord(escapes, used)
    if battle:
        fight_together()
    if battle and any("Battle lost" in (lua_dir(s) / "poc_status.txt").read_text(encoding="utf-8", errors="replace")
                      for s in (0, 1)):
        raise RuntimeError("the players lost the battle and are captives now: no duel possible, run it again")
    if battle or fight:
        duel()
    if two:
        two_battles()
    if talk:
        time.sleep(25 if battle or lord or fight or two else 0)     # no trade right after a battle
        social()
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
    for name, _p in games:     # losses not taken off yet would hit the restored army
        (lua_dir(int(name[-1])) / "apply_casualties.txt").unlink(missing_ok=True)


def main() -> int:
    global LOGS, SESSIONS
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", type=float, default=30)
    ap.add_argument("--battle", action="store_true")
    ap.add_argument("--duel", action="store_true")
    ap.add_argument("--lord", action="store_true")
    ap.add_argument("--town", action="store_true")
    ap.add_argument("--players", type=int, choices=(2, 3), default=2)
    ap.add_argument("--two", action="store_true")
    ap.add_argument("--social", action="store_true")
    ap.add_argument("--keep", action="store_true")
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
    LOGS = DEV / "_smoke"
    LOGS.mkdir(exist_ok=True)

    sys.path.insert(0, str(DEV / "CampaignMP_Phase7"))
    import profiles_util

    SESSIONS = test_accounts()
    keep = [profiles_util.live_profiles_path()]
    saved = {p: p.read_bytes() if p.is_file() else None for p in keep}
    began = time.time()
    error = ""
    try:
        play(args.watch, args.battle, args.lord, args.town, args.duel, args.two, args.social)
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
