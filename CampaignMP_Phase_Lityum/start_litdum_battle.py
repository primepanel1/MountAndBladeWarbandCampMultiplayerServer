#!/usr/bin/env python3
"""Start LitdumBattle dedicated + two WSE2 clients (Phase 8 Native Battle untouched).

Uses UDP 7248 and mutex-patched p8a/p8b so Litdum campaign A/B can stay up.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P8 = WARBAND / "CampaignMP_Phase8"
RT = P8 / "runtime"
MODULE_NAME = "LitdumBattle"
CONFIG_NAME = "LitdumBattle.txt"
# The dedicated and both clients are launched out of RT, so the live module is
# the Phase 8 copy. The dev tree links it to the Litdum runtime; a packaged
# bundle has two real copies and only this one is the one the game reads.
MOD = RT / "Modules" / MODULE_NAME
RESULT = LIT / "litdum_battle_result.txt"
PIDS = LIT / "litdum_battle_pids.txt"
BLOG = LIT / "litdum_battle.log"
PORT = 7248

if str(LIT) not in sys.path:
    sys.path.insert(0, str(LIT))
if str(WARBAND / "CampaignMP_Phase7") not in sys.path:
    sys.path.append(str(WARBAND / "CampaignMP_Phase7"))
import server_passwords  # noqa: E402
from launcher_server import load_launcher_server  # noqa: E402

_SRV_CFG = load_launcher_server()
BATTLE_HOST = str(_SRV_CFG.get("battle_host") or "127.0.0.1")
PORT = int(_SRV_CFG.get("battle_port") or PORT)

_BODY84 = bytes.fromhex(
    "00000000ffffffff0100008001000000dbb66ddbb66ddb36dbb61d00000000"
    "00000000000000000000000000010000000000000000000000000000000000"
    "00000000000000000000000000000000000000000000"
)


def blog(*parts: object) -> None:
    line = time.strftime("%H:%M:%S ") + " ".join(str(p) for p in parts)
    try:
        # The console hub may be gone; the log file is the real record.
        print(line, flush=True)
    except (OSError, ValueError, AttributeError):
        pass
    try:
        with BLOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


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
        blog("backed up live WSE2 profiles.dat")


def install_live_profile(name: str) -> None:
    write_single_profile(live_profiles_path(), name)


def client_env(slot: str, profile: str) -> dict:
    env = os.environ.copy()
    appdata = RT / "appdata" / slot
    write_single_profile(appdata / "Mount&Blade Warband WSE2" / "profiles.dat", profile)
    env["APPDATA"] = str(appdata)
    return env


def map_from_campaign_state() -> tuple[int | None, str]:
    """terrain id + dedicated scene name. Missing map keeps LitdumBattle.txt default."""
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
    path = LIT / "campaign_state.txt"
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


def _litdum_battle_txt() -> Path:
    """Dev tree keeps the template next to this script; the server bundle
    already ships a copy under Phase8/runtime (the dedicated working dir)."""
    for path in (LIT / "LitdumBattle.txt", RT / "LitdumBattle.txt"):
        if path.is_file():
            return path
    raise FileNotFoundError(
        "LitdumBattle.txt missing from %s and %s" % (LIT, RT)
    )


def write_runtime_native_txt(join: str = "") -> str:
    # The server only reads its password here, at its start (setting it from
    # Lua has no effect: an empty server does not tick).
    src = _litdum_battle_txt().read_text(encoding="utf-8", errors="replace")
    src = server_passwords.fill(src, join or server_passwords.new_password())
    terrain, map_name = map_from_campaign_state()
    if not map_name:
        (RT / CONFIG_NAME).write_text(src, encoding="utf-8")
        blog("dedicated map: LitdumBattle.txt default (open field)")
        return "random_multi_plain_medium"
    lines = []
    for line in src.splitlines():
        if line.startswith("set_map ") or line.startswith("add_map "):
            lines.append("%s %s" % (line.split()[0], map_name))
        else:
            lines.append(line)
    (RT / CONFIG_NAME).write_text("\n".join(lines) + "\n", encoding="utf-8")
    blog("dedicated map:", map_name, "terrain=", terrain)
    return map_name


def battle_password() -> str:
    """The join password of the battle the controller started last."""
    try:
        fight = json.loads((LIT / "runtime" / "battle_cache" / "battle.json").read_text(encoding="utf-8"))
        return str(fight.get("password") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def refresh_module(join: str = "") -> None:
    from setup_litdum_battle import setup_litdum_battle
    from patch_litdum_battle import patch_all
    from join_battle import DEFAULT_A, DEFAULT_B, DEFAULT_MAP, write_campaign_state

    setup_litdum_battle()
    if not (LIT / "campaign_state.txt").is_file():
        write_campaign_state(DEFAULT_A, DEFAULT_B, 3, DEFAULT_MAP)
    patch_all(MOD)
    write_runtime_native_txt(join)


def kill_pid_tree(pid: int) -> None:
    if not pid or pid <= 0:
        return
    subprocess.call(
        ["taskkill", "/F", "/T", "/PID", str(pid)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def kill_litdum_battle() -> None:
    pids_path = PIDS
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
    kill_dedicated()


def kill_dedicated() -> None:
    if os.name == "nt":
        subprocess.call(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                (
                    "Get-CimInstance Win32_Process |"
                    " Where-Object {"
                    " $_.Name -eq 'mb_warband_wse2_dedicated.exe'"
                    " -and $_.CommandLine -match 'LitdumBattle'"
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
            blog("waiting for round end... " + living)
        time.sleep(0.5)
    return None


def write_team(team: int) -> None:
    lua = MOD / "lua"
    lua.mkdir(parents=True, exist_ok=True)
    (lua / "team.txt").write_text("%d\n" % team, encoding="ascii")
    (lua / "join_now.txt").write_text("1\n", encoding="ascii")
    (lua / "connect_addr.txt").write_text(
        "%s:%d\n" % (BATTLE_HOST, PORT), encoding="ascii"
    )
    (lua / "connect_pass.txt").write_text(
        server_passwords.join_password(RT / CONFIG_NAME) + "\n", encoding="ascii")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--dedicated-only",
        action="store_true",
        help="Start dedicated only; remote clients connect from their machines.",
    )
    args = ap.parse_args()
    dedicated_only = bool(args.dedicated_only)

    try:
        BLOG.write_text("", encoding="utf-8")
    except OSError:
        pass
    blog("=== LitdumBattle session start ===")
    if dedicated_only:
        blog("mode: dedicated-only (distributed clients join remotely)")
    exe_d = RT / "mb_warband_wse2_dedicated.exe"
    exe_a = RT / "mb_warband_wse2_p8a.exe"
    exe_b = RT / "mb_warband_wse2_p8b.exe"
    if not exe_d.is_file():
        blog("Phase 8 runtime dedicated exe missing at", exe_d)
        return 1

    blog("Stopping previous LitdumBattle clients/dedicated (Phase 8 Native untouched)...")
    kill_litdum_battle()
    for _ in range(20):
        if not port_listening(PORT):
            break
        time.sleep(0.25)
    if port_listening(PORT):
        blog("UDP %d still in use after LitdumBattle pid kill." % PORT)
        RESULT.write_text("FAIL port %d in use\n" % PORT, encoding="utf-8")
        return 1

    refresh_module()
    flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0

    write_team(0)
    blog("Starting LitdumBattle dedicated on UDP %d..." % PORT)
    ded_cmd = [
        str(exe_d),
        "--config-path",
        "server_config.ini",
        "-r",
        CONFIG_NAME,
        "--module",
        MODULE_NAME,
    ]
    launcher = WARBAND / "LAUNCHER_PRIME" / "launch_with_banner.py"
    if launcher.is_file():
        ded_argv = [
            sys.executable,
            str(launcher),
            "--banner",
            "battle",
            "--title",
            "LitdumBattle UDP %d" % PORT,
            "--",
        ] + ded_cmd
    else:
        ded_argv = ded_cmd
    ded = subprocess.Popen(
        ded_argv,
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
            blog("Dedicated exited early", ded.returncode)
            RESULT.write_text("FAIL dedicated exited\n", encoding="utf-8")
            return 1
    blog("dedicated pid", ded.pid, "udp%d" % PORT, ready)
    if not ready:
        RESULT.write_text("FAIL dedicated did not bind %d\n" % PORT, encoding="utf-8")
        return 1

    try:
        from join_battle import write_battle_state

        write_battle_state("running")
        blog("battle_cache state=running (clients may join)")
    except Exception as exc:
        blog("WARN could not write battle_cache state:", exc)

    ca = cb = None
    lua = ""
    body = ""
    if dedicated_only:
        blog("Dedicated up — waiting for remote clients and round end...")
        PIDS.write_text("dedicated=%s\n" % ded.pid, encoding="ascii")
        found = wait_battle_result(20 * 60)
        result_text = ""
        if found is not None:
            result_text = found.read_text(encoding="utf-8", errors="replace")
            (LIT / "battle_result.txt").write_text(result_text, encoding="utf-8")
            blog("battle result:")
            blog(result_text.rstrip())
        else:
            blog("Timed out waiting for round end")
        blog("Closing dedicated...")
        if ded.poll() is None:
            kill_pid_tree(ded.pid)
            try:
                ded.kill()
            except OSError:
                pass
        kill_litdum_battle()
        RESULT.write_text(
            ("PASS round recorded\n" if result_text else "TIMEOUT no battle_result\n") + result_text,
            encoding="utf-8",
        )
        return 0 if result_text else 2

    blog("Starting client A (team 0, MutE0, profile PlayerA)...")
    backup_live_profiles()
    install_live_profile("PlayerA")
    ca = subprocess.Popen(
        [str(exe_a), "--module", MODULE_NAME, "--no-intro"],
        cwd=str(RT),
        env=client_env("p8a", "PlayerA"),
        creationflags=flags,
    )
    if not wait_lua("dedicated=false team=0", 90):
        blog("Client A lua did not cache team 0 (still starting B after timeout)")
    write_team(1)
    install_live_profile("PlayerB")
    blog("Starting client B (team 1, MutF0, profile PlayerB)...")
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
    blog(msg)
    PIDS.write_text(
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
        blog("See", RESULT)
        return 2

    blog("PASS (clients connected). Waiting for round 1 to end...")
    found = wait_battle_result(20 * 60)
    result_text = ""
    if found is not None:
        result_text = found.read_text(encoding="utf-8", errors="replace")
        (LIT / "battle_result.txt").write_text(result_text, encoding="utf-8")
        blog("battle result:")
        blog(result_text.rstrip())
    else:
        blog("Timed out waiting for round end")

    blog("Closing LitdumBattle windows so round 2 cannot start...")
    for proc in (ca, cb, ded):
        if proc is not None and proc.poll() is None:
            kill_pid_tree(proc.pid)
            try:
                proc.kill()
            except OSError:
                pass
    kill_litdum_battle()
    time.sleep(2)
    still = []
    if ca and ca.poll() is None:
        still.append("clientA")
    if cb and cb.poll() is None:
        still.append("clientB")
    if ded.poll() is None:
        still.append("dedicated")
    if still:
        blog("still running after kill:", ", ".join(still), "(close them if they stay up)")
    else:
        blog("LitdumBattle windows closed")
    RESULT.write_text(
        ("PASS round recorded\n" if result_text else "TIMEOUT no battle_result\n")
        + result_text
        + body,
        encoding="utf-8",
    )
    return 0 if result_text else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        blog("FATAL", exc)
        import traceback

        traceback.print_exc()
        try:
            with BLOG.open("a", encoding="utf-8") as f:
                traceback.print_exc(file=f)
        except OSError:
            pass
        raise SystemExit(1)
