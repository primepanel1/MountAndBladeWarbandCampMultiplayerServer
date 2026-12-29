#!/usr/bin/env python3
"""Start the server, the world host and both clients; check they talk; stop them.

    py -3 tools/smoke_test.py              needs server\\, client_a\\ and client_b\\
    py -3 tools/smoke_test.py --watch 60   watch the running game longer
    py -3 tools/smoke_test.py --keep       leave everything running at the end

It tests the bundles, so deploy first (py -3 deploy_dual_to_bundles.py).
Do not use mouse or keyboard while the games open: the start clicks need the
window in front. The world save and the player profiles are put back afterwards.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

DEV = Path(__file__).resolve().parent.parent
GAME = DEV.parent
LIT = "CampaignMP_Phase_Lityum"
RT = "CampaignMP_Phase7/runtime"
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
        log = GAME / bundle / RT / "rgl_log.txt"
        if log.is_file() and log.stat().st_mtime >= since:
            for ln in log.read_text(encoding="utf-8", errors="replace").splitlines():
                if "SCRIPT ERROR" in ln.upper():
                    out.append("%s: %s" % (NAMES[slot], ln.strip()[:200]))
    return out


def play(watch: float) -> None:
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


def main() -> int:
    global LOGS
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--watch", type=float, default=30)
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
        play(args.watch)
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
