#!/usr/bin/env python3
"""Launch Phase 7: dedicated + controller + campaign A/B.

Does not modify Phase 4/5/6 trees. Campaign windows stay alive on Accept.
Dedicated uses Phase 7 Native.txt (Team Deathmatch on multi_scene_1).
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

P7 = Path(__file__).resolve().parent
WARBAND = P7.parents[1]
P6_RT = WARBAND / "archive/wse2_poc" / "runtime"
RT = P7 / "runtime"
CTRL = P7 / "external_controller" / "controller.py"

from phase7_clients import (
    clear_battle_join,
    ensure_battle_module_copy,
    kill_phase7_clients,
    launch_client,
    patch_all_mutex_exes,
    wait_client_window,
    write_pids,
)


def port_listening_udp(port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("0.0.0.0", port))
        sock.close()
        return False
    except OSError:
        try:
            sock.close()
        except OSError:
            pass
        return True


def install_campaign_lua(test_seed: bool = False) -> None:
    src_lua = P7 / "lua_main.lua"
    if not src_lua.is_file():
        return
    for name, seed in (("RemotePlayerPhase7A", "a"), ("RemotePlayerPhase7B", "b")):
        lua = RT / "Modules" / name / "lua"
        lua.mkdir(parents=True, exist_ok=True)
        (lua / "main.lua").write_bytes(src_lua.read_bytes())
        (lua / "poc_armed.txt").write_text("0\n", encoding="ascii")
        for stale in ("apply_casualties.txt", "test_seeded.txt", "party_stacks.txt", "terrain.txt"):
            old = lua / stale
            if old.is_file():
                old.unlink()
        if test_seed:
            (lua / "test_seed.txt").write_text(seed + "\n", encoding="ascii")
        else:
            seed_path = lua / "test_seed.txt"
            if seed_path.is_file():
                seed_path.unlink()


def kill_dedicated() -> None:
    if os.name != "nt":
        return
    subprocess.call(
        ["taskkill", "/F", "/IM", "mb_warband_wse2_dedicated.exe"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(20):
        if not port_listening_udp(7240):
            return
        time.sleep(0.25)


def dedicated_match_started() -> bool:
    for name in ("dedicated_rgl_log.txt", "rgl_log.txt"):
        path = RT / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "multi_scene" in text or "multiplayer_tdm" in text or "multiplayer_bt" in text:
            return True
    return False


def install_dedicated_config() -> Path:
    src = P7 / "Native.txt"
    if not src.is_file():
        raise FileNotFoundError("Phase 7 Native.txt missing")
    dst = RT / "Native.txt"
    dst.parent.mkdir(parents=True, exist_ok=True)
    from server_passwords import fill

    dst.write_text(fill(src.read_text(encoding="utf-8")), encoding="utf-8")
    cfg = RT / "server_config.ini"
    if not cfg.is_file() and (P6_RT / "server_config.ini").is_file():
        shutil.copy2(P6_RT / "server_config.ini", cfg)
    return dst


def main() -> int:
    log_path = P7 / "start_phase7_last.log"
    try:
        test = "--test" in sys.argv
        return _main(test=test)
    except Exception:
        import traceback

        text = traceback.format_exc()
        log_path.write_text(text, encoding="utf-8")
        print(text)
        return 1


def _main(test: bool = False) -> int:
    exe_a = RT / "mb_warband_wse2.exe"
    mod_a = RT / "Modules" / "RemotePlayerPhase7A"
    if not exe_a.is_file() or not mod_a.is_dir():
        print("Run setup_runtime.py then build_phase7.py both")
        return 1

    print("Stopping leftover Phase 7 clients and old dedicated...")
    kill_phase7_clients()
    kill_dedicated()
    time.sleep(1.5)
    ensure_battle_module_copy()
    patch_all_mutex_exes()
    install_campaign_lua(test_seed=test)
    if not test:
        install_dedicated_config()
    clear_battle_join()

    flags = subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0

    if not test:
        exe_d = RT / "mb_warband_wse2_dedicated.exe"
        if not exe_d.is_file():
            exe_d = P6_RT / "mb_warband_wse2_dedicated.exe"
        if not exe_d.is_file():
            print("dedicated exe missing")
            return 1
        print("Starting Phase 7 dedicated from", exe_d, "...")
        subprocess.Popen(
            [
                str(exe_d),
                "--config-path",
                "server_config.ini",
                "-r",
                "Native.txt",
                "--module",
                "WSE2PoCConnect",
            ],
            cwd=str(RT),
            creationflags=flags,
        )
        ready = False
        for _ in range(40):
            time.sleep(0.5)
            if port_listening_udp(7240):
                ready = True
                break
        if not ready:
            print("Dedicated did not bind 7240")
            return 1
        print("dedicated udp7240 ready")
        time.sleep(5)
        print(
            "dedicated match:",
            "tdm" if dedicated_match_started() else "still default scene — check dedicated_rgl_log.txt",
        )
    else:
        print("Test mode: no 7240 dedicated. Accept starts Phase 8 Native Battle on 7248.")

    print("Starting Phase 7 controller...")
    subprocess.Popen(
        [sys.executable, str(CTRL), "--open-local"],
        cwd=str(CTRL.parent),
        creationflags=flags,
    )
    time.sleep(1.5)

    pids = {}
    print("Campaign A (visible, profile PlayerA)...")
    pids["campaign_a"] = launch_client(
        "mb_warband_wse2_a.exe", "RemotePlayerPhase7A", False, "PlayerA", "campaign_a"
    ).pid
    if wait_client_window(pids["campaign_a"], 45):
        print("Campaign A window up, starting B...")
    else:
        print("Campaign A window slow, starting B anyway...")
        time.sleep(6)
    print("Campaign B (visible, profile PlayerB)...")
    pids["campaign_b"] = launch_client(
        "mb_warband_wse2_b.exe", "RemotePlayerPhase7B", False, "PlayerB", "campaign_b"
    ).pid
    write_pids(pids)

    print("Campaign A/B visible. A = PlayerA, B = PlayerB.")
    print("If Start a New Game is grey, pick the other name from the top profile dropdown.")
    print("Load campaign, walk close, Attack, Accept.")
    if test:
        print("Test seed: Swadia 10/20/30 vs Vaegir 10/20/30 if the party is empty.")
        print("Accept hides campaign, runs Phase 8, then restores campaign with losses.")
    else:
        print("Accept hides campaign, then opens battle C (PlayerA) then D (PlayerB).")
        print("Do not click Yes on a module-switch dialog.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
