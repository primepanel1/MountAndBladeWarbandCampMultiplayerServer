#!/usr/bin/env python3
"""Launch one WSE2 LitdumSrc client for launcher HARITAYA CIK (Phase 11).

Starts Location Manager + location bridge, installs presence/request lua,
starter kit, and seamless menus. Does not start Phase 7 A/B dual.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WARBAND = HERE.parent
P7_RT = WARBAND / "server/campaign" / "runtime"
P11 = WARBAND / "server/towns/manager"
POC_DIR = WARBAND / "game/menu"
OUT = HERE / "runtime" / "Modules" / "LitdumSrc"
MOD = "LitdumSrc"
READY_NAME = "menu_ready.txt"
QUIT_NAME = "quit_to_launcher.txt"


def _ensure_poc_path() -> None:
    root = str(POC_DIR)
    if root not in sys.path:
        sys.path.insert(0, root)


def quit_flag_path() -> Path:
    return P7_RT / "Modules" / MOD / "lua" / QUIT_NAME


def restore_shared_boot_art() -> None:
    _ensure_poc_path()
    from start_pause_poc import restore_shared_boot_art as _restore

    _restore()


def _install_lua(mod: Path) -> None:
    lua_src = HERE / "lua_main.lua"
    lua_dst = mod / "lua" / "main.lua"
    lua_dst.parent.mkdir(parents=True, exist_ok=True)
    if lua_src.is_file():
        lua_dst.write_bytes(lua_src.read_bytes())
    kit = HERE / "lua_starter_kit.lua"
    if kit.is_file():
        (mod / "lua" / "starter_kit.lua").write_bytes(kit.read_bytes())
    msfiles = lua_dst.parent / "msfiles"
    msfiles.mkdir(parents=True, exist_ok=True)
    hdr = HERE / "litdum_src" / "header_operations.py"
    if hdr.is_file():
        msfiles.joinpath("header_operations.py").write_bytes(hdr.read_bytes())
    _ensure_poc_path()
    from character import load, write_txt

    write_txt(mod / "lua", load())
    (mod / "lua" / "player_slot.txt").write_text("PlayerA\n", encoding="ascii")
    for name in (READY_NAME, QUIT_NAME, "kit_applied.txt", "location_request.txt", "location_presence.txt"):
        try:
            (mod / "lua" / name).unlink()
        except OSError:
            pass
    try:
        from install_location_presence import install_presence_lua

        install_presence_lua(mod / "lua", "PlayerA")
    except Exception as exc:
        print("WARN location presence:", exc)


def _ensure_junction(src: Path, dest: Path) -> None:
    if dest.exists():
        return
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dest), str(src)])
    if rc != 0:
        raise RuntimeError("mklink failed %s -> %s" % (dest, src))


def _start_phase11_services() -> None:
    flags = subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0
    if str(P11) not in sys.path:
        sys.path.insert(0, str(P11))
    # Manager
    subprocess.Popen(
        [sys.executable, str(P11 / "start_location_manager.py")],
        cwd=str(P11),
        creationflags=flags,
    )
    from location_manager.ipc import ManagerIpcClient
    from location_manager.manager import load_config

    cfg = load_config()
    ipc = ManagerIpcClient(cfg.get("ipc_host", "127.0.0.1"), int(cfg.get("ipc_port", 8765)))
    for _ in range(60):
        try:
            if ipc.request({"cmd": "ping"}).get("ok"):
                print("Location Manager IPC up.")
                break
        except OSError:
            pass
        time.sleep(0.5)
    stop = HERE / "location_bridge_stop.txt"
    if stop.is_file():
        stop.unlink()
    subprocess.Popen(
        [sys.executable, str(HERE / "start_location_bridge.py")],
        env=dict(os.environ, WOR_LOCAL_URL="http://127.0.0.1:27100"),
        cwd=str(HERE),
        creationflags=flags,
    )
    print("Location bridge started (Phase 11).")


def _ensure_seamless(mod: Path) -> None:
    try:
        if str(P11) not in sys.path:
            sys.path.insert(0, str(P11))
        from patch_seamless_menus import patch_mod

        patch_mod(mod)
    except Exception as exc:
        print("WARN seamless patch:", exc)


def launch_litdum_campaign():
    _ensure_poc_path()
    from start_pause_poc import (
        apply_shared_boot_art,
        hide_engine_menu,
        _patch_wse2_icons,
        _spawn_menu_clicker,
    )

    exe = P7_RT / "mb_warband_wse2.exe"
    if not exe.is_file():
        exe = P7_RT / "mb_warband_wse2_a.exe"
    if not exe.is_file():
        print("WSE2 exe missing at", exe)
        return None
    if not (OUT / "simple_triggers.txt").is_file():
        print("Compile first: py -3 build_litdum_src.py")
        return None
    try:
        from install_boot_art import dress_escape_menu, install_all as install_boot_art, restore_escape_buttons

        install_boot_art()
    except Exception:
        restore_escape_buttons = None  # type: ignore
    _ensure_seamless(OUT)
    _install_lua(OUT)
    hide_engine_menu(OUT / "game_variables.txt")
    if restore_escape_buttons:
        try:
            restore_escape_buttons(OUT)
            dress_escape_menu(OUT)
        except Exception:
            pass
    dest = P7_RT / "Modules" / MOD
    _ensure_junction(OUT, dest)
    _install_lua(dest)
    hide_engine_menu(dest / "game_variables.txt")
    if restore_escape_buttons:
        try:
            restore_escape_buttons(dest)
            dress_escape_menu(dest)
        except Exception:
            pass
    try:
        from install_location_presence import ensure_location_mp, patch_location_ticks

        ensure_location_mp()
        patch_location_ticks(OUT)
    except Exception as exc:
        print("WARN location ticks:", exc)
    print("Starting Phase 11 services…")
    _start_phase11_services()
    print("Starting WSE2, module", MOD)
    _patch_wse2_icons()
    # War of Realms launcher boot art — never re-apply Litdum workshop loadscreens
    from install_boot_art import BOOT_ART, bake_boot_art

    try:
        load_art = bake_boot_art() / "loadscreen.dds"
    except Exception:
        load_art = BOOT_ART / "loadscreen.dds"
    if not load_art.is_file():
        load_art = dest / "Textures" / "loadscreen.dds"
    apply_shared_boot_art(load_art)
    try:
        proc = subprocess.Popen(
            [str(exe), "--module", MOD, "--no-intro"],
            cwd=str(P7_RT),
        )
    except OSError:
        restore_shared_boot_art()
        raise
    # Bridge watches campaign_a — register this single client as campaign_a
    try:
        p7 = str(WARBAND / "server/campaign")
        if p7 not in sys.path:
            sys.path.insert(0, p7)
        from phase7_clients import read_pids, write_pids

        pids = read_pids()
        pids["campaign_a"] = proc.pid
        write_pids(pids)
    except Exception as exc:
        print("WARN pids:", exc)
    _spawn_menu_clicker(proc.pid, dest / "lua" / READY_NAME)
    return proc


def main() -> int:
    proc = launch_litdum_campaign()
    if proc is None:
        return 1
    try:
        proc.wait()
    finally:
        restore_shared_boot_art()
        stop = HERE / "location_bridge_stop.txt"
        stop.write_text("1\n", encoding="ascii")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
