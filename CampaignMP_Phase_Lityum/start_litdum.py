#!/usr/bin/env python3
"""Launch compiled Diplomacy 4.litdum 1.7 via Workshop art. Does not write Workshop or A/B."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WARBAND = HERE.parent
P7_RT = WARBAND / "CampaignMP_Phase7" / "runtime"
# Same Steam library as this install; the default Steam path otherwise.
WORKSHOP = Path(__file__).resolve().parent.joinpath(
    "../../../../workshop/content/48700/1518700104").resolve()
if not WORKSHOP.is_dir():
    WORKSHOP = Path(
        r"C:\Program Files (x86)\Steam\steamapps\workshop\content\48700\1518700104"
    )
MOD = "Diplomacy_4.litdum"


def ensure_junction() -> Path | None:
    dest = P7_RT / "Modules" / MOD
    if dest.is_dir() and (dest / "simple_triggers.txt").is_file():
        return dest
    if not WORKSHOP.is_dir() or not (WORKSHOP / "simple_triggers.txt").is_file():
        print("Workshop Litdum missing:", WORKSHOP)
        return None
    if dest.exists():
        print("Exists but incomplete:", dest)
        return None
    print("Junction", dest, "->", WORKSHOP)
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dest), str(WORKSHOP)])
    if rc != 0:
        print("mklink failed", rc)
        return None
    return dest


def main() -> int:
    exe = P7_RT / "mb_warband_wse2.exe"
    if not exe.is_file():
        exe = P7_RT / "mb_warband_wse2_a.exe"
    if not exe.is_file():
        print("WSE2 exe missing at", exe)
        return 1
    dest = ensure_junction()
    if dest is None:
        return 1
    print("Starting WSE2, module", MOD)
    print("Bu GERCEK Litdum 1.7 (Workshop BRF). Hire/pause Native patch YOK.")
    print("Workshop klasorune yazilmaz.")
    proc = subprocess.Popen(
        [str(exe), "--module", MOD, "--no-intro"],
        cwd=str(P7_RT),
    )
    return proc.wait()


if __name__ == "__main__":
    raise SystemExit(main())
