#!/usr/bin/env python3
"""Start dedicated Native Battle + two WSE2 clients that auto-connect.

Does not touch Phase 4/5. Success = both clients reach the Battle scene
and UDP 7240 is listening.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

POC = Path(__file__).resolve().parent
RT = POC / "runtime"
RESULT = POC / "connect_test_result.txt"


def port_listening(port: int) -> bool:
    # UDP: try bind; if it fails, something is already on the port.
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


def main() -> int:
    from patch_poc_module import patch_client_b_mutex

    exe_d = RT / "mb_warband_wse2_dedicated.exe"
    exe_a = RT / "mb_warband_wse2_a.exe"
    if not exe_d.is_file():
        print("Run setup_runtime.py first")
        return 1
    if not exe_a.is_file():
        import shutil

        shutil.copy2(RT / "mb_warband_wse2.exe", exe_a)
    patch_client_b_mutex()
    exe_b = RT / "mb_warband_wse2_b.exe"
    flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0

    print("Starting dedicated Native Battle on UDP 7240...")
    ded = subprocess.Popen(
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
        if port_listening(7240):
            ready = True
            break
        if ded.poll() is not None:
            print("Dedicated exited early", ded.returncode)
            RESULT.write_text("FAIL dedicated exited\n", encoding="utf-8")
            return 1
    print("dedicated pid", ded.pid, "udp7240", ready)
    if not ready:
        RESULT.write_text("FAIL dedicated did not bind 7240 (check add_factions / start)\n", encoding="utf-8")
        return 1

    print("Starting client A...")
    ca = subprocess.Popen(
        [str(exe_a), "--module", "WSE2PoCConnect", "--no-intro"],
        cwd=str(RT),
        creationflags=flags,
    )
    time.sleep(12)
    print("Starting client B (mutex-patched)...")
    cb = subprocess.Popen(
        [str(exe_b), "--module", "WSE2PoCConnect", "--no-intro"],
        cwd=str(RT),
        creationflags=flags,
    )
    time.sleep(15)
    a_alive = ca.poll() is None
    b_alive = cb.poll() is None
    msg = "dedicated_alive=%s a_alive=%s b_alive=%s udp7240=%s" % (
        ded.poll() is None,
        a_alive,
        b_alive,
        port_listening(7240),
    )
    print(msg)
    lua = (RT / "Modules" / "WSE2PoCConnect" / "lua" / "poc_status.txt").read_text(
        encoding="utf-8", errors="replace"
    )
    if a_alive and b_alive and lua.count("CONNECT result ok=true") >= 2:
        RESULT.write_text("PASS two WSE2 clients launched and issued connect\n" + msg + "\n" + lua, encoding="utf-8")
        print("PASS")
        return 0
    RESULT.write_text("INCOMPLETE\n" + msg + "\n" + lua, encoding="utf-8")
    print("See", RESULT)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
