#!/usr/bin/env python3
"""Phase 10 location tests.

Does not start LitdumSrcA/B, LitdumBattle, or Phase 9.
UDP 7250. Mutex p10a/p10b (MP) and p10c/p10d (campaign).

  py -3 start_location_test.py --direct --scene town_6_castle
  py -3 start_location_test.py --direct --scene town_6_center
  py -3 start_location_test.py --direct --scene village_12
  py -3 start_location_test.py --mismatch   # keep vs center -> no shared instance
  py -3 start_location_test.py --registry   # print discovery report
  py -3 start_location_test.py --campaign --scene town_6_castle
"""
from __future__ import annotations

import argparse
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

P10 = Path(__file__).resolve().parent
P7 = P10.parents[1] / "server/campaign"
P8 = P10.parents[1] / "server/battle"
RT = P10 / "runtime"
MOD = RT / "Modules" / "LocationMP"
CAMP_A = RT / "Modules" / "LocationCampA"
CAMP_B = RT / "Modules" / "LocationCampB"
RESULT = P10 / "location_test_result.txt"
PIDS = P10 / "location_test_pids.txt"
PORT = 7250
MODULE_NAME = "LocationMP"
CONFIG_NAME = "LocationMP.txt"
# Must NOT reuse PlayerA/PlayerB while campaign windows hold those profiles.
sys.path.append(str(P7 / "external_controller"))
from protocol import PLAYER_SLOTS, letter  # noqa: E402

LOCATION_MP_PROFILES = tuple("Location" + letter(s).upper() for s in PLAYER_SLOTS)

_BODY84 = bytes.fromhex(
    "00000000ffffffff0100008001000000dbb66ddbb66ddb36dbb61d00000000"
    "00000000000000000000000000010000000000000000000000000000000000"
    "00000000000000000000000000000000000000000000"
)

POC_SCENES = ("town_6_castle", "town_6_center", "village_12")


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


def _profiles_util():
    if str(P7) not in sys.path:
        sys.path.insert(0, str(P7))
    from profiles_util import install_live_profiles, write_profiles

    return install_live_profiles, write_profiles


def mp_profile_name(player_slot: str) -> str:
    return "Location" + player_slot.removeprefix("Player")


def prepare_mp_client_env(slot: str, player_slot: str) -> dict:
    """WSE2 reads the real Roaming profiles.dat — keep both Location* names there."""
    install_live_profiles, write_profiles = _profiles_util()
    mp_name = mp_profile_name(player_slot)
    selected = LOCATION_MP_PROFILES.index(mp_name)
    install_live_profiles(LOCATION_MP_PROFILES, selected)
    env = os.environ.copy()
    appdata = RT / "appdata" / slot
    prf = appdata / "Mount&Blade Warband WSE2" / "profiles.dat"
    write_profiles(prf, LOCATION_MP_PROFILES, selected)
    env["APPDATA"] = str(appdata)
    return env


def wait_client_window(pid: int, timeout: float = 75.0) -> bool:
    if str(P7) not in sys.path:
        sys.path.insert(0, str(P7))
    from phase7_clients import wait_client_window as _wait

    return _wait(int(pid), timeout)


def backup_live_profiles() -> None:
    src = live_profiles_path()
    bak = P10 / "live_profiles.dat.bak"
    if src.is_file() and not bak.is_file():
        shutil.copy2(src, bak)
    # Also keep Phase7-style backup for restore if needed.
    p7_bak = P7 / "live_profiles.dat.bak"
    if src.is_file() and not p7_bak.is_file():
        p7_bak.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, p7_bak)


def install_live_profile(name: str) -> None:
    """Legacy helper for LocationCamp* tests only — not for MP while campaign runs."""
    write_single_profile(live_profiles_path(), name)


def client_env(slot: str, profile: str) -> dict:
    env = os.environ.copy()
    appdata = RT / "appdata" / slot
    write_single_profile(appdata / "Mount&Blade Warband WSE2" / "profiles.dat", profile)
    env["APPDATA"] = str(appdata)
    return env


def kill_pid_tree(pid: int) -> None:
    if not pid or pid <= 0:
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0
    subprocess.call(
        ["taskkill", "/F", "/T", "/PID", str(pid)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )


def kill_phase10() -> None:
    pids = []
    if PIDS.is_file():
        for line in PIDS.read_text(encoding="ascii", errors="replace").splitlines():
            if "=" not in line:
                continue
            try:
                pids.append(int(line.split("=", 1)[1].strip()))
            except ValueError:
                pass
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        for exe in (
            "mb_warband_wse2_p10a.exe",
            "mb_warband_wse2_p10b.exe",
            "mb_warband_wse2_p10c.exe",
            "mb_warband_wse2_p10d.exe",
        ):
            subprocess.call(
                ["taskkill", "/F", "/T", "/IM", exe],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
            )
        for pid in pids:
            kill_pid_tree(pid)
        rt = str(RT).replace("'", "''")
        subprocess.call(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                (
                    "$rt = '%s';"
                    "Get-CimInstance Win32_Process |"
                    " Where-Object {"
                    " $_.ExecutablePath -and $_.ExecutablePath.StartsWith($rt)"
                    " } |"
                    " ForEach-Object {"
                    " taskkill /F /T /PID $_.ProcessId | Out-Null"
                    " }"
                )
                % rt,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(2)


def write_mp_team(team: int, join: bool, port: int | None = None, host: str = "127.0.0.1") -> None:
    lua = MOD / "lua"
    lua.mkdir(parents=True, exist_ok=True)
    (lua / "team.txt").write_text("%d\n" % team, encoding="ascii")
    (lua / "join_now.txt").write_text("1\n" if join else "0\n", encoding="ascii")
    # Do NOT hardcode 7250 — Location Manager may use any port (tavern/center/…).
    if port is not None:
        (lua / "connect_addr.txt").write_text("%s:%d\n" % (host, int(port)), encoding="ascii")


def wait_lua(needle: str, timeout: float) -> bool:
    path = MOD / "lua" / "poc_status.txt"
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.is_file() and needle in path.read_text(encoding="utf-8", errors="replace"):
            return True
        time.sleep(0.5)
    return False


def start_dedicated() -> subprocess.Popen:
    exe_d = RT / "mb_warband_wse2_dedicated.exe"
    flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
    print("Starting LocationMP dedicated on UDP %d..." % PORT)
    cmd = [
        str(exe_d),
        "--config-path",
        "server_config.ini",
        "-r",
        CONFIG_NAME,
        "--module",
        MODULE_NAME,
    ]
    launcher = Path(__file__).resolve().parents[2] / "launcher" / "launch_with_banner.py"
    if launcher.is_file():
        argv = [
            sys.executable,
            str(launcher),
            "--banner",
            "location",
            "--title",
            "LOC UDP %d" % PORT,
            "--",
        ] + cmd
    else:
        argv = cmd
    ded = subprocess.Popen(
        argv,
        cwd=str(RT),
        creationflags=flags,
    )
    for _ in range(50):
        time.sleep(0.5)
        if port_listening(PORT):
            print("dedicated pid", ded.pid, "udp%d" % PORT)
            return ded
        if ded.poll() is not None:
            log = RT / "dedicated_rgl_log.txt"
            if log.is_file():
                print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-12:]))
            raise RuntimeError("dedicated exited %s" % ded.returncode)
    raise RuntimeError("dedicated did not bind %d" % PORT)


_MP_REVEAL: set[int] = set()


def start_mp_client(
    slot: str,
    exe_name: str,
    profile: str,
    team: int,
    hidden: bool = False,
    port: int | None = None,
    host: str = "127.0.0.1",
) -> subprocess.Popen:
    """Launch Location MP client.

    Uses LocationA/LocationB profiles so we never collide with campaign PlayerA/B.
    """
    # GUI game: flags=0. CREATE_NO_WINDOW can prevent DlEmWin from ever appearing.
    flags = 0
    write_mp_team(team, True, port=port if port is not None else PORT, host=host)
    backup_live_profiles()
    mp_name = mp_profile_name(profile)
    print(
        "Starting MP client slot=%s profile=%s mp=%s team=%s hidden=%s port=%s"
        % (slot, profile, mp_name, team, hidden, port if port is not None else PORT)
    )
    env = prepare_mp_client_env(slot, profile)
    time.sleep(0.5)
    proc = subprocess.Popen(
        [str(RT / exe_name), "--module", MODULE_NAME, "--no-intro"],
        cwd=str(RT),
        env=env,
        creationflags=flags,
    )
    if not wait_client_window(proc.pid, 75.0):
        print("WARN: MP client window slow pid=%s profile=%s" % (proc.pid, mp_name))
    # Always force-visible after window appears (black + buried was common).
    reveal_mp_client(int(proc.pid))
    if hidden and os.name == "nt":
        def _hide_once() -> None:
            p7 = str(P8.parents[1] / "server/campaign")
            if p7 not in sys.path:
                sys.path.insert(0, p7)
            from window_util import set_pid_visible

            for _ in range(20):
                if proc.pid in _MP_REVEAL:
                    return
                time.sleep(0.25)
                if proc.pid in _MP_REVEAL:
                    return
                set_pid_visible(proc.pid, False)

        import threading

        threading.Thread(target=_hide_once, args=(), daemon=True).start()
    return proc


def reveal_mp_client(pid: int) -> None:
    """Stop hide race and force-show the Location MP window (gentle — no D3D spam)."""
    _MP_REVEAL.add(int(pid))
    p7 = str(P8.parents[1] / "server/campaign")
    if p7 not in sys.path:
        sys.path.insert(0, p7)
    from window_util import hide_aux_hwnds_for_pid, nudge_pid_redraw, set_pid_visible

    hide_aux_hwnds_for_pid(int(pid))
    set_pid_visible(int(pid), True)
    nudge_pid_redraw(int(pid))
    time.sleep(0.3)
    hide_aux_hwnds_for_pid(int(pid))
    set_pid_visible(int(pid), True)
    nudge_pid_redraw(int(pid))


def start_camp_client(slot: str, exe_name: str, module: str, profile: str) -> subprocess.Popen:
    flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
    install_live_profile(profile)
    print("Starting campaign", module, profile)
    return subprocess.Popen(
        [str(RT / exe_name), "--module", module, "--no-intro"],
        cwd=str(RT),
        env=client_env(slot, profile),
        creationflags=flags,
    )


def ensure_built() -> None:
    from build_location_registry import main as build_reg
    from setup_location_mp import setup_location_mp
    from patch_location_mp import patch_all

    build_reg()
    setup_location_mp()
    patch_all(MOD)


def prepare_instance(mp_scene: str) -> None:
    from location_coordinator import load_registry, write_active_location, write_dedicated_config, make_instance, Presence

    reg = load_registry()
    e = reg["by_mp_scene"].get(mp_scene)
    if not e:
        raise SystemExit("unknown scene %s" % mp_scene)
    members = [
        Presence("PlayerA", True, e["scene_id"], e["mp_scene"], e["location_id"], e["location_kind"], e["spawn_profile"], e["instance_key"]),
        Presence("PlayerB", True, e["scene_id"], e["mp_scene"], e["location_id"], e["location_kind"], e["spawn_profile"], e["instance_key"]),
    ]
    inst = make_instance(e["instance_key"], members, PORT)
    write_dedicated_config(P10 / CONFIG_NAME, RT / CONFIG_NAME, inst.mp_scene, PORT)
    write_active_location(MOD / "lua", inst)
    print("instance", inst.instance_key, "kind", inst.location_kind, "profile", inst.spawn_profile)


def run_registry_report() -> int:
    from build_location_registry import main as build_reg

    build_reg()
    report = (P10 / "REGISTRY_REPORT.txt").read_text(encoding="utf-8")
    print(report)
    RESULT.write_text("REGISTRY\n" + report, encoding="utf-8")
    return 0


def run_mismatch() -> int:
    """Test 4: A keep + B center => coordinator must NOT open a shared instance."""
    from location_coordinator import (
        Presence,
        group_by_instance,
        load_registry,
        make_instance,
    )

    ensure_built()
    reg = load_registry()
    keep = reg["by_mp_scene"]["town_6_castle"]
    center = reg["by_mp_scene"]["town_6_center"]
    a = Presence(
        "PlayerA", True, keep["scene_id"], keep["mp_scene"], keep["location_id"],
        keep["location_kind"], keep["spawn_profile"], keep["instance_key"],
    )
    b = Presence(
        "PlayerB", True, center["scene_id"], center["mp_scene"], center["location_id"],
        center["location_kind"], center["spawn_profile"], center["instance_key"],
    )
    groups = group_by_instance([a, b])
    shared = [k for k, v in groups.items() if len(v) >= 2]
    ok = len(shared) == 0 and a.instance_key != b.instance_key
    msg = (
        "mismatch keep=%s center=%s shared_groups=%s PASS=%s"
        % (a.instance_key, b.instance_key, shared, ok)
    )
    print(msg)
    RESULT.write_text(("PASS\n" if ok else "FAIL\n") + msg + "\n", encoding="utf-8")
    return 0 if ok else 2


def run_direct(mp_scene: str) -> int:
    kill_phase10()
    ensure_built()
    prepare_instance(mp_scene)
    for _ in range(20):
        if not port_listening(PORT):
            break
        time.sleep(0.25)
    if port_listening(PORT):
        RESULT.write_text("FAIL port %d in use\n" % PORT, encoding="utf-8")
        return 1
    backup_live_profiles()
    (MOD / "lua" / "poc_status.txt").write_text("reset\n", encoding="ascii")
    ded = start_dedicated()
    ca = start_mp_client("p10a", "mb_warband_wse2_p10a.exe", "PlayerA", 0)
    wait_lua("dedicated=false", 90)
    cb = start_mp_client("p10b", "mb_warband_wse2_p10b.exe", "PlayerB", 1)
    wait_lua("CONNECT result ok=true", 50)
    time.sleep(20)
    lua = ""
    lua_path = MOD / "lua" / "poc_status.txt"
    if lua_path.is_file():
        lua = lua_path.read_text(encoding="utf-8", errors="replace")
    connects = lua.count("CONNECT result ok=true")
    msg = "direct scene=%s dedicated_alive=%s a=%s b=%s connects=%d" % (
        mp_scene,
        ded.poll() is None,
        ca.poll() is None,
        cb.poll() is None,
        connects,
    )
    print(msg)
    PIDS.write_text("dedicated=%s\nmp_a=%s\nmp_b=%s\n" % (ded.pid, ca.pid, cb.pid), encoding="ascii")
    ok = ca.poll() is None and cb.poll() is None and connects >= 2
    RESULT.write_text(("PASS\n" if ok else "INCOMPLETE\n") + msg + "\n" + lua[-4000:], encoding="utf-8")
    print("Walk together; both humans are real MP players. See", RESULT)
    return 0 if ok else 2


def run_campaign(mp_scene: str) -> int:
    from setup_location_camp import setup_location_camp
    from location_coordinator import LocationCoordinator, load_registry

    kill_phase10()
    ensure_built()
    setup_location_camp()
    for _ in range(20):
        if not port_listening(PORT):
            break
        time.sleep(0.25)
    if port_listening(PORT):
        RESULT.write_text("FAIL port %d in use\n" % PORT, encoding="utf-8")
        return 1
    backup_live_profiles()
    (MOD / "lua" / "poc_status.txt").write_text("reset\n", encoding="ascii")
    for camp in (CAMP_A, CAMP_B):
        pres = camp / "lua" / "location_presence.txt"
        if pres.is_file():
            pres.unlink()
        (camp / "lua" / "poc_status.txt").write_text("reset\n", encoding="ascii")
    write_mp_team(0, False)

    e = load_registry()["by_mp_scene"][mp_scene]
    print("Walk both campaigns into", e["mp_scene"], "(%s)" % e["location_kind"])
    print("Coordinator waits for matching instance_key", e["instance_key"])

    camp_a = start_camp_client("p10c", "mb_warband_wse2_p10c.exe", "LocationCampA", "PlayerA")
    time.sleep(8)
    camp_b = start_camp_client("p10d", "mb_warband_wse2_p10d.exe", "LocationCampB", "PlayerB")
    PIDS.write_text("camp_a=%s\ncamp_b=%s\n" % (camp_a.pid, camp_b.pid), encoding="ascii")

    coord = LocationCoordinator(
        [CAMP_A, CAMP_B],
        MOD,
        P10 / CONFIG_NAME,
        RT / CONFIG_NAME,
        PORT,
    )
    inst = coord.wait_for_shared(timeout=45 * 60, poll_s=1.0)
    if inst is None:
        RESULT.write_text("INCOMPLETE no shared presence\n", encoding="utf-8")
        print("Timed out waiting for both players in same location")
        return 2
    print("shared instance", inst.instance_key, "players", inst.players)
    ded = start_dedicated()
    mp_a = start_mp_client("p10a", "mb_warband_wse2_p10a.exe", "PlayerA", 0)
    wait_lua("dedicated=false", 90)
    mp_b = start_mp_client("p10b", "mb_warband_wse2_p10b.exe", "PlayerB", 1)
    wait_lua("CONNECT result ok=true", 50)
    time.sleep(15)
    lua = ""
    if (MOD / "lua" / "poc_status.txt").is_file():
        lua = (MOD / "lua" / "poc_status.txt").read_text(encoding="utf-8", errors="replace")
    connects = lua.count("CONNECT result ok=true")
    msg = "campaign key=%s connects=%d" % (inst.instance_key, connects)
    print(msg)
    PIDS.write_text(
        "dedicated=%s\ncamp_a=%s\ncamp_b=%s\nmp_a=%s\nmp_b=%s\n"
        % (ded.pid, camp_a.pid, camp_b.pid, mp_a.pid, mp_b.pid),
        encoding="ascii",
    )
    ok = connects >= 2
    RESULT.write_text(("PASS\n" if ok else "INCOMPLETE\n") + msg + "\n" + lua[-4000:], encoding="utf-8")
    return 0 if ok else 2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--direct", action="store_true")
    parser.add_argument("--campaign", action="store_true")
    parser.add_argument("--mismatch", action="store_true", help="Test 4: different scenes")
    parser.add_argument("--registry", action="store_true")
    parser.add_argument("--scene", default="town_6_castle", choices=list(POC_SCENES))
    args = parser.parse_args()
    if not (P8 / "runtime" / "mb_warband_wse2_dedicated.exe").is_file():
        print("Phase 8 dedicated exe missing")
        return 1
    modes = sum(bool(x) for x in (args.direct, args.campaign, args.mismatch, args.registry))
    if modes != 1:
        print("pick exactly one of --direct --campaign --mismatch --registry")
        return 1
    if args.registry:
        return run_registry_report()
    if args.mismatch:
        return run_mismatch()
    if args.direct:
        return run_direct(args.scene)
    return run_campaign(args.scene)


if __name__ == "__main__":
    raise SystemExit(main())
