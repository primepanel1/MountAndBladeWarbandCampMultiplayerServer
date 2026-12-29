#!/usr/bin/env python3
"""Start every War Of Realms server process, each in its own console.

This bundle root behaves like a Warband install root, so the phase scripts
resolve their siblings without any path juggling.

  start_server.bat              start everything
  py -3 start_server.py --check  only report config / ports
"""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIT = HERE / "CampaignMP_Phase_Lityum"
P11 = HERE / "CampaignMP_Phase11"
CONFIG = HERE / "config.json"

NEW_CONSOLE = subprocess.CREATE_NEW_CONSOLE if sys.platform == "win32" else 0
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0


def load_config() -> dict:
    defaults = {
        "bind_host": "0.0.0.0",
        "controller_port": 27100,
        "battle_port": 7248,
        "location_base_port": 7250,
        "ipc_port": 8765,
    }
    if CONFIG.is_file():
        try:
            defaults.update(json.loads(CONFIG.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as exc:
            print("config.json unreadable (%s), using defaults" % exc)
    return defaults


def lan_ipv4() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def spawn(title: str, script: Path, cwd: Path) -> subprocess.Popen | None:
    if not script.is_file():
        print("  !! MISSING %s" % script)
        print("     (this console will not start)")
        return None
    print("  start %-26s %s" % (title, script.name))
    if sys.platform == "win32":
        # Trailing pause: without it a crashing child closes its console
        # instantly and the traceback is lost.
        line = 'cmd /c title %s & "%s" "%s" & echo. & echo [%s] exited & pause' % (
            title,
            sys.executable,
            script,
            title,
        )
        return subprocess.Popen(line, cwd=str(cwd), creationflags=NEW_CONSOLE)
    return subprocess.Popen([sys.executable, str(script)], cwd=str(cwd))


def _org_register(pid: int, label: str) -> None:
    tile = LIT / "console_tile.py"
    if not tile.is_file() or not pid:
        return
    try:
        subprocess.call(
            [sys.executable, str(tile), "register", "server", str(pid), label],
            cwd=str(LIT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        pass


def _org_watch() -> None:
    """Background: keep tiling CMD + Python LOC/battle consoles for ~2 min."""
    tile = LIT / "console_tile.py"
    if not tile.is_file():
        return
    try:
        subprocess.Popen(
            [sys.executable, str(tile), "watch", "server", "left", "--seconds", "120"],
            cwd=str(LIT),
            creationflags=NO_WINDOW,
        )
        print("  window org: dock server pack -> LEFT monitor (120s watch)")
    except OSError as exc:
        print("  WARN window org:", exc)


def wait_ipc(port: int, timeout: float) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1.0):
                return True
        except OSError:
            time.sleep(0.5)
    return False


def publish_addresses(cfg: dict, ip: str) -> None:
    """Advertise a reachable address instead of loopback."""
    payload = {
        "controller_host": ip,
        "controller_port": int(cfg["controller_port"]),
        "battle_host": ip,
        "battle_port": int(cfg["battle_port"]),
        "location_host": ip,
        "location_port": int(cfg["location_base_port"]),
        "ipc_host": "127.0.0.1",
        "ipc_port": int(cfg["ipc_port"]),
    }
    target = LIT / "launcher_server.json"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print("  launcher_server.json -> %s" % ip)
    except OSError as exc:
        print("  WARN could not write launcher_server.json: %s" % exc)


def ensure_litdum_battle_junction() -> None:
    if sys.platform != "win32":
        return
    lit_mod = LIT / "runtime" / "Modules" / "LitdumBattle"
    p8_mod = HERE / "CampaignMP_Phase8" / "runtime" / "Modules" / "LitdumBattle"
    if not lit_mod.is_dir():
        return
    if p8_mod.exists():
        rc = subprocess.call(
            ["cmd", "/c", "fsutil", "reparsepoint", "query", str(p8_mod)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if rc == 0:
            return
    if p8_mod.exists() and p8_mod.is_dir():
        import shutil
        shutil.rmtree(p8_mod)
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(p8_mod), str(lit_mod)])
    if rc == 0:
        print("  LitdumBattle junction: Phase8 -> Lityum")
    else:
        print("  WARN LitdumBattle junction failed — see README")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="report config, start nothing")
    args = ap.parse_args()

    cfg = load_config()
    ip = lan_ipv4()

    print("=" * 58)
    print("WoR SERVER")
    print("bundle  %s" % HERE)
    print("LAN IP  %s" % ip)
    print("=" * 58)
    print("Players connect   TCP %s:%s (encrypted)" % (ip, int(cfg["controller_port"]) + 1))
    print("Owner's tools     TCP 127.0.0.1:%s" % cfg["controller_port"])
    print("Battle servers    UDP %s, then counting down (one per battle)" % cfg["battle_port"])
    print("Location servers  UDP %s+" % cfg["location_base_port"])
    print("Manager IPC       TCP 127.0.0.1:%s" % cfg["ipc_port"])
    print()

    if args.check:
        return 0

    publish_addresses(cfg, ip)
    ensure_litdum_battle_junction()
    # Reset window org registry for this boot
    tile = LIT / "console_tile.py"
    if tile.is_file():
        subprocess.call(
            [sys.executable, str(tile), "clear", "server"],
            cwd=str(LIT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    print("Starting consoles...")
    children: dict[str, subprocess.Popen] = {}
    ctrl = spawn("[server] HTTP controller", LIT / "external_controller" / "controller.py",
                 LIT / "external_controller")
    if ctrl:
        children["HTTP controller"] = ctrl
        _org_register(ctrl.pid, "http")
    time.sleep(2.0)
    mgr = spawn("[server] Location manager", P11 / "start_location_manager.py", P11)
    if mgr:
        children["Location manager"] = mgr
        _org_register(mgr.pid, "location-mgr")
    time.sleep(1.0)
    battle = spawn("[server] Battle daemon", LIT / "start_battle_daemon.py", LIT)
    if battle:
        children["Battle daemon"] = battle
        _org_register(battle.pid, "battle-daemon")

    _org_watch()

    print()
    if ctrl and wait_ipc(int(cfg["controller_port"]), 20.0):
        print("  HTTP controller answering on %s" % cfg["controller_port"])
    elif ctrl:
        print("  WARN controller not answering on %s -- see its console"
              % cfg["controller_port"])
    if mgr and wait_ipc(int(cfg["ipc_port"]), 40.0):
        print("  Location manager IPC OK")
    elif mgr:
        print("  WARN manager IPC not answering on %s -- see its console"
              % cfg["ipc_port"])

    print()
    print("=" * 58)
    if len(children) >= 2:
        print("SERVER LIVE")
    else:
        print("SERVER PARTIALLY UP (%d/3 consoles)" % len(children))
    print("Players log in at %s. Invite codes and accounts: accounts.bat" % ip)
    print("Battle dedicated runs from boot (Battle daemon console). Accept starts a round.")
    print("=" * 58)
    print()
    print("Watching consoles. Ctrl+C closes this window only.")
    try:
        while children:
            time.sleep(2.0)
            for name in [n for n, p in children.items() if p.poll() is not None]:
                print("  !! %s console exited (code %s)" % (name, children[name].returncode))
                children.pop(name)
        print("All consoles have exited.")
    except KeyboardInterrupt:
        print("Detached. The other consoles keep running.")
    input("Press Enter to close this window...")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
