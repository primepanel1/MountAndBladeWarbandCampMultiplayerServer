#!/usr/bin/env python3
"""Run and supervise the WoR world host (number 100) on the server machine.

Starts mb_warband_wse2_w.exe --module LitdumSrcW (built by setup_world_host.py),
clicks it into a new game, runs the link sidecar as number 100 and restarts
either one if it dies. The server hub starts this as a tab ("World host").

    py -3 start_world_host.py          (stop: create world_host_stop.txt)
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent              # <bundle>/CampaignMP_Phase_Lityum
BUNDLE = HERE.parent
P7 = BUNDLE / "CampaignMP_Phase7"
RT = P7 / "runtime"
MODULE = "LitdumSrcW"
EXE = RT / "mb_warband_wse2_w.exe"
LUA = RT / "Modules" / MODULE / "lua"
POC = BUNDLE / "CampaignMP_PausePoC" / "start_pause_poc.py"
NET_LINK = HERE / "start_net_link.py"
STOP = HERE / "world_host_stop.txt"
LOG = HERE / "world_host.log"
PID_KEY = "world_host"
HOST_SLOT = "100"      # protocol.HOST_SLOT
RESTART_DELAY = 5.0
STATE_FILES = ("menu_ready.txt", "link_in.txt", "link_out.txt", "native_cmd.txt",
               "native_out.txt", "quit_to_launcher.txt")

if str(P7) not in sys.path:
    sys.path.insert(0, str(P7))


def log(msg: str) -> None:
    line = time.strftime("%H:%M:%S ") + msg
    try:
        print(line, flush=True)
    except (OSError, ValueError):
        pass
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def write_pid(pid: int) -> None:
    try:
        from phase7_clients import read_pids, write_pids

        pids = read_pids()
        pids[PID_KEY] = pid
        write_pids(pids)
    except Exception as exc:  # noqa: BLE001
        log("WARN pid file: %s" % exc)


def kill_stale() -> None:
    """A host game or its link left over from an earlier run of this bundle
    (its supervisor was killed) would fight the new one for its place."""
    import json

    exe = str(EXE).lower()
    link = str(NET_LINK).lower()
    ps = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine } | "
          "Select-Object ProcessId, ExecutablePath, CommandLine | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                             text=True, timeout=30, creationflags=0x08000000).stdout
        procs = json.loads(out or "[]")
    except Exception as exc:  # noqa: BLE001
        log("WARN stale scan: %s" % exc)
        return
    for p in procs if isinstance(procs, list) else [procs]:
        cmd = str(p.get("CommandLine") or "").lower()
        path = str(p.get("ExecutablePath") or "").lower()
        stale = path == exe or (link in cmd and cmd.rstrip().endswith(" " + HOST_SLOT))
        if stale and int(p["ProcessId"]) != os.getpid():
            subprocess.call(["taskkill", "/F", "/T", "/PID", str(p["ProcessId"])],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            log("killed stale %s pid=%s" % ("game" if path == exe else "net link", p["ProcessId"]))


def prepare() -> None:
    for name in STATE_FILES:
        try:
            (LUA / name).unlink()
        except OSError:
            pass
    from server_access import HOST_SLOT, local_url, patch_game_urls

    patch_game_urls(RT / "Modules" / MODULE, local_url(HOST_SLOT))
    # Engine main menu: only a full-window, invisible Start New Game button.
    try:
        sys.path.insert(0, str(POC.parent))
        from start_pause_poc import hide_engine_menu

        gv = RT / "Modules" / MODULE / "game_variables.txt"
        hide_engine_menu(gv)
    except Exception as exc:  # noqa: BLE001
        log("WARN hide_engine_menu: %s" % exc)


def start_game() -> subprocess.Popen:
    prepare()
    proc = subprocess.Popen([str(EXE), "--module", MODULE, "--no-intro"], cwd=str(RT))
    write_pid(proc.pid)
    log("world host game pid=%d" % proc.pid)
    # Clicks Start New Game once menu_ready.txt appears (needs the window
    # in front for a moment); the module then skips to the map by itself.
    subprocess.Popen([sys.executable, str(POC), "--click-menu", str(proc.pid),
                      str(LUA / "menu_ready.txt")], cwd=str(POC.parent))
    return proc


def start_link() -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, str(NET_LINK), HOST_SLOT], cwd=str(HERE))
    log("net link (slot %s) pid=%d" % (HOST_SLOT, proc.pid))
    return proc


def main() -> int:
    if not EXE.is_file():
        log("missing %s - run setup_world_host.py first" % EXE)
        return 1
    try:
        STOP.unlink()
    except OSError:
        pass
    kill_stale()
    game = start_game()
    link = start_link()
    try:
        while not STOP.is_file():
            time.sleep(1.0)
            if game.poll() is not None:
                log("world host game exited rc=%s - restart in %.0fs" % (game.returncode, RESTART_DELAY))
                time.sleep(RESTART_DELAY)
                game = start_game()
            if link.poll() is not None:
                log("net link exited rc=%s - restart" % link.returncode)
                time.sleep(1.0)
                link = start_link()
    finally:
        for p in (link, game):
            if p.poll() is None:
                p.terminate()
        log("world host stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
