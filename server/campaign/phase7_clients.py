"""Campaign + hidden battle clients. Campaign is not killed on Accept."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict

P7 = Path(__file__).resolve().parent
WARBAND = P7.parents[1]
P6_RT = WARBAND / "archive/wse2_poc" / "runtime"
RT = P7 / "runtime"
PIDS = RT / "phase7_pids.txt"
BATTLE_MODULE = "WSE2PoCConnect"
_hide_stop: Dict[int, bool] = {}

CLIENTS = (
    ("campaign_a", "mb_warband_wse2_a.exe", b"WSE2 MutA0", "RemotePlayerPhase7A", False, "PlayerA"),
    ("campaign_b", "mb_warband_wse2_b.exe", b"WSE2 MutB0", "RemotePlayerPhase7B", False, "PlayerB"),
    ("battle_c", "mb_warband_wse2_c.exe", b"WSE2 MutC0", BATTLE_MODULE, True, "PlayerA"),
    ("battle_d", "mb_warband_wse2_d.exe", b"WSE2 MutD0", BATTLE_MODULE, True, "PlayerB"),
)
LIVE_PROFILES = ("PlayerA", "PlayerB")


def _flags(hidden: bool) -> int:
    if os.name != "nt":
        return 0
    if hidden:
        return subprocess.CREATE_NO_WINDOW
    return subprocess.CREATE_NEW_CONSOLE


def write_pids(pids: Dict[str, int]) -> None:
    lines = ["%s=%s" % (k, v) for k, v in pids.items()]
    PIDS.write_text("\n".join(lines) + "\n", encoding="ascii")


def read_pids() -> Dict[str, int]:
    out: Dict[str, int] = {}
    if not PIDS.is_file():
        return out
    for line in PIDS.read_text(encoding="ascii", errors="replace").splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        try:
            out[k.strip()] = int(v.strip())
        except ValueError:
            pass
    return out


def patch_mutex_exe(dst_name: str, mutex: bytes) -> Path:
    src = RT / "mb_warband_wse2.exe"
    dst = RT / dst_name
    if dst.is_file() and mutex in dst.read_bytes():
        return dst
    data = bytearray(src.read_bytes())
    if b"WSE2 Mutex" not in data:
        print("WSE2 Mutex string missing in", src.name)
        return dst
    data = data.replace(b"WSE2 Mutex", mutex)
    try:
        dst.write_bytes(bytes(data))
        print("patched mutex", dst_name, mutex.decode("ascii"))
    except OSError as exc:
        print("mutex patch skipped", dst_name, exc)
    return dst


def patch_all_mutex_exes() -> None:
    for _key, exe, mutex, _mod, _hidden, _profile in CLIENTS:
        patch_mutex_exe(exe, mutex)


def kill_battle_clients() -> None:
    if os.name != "nt":
        return
    for exe in ("mb_warband_wse2_c.exe", "mb_warband_wse2_d.exe"):
        subprocess.call(
            ["taskkill", "/F", "/IM", exe],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def kill_phase7_clients() -> None:
    if os.name != "nt":
        return
    for _k, exe, _m, _mod, _h, _p in CLIENTS:
        subprocess.call(
            ["taskkill", "/F", "/IM", exe],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def ensure_battle_module_copy() -> None:
    """Own copy so Phase 7 can write lua without touching Phase 6."""
    src = P6_RT / "Modules" / BATTLE_MODULE
    dst = RT / "Modules" / BATTLE_MODULE
    if not src.is_dir():
        print("WARNING: Phase 6 WSE2PoCConnect missing at", src)
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    is_junction = False
    if dst.exists():
        rc = subprocess.call(
            ["cmd", "/c", "fsutil", "reparsepoint", "query", str(dst)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        is_junction = rc == 0
    if is_junction:
        subprocess.call(["cmd", "/c", "rmdir", str(dst)])
    if not dst.is_dir():
        print("copy WSE2PoCConnect into Phase 7 runtime (Phase 6 unchanged)...")
        shutil.copytree(src, dst)
    lua_src = P7 / "lua_battle.lua"
    lua_dst = dst / "lua" / "main.lua"
    lua_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(lua_src, lua_dst)
    join = dst / "lua" / "join_now.txt"
    join.write_text("0\n", encoding="ascii")
    addr = dst / "lua" / "connect_addr.txt"
    if not addr.is_file():
        addr.write_text("127.0.0.1:7240\n", encoding="ascii")


def clear_battle_join() -> None:
    p = RT / "Modules" / BATTLE_MODULE / "lua" / "join_now.txt"
    if p.parent.is_dir():
        p.write_text("0\n", encoding="ascii")


def arm_battle_join() -> None:
    lua = RT / "Modules" / BATTLE_MODULE / "lua"
    lua.mkdir(parents=True, exist_ok=True)
    (lua / "join_now.txt").write_text("1\n", encoding="ascii")
    (lua / "connect_addr.txt").write_text("127.0.0.1:7240\n", encoding="ascii")


def pid_alive(pid: int) -> bool:
    if not pid:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)         # asks only, sends nothing
        except OSError:
            return False
        return True
    import ctypes
    from ctypes import wintypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    handle = ctypes.windll.kernel32.OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid)
    )
    if not handle:
        return False
    code = wintypes.DWORD()
    ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(handle)
    return int(code.value) == STILL_ACTIVE


def _client_env(slot: str, profile: str, team: int | None) -> dict:
    env = os.environ.copy()
    appdata = RT / "appdata" / slot
    from profiles_util import prepare_isolated_appdata

    env["APPDATA"] = str(prepare_isolated_appdata(appdata, profile))
    if team is not None:
        env["PHASE7_TEAM"] = str(int(team))
    return env


def _hide_later(pid: int) -> None:
    from window_util import set_pid_visible

    for _ in range(40):
        if _hide_stop.get(int(pid)):
            return
        time.sleep(0.5)
        if _hide_stop.get(int(pid)):
            return
        set_pid_visible(pid, False)


def launch_client(
    exe_name: str,
    module: str,
    hidden: bool,
    profile: str,
    slot: str,
    team: int | None = None,
) -> subprocess.Popen:
    exe = RT / exe_name
    from profiles_util import backup_live_profiles, install_live_profiles

    backup_live_profiles(P7 / "live_profiles.dat.bak")
    # Keep both names in the live file. A single-name rewrite greys
    # Start a New Game on the other window (profile in use / missing).
    selected = 1 if profile == "PlayerB" else 0
    install_live_profiles(LIVE_PROFILES, selected)
    if team is not None:
        team_file = RT / "Modules" / BATTLE_MODULE / "lua" / "team.txt"
        team_file.parent.mkdir(parents=True, exist_ok=True)
        team_file.write_text("%s\n" % int(team), encoding="ascii")
    time.sleep(0.4)
    env = _client_env(slot, profile, team)
    si = None
    if hidden and os.name == "nt":
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 0
    proc = subprocess.Popen(
        [str(exe), "--module", module, "--no-intro"],
        cwd=str(RT),
        env=env,
        creationflags=_flags(hidden),
        startupinfo=si,
    )
    if hidden:
        threading.Thread(target=_hide_later, args=(proc.pid,), daemon=True).start()
    return proc


def wait_client_window(pid: int, timeout: float = 45.0) -> bool:
    from window_util import hwnds_for_pid, nudge_pid_redraw

    deadline = time.time() + timeout
    while time.time() < deadline:
        hwnds = hwnds_for_pid(pid)
        if hwnds:
            try:
                launch = P7.parents[1] / "launcher"
                if str(launch) not in sys.path:
                    sys.path.insert(0, str(launch))
                from mount_launcher.services.app_icon import apply_hwnd_icon

                for hwnd in hwnds:
                    apply_hwnd_icon(hwnd)
            except Exception:
                pass
            # A must finish reading profiles.dat before we switch
            # the selected slot to PlayerB, or both windows lock one name.
            time.sleep(8.0)
            # DirectX often paints black until focus cycle — nudge like alt-tab.
            nudge_pid_redraw(pid)
            time.sleep(0.35)
            nudge_pid_redraw(pid)
            return True
        time.sleep(0.4)
    return False


def show_battle_hide_campaign() -> None:
    from window_util import set_pid_visible

    pids = read_pids()
    for key in ("campaign_a", "campaign_b"):
        if key in pids:
            set_pid_visible(pids[key], False)
    for key in ("battle_c", "battle_d"):
        if key in pids:
            _hide_stop[int(pids[key])] = True
            set_pid_visible(pids[key], True)


def show_campaign_hide_battle() -> None:
    from window_util import set_pid_visible

    pids = read_pids()
    for key in ("battle_c", "battle_d"):
        if key in pids:
            set_pid_visible(pids[key], False)
    for key in ("campaign_a", "campaign_b"):
        if key in pids:
            set_pid_visible(pids[key], True)


def window_director_loop(stop_event: threading.Event) -> None:
    """Restore campaign only after battle clients have run and then both exited."""
    restored = False
    saw_battle = False
    join_path = RT / "Modules" / BATTLE_MODULE / "lua" / "join_now.txt"
    while not stop_event.wait(1.0):
        pids = read_pids()
        armed = False
        if join_path.is_file():
            try:
                armed = "1" in join_path.read_text(encoding="ascii", errors="replace")
            except OSError:
                armed = False
        if not armed:
            restored = False
            saw_battle = False
            continue
        c = pids.get("battle_c")
        d = pids.get("battle_d")
        c_alive = bool(c and pid_alive(c))
        d_alive = bool(d and pid_alive(d))
        if c_alive or d_alive:
            saw_battle = True
        if restored:
            continue
        if saw_battle and not c_alive and not d_alive:
            show_campaign_hide_battle()
            restored = True
