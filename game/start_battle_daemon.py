#!/usr/bin/env python3
"""Always-on LitdumBattle dedicated. Started with the server bundle.

Watches battle_cache/state.txt:
  starting -> reload campaign_state into MOD/lua, expose running
  running  -> wait for battle_result.txt
  done     -> publish result, return to idle lobby
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import threading
from pathlib import Path

import battle_server
from battle_server import MODULE_NAME, RT, own_file

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
MOD = RT / "Modules" / MODULE_NAME
BLOG = own_file("litdum_battle.log")
STOP = LIT / "battle_daemon_stop.txt"

if str(LIT) not in sys.path:
    sys.path.insert(0, str(LIT))

from join_battle import (  # noqa: E402
    battle,
    DEFAULT_A,
    DEFAULT_B,
    DEFAULT_MAP,
    battle_cache_dir,
    write_battle_state,
    write_campaign_state,
)
from start_litdum_battle import (  # noqa: E402
    blog,
    battle_password,
    kill_dedicated,
    kill_pid_tree,
    port_listening,
    refresh_module,
    wait_battle_result,
    write_team,
    PORT,
    PIDS,
)

POC = MOD / "lua" / "poc_status.txt"
RESULT_MOD = MOD / "lua" / "battle_result.txt"
CONSOLE_PID = own_file("battle_console.pid")
CONSOLE_SCRIPT = LIT / "run_battle_dedicated_console.py"


def tail_poc_status(stop: threading.Event) -> None:
    """Deprecated: live logs go to run_battle_dedicated_console.py."""
    stop.wait()


def battle_console_alive() -> bool:
    if not CONSOLE_PID.is_file():
        return False
    try:
        pid = int(CONSOLE_PID.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return False
    if pid <= 0:
        return False
    try:
        from phase7_clients import pid_alive

        return pid_alive(pid)
    except Exception:
        return False


def reset_round_lua() -> None:
    lua = MOD / "lua"
    lua.mkdir(parents=True, exist_ok=True)
    (lua / "poc_status.txt").write_text("reset\n", encoding="ascii")
    for name in ("battle_result.txt", battle.NOW_NAME, "quit_now.txt", "helpers.txt"):
        p = lua / name
        if p.is_file():
            try:
                p.unlink()
            except OSError:
                pass
    (lua / "reload_battle.txt").write_text("1\n", encoding="ascii")
    (lua / "join_now.txt").write_text("1\n", encoding="ascii")


def prepare_default_state(join: str = "") -> None:
    if not battle_server.CAMPAIGN_STATE.is_file():
        write_campaign_state(DEFAULT_A, DEFAULT_B, 3, DEFAULT_MAP)
    refresh_module(join)
    reset_round_lua()


def start_dedicated() -> subprocess.Popen | None:
    if not CONSOLE_SCRIPT.is_file():
        blog("run_battle_dedicated_console.py missing")
        return None
    if battle_console_alive() or port_listening(PORT):
        if port_listening(PORT):
            blog("Battle console / UDP %d already up" % PORT)
        return None
    from wor_embed import embedded

    blog("Opening Battle Server (embedded=%s)..." % embedded())
    # Under Console Hub: no new Python window — stdout flows into hub Battle tab.
    if embedded():
        from wor_embed import popen_flags_no_window

        flags = popen_flags_no_window()
    else:
        flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
    proc = subprocess.Popen(
        [sys.executable, str(CONSOLE_SCRIPT)],
        cwd=str(LIT),
        creationflags=flags,
        # Inherit stdout/stderr so QProcess (hub) sees [battle] lines.
        stdout=None,
        stderr=None,
    )
    for _ in range(60):
        time.sleep(0.5)
        if port_listening(PORT):
            blog("Battle Server ready (console pid %s)" % proc.pid)
            PIDS.write_text("console=%s\n" % proc.pid, encoding="ascii")
            try:
                from console_tile import register

                register("server", int(proc.pid), "battle-console")
            except Exception:
                pass
            return proc
        if proc.poll() is not None:
            blog("Battle console exited early", proc.returncode)
            return None
    blog("Battle Server failed to bind UDP", PORT)
    return None


def stop_dedicated() -> bool:
    """Only the battle server: a player on this PC may have his own window."""
    try:
        kill_pid_tree(int(CONSOLE_PID.read_text(encoding="ascii").strip()))
        CONSOLE_PID.unlink()
    except (OSError, ValueError):
        pass
    for wait in range(20):
        if not port_listening(PORT):
            return True
        if wait == 4:
            kill_dedicated()       # one that an earlier daemon left behind
        time.sleep(0.25)
    return False


def read_state() -> str:
    p = battle_cache_dir() / "state.txt"
    if not p.is_file():
        return "idle"
    return p.read_text(encoding="ascii", errors="replace").strip() or "idle"


def bring_helpers(over: threading.Event) -> None:
    """An ally may join a battle that has begun: his army (helper_<battle>_
    <player>.txt from the controller) goes to the battle server's Lua, which
    takes helpers.txt in and deletes it."""
    cache, target, done = battle_cache_dir(), MOD / "lua" / "helpers.txt", set()
    fight = battle.load(cache) or {}
    while not over.wait(0.5):
        for path in cache.glob("helper_%s_*.txt" % fight.get("battle_id")):
            if path.name in done or target.exists():
                continue
            done.add(path.name)
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(path.read_bytes())
            tmp.replace(target)
            blog("%s handed over" % path.name)
    for path in cache.glob("helper_*.txt"):
        path.unlink(missing_ok=True)


def run_round() -> bool:
    # A new server for every battle: with this battle's password and map.
    blog("Round prep — restarting the battle server")
    if not stop_dedicated():
        blog("UDP %d is still taken by another program" % PORT)
    prepare_default_state(battle_password())
    if start_dedicated() is None:
        write_battle_state("idle")
        return False
    write_battle_state("running")
    blog("Round running — waiting for clients")
    over = threading.Event()
    threading.Thread(target=bring_helpers, args=(over,), daemon=True).start()
    try:
        found = wait_battle_result(20 * 60)
    finally:
        over.set()
    if found is None:
        blog("Round timeout (no battle_result.txt)")
        write_battle_state("idle")
        return False
    text = found.read_text(encoding="utf-8", errors="replace")
    cache = battle_cache_dir()
    (cache / "battle_result.txt").write_text(text, encoding="utf-8")
    own_file("battle_result.txt").write_text(text, encoding="utf-8")
    blog("Round done — full result in Battle Server console")
    write_battle_state("done")
    time.sleep(2.0)
    reset_round_lua()
    write_battle_state("idle")
    return True


def run_once() -> int:
    """A battle on a server that is only up for it (join_battle.py)."""
    try:
        return 0 if run_round() else 2
    finally:
        stop_dedicated()


def main() -> int:
    if "--once" in sys.argv[1:]:
        return run_once()
    from wor_embed import embedded

    _launcher = WARBAND / "launcher"
    if str(_launcher) not in sys.path:
        sys.path.insert(0, str(_launcher))
    if not embedded():
        try:
            from console_banner import print_banner

            print_banner("battle", title="LitdumBattle Daemon")
        except Exception:
            pass
    else:
        blog("embedded mode — daemon console suppressed")

    if STOP.is_file():
        STOP.unlink()
    try:
        BLOG.write_text("", encoding="utf-8")
    except OSError:
        pass
    blog("=== LitdumBattle daemon start ===")
    # A round left "running"/"starting" by a killed server would make every
    # client bridge join a battle nobody accepted. A fresh daemon has no round.
    stale = read_state()
    if stale != "idle":
        blog("Stale battle state %r from last run — reset to idle" % stale)
    write_battle_state("idle")
    import panel_api

    if panel_api.enabled():
        blog("The battles run in the panel (config.json), none on this PC")
        while not STOP.is_file():
            time.sleep(1.0)
        return 0
    prepare_default_state()
    write_team(0)
    start_dedicated()
    stop_tail = threading.Event()
    threading.Thread(target=tail_poc_status, args=(stop_tail,), daemon=True).start()
    blog("Battle logs -> Battle Server console ([battle] lines)")
    blog("Daemon idle — Accept in game starts a round")

    try:
        while True:
            if STOP.is_file():
                blog("stop requested")
                break
            st = read_state()
            if st == "starting":
                run_round()
            elif not port_listening(PORT) and not battle_console_alive():
                blog("Battle Server offline — reopening console")
                start_dedicated()
            time.sleep(0.5)
    finally:
        stop_tail.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
