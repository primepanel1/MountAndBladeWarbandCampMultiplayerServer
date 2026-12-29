"""Litdum A/B dual launch from the launcher UI. A7+B7 Native stays."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Callable

from mount_launcher.services.warband import WarbandLaunchError, find_warband_exe

PROGRESS_CB = Callable[[str], None]


def launch_litdum_dual(cfg: dict, progress: PROGRESS_CB | None = None) -> str:
    if sys.platform != "win32":
        raise WarbandLaunchError("Warband yalnızca Windows'ta başlatılabilir.")
    warband_exe = find_warband_exe(cfg.get("game_executable", ""))
    if not warband_exe:
        raise WarbandLaunchError("mb_warband.exe bulunamadı.")
    start = warband_exe.parent / "CampaignMP_Phase_Lityum" / "start_litdum_dual.py"
    if not start.is_file():
        raise WarbandLaunchError("start_litdum_dual.py yok:\n%s" % start)
    if progress:
        progress("Litdum A+B: kampanya + savaş + location MP hazırlanıyor…")
    r = subprocess.run(
        [sys.executable, str(start)],
        cwd=str(start.parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    log = start.parent / "start_litdum_dual_last.log"
    combined = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    try:
        log.write_text(combined or "(no output)", encoding="utf-8")
    except OSError:
        pass
    if r.returncode != 0:
        tail = combined[-1800:] if combined else "start_litdum_dual.py çıktı kodu %s" % r.returncode
        raise WarbandLaunchError(tail)
    return (
        "Litdum A + B hazır. Praven keep Location sunucusu arka planda ısınır (7250). "
        "Kaleye girince kampanya gizlenir, MP client bağlanır. Savaş: 7248."
    )
