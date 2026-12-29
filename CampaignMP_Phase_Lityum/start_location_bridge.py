#!/usr/bin/env python3
"""Location bridge for Litdum dual.

- Pre-warms Praven keep (town_6_castle) dedicated on UDP 7250 at start.
- When a campaign client enters that (or any) location, only MP clients join;
  dedicated is not restarted if the scene already matches.
- Campaign windows for entering players are hidden ASAP.
- Leaving / ESC Quit closes MP clients and restores the campaign window.
- Quit does not auto-reopen MP until the player leaves the location and enters again.
- Battle (7248) tears location clients down; dedicated is re-prewarmed after.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P7 = WARBAND / "CampaignMP_Phase7"
P10 = WARBAND / "CampaignMP_Phase10"
P11 = WARBAND / "CampaignMP_Phase11"
BATTLE_PORT = 7248
PORT = 7250
LOG = LIT / "location_bridge.log"
STOP = LIT / "location_bridge_stop.txt"

# Pre-warm this keep so entering Praven castle is connect-only.
PREWARM_MP_SCENE = "town_6_castle"
PREWARM_KEY = "%s:1" % PREWARM_MP_SCENE

SLOT_EXE = {
    "PlayerA": ("p10a", "mb_warband_wse2_p10a.exe", 0),
    "PlayerB": ("p10b", "mb_warband_wse2_p10b.exe", 1),
}
SLOT_CAMP = {"PlayerA": "campaign_a", "PlayerB": "campaign_b"}

if str(P7) not in sys.path:
    sys.path.insert(0, str(P7))
if str(P10) not in sys.path:
    sys.path.insert(0, str(P10))
if str(P11) not in sys.path:
    sys.path.insert(0, str(P11))

from location_coordinator import (  # noqa: E402
    Presence,
    group_by_instance,
    load_registry,
    make_instance,
    read_camp_presences,
    write_active_location,
)
from location_manager.ipc import ManagerIpcClient  # noqa: E402
from location_manager.manager import load_config as load_mgr_config  # noqa: E402
from phase7_clients import pid_alive, read_pids, write_pids  # noqa: E402
from start_location_test import (  # noqa: E402
    MOD,
    PIDS,
    port_listening,
    start_mp_client,
    write_mp_team,
)
from launcher_server import load_launcher_server  # noqa: E402
from window_util import set_pid_visible  # noqa: E402
from wor_layout import campaign_module_dirs  # noqa: E402

_MGR_CFG = load_mgr_config()
# launcher_server.json wins: it is the per-machine file the launcher writes, so a
# client bundle can point at a remote manager while the manager keeps its own
# local config.
_SRV_CFG = load_launcher_server()
LOCATION_HOST = str(_SRV_CFG.get("location_host") or "127.0.0.1")
MGR = ManagerIpcClient(
    str(_SRV_CFG.get("ipc_host") or _MGR_CFG.get("ipc_host", "127.0.0.1")),
    int(_SRV_CFG.get("ipc_port") or _MGR_CFG.get("ipc_port", 8765)),
    timeout=90.0,
)


def log(msg: str) -> None:
    line = time.strftime("%H:%M:%S") + " " + msg
    print(line, flush=True)
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


_WAITED_FOR_CAMPAIGN = False


def log_wait_once() -> None:
    """One line only — this runs every 0.75s while the client loads."""
    global _WAITED_FOR_CAMPAIGN
    if not _WAITED_FOR_CAMPAIGN:
        _WAITED_FOR_CAMPAIGN = True
        log("waiting for campaign client...")


def camp_mods() -> list[Path]:
    mods: list[Path] = []
    for name in ("LitdumSrcA", "LitdumSrcB", "LitdumSrc"):
        mods.extend(campaign_module_dirs(name))
    return [m for m in mods if (m / "lua").is_dir()]


def campaigns_alive() -> bool:
    pids = read_pids()
    a = pid_alive(int(pids.get("campaign_a") or 0))
    b = pid_alive(int(pids.get("campaign_b") or 0))
    if a or b:
        return True
    # Hub may start the bridge before pids are written, or pids go stale while
    # the WSE2 campaign exe is still up — detect the live process as fallback.
    return _campaign_exe_running()


def _campaign_exe_running() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        CreateToolhelp32Snapshot = kernel32.CreateToolhelp32Snapshot
        Process32FirstW = kernel32.Process32FirstW
        Process32NextW = kernel32.Process32NextW
        CloseHandle = kernel32.CloseHandle
        TH32CS_SNAPPROCESS = 0x00000002

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == -1:
            return False
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        found_pids: dict[str, int] = {}
        ok = Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            name = (entry.szExeFile or "").lower()
            pid = int(entry.th32ProcessID)
            if name == "mb_warband_wse2_a.exe":
                found_pids["campaign_a"] = pid
            elif name == "mb_warband_wse2_b.exe":
                found_pids["campaign_b"] = pid
            elif (
                name.startswith("mb_warband_wse2")
                and "dedicated" not in name
                and name.endswith(".exe")
                and "campaign_a" not in found_pids
            ):
                # Generic client fallback (single-exe layouts).
                found_pids.setdefault("campaign_a", pid)
            ok = Process32NextW(snap, ctypes.byref(entry))
        CloseHandle(snap)
        if found_pids:
            try:
                cur = read_pids()
                cur.update(found_pids)
                write_pids(cur)
            except Exception:
                pass
            return True
        return False
    except Exception:
        return False


_BATTLE_CACHE: tuple[float, bool] = (0.0, False)
_BATTLE_HTTP_AT = 0.0


def battle_active() -> bool:
    """True only when a real fight is in progress — NOT when battle dedicated is prewarmed.

    LitdumBattle dedicated always binds UDP 7248, so port_listening(7248) would
    permanently block Location MP attach. Cached — no tasklist.exe.
    """
    global _BATTLE_CACHE, _BATTLE_HTTP_AT
    now = time.time()
    cached_at, cached_val = _BATTLE_CACHE
    if now - cached_at < 2.0:
        return cached_val

    active = False
    try:
        from join_battle import read_battle_state

        st = (read_battle_state() or "").strip().lower()
        if st in ("accepted", "starting", "running"):
            active = True
    except Exception:
        pass
    # HTTP is slow when controller is down — poll at most every 10s.
    if not active and (now - _BATTLE_HTTP_AT) >= 10.0:
        _BATTLE_HTTP_AT = now
        try:
            from start_battle_bridge import fetch_status, status_urls

            st_obj = fetch_status(status_urls(_SRV_CFG))
            if st_obj:
                st = str(st_obj.get("state") or "").strip().lower()
                if st in ("accepted", "starting", "running"):
                    active = True
        except Exception:
            pass
    _BATTLE_CACHE = (now, active)
    return active


def want_stop() -> bool:
    return STOP.is_file()


def parse_request(path: Path) -> Presence | None:
    if not path.is_file():
        return None
    data: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip()
    if data.get("active", "0") in ("0", "", "false", "False"):
        return None
    mp = data.get("mp_scene") or ""
    if not mp:
        return None
    slot = data.get("player_slot") or "Player"
    key = data.get("instance_key") or ("%s:1" % mp)
    return Presence(
        player_slot=slot,
        active=True,
        scene_id=int(data.get("scene_id") or 0),
        mp_scene=mp,
        location_id=data.get("location_id") or "",
        location_kind=data.get("kind") or data.get("location_kind") or "",
        spawn_profile=data.get("spawn_profile") or "default",
        instance_key=key,
        source=path,
    )


def read_seamless_presences() -> list[Presence]:
    out: list[Presence] = []
    for mod in camp_mods():
        p = parse_request(mod / "lua" / "location_request.txt")
        if p:
            out.append(p)
    return out


def clear_slot_request(slot: str) -> None:
    for mod in camp_mods():
        path = mod / "lua" / "location_request.txt"
        p = parse_request(path)
        if p and p.player_slot == slot:
            try:
                path.unlink()
            except OSError:
                pass


def write_connect_addr(port: int) -> None:
    lua = MOD / "lua"
    lua.mkdir(parents=True, exist_ok=True)
    (lua / "connect_addr.txt").write_text(
        "%s:%d\n" % (LOCATION_HOST, int(port)), encoding="ascii"
    )
    # Client lua only dials while join_now=1 — keep it armed for every attach.
    (lua / "join_now.txt").write_text("1\n", encoding="ascii")


def active_instance():
    members = read_seamless_presences()
    if not members:
        members = [p for p in read_camp_presences(camp_mods()) if p.active and p.instance_key]
    groups = group_by_instance(members)
    candidates = [(k, v) for k, v in groups.items() if len(v) >= 1]
    if not candidates:
        return None
    candidates.sort(key=lambda kv: (-len(kv[1]), kv[0]))
    key, group = candidates[0]
    port = SESSION.port or PORT
    return make_instance(key, group, port)


def set_campaign_hidden(slots: list[str], hidden: bool) -> None:
    pids = read_pids()
    for slot in slots:
        key = SLOT_CAMP.get(slot)
        if not key or key not in pids:
            continue
        set_pid_visible(int(pids[key]), not hidden)


class Session:
    def __init__(self) -> None:
        self.mp_scene: str = ""
        self.key: str = ""
        self.dedicated_pid: int = 0
        self.port: int = PORT
        self.mp: dict[str, int] = {}
        # slot -> pid we already brought to the front, so the poll loop does not
        # re-assert window state (and clobber the player's own sizing) forever.
        self.shown: dict[str, int] = {}

    def clear_clients(self) -> None:
        self.mp.clear()
        self.shown.clear()

    def clear_all(self) -> None:
        self.mp_scene = ""
        self.key = ""
        self.dedicated_pid = 0
        self.port = PORT
        self.mp.clear()
        self.shown.clear()


SESSION = Session()
# Slots that Quit/closed Location MP while still inside the SP location.
# Do not auto-rejoin until their campaign presence goes inactive (leave keep).
OPTED_OUT: set[str] = set()
CONNECT_COOLDOWN: dict[str, float] = {}
CONNECT_FAILS: dict[str, int] = {}
MAX_CONNECT_FAILS = 3
CONNECT_COOLDOWN_SEC = 20.0


def present_active_slots() -> set[str]:
    slots: set[str] = set()
    for p in read_seamless_presences():
        slots.add(p.player_slot)
    for p in read_camp_presences(camp_mods()):
        if p.active and p.instance_key:
            slots.add(p.player_slot)
    return slots


def refresh_opted_out() -> None:
    present = present_active_slots()
    for slot in list(OPTED_OUT):
        if slot not in present:
            log("opt-out clear %s (left location — can rejoin next enter)" % slot)
            OPTED_OUT.discard(slot)
    for slot in list(CONNECT_FAILS.keys()):
        if slot not in present:
            CONNECT_FAILS.pop(slot, None)
            CONNECT_COOLDOWN.pop(slot, None)


def on_mp_quit(slot: str) -> None:
    """ESC Quit / window closed: restore campaign, block auto-rejoin."""
    OPTED_OUT.add(slot)
    clear_slot_request(slot)
    if slot in SESSION.mp:
        del SESSION.mp[slot]
    set_campaign_hidden([slot], False)
    # Force-show a few times — restore can race with hide from attach.
    for _ in range(6):
        set_campaign_hidden([slot], False)
        time.sleep(0.1)
    _merge_location_pids()
    log("MP quit %s — campaign map shown; rejoin after leave+reenter keep" % slot)


def poll_leave_flags() -> None:
    """ESC Quit writes leave_PlayerA/B.txt — restore campaign, do not relaunch."""
    lua = MOD / "lua"
    for slot in ("PlayerA", "PlayerB"):
        path = lua / ("leave_%s.txt" % slot)
        if not path.is_file():
            continue
        try:
            path.unlink()
        except OSError:
            pass
        log("leave flag %s" % slot)
        pid = SESSION.mp.get(slot)
        on_mp_quit(slot)
        if pid and pid_alive(int(pid)):
            _taskkill_pid(int(pid))


def clear_leave_flags() -> None:
    lua = MOD / "lua"
    for slot in ("PlayerA", "PlayerB"):
        path = lua / ("leave_%s.txt" % slot)
        if path.is_file():
            try:
                path.unlink()
            except OSError:
                pass


def reap_dead_mp_clients() -> None:
    for slot, pid in list(SESSION.mp.items()):
        if pid and not pid_alive(int(pid)):
            log("MP process dead %s pid=%s" % (slot, pid))
            on_mp_quit(slot)


MP_EXES = ("mb_warband_wse2_p10a.exe", "mb_warband_wse2_p10b.exe")

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0


def _taskkill_pid(pid: int) -> None:
    """Kill by PID without flashing a console (taskkill.exe window)."""
    subprocess.call(
        ["taskkill", "/F", "/T", "/PID", str(pid)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=_CREATE_NO_WINDOW,
    )


def _pids_for_image(exe_name: str) -> list[int]:
    """Find PIDs by image name via Toolhelp — no tasklist.exe console flash."""
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        TH32CS_SNAPPROCESS = 0x00000002

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        want = exe_name.lower()
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == -1:
            return []
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        pids: list[int] = []
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if (entry.szExeFile or "").lower() == want:
                pids.append(int(entry.th32ProcessID))
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        kernel32.CloseHandle(snap)
        return pids
    except Exception:
        return []


def _process_image_path(pid: int) -> str:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.windll.kernel32
    handle = k32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buf))
        if k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        k32.CloseHandle(handle)


def _sweep_orphan_mp_clients() -> None:
    """Kill leftover MP clients belonging to this bundle only.

    A second client folder on the same PC runs the very same exe names, so a
    machine-wide taskkill /IM would take its windows down as well. The trailing
    separator matters: without it "client" also matches "client_b".
    """
    root = str(WARBAND).lower().rstrip("\\/") + os.sep
    for exe in MP_EXES:
        for pid in _pids_for_image(exe):
            path = _process_image_path(pid).lower()
            if not path or not path.startswith(root):
                continue
            _taskkill_pid(pid)


def kill_mp_clients_only() -> None:
    for slot, pid in list(SESSION.mp.items()):
        if pid:
            _taskkill_pid(int(pid))
    _sweep_orphan_mp_clients()
    SESSION.clear_clients()
    write_mp_team(0, False)


def _merge_location_pids() -> None:
    pids = read_pids()
    for k in list(pids):
        if k.startswith("location_"):
            del pids[k]
    if SESSION.dedicated_pid:
        pids["location_dedicated"] = SESSION.dedicated_pid
    for slot, pid in SESSION.mp.items():
        pids["location_%s" % slot.lower()] = pid
    write_pids(pids)
    lines = ["dedicated=%s" % SESSION.dedicated_pid, "scene=%s" % SESSION.mp_scene]
    for slot, pid in SESSION.mp.items():
        lines.append("%s=%s" % (slot, pid))
    PIDS.write_text("\n".join(lines) + "\n", encoding="ascii")


def _instance_for_scene(mp_scene: str) -> object:
    reg = load_registry()
    e = reg["by_mp_scene"].get(mp_scene)
    if not e:
        raise KeyError(mp_scene)
    fake = Presence(
        "Prewarm",
        True,
        e["scene_id"],
        e["mp_scene"],
        e["location_id"],
        e["location_kind"],
        e["spawn_profile"],
        e["instance_key"],
    )
    return make_instance(e["instance_key"], [fake], SESSION.port or PORT)


def wait_manager(timeout: float = 60.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            resp = MGR.request({"cmd": "ping"})
            if resp.get("ok"):
                return True
        except OSError:
            pass
        time.sleep(0.5)
    return False


def ensure_dedicated(mp_scene: str) -> bool:
    """Ask Location Manager to ensure dedicated for mp_scene; write connect_addr."""
    try:
        resp = MGR.ensure(mp_scene)
    except OSError as exc:
        log("manager ensure failed: %s" % exc)
        return False
    if not resp.get("ok"):
        log("manager ensure error: %s" % resp.get("error"))
        return False
    loc = resp.get("location") or {}
    port = int(loc.get("port") or PORT)
    pid = int(loc.get("process_id") or 0)
    key = loc.get("instance_key") or ("%s:1" % mp_scene)
    write_connect_addr(port)
    try:
        inst = _instance_for_scene(mp_scene)
        write_active_location(MOD / "lua", inst)
    except Exception as exc:
        log("active_location warn: %s" % exc)
    SESSION.dedicated_pid = pid
    SESSION.mp_scene = mp_scene
    SESSION.port = port
    SESSION.key = key
    _merge_location_pids()
    log("dedicated ready scene=%s pid=%s udp=%d via manager" % (mp_scene, pid, port))
    return True


def sync_dedicated_if_port_live(mp_scene: str) -> bool:
    """If UDP port still listening, refresh pid from manager — never relaunch."""
    port = SESSION.port or 0
    if not port or not port_listening(port):
        return False
    try:
        resp = MGR.snapshot()
    except OSError:
        return True  # port up; leave session as-is
    if not resp.get("ok"):
        return True
    locs = (resp.get("data") or {}).get("locations") or []
    key = "%s:1" % mp_scene
    for loc in locs:
        if loc.get("instance_key") == key or loc.get("mp_scene") == mp_scene:
            SESSION.dedicated_pid = int(loc.get("process_id") or SESSION.dedicated_pid or 0)
            SESSION.port = int(loc.get("port") or port)
            SESSION.mp_scene = mp_scene
            write_connect_addr(SESSION.port)
            return True
    return True


def prewarm() -> None:
    log("ensuring prewarm via Location Manager %s..." % PREWARM_MP_SCENE)
    if ensure_dedicated(PREWARM_MP_SCENE):
        log("pre-warm OK — enter keep to connect only")
    else:
        log("pre-warm FAILED — will cold-start on enter")


def stop_clients_restore_campaign() -> None:
    log("stopping Location MP clients (dedicated stays with manager)")
    slots = list(SESSION.mp.keys()) or ["PlayerA", "PlayerB"]
    kill_mp_clients_only()
    for slot in slots:
        clear_slot_request(slot)
    set_campaign_hidden(["PlayerA", "PlayerB"], False)
    _merge_location_pids()


def stop_everything(restore_campaign: bool) -> None:
    """Stop MP clients only — Location Manager owns dedicated lifecycle."""
    log("stopping LocationMP clients (manager keeps dedications)")
    kill_mp_clients_only()
    for slot in ("PlayerA", "PlayerB"):
        clear_slot_request(slot)
    write_mp_team(0, False)
    if restore_campaign:
        set_campaign_hidden(["PlayerA", "PlayerB"], False)
    SESSION.clear_clients()
    SESSION.mp_scene = ""
    SESSION.key = ""
    pids = read_pids()
    for k in list(pids):
        if k.startswith("location_") and k != "location_dedicated":
            del pids[k]
    write_pids(pids)


def _status_tail(n: int = 6) -> str:
    path = MOD / "lua" / "poc_status.txt"
    if not path.is_file():
        return "(no poc_status)"
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return " | ".join(lines[-n:])


def _wait_status(needle: str, timeout: float) -> bool:
    path = MOD / "lua" / "poc_status.txt"
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.is_file() and needle in path.read_text(encoding="utf-8", errors="replace"):
            return True
        time.sleep(0.4)
    return False


def _wait_new_connect(before_count: int, timeout: float = 45.0) -> bool:
    path = MOD / "lua" / "poc_status.txt"
    deadline = time.time() + timeout
    while time.time() < deadline:
        n = 0
        if path.is_file():
            n = path.read_text(encoding="utf-8", errors="replace").count("CONNECT result ok=true")
        if n > before_count:
            return True
        time.sleep(0.4)
    return False


def _note_connect_fail(slot: str) -> None:
    CONNECT_FAILS[slot] = CONNECT_FAILS.get(slot, 0) + 1
    pause = CONNECT_COOLDOWN_SEC
    if CONNECT_FAILS[slot] >= MAX_CONNECT_FAILS:
        pause = 90.0
        log("MP paused %s after %d fails — leave keep and re-enter" % (slot, CONNECT_FAILS[slot]))
    CONNECT_COOLDOWN[slot] = time.time() + pause


def _start_one_client(slot: str) -> int | None:
    meta = SLOT_EXE.get(slot)
    if not meta:
        log("unknown slot %s" % slot)
        return None
    if time.time() < CONNECT_COOLDOWN.get(slot, 0):
        return None
    app_slot, exe, team = meta
    # Keep campaign visible until MP actually connects — otherwise a black
    # DlEmWin leaves the player staring at nothing (campaign already hidden).
    status_path = MOD / "lua" / "poc_status.txt"
    before = 0
    if status_path.is_file():
        before = status_path.read_text(encoding="utf-8", errors="replace").count(
            "CONNECT result ok=true"
        )
    try:
        proc = start_mp_client(app_slot, exe, slot, team, hidden=False, port=SESSION.port or PORT)
    except Exception as exc:
        log("mp client failed %s: %s — campaign stays up" % (slot, exc))
        _note_connect_fail(slot)
        return None
    try:
        from start_location_test import reveal_mp_client

        reveal_mp_client(int(proc.pid))
    except Exception:
        set_pid_visible(int(proc.pid), True)
    try:
        from window_util import nudge_pid_redraw

        nudge_pid_redraw(int(proc.pid))
    except Exception:
        pass
    lua_ok = _wait_status("lua ready location mp10 dedicated=false", 90.0)
    alive = pid_alive(int(proc.pid))
    if not lua_ok or not alive:
        log(
            "MP lua fail %s lua=%s alive=%s tail=%s"
            % (slot, lua_ok, alive, _status_tail())
        )
        if alive:
            _taskkill_pid(int(proc.pid))
        set_campaign_hidden([slot], False)
        _note_connect_fail(slot)
        return None
    ok = _wait_new_connect(before, 45.0)
    alive = pid_alive(int(proc.pid))
    if not ok or not alive:
        log(
            "MP connect fail %s ok=%s alive=%s tail=%s — leaving MP window up"
            % (slot, ok, alive, _status_tail())
        )
        # Do NOT kill a live black window immediately — player can Alt-Tab;
        # still restore campaign so they are not stuck on black-only.
        set_campaign_hidden([slot], False)
        if alive:
            # Keep process tracked so leave/ESC can clean it; treat as attached.
            CONNECT_FAILS[slot] = 0
            set_pid_visible(int(proc.pid), True)
            try:
                from window_util import nudge_pid_redraw

                nudge_pid_redraw(int(proc.pid))
            except Exception:
                pass
            log("MP soft-attach %s pid=%s (connect timeout, window kept)" % (slot, proc.pid))
            return proc.pid
        _note_connect_fail(slot)
        return None
    CONNECT_FAILS[slot] = 0
    CONNECT_COOLDOWN.pop(slot, None)
    set_campaign_hidden([slot], True)
    set_pid_visible(proc.pid, True)
    try:
        from window_util import nudge_pid_redraw

        nudge_pid_redraw(proc.pid)
    except Exception:
        pass
    log("MP ready %s pid=%s" % (slot, proc.pid))
    return proc.pid


def attach_players(inst) -> bool:
    """Join present players to warm dedicated. Hide campaign only per successful boot."""
    refresh_opted_out()
    joinable = [s for s in inst.players if s not in OPTED_OUT]
    if not joinable:
        set_campaign_hidden(list(inst.players), False)
        return False
    need_boot = [s for s in joinable if s not in SESSION.mp or not pid_alive(SESSION.mp.get(s, 0))]
    if need_boot or SESSION.mp_scene != inst.mp_scene or SESSION.port != inst.port:
        if not ensure_dedicated(inst.mp_scene):
            set_campaign_hidden(joinable, False)
            return False
        write_connect_addr(SESSION.port or PORT)
        write_active_location(MOD / "lua", inst)
    clear_leave_flags()
    SESSION.key = inst.instance_key
    SESSION.mp_scene = inst.mp_scene
    for slot in joinable:
        if slot in SESSION.mp and pid_alive(SESSION.mp[slot]):
            pid = SESSION.mp[slot]
            if SESSION.shown.get(slot) != pid:
                set_pid_visible(pid, True)
                set_campaign_hidden([slot], True)
                SESSION.shown[slot] = pid
            continue
        if time.time() < CONNECT_COOLDOWN.get(slot, 0):
            continue
        # One MP boot at a time — profile.dat swap + WSE2 load is fragile.
        pending = [s for s in joinable if s not in SESSION.mp and s not in OPTED_OUT]
        if pending and slot != pending[0]:
            continue
        write_connect_addr(SESSION.port or PORT)
        log("connect %s -> %s udp=%s" % (slot, inst.instance_key, SESSION.port))
        log(
            "NOTE dedicated rgl may sit on 'Starting map' forever — lua ticks mean it is up"
        )
        pid = _start_one_client(slot)
        if pid:
            SESSION.mp[slot] = pid
        break
    for slot in list(SESSION.mp.keys()):
        if slot not in inst.players:
            log("leave MP slot=%s" % slot)
            pid = SESSION.mp.pop(slot)
            _taskkill_pid(int(pid))
            set_campaign_hidden([slot], False)
            OPTED_OUT.discard(slot)
    _merge_location_pids()
    # Anyone joinable who still has no MP keeps seeing campaign.
    for slot in joinable:
        if slot not in SESSION.mp:
            set_campaign_hidden([slot], False)
    if not SESSION.mp:
        return False
    log(
        "session clients=%s scene=%s opted_out=%s"
        % (SESSION.mp, SESSION.mp_scene, sorted(OPTED_OUT))
    )
    return True


def main() -> int:
    import os

    _launcher = WARBAND / "LAUNCHER_PRIME"
    if str(_launcher) not in sys.path:
        sys.path.insert(0, str(_launcher))
    embedded = os.environ.get("WOR_EMBEDDED", "").strip() in ("1", "true", "yes", "on")
    if not embedded:
        try:
            from console_banner import print_banner

            print_banner("bridge")
        except Exception:
            pass

    if STOP.is_file():
        STOP.unlink()
    LOG.write_text("bridge start\n", encoding="utf-8")
    log(
        "bridge up. manager IPC + prewarm=%s battle=%d"
        % (PREWARM_MP_SCENE, BATTLE_PORT)
    )
    kill_mp_clients_only()
    if not wait_manager(90.0):
        log("Location Manager not reachable on IPC — exit")
        return 1
    clear_leave_flags()
    OPTED_OUT.clear()
    CONNECT_COOLDOWN.clear()
    CONNECT_FAILS.clear()
    set_campaign_hidden(["PlayerA", "PlayerB"], False)
    prewarm()

    pending_key = None
    pending_n = 0
    missing_n = 0
    had_battle = False
    # The campaign client may still be loading when the bridge comes up, so an
    # empty pid file is not yet a reason to quit.
    seen_campaign = False
    startup_deadline = time.monotonic() + 300.0
    lost_since: float | None = None

    while True:
        # A live location_request means the campaign module wrote it — treat as
        # alive even when phase7_pids / process scan briefly fails (common on hub).
        has_request = bool(read_seamless_presences())
        alive = campaigns_alive() or has_request
        if alive:
            seen_campaign = True
            lost_since = None
        if want_stop():
            stop_everything(restore_campaign=True)
            log("bridge exit (stop requested)")
            return 0
        if not alive:
            # Do NOT exit forever — hub/game restarts are common. Wait and resume.
            if seen_campaign:
                if lost_since is None:
                    lost_since = time.monotonic()
                    log("campaign missing — waiting to resume (bridge stays up)")
                # Grace: only tear MP down after a long quiet gap (not on flicker).
                elif (time.monotonic() - lost_since) > 45.0:
                    stop_everything(restore_campaign=True)
                    lost_since = time.monotonic()  # avoid spam-teardown
                    log("campaign gone 45s — cleared MP clients, still waiting")
                time.sleep(1.0)
                continue
            if time.monotonic() > startup_deadline:
                log("no campaign yet — still waiting (bridge stays up)")
                startup_deadline = time.monotonic() + 300.0
            log_wait_once()
            time.sleep(0.75)
            continue

        if has_request and not campaigns_alive():
            # pid scan failed but request is live — still try attach.
            log("request present (pid scan miss) — attaching anyway")

        if battle_active():
            if SESSION.mp:
                log("battle running — pause location clients")
                stop_everything(restore_campaign=False)
            elif has_request and not had_battle:
                log("battle running — defer location enter until fight ends")
            had_battle = True
            pending_key = None
            pending_n = 0
            missing_n = 0
            time.sleep(1.5)
            continue

        if had_battle:
            had_battle = False
            log("battle over — re-ensure keep via manager")
            prewarm()

        inst = active_instance()
        key = inst.instance_key if inst else None

        refresh_opted_out()
        poll_leave_flags()
        reap_dead_mp_clients()

        if SESSION.mp:
            if key == SESSION.key:
                missing_n = 0
                joinable = [s for s in inst.players if s not in OPTED_OUT]
                if joinable:
                    attach_players(inst)
                if OPTED_OUT:
                    set_campaign_hidden(
                        [s for s in OPTED_OUT if s in (inst.players if inst else [])],
                        False,
                    )
            else:
                missing_n += 1
                if missing_n >= 2:
                    log("left location %s" % SESSION.key)
                    stop_clients_restore_campaign()
                    OPTED_OUT.clear()
                    missing_n = 0
            pending_key = None
            pending_n = 0
        elif key:
            joinable = [s for s in inst.players if s not in OPTED_OUT]
            if not joinable:
                set_campaign_hidden(list(inst.players), False)
                pending_key = None
                pending_n = 0
            else:
                if pending_key == key:
                    pending_n += 1
                else:
                    pending_key = key
                    pending_n = 1
                if pending_n >= 1:
                    attach_players(inst)
                    pending_key = None
                    pending_n = 0
        else:
            pending_key = None
            pending_n = 0
            if OPTED_OUT:
                OPTED_OUT.clear()

        # Keep session dedicated alive — if UDP still up, sync pid only (no relaunch storm).
        if not battle_active():
            scene = SESSION.mp_scene or PREWARM_MP_SCENE
            port = SESSION.port or PORT
            if port_listening(port):
                if not (SESSION.dedicated_pid and pid_alive(SESSION.dedicated_pid)):
                    sync_dedicated_if_port_live(scene)
            else:
                log("dedicated lost — re-ensure %s" % scene)
                ensure_dedicated(scene)

        time.sleep(0.75)


if __name__ == "__main__":
    raise SystemExit(main())
