#!/usr/bin/env python3
"""Keep local Warband campaign clients running while unfocused (same-PC dual).

Patches campaign PIDs from phase7_pids.txt every few seconds using warband_nopause.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P7 = WARBAND / "CampaignMP_Phase7"
STOP = LIT / "nopause_watchdog_stop.txt"
LOG = LIT / "nopause_watchdog.log"


def log(msg: str) -> None:
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def load_nopause():
    candidates = [
        WARBAND / "LAUNCHER_PRIME" / "mount_launcher" / "services" / "warband_nopause.py",
        WARBAND.parent / "dev" / "LAUNCHER_PRIME" / "mount_launcher" / "services" / "warband_nopause.py",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        import importlib.util

        spec = importlib.util.spec_from_file_location("warband_nopause", path)
        if spec is None or spec.loader is None:
            continue
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    return None


def campaign_pids() -> list[int]:
    if str(P7) not in sys.path:
        sys.path.insert(0, str(P7))
    try:
        from phase7_clients import pid_alive, read_pids
    except Exception:
        return []
    pids = read_pids()
    out = []
    for key in ("campaign_a", "campaign_b"):
        pid = int(pids.get(key) or 0)
        if pid and pid_alive(pid):
            out.append(pid)
    return out


def main() -> int:
    if STOP.is_file():
        STOP.unlink()
    mod = load_nopause()
    if mod is None:
        log("warband_nopause.py missing — exit")
        return 1
    # Subclass path is permanently disabled (blackscreens / kills Warband).
    # Stay quiet so the hub is not flooded with false "crash" lines.
    sample = ""
    try:
        sample = str(mod.patch_pid(0, Path("mb_warband.exe")))
    except Exception:
        sample = ""
    if "disabled" in sample.lower() or "subclass crashed" in sample.lower():
        log("nopause permanently disabled — watchdog idle (safe)")
        while True:
            if STOP.is_file():
                log("stop")
                return 0
            time.sleep(2.0)
        return 0
    log("nopause watchdog start")
    while True:
        if STOP.is_file():
            log("stop")
            return 0
        for pid in campaign_pids():
            try:
                if hasattr(mod, "patch_pid"):
                    msg = mod.patch_pid(pid, Path("mb_warband.exe"))
                else:
                    msg = mod.patch_warband_process(pid, Path("mb_warband.exe"))
                if msg and "ok" in str(msg).lower():
                    pass
                elif msg and "disabled" not in str(msg).lower():
                    log("pid %s: %s" % (pid, msg))
            except Exception as exc:
                log("pid %s err: %s" % (pid, exc))
        time.sleep(4.0)


if __name__ == "__main__":
    raise SystemExit(main())
