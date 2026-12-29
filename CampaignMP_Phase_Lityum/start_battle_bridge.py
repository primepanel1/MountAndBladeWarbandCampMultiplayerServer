#!/usr/bin/env python3
"""Client battle bridge: join remote LitdumBattle dedicated when Accept lands."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P7 = WARBAND / "CampaignMP_Phase7"
P8 = WARBAND / "CampaignMP_Phase8"
RT = P8 / "runtime"
MOD = RT / "Modules" / "LitdumBattle"
MODULE_NAME = "LitdumBattle"
LOG = LIT / "battle_bridge.log"
STOP = LIT / "battle_bridge_stop.txt"

SLOT_META = {
    0: ("campaign_a", "PlayerA", "p8a", "mb_warband_wse2_p8a.exe", ("LitdumSrc", "LitdumSrcA")),
    1: ("campaign_b", "PlayerB", "p8b", "mb_warband_wse2_p8b.exe", ("LitdumSrcB",)),
}

# LIT must come first: Phase 7 has its own, older join_battle.py.
for _p in (P7, LIT):
    if str(_p) in sys.path:
        sys.path.remove(str(_p))
    sys.path.insert(0, str(_p))

from join_battle import dead_stacks, write_apply  # noqa: E402
from launcher_server import load_launcher_server  # noqa: E402
from wor_layout import campaign_lua_dirs  # noqa: E402
from phase7_clients import pid_alive, read_pids  # noqa: E402
from window_util import set_pid_visible  # noqa: E402


def log(msg: str) -> None:
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def resolve_slot() -> int:
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        return 1 if int(sys.argv[1]) == 1 else 0
    cfg = load_launcher_server()
    try:
        return 1 if int(cfg.get("player_slot", 0)) == 1 else 0
    except (TypeError, ValueError):
        return 0


def status_urls(cfg: dict) -> list[str]:
    host = str(cfg.get("controller_host") or "127.0.0.1")
    ports: list[int] = []
    try:
        ports.append(int(cfg.get("controller_port") or 27100))
    except (TypeError, ValueError):
        ports.append(27100)
    for part in str(cfg.get("controller_alt_ports") or "").split(","):
        part = part.strip()
        if part.isdigit():
            p = int(part)
            if p not in ports:
                ports.append(p)
    urls: list[str] = []
    for port in ports:
        urls.append("http://%s:%d/warband/battle/status" % (host, port))
        if port == 80:
            urls.insert(0, "http://%s/warband/battle/status" % host)
    return urls


def battle_port_open(host: str, port: int) -> bool:
    """True when the remote dedicated has bound UDP (same check as start_litdum_battle)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("0.0.0.0", int(port)))
        sock.close()
        return False
    except OSError:
        try:
            sock.close()
        except OSError:
            pass
        # Port taken locally usually means dedicated is up on this machine.
        if host in ("127.0.0.1", "localhost", "0.0.0.0"):
            return True
        # For a remote host we rely on controller state=running after dedicated bind.
        return False


def fetch_status(urls: list[str]) -> dict | None:
    for url in urls:
        try:
            with urllib.request.urlopen(url, timeout=4) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, OSError, TimeoutError, json.JSONDecodeError):
            continue
    return None


# Written by lua_battle.lua's network-error hook (wor_native, FFI DLL):
# "<kind> <code> <time>", kind = reconnect | giveup | kicked.
NET_EVENT = MOD / "lua" / "net_event.txt"
NET_RECONNECT_GRACE = 25.0


def read_net_event() -> tuple[str, float]:
    """(kind, age in seconds) of the last network event, ("", inf) if none."""
    try:
        kind = NET_EVENT.read_text(encoding="ascii", errors="replace").split()[0]
        return kind, time.time() - NET_EVENT.stat().st_mtime
    except (OSError, IndexError):
        return "", float("inf")


def write_team(host: str, port: int, team: int) -> None:
    lua = MOD / "lua"
    lua.mkdir(parents=True, exist_ok=True)
    try:
        NET_EVENT.unlink()
    except OSError:
        pass
    (lua / "team.txt").write_text("%d\n" % team, encoding="ascii")
    (lua / "join_now.txt").write_text("1\n", encoding="ascii")
    (lua / "connect_addr.txt").write_text("%s:%d\n" % (host, port), encoding="ascii")


def wait_lua(needle: str, timeout: float) -> bool:
    path = MOD / "lua" / "poc_status.txt"
    deadline = time.time() + timeout
    while time.time() < deadline:
        if path.is_file() and needle in path.read_text(encoding="utf-8", errors="replace"):
            return True
        time.sleep(0.4)
    return False


JOIN_ATTEMPTS = 3
MAP_START_TIMEOUT = 20


def wait_map_started(proc: subprocess.Popen, timeout: float) -> bool:
    """True once the engine log shows the battle map loading.

    Called after lua reported CONNECT, so rgl_log.txt already belongs to this
    process (the engine rewrites it at start-up).
    """
    path = RT / "rgl_log.txt"
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        # The lua net-error hook is waiting to reconnect (e.g. code 7 while
        # the server still holds our dead session): give it time.
        kind, age = read_net_event()
        if kind == "reconnect" and age < NET_RECONNECT_GRACE:
            deadline = max(deadline, time.time() + 2.0)
        try:
            if "Starting map" in path.read_text(encoding="utf-8", errors="replace"):
                return True
        except OSError:
            pass
        time.sleep(0.5)
    return False


def kill_battle_client(pid: int) -> None:
    if pid and pid_alive(pid):
        subprocess.call(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def battle_client_on_mp_menu(pid: int) -> bool:
    """True if the battle process is stuck on Choose Profile / Multiplayer menu."""
    if not pid or sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        found: list[bool] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(hwnd, _lp):
            if not user32.IsWindowVisible(hwnd):
                return True
            pid_out = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_out))
            if int(pid_out.value) != int(pid):
                return True
            buf = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, buf, 512)
            title = (buf.value or "").lower()
            if "choose profile" in title or title.strip() == "multiplayer":
                found.append(True)
            return True

        user32.EnumWindows(cb, 0)
        return bool(found)
    except Exception:
        return False


def sync_campaign_state(st: dict) -> None:
    cs = str(st.get("campaign_state") or "").strip()
    if not cs:
        return
    (LIT / "campaign_state.txt").write_text(cs, encoding="utf-8")
    lua = MOD / "lua"
    lua.mkdir(parents=True, exist_ok=True)
    (lua / "campaign_state.txt").write_text(cs, encoding="utf-8")
    log("synced campaign_state from server (%d bytes)" % len(cs))


def battle_still_running(urls: list[str], bid: int) -> bool:
    """False once the controller says this battle is over (unreachable = keep going)."""
    st = fetch_status(urls)
    if not st:
        return True
    return str(st.get("state") or "") == "running" and int(st.get("battle_id") or 0) == int(bid)


def launch_battle_client(
    slot: int, team: int, host: str, port: int, urls: list[str] | None = None, bid: int = 0
) -> subprocess.Popen | None:
    from start_litdum_battle import client_env, install_live_profile

    camp_key, profile, app_slot, exe_name, _mods = SLOT_META[slot]
    exe = RT / exe_name
    if not exe.is_file():
        log("missing battle exe %s" % exe)
        return None
    pids = read_pids()
    camp_pid = int(pids.get(camp_key) or 0)
    if camp_pid and pid_alive(camp_pid):
        set_pid_visible(camp_pid, False)
    try:
        from patch_litdum_battle import patch_all

        patch_all(MOD)
    except Exception as exc:
        log("patch_all warn: %s" % exc)
    write_team(host, port, team)
    install_live_profile(profile)
    flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
    for attempt in range(1, JOIN_ATTEMPTS + 1):
        if urls and not battle_still_running(urls, bid):
            log("battle %s no longer running — not joining" % bid)
            return None
        # Old CONNECT / "Starting map" lines must not satisfy this attempt.
        for stale, text in ((MOD / "lua" / "poc_status.txt", "reset\n"), (RT / "rgl_log.txt", "")):
            try:
                stale.write_text(text, encoding="utf-8")
            except OSError:
                pass
        proc = subprocess.Popen(
            [str(exe), "--module", MODULE_NAME, "--no-intro"],
            cwd=str(RT),
            env=client_env(app_slot, profile),
            creationflags=flags,
        )
        log(
            "battle client team=%d pid=%s -> %s:%d (attempt %d/%d)"
            % (team, proc.pid, host, port, attempt, JOIN_ATTEMPTS)
        )
        if not wait_lua("CONNECT result ok=true", 90):
            log("no CONNECT from lua in 90s")
        elif wait_map_started(proc, MAP_START_TIMEOUT):
            log("battle map started")
            return proc
        else:
            # Two clients joining the same moment can stall one in "meta mission"
            # until the server drops it ("Connection to server is lost").
            # A fresh client joins in about a second, so retry.
            log("map did not start in %ds — restarting battle client" % MAP_START_TIMEOUT)
        kill_battle_client(proc.pid)
        if attempt < JOIN_ATTEMPTS:
            time.sleep(3.0 + attempt)
    log("battle join failed after %d attempts" % JOIN_ATTEMPTS)
    return None


def apply_casualties(slot: int, result_text: str) -> None:
    mod_names = SLOT_META[slot][4]
    stacks = dead_stacks(result_text, slot)
    for mod in mod_names:
        for lua in campaign_lua_dirs(mod):
            write_apply(lua, stacks)
    log("applied casualties %s" % stacks)


def main() -> int:
    if STOP.is_file():
        STOP.unlink()
    slot = resolve_slot()
    cfg = load_launcher_server()
    urls = status_urls(cfg)
    camp_key = SLOT_META[slot][0]
    log("battle bridge slot=%d (%s)" % (slot, camp_key))
    battle_proc: subprocess.Popen | None = None
    seen_battle = 0
    failed_battle = -1
    applied = False
    # last_result_at seen when the current battle started (server clock):
    # a newer last_result belongs to this battle.
    result_base = None

    while True:
        if STOP.is_file():
            if battle_proc and battle_proc.poll() is None:
                kill_battle_client(battle_proc.pid)
            log("stop requested")
            return 0
        pids = read_pids()
        camp_pid = int(pids.get(camp_key) or 0)
        if not camp_pid or not pid_alive(camp_pid):
            if battle_proc and battle_proc.poll() is None:
                kill_battle_client(battle_proc.pid)
            time.sleep(1.0)
            continue

        st = fetch_status(urls) or {}
        state = str(st.get("state") or "idle")
        # This client's own config wins: the controller always reports the
        # address as it sees itself (127.0.0.1), which a client on another PC
        # cannot reach.
        host = str(cfg.get("battle_host") or st.get("host") or "127.0.0.1")
        port = int(st.get("port") or cfg.get("battle_port") or 7248)
        bid = int(st.get("battle_id") or 0)
        result = str(st.get("result") or "")
        last_result = str(st.get("last_result") or "")
        last_result_at = float(st.get("last_result_at") or 0.0)

        # PvE (12.12.2026): only the player fighting the world party joins
        # and applies the result.
        parts = st.get("participants")
        if isinstance(parts, list) and parts and slot not in parts:
            if bid and bid != seen_battle and state in ("starting", "running", "done"):
                seen_battle = bid
                # Its result must never reach this player's army, also once
                # the participant list is gone after the battle.
                applied = True
                result_base = last_result_at
                log("battle %s is not ours (participants %s)" % (bid, parts))
            time.sleep(1.0)
            continue
        if state == "running" and battle_proc is None and bid != failed_battle:
            if bid != seen_battle:
                seen_battle = bid
                applied = False
                result_base = last_result_at
            if not battle_port_open(host, port):
                time.sleep(0.5)
                continue
            sync_campaign_state(st)
            if slot == 1:
                log("slot B — stagger 4s before connect")
                time.sleep(4.0)
            # The server says which side this player is on.
            team = int((st.get("teams") or {}).get(str(slot), slot))
            battle_proc = launch_battle_client(slot, team, host, port, urls, bid)
            if battle_proc is None:
                failed_battle = bid
                if camp_pid and pid_alive(camp_pid):
                    set_pid_visible(camp_pid, True)
                log("campaign restored after failed battle join (battle %s)" % bid)

        # ESC quit leaves Choose Profile alive — kill and restore campaign.
        if (
            state == "running"
            and battle_proc is not None
            and battle_proc.poll() is None
            and battle_client_on_mp_menu(battle_proc.pid)
        ):
            kind, age = read_net_event()
            if kind == "reconnect" and age < NET_RECONNECT_GRACE:
                time.sleep(0.75)
                continue
            log("battle client on MP menu (ESC?) — killing")
            kill_battle_client(battle_proc.pid)
            battle_proc = None
            if camp_pid and pid_alive(camp_pid):
                set_pid_visible(camp_pid, True)

        # Missed the short "done" window (e.g. busy relaunching the client):
        # apply the result published since this battle started.
        if (
            state != "done"
            and not applied
            and result_base is not None
            and last_result.strip()
            and last_result_at > result_base
        ):
            state = "done"
            result = last_result
            log("battle %s result picked up after the done window" % seen_battle)
        if state == "done" and result.strip() and not applied:
            if battle_proc and battle_proc.poll() is None:
                kill_battle_client(battle_proc.pid)
            battle_proc = None
            apply_casualties(slot, result)
            applied = True
            if camp_pid and pid_alive(camp_pid):
                set_pid_visible(camp_pid, True)
            log("battle done — campaign restored")

        # ESC quit / os.exit / window close: process dead but campaign still hidden.
        if battle_proc is not None and battle_proc.poll() is not None:
            battle_proc = None
            kind, _age = read_net_event()
            if kind in ("kicked", "quit"):
                # The server kicked us (battle over / banned) or the player
                # pressed Quit in the battle (retreat): do not rejoin.
                failed_battle = seen_battle
            if camp_pid and pid_alive(camp_pid):
                set_pid_visible(camp_pid, True)
            log("battle client exited (net=%s) — campaign restored" % (kind or "-"))

        # Result applied but our client is still in a battle: it rejoined a
        # dedicated that had already reset for the next round.
        if applied and state == "idle" and battle_proc is not None and battle_proc.poll() is None:
            log("battle over but client still running — killing")
            kill_battle_client(battle_proc.pid)
            battle_proc = None
            if camp_pid and pid_alive(camp_pid):
                set_pid_visible(camp_pid, True)

        if state in ("idle",) and battle_proc is not None and battle_proc.poll() is not None:
            battle_proc = None
            if camp_pid and pid_alive(camp_pid):
                set_pid_visible(camp_pid, True)

        time.sleep(0.75)


if __name__ == "__main__":
    raise SystemExit(main())
