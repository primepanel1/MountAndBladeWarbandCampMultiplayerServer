#!/usr/bin/env python3
"""Yeni konsolda banner bas, sonra başka programı çalıştır (exec)."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from console_banner import print_banner  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Print LAUNCHER_PRIME ASCII banner then exec.")
    ap.add_argument("--banner", required=True, help="location | server | ipc | bridge | battle")
    ap.add_argument("--title", default="", help="Windows console title override")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    cmd = args.cmd
    if cmd and cmd[0] == "--":
        cmd = cmd[1:]
    if not cmd:
        ap.error("missing command after --")
    print_banner(args.banner, title=args.title or None)
    raise SystemExit(subprocess.call(cmd))


if __name__ == "__main__":
    raise SystemExit(main())
