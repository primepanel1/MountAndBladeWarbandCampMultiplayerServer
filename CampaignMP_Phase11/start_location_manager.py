#!/usr/bin/env python3
"""Start Phase 11 Location Manager + IPC (+ optional prewarm)."""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

P11 = Path(__file__).resolve().parent
if str(P11) not in sys.path:
    sys.path.insert(0, str(P11))

from location_manager.manager import LocationManager, load_config
from location_manager.ipc import ManagerIpcServer

LOG = P11 / "location_manager.log"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-prewarm", action="store_true")
    ap.add_argument("--config", type=Path, default=None)
    args = ap.parse_args()

    _warband = P11.parent
    _launcher = _warband / "LAUNCHER_PRIME"
    if str(_launcher) not in sys.path:
        sys.path.insert(0, str(_launcher))
    import os

    embedded = os.environ.get("WOR_EMBEDDED", "").strip() in ("1", "true", "yes", "on")
    if not embedded:
        try:
            from console_banner import print_banner

            print_banner("ipc")
        except Exception:
            pass

    LOG.write_text("manager start\n", encoding="utf-8")

    def log(msg: str) -> None:
        print(msg, flush=True)
        try:
            with LOG.open("a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except OSError:
            pass

    cfg = load_config(args.config)
    mgr = LocationManager(config_path=args.config)
    mgr.set_logger(log)
    # ipc_host is where *clients dial*; the server writes its LAN IP there, and
    # binding that address alone rejects loopback, so a client on this same PC
    # (ipc_host=127.0.0.1) could never reach the manager. Listen on every
    # interface unless a bind address is pinned explicitly.
    bind_host = str(cfg.get("ipc_bind", "0.0.0.0"))
    ipc = ManagerIpcServer(mgr, bind_host, int(cfg.get("ipc_port", 8765)))
    ipc.start()
    mgr.start_watchdog()
    if not args.no_prewarm:
        log("prewarming...")
        keys = mgr.prewarm()
        log("prewarm done: %s" % keys)
    log("Location Manager running. Ctrl+C to stop.")
    try:
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        log("shutting down...")
    finally:
        ipc.stop()
        mgr.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
