"""Phase 7 dual WSE2 launch from the launcher UI."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Callable

from mount_launcher.services.warband import WarbandLaunchError, find_warband_exe

PROGRESS_CB = Callable[[str], None]


def launch_phase7_dual(cfg: dict, progress: PROGRESS_CB | None = None) -> str:
    if sys.platform != "win32":
        raise WarbandLaunchError("Warband yalnızca Windows'ta başlatılabilir.")
    warband_exe = find_warband_exe(cfg.get("game_executable", ""))
    if not warband_exe:
        raise WarbandLaunchError("mb_warband.exe bulunamadı.")
    start = warband_exe.parent / "CampaignMP_Phase7" / "start_phase7.py"
    if not start.is_file():
        raise WarbandLaunchError("start_phase7.py yok:\n%s" % start)
    if progress:
        progress("A7+B7 test: iki kampanya açılıyor, Accept → Native Battle…")
    r = subprocess.run(
        [sys.executable, str(start), "--test"],
        cwd=str(start.parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    log = start.parent / "start_phase7_last.log"
    combined = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    try:
        log.write_text(combined or "(no output)", encoding="utf-8")
    except OSError:
        pass
    if r.returncode != 0:
        tail = combined[-1800:] if combined else "start_phase7.py çıktı kodu %s" % r.returncode
        raise WarbandLaunchError(tail)
    return (
        "A7 + B7 açıldı. Yaklaş, Attack, Accept. "
        "Native Battle biter, kayıplar orduya yazılır, kampanya geri gelir."
    )
