#!/usr/bin/env python3
"""Start Phase 8 dedicated Native Battle + two WSE2 clients.

Does not touch Phase 4/5/6/7 processes or files. Uses UDP 7248 and
mutex-patched p8a/p8b exes so a running Phase 7 session can stay up.
"""
from __future__ import annotations

import os
import shutil
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

P8 = Path(__file__).resolve().parent
RT = P8 / "runtime"
MOD = RT / "Modules" / "Phase8Battle"
RESULT = P8 / "phase8_result.txt"
PORT = 7248
MODULE_NAME = "Phase8Battle"

_BODY84 = bytes.fromhex(
    "00000000ffffffff0100008001000000dbb66ddbb66ddb36dbb61d00000000"
    "00000000000000000000000000010000000000000000000000000000000000"
    "00000000000000000000000000000000000000000000"
)


def port_listening(port: int) -> bool:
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


def write_single_profile(path: Path, name: str) -> None:
    name_b = name.encode("ascii")
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = struct.pack("<III", 10, 0, 1)
    blob += struct.pack("<I", len(name_b)) + name_b + _BODY84
    path.write_bytes(blob)


def live_profiles_path() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Mount&Blade Warband WSE2" / "profiles.dat"


def backup_live_profiles() -> None:
    src = live_profiles_path()
    bak = P8 / "live_profiles.dat.bak"
    if src.is_file() and not bak.is_file():
        shutil.copy2(src, bak)
        print("backed up live WSE2 profiles.dat")


def install_live_profile(name: str) -> None:
    write_single_profile(live_profiles_path(), name)


def client_env(slot: str, profile: str) -> dict:
    env = os.environ.copy()
    appdata = RT / "appdata" / slot
    write_single_profile(appdata / "Mount&Blade Warband WSE2" / "profiles.dat", profile)
    env["APPDATA"] = str(appdata)
    return env


def map_from_campaign_state() -> tuple[int | None, str]:
    """terrain id + dedicated scene name. Standalone P8 keeps Native.txt default."""
    terrain_to_map = {
        0: "random_multi_plain_medium",
        1: "random_multi_steppe_medium",
        2: "random_multi_steppe_medium",
        3: "random_multi_plain_medium",
        4: "cmp_field_snow",
        5: "cmp_field_desert",
        7: "random_multi_plain_medium",
        8: "random_multi_plain_medium",
        9: "random_multi_steppe_medium",
        10: "random_multi_steppe_medium",
        11: "random_multi_plain_medium",
        12: "cmp_field_snow",
        13: "cmp_field_desert",
    }
    path = P8 / "campaign_state.txt"
    terrain = None
    map_name = ""
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("terrain="):
                raw = line.split("=", 1)[1].strip()
                try:
                    terrain = int(raw)
                except ValueError:
                    terrain = None
            elif line.startswith("map="):
                map_name = line.split("=", 1)[1].strip()
    if map_name and all(c.isalnum() or c == "_" for c in map_name):
        return terrain, map_name
    if terrain is not None:
        return terrain, terrain_to_map.get(terrain, "random_multi_plain_medium")
    return None, ""


def write_runtime_native_txt() -> str:
    sys.path.append(str(P8.parents[1] / "server/campaign"))
    from server_passwords import fill

    src = fill((P8 / "Native.txt").read_text(encoding="utf-8", errors="replace"))
    terrain, map_name = map_from_campaign_state()
    if not map_name:
        (RT / "Native.txt").write_text(src, encoding="utf-8")
        print("dedicated map: Native.txt default (open field)")
        return "random_multi_plain_medium"
    lines = []
    for line in src.splitlines():
        if line.startswith("set_map ") or line.startswith("add_map "):
            lines.append("%s %s" % (line.split()[0], map_name))
        else:
            lines.append(line)
    (RT / "Native.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("dedicated map:", map_name, "terrain=", terrain)
    return map_name


def refresh_module() -> None:
    from patch_module import patch_all

    patch_all(MOD)
    write_runtime_native_txt()


def kill_pid_tree(pid: int) -> None:
    if not pid or pid <= 0:
        return
    subprocess.call(
        ["taskkill", "/F", "/T", "/PID", str(pid)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def kill_phase8() -> None:
    pids_path = RT / "phase8_pids.txt"
    pids = []
    if pids_path.is_file():
        for line in pids_path.read_text(encoding="ascii", errors="replace").splitlines():
            if "=" not in line:
                continue
            try:
                pids.append(int(line.split("=", 1)[1].strip()))
            except ValueError:
                pass
    if os.name == "nt":
        for exe in ("mb_warband_wse2_p8a.exe", "mb_warband_wse2_p8b.exe"):
            subprocess.call(
                ["taskkill", "/F", "/T", "/IM", exe],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        for pid in pids:
            kill_pid_tree(pid)
        subprocess.call(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                (
                    "Get-CimInstance Win32_Process |"
                    " Where-Object {"
                    " $_.Name -eq 'mb_warband_wse2_dedicated.exe'"
                    " -and $_.CommandLine -match 'Phase8Battle'"
                    " } |"
                    " ForEach-Object {"
                    " taskkill /F /T /PID $_.ProcessId | Out-Null;"
                    " Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue"
                    " }"
                ),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(1)


def wait_lua(needle: str, timeout: float) -> bool:
    path = MOD / "lua" / "poc_status.txt"
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            if needle in text:
                return True
        time.sleep(0.5)
    return False


def wait_battle_result(timeout: float) -> Path | None:
    path = MOD / "lua" / "battle_result.txt"
    deadline = time.time() + timeout
    last_note = 0.0
    while time.time() < deadline:
        if path.is_file() and path.stat().st_size > 0:
            return path
        now = time.time()
        if now - last_note >= 15:
            last_note = now
            status = MOD / "lua" / "poc_status.txt"
            living = ""
            if status.is_file():
                lines = status.read_text(encoding="utf-8", errors="replace").splitlines()
                for line in reversed(lines):
                    if "living A=" in line or "ROUND END" in line:
                        living = line.strip()
                        break
            print("waiting for round end...", living)
        time.sleep(0.5)
    return None


def write_team(team: int) -> None:
    lua = MOD / "lua"
    lua.mkdir(parents=True, exist_ok=True)
    (lua / "team.txt").write_text("%d\n" % team, encoding="ascii")
    (lua / "join_now.txt").write_text("1\n", encoding="ascii")
    (lua / "connect_addr.txt").write_text("127.0.0.1:%d\n" % PORT, encoding="ascii")


def main() -> int:
    exe_d = RT / "mb_warband_wse2_dedicated.exe"
    exe_a = RT / "mb_warband_wse2_p8a.exe"
    exe_b = RT / "mb_warband_wse2_p8b.exe"
    if not exe_d.is_file() or not MOD.is_dir():
        print("Run setup_runtime.py first")
        return 1

    print("Stopping previous Phase 8 clients/dedicated (P4-P7 untouched)...")
    kill_phase8()
    for _ in range(20):
        if not port_listening(PORT):
            break
        time.sleep(0.25)
    if port_listening(PORT):
        print("UDP %d still in use after Phase 8 pid kill." % PORT)
        RESULT.write_text("FAIL port %d in use\n" % PORT, encoding="utf-8")
        return 1

    refresh_module()
    flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0

    write_team(0)
    print("Starting Phase 8 dedicated Native Battle on UDP %d..." % PORT)
    ded = subprocess.Popen(
        [
            str(exe_d),
            "--config-path",
            "server_config.ini",
            "-r",
            "Native.txt",
            "--module",
            MODULE_NAME,
        ],
        cwd=str(RT),
        creationflags=flags,
    )
    ready = False
    for _ in range(50):
        time.sleep(0.5)
        if port_listening(PORT):
            ready = True
            break
        if ded.poll() is not None:
            print("Dedicated exited early", ded.returncode)
            RESULT.write_text("FAIL dedicated exited\n", encoding="utf-8")
            return 1
    print("dedicated pid", ded.pid, "udp%d" % PORT, ready)
    if not ready:
        RESULT.write_text("FAIL dedicated did not bind %d\n" % PORT, encoding="utf-8")
        return 1

    print("Starting client A (team 0, MutE0, profile PlayerA)...")
    backup_live_profiles()
    install_live_profile("PlayerA")
    ca = subprocess.Popen(
        [str(exe_a), "--module", MODULE_NAME, "--no-intro"],
        cwd=str(RT),
        env=client_env("p8a", "PlayerA"),
        creationflags=flags,
    )
    if not wait_lua("dedicated=false team=0", 90):
        print("Client A lua did not cache team 0 (still starting B after timeout)")
    write_team(1)
    install_live_profile("PlayerB")
    print("Starting client B (team 1, MutF0, profile PlayerB)...")
    cb = subprocess.Popen(
        [str(exe_b), "--module", MODULE_NAME, "--no-intro"],
        cwd=str(RT),
        env=client_env("p8b", "PlayerB"),
        creationflags=flags,
    )
    wait_lua("CONNECT result ok=true", 40)
    time.sleep(25)
    a_alive = ca.poll() is None
    b_alive = cb.poll() is None
    lua = ""
    lua_path = MOD / "lua" / "poc_status.txt"
    if lua_path.is_file():
        lua = lua_path.read_text(encoding="utf-8", errors="replace")
    msg = "dedicated_alive=%s a_alive=%s b_alive=%s udp%d=%s" % (
        ded.poll() is None,
        a_alive,
        b_alive,
        PORT,
        port_listening(PORT),
    )
    print(msg)
    (RT / "phase8_pids.txt").write_text(
        "dedicated=%s\na=%s\nb=%s\n" % (ded.pid, ca.pid, cb.pid),
        encoding="ascii",
    )
    connects = lua.count("CONNECT result ok=true")
    visitors = lua.count("visitor e=")
    gear = lua.count("gear ") + lua.count("agent equipped")
    body = "\n".join(
        [
            msg,
            "connects=%d visitors_logged=%d gear_lines=%d" % (connects, visitors, gear),
            lua[-8000:],
        ]
    )
    if not (a_alive and b_alive and connects >= 2):
        RESULT.write_text("INCOMPLETE\n" + body, encoding="utf-8")
        print("See", RESULT)
        return 2

    print("PASS (clients connected). Waiting for round 1 to end...")
    found = wait_battle_result(20 * 60)
    result_text = ""
    if found is not None:
        result_text = found.read_text(encoding="utf-8", errors="replace")
        (P8 / "battle_result.txt").write_text(result_text, encoding="utf-8")
        print("battle result:")
        print(result_text.rstrip())
    else:
        print("Timed out waiting for round end")

    print("Closing Phase 8 windows so round 2 cannot start...")
    for proc in (ca, cb, ded):
        if proc is not None and proc.poll() is None:
            kill_pid_tree(proc.pid)
            try:
                proc.kill()
            except OSError:
                pass
    kill_phase8()
    time.sleep(2)
    still = []
    if ca.poll() is None:
        still.append("clientA")
    if cb.poll() is None:
        still.append("clientB")
    if ded.poll() is None:
        still.append("dedicated")
    if still:
        print("still running after kill:", ", ".join(still), "(close them if they stay up)")
    else:
        print("Phase 8 windows closed")
    RESULT.write_text(
        ("PASS round recorded\n" if result_text else "TIMEOUT no battle_result\n")
        + result_text
        + body,
        encoding="utf-8",
    )
    return 0 if result_text else 2


if __name__ == "__main__":
    raise SystemExit(main())
