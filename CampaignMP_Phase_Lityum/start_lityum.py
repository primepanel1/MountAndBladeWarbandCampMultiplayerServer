#!/usr/bin/env python3
"""Launch Diplomacy 4.3 Plus (default) or Diplomacy 4 PoC.

Does not start Phase 7 A/B or PausePoC.
  py -3 start_lityum.py
  py -3 start_lityum.py Diplomacy4PoC
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WARBAND = HERE.parent
P7_RT = WARBAND / "CampaignMP_Phase7" / "runtime"
LIT_RT = HERE / "runtime"
DEFAULT_MOD = "Diplomacy43Plus"


def launch(mod: str) -> subprocess.Popen | None:
    exe = P7_RT / "mb_warband_wse2.exe"
    if not exe.is_file():
        exe = P7_RT / "mb_warband_wse2_a.exe"
    src = LIT_RT / "Modules" / mod
    if not exe.is_file():
        print("WSE2 exe missing at", exe)
        return None
    if not (src / "simple_triggers.txt").is_file():
        if mod == "Diplomacy43Plus":
            print("Compile first: py -3 build_d43plus.py")
        elif mod == "LitdumSrc":
            print("Compile first: py -3 build_litdum_src.py")
        else:
            print("Compile first: py -3 build_lityum.py")
        return None
    dest = P7_RT / "Modules" / mod
    if mod == "LitdumSrc":
        # Junction: do not robocopy Workshop art (~1GB).
        if not dest.exists():
            print("Junction", dest, "->", src)
            rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dest), str(src)])
            if rc != 0:
                print("mklink failed", rc)
                return None
        elif not (dest / "simple_triggers.txt").is_file():
            print("Incomplete LitdumSrc at", dest)
            return None
    else:
        print("Copying", mod, "into Phase 7 runtime Modules (A/B untouched)...")
        subprocess.call(
            [
                "robocopy",
                str(src),
                str(dest),
                "/E",
                "/NFL",
                "/NDL",
                "/NJH",
                "/NJS",
                "/nc",
                "/ns",
                "/np",
            ]
        )
    print("Starting WSE2, module", mod)
    if mod == "LitdumSrc":
        print("Bu decompile edilip yeniden derlenen Litdum 1.7.")
    elif mod == "Diplomacy43Plus":
        print("Bu Diplomacy 4.3 Plus: Native gorunum + extra OSP script.")
        print("Litdum silah/model/kaplama YOK. Ilk ekran Native gibi durur.")
        print("Start Game: Diplomacy metni. Camp -> Diplomacy preferences.")
    else:
        print("Ilk ekran Native gibi durur (WSE2 motor menusu).")
    return subprocess.Popen(
        [str(exe), "--module", mod, "--no-intro"],
        cwd=str(P7_RT),
    )


def main() -> int:
    mod = DEFAULT_MOD
    if len(sys.argv) > 1:
        mod = sys.argv[1]
    proc = launch(mod)
    if proc is None:
        return 1
    return proc.wait()


if __name__ == "__main__":
    raise SystemExit(main())
