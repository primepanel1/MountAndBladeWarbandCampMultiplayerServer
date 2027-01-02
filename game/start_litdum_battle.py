#!/usr/bin/env python3
"""What the battle server (start_battle_daemon.py) and the battle clients
(start_battle_bridge.py) share: ports, module, config, profiles."""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P8 = WARBAND / "server/battle"

if str(LIT) not in sys.path:
    sys.path.insert(0, str(LIT))
import battle_server  # noqa: E402
from battle_server import CONFIG_NAME, MODULE_NAME, RT, own_file  # noqa: E402

# The dedicated and both clients are launched out of RT, so the live module is
# the Phase 8 copy. The dev tree links it to the Litdum runtime; a packaged
# bundle has two real copies and only this one is the one the game reads.
MOD = RT / "Modules" / MODULE_NAME
RESULT = LIT / "litdum_battle_result.txt"
PIDS = own_file("litdum_battle_pids.txt")
BLOG = own_file("litdum_battle.log")
PORT = 7248

if str(WARBAND / "server/campaign") not in sys.path:
    sys.path.append(str(WARBAND / "server/campaign"))
import server_passwords  # noqa: E402
from launcher_server import load_launcher_server  # noqa: E402

_SRV_CFG = load_launcher_server()
BATTLE_HOST = str(_SRV_CFG.get("battle_host") or "127.0.0.1")
PORT = int(_SRV_CFG.get("battle_port") or PORT) - battle_server.INDEX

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
    path = battle_server.CAMPAIGN_STATE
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
    for path in (LIT / "LitdumBattle.txt", RT / "LitdumBattle.txt"):      # the template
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
    src = re.sub(r"(?m)^set_port .*$", "set_port %d" % PORT, src)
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
        fight = json.loads((battle_server.CACHE / "battle.json").read_text(encoding="utf-8"))
        return str(fight.get("password") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def refresh_module(join: str = "") -> None:
    from setup_litdum_battle import setup_litdum_battle
    from patch_litdum_battle import patch_all
    from join_battle import DEFAULT_A, DEFAULT_B, DEFAULT_MAP, write_campaign_state

    if battle_server.INDEX:
        battle_server.ensure_runtime()
    else:
        setup_litdum_battle()
    if not battle_server.CAMPAIGN_STATE.is_file():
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
                    " -and $_.CommandLine -match '-r %s '"
                    " } |"
                    " ForEach-Object {"
                    " taskkill /F /T /PID $_.ProcessId | Out-Null;"
                    " Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue"
                    " }"
                ) % CONFIG_NAME.replace(".", "\\."),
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
    from join_battle import battle      # the server's own rules, not in a player's folder

    path = MOD / "lua" / "battle_result.txt"
    now_file, watch = MOD / "lua" / battle.NOW_NAME, battle.Watch()
    deadline = time.time() + timeout
    last_note = 0.0
    while time.time() < deadline:
        if path.is_file() and path.stat().st_size > 0:
            return path
        left = watch.look(now_file.read_text(encoding="utf-8", errors="replace") if now_file.is_file() else None)
        if left is not None:
            blog("everybody has left the battle" if left else "nobody came to the battle")
            if not left:
                return None
            path.write_text(left, encoding="utf-8")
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


