#!/usr/bin/env python3
"""Launch LitdumSrcA/B + HTTP controller + LitdumBattle + location bridge.

Does not replace A7+B7 Native. Does not write Workshop or Phase 7/8 sources.
Location MP uses Phase 10 runtime on UDP 7250.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WARBAND = HERE.parent
P7 = WARBAND / "CampaignMP_Phase7"
P7_RT = P7 / "runtime"
POC_DIR = WARBAND / "CampaignMP_PausePoC"
CTRL = HERE / "external_controller" / "controller.py"
RT = HERE / "runtime"

if str(P7) not in sys.path:
    sys.path.insert(0, str(P7))
from phase7_clients import (
    clear_battle_join,
    ensure_battle_module_copy,
    kill_phase7_clients,
    launch_client,
    patch_all_mutex_exes,
    wait_client_window,
    write_pids,
)


def _ensure_poc_path() -> None:
    root = str(POC_DIR)
    if root not in sys.path:
        sys.path.insert(0, root)


def _ensure_junction(src: Path, dest: Path) -> None:
    if dest.exists():
        return
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dest), str(src)])
    if rc != 0:
        raise RuntimeError("mklink failed %s -> %s" % (dest, src))


def _install_lua(mod: Path, seed: str) -> None:
    lua_src = HERE / "lua_dual.lua"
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
    (mod / "lua" / "poc_armed.txt").write_text("0\n", encoding="ascii")
    (mod / "lua" / "test_seed.txt").write_text(seed + "\n", encoding="ascii")
    slot = "PlayerA" if seed == "a" else "PlayerB"
    from install_location_presence import install_presence_lua

    install_presence_lua(mod / "lua", slot)
    for stale in (
        "apply_casualties.txt",
        "test_seeded.txt",
        "party_stacks.txt",
        "terrain.txt",
        "menu_ready.txt",
        "quit_to_launcher.txt",
    ):
        old = mod / "lua" / stale
        if old.is_file():
            old.unlink()


def main() -> int:
    log_path = HERE / "start_litdum_dual_last.log"
    try:
        return _main()
    except Exception:
        import traceback

        text = traceback.format_exc()
        log_path.write_text(text, encoding="utf-8")
        print(text)
        return 1


def _main() -> int:
    _ensure_poc_path()
    from start_pause_poc import hide_engine_menu, _patch_wse2_icons, _spawn_menu_clicker

    mod_a = RT / "Modules" / "LitdumSrcA"
    mod_b = RT / "Modules" / "LitdumSrcB"
    if not (mod_a / "simple_triggers.txt").is_file() or not (mod_b / "simple_triggers.txt").is_file():
        print("Compile first: py -3 build_litdum_dual.py")
        return 1
    exe_a = P7_RT / "mb_warband_wse2_a.exe"
    if not exe_a.is_file():
        print("WSE2 A exe missing at", exe_a)
        return 1

    print("Stopping leftover WSE2 clients...")
    kill_phase7_clients()
    stop_old = HERE / "location_bridge_stop.txt"
    stop_old.write_text("1\n", encoding="ascii")
    time.sleep(0.8)
    p10 = str(WARBAND / "CampaignMP_Phase10")
    if p10 not in sys.path:
        sys.path.insert(0, p10)
    try:
        from start_location_test import kill_phase10

        kill_phase10()
    except Exception:
        pass
    time.sleep(0.4)
    ensure_battle_module_copy()
    patch_all_mutex_exes()
    clear_battle_join()

    dest_a = P7_RT / "Modules" / "LitdumSrcA"
    dest_b = P7_RT / "Modules" / "LitdumSrcB"
    _ensure_junction(mod_a, dest_a)
    _ensure_junction(mod_b, dest_b)
    patched = set()
    from install_location_presence import ensure_location_mp, patch_location_ticks

    print("Preparing LocationMP (UDP 7250)...")
    ensure_location_mp()
    print("Installing launcher loading art / logo...")
    from install_boot_art import install_all as install_boot_art

    install_boot_art()
    from install_boot_art import restore_escape_buttons

    for mod, seed in ((mod_a, "a"), (mod_b, "b"), (dest_a, "a"), (dest_b, "b")):
        _install_lua(mod, seed)
        hide_engine_menu(mod / "game_variables.txt")
        # hide_engine_menu used to wipe ESC buttons — always re-apply Native ESC layout.
        restore_escape_buttons(mod)
        key = str(mod.resolve())
        if key not in patched:
            patched.add(key)
            patch_location_ticks(mod)

    flags = subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0
    print("Starting Litdum dual controller...")
    subprocess.Popen(
        [sys.executable, str(CTRL), "--open-local"],
        cwd=str(CTRL.parent),
        creationflags=flags,
    )
    time.sleep(1.5)

    _patch_wse2_icons()
    pids = {}
    print("Campaign A LitdumSrcA (PlayerA)...")
    pids["campaign_a"] = launch_client(
        "mb_warband_wse2_a.exe", "LitdumSrcA", False, "PlayerA", "campaign_a"
    ).pid
    _spawn_menu_clicker(pids["campaign_a"], dest_a / "lua" / "menu_ready.txt")
    if wait_client_window(pids["campaign_a"], 45):
        print("Campaign A window up, starting B...")
    else:
        print("Campaign A window slow, starting B anyway...")
        time.sleep(6)
    print("Campaign B LitdumSrcB (PlayerB)...")
    pids["campaign_b"] = launch_client(
        "mb_warband_wse2_b.exe", "LitdumSrcB", False, "PlayerB", "campaign_b"
    ).pid
    _spawn_menu_clicker(pids["campaign_b"], dest_b / "lua" / "menu_ready.txt")
    write_pids(pids)

    stop = HERE / "location_bridge_stop.txt"
    if stop.is_file():
        stop.unlink()

    P11 = WARBAND / "CampaignMP_Phase11"
    print("Starting Location Manager (Phase 11)...")
    flags = subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0
    subprocess.Popen(
        [sys.executable, str(P11 / "start_location_manager.py")],
        cwd=str(P11),
        creationflags=flags,
    )
    # Wait briefly for IPC before bridge attaches.
    if str(P11) not in sys.path:
        sys.path.insert(0, str(P11))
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
    else:
        print("WARN: Location Manager IPC not ready — bridge may exit")

    print("Starting location bridge...")
    subprocess.Popen(
        # no login here: the bridge asks the controller's --open-local port
        [sys.executable, str(HERE / "start_location_bridge.py")],
        env=dict(os.environ, WOR_LOCAL_URL="http://127.0.0.1:27100"),
        cwd=str(HERE),
        creationflags=flags,
    )

    print("Litdum A/B visible. Skip wizard lands near Praven.")
    print("Walk close, Camp -> Attack Player, other Accept.")
    print("Accept hides campaign, runs LitdumBattle, then restores with losses.")
    print("Visit Castle/Center/Tavern: seamless LocationMP via Manager (no SP flash).")
    print("Server Manager GUI: py -3 CampaignMP_Phase11/start_server_manager_gui.py")
    print("A7+B7 Native button is unchanged.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
