"""HARITAYA CIK: LitdumSrc campaign + launcher loading. A7+B7 Native kalir."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from mount_launcher.config import load_config
from mount_launcher.services.warband import WarbandLaunchError

WARBAND_ROOT = Path(__file__).resolve().parents[3]
LIT_DIR = WARBAND_ROOT / "CampaignMP_Phase_Lityum"
POC_DIR = WARBAND_ROOT / "CampaignMP_PausePoC"


def _ensure_path(folder: Path) -> None:
    root = str(folder)
    if root not in sys.path:
        sys.path.insert(0, root)


def _client_mode() -> bool:
    """client_mode of the launcher config.

    A packaged client bundle must join the dedicated server instead of standing
    up its own HTTP controller and Location Manager, which would fight the real
    server over the IPC port.
    """
    return bool(load_config().get("client_mode", False))


def sync_character_name(name: str) -> None:
    _ensure_path(POC_DIR)
    from character import load, save

    data = load()
    cleaned = (name or "").strip()
    if cleaned:
        data["name"] = cleaned
    save(data)


def start_pause_poc_process(name: str = ""):
    if not LIT_DIR.is_dir():
        raise WarbandLaunchError("CampaignMP_Phase_Lityum klasoru yok:\n%s" % LIT_DIR)
    try:
        sync_character_name(name)
    except Exception as exc:
        raise WarbandLaunchError("Karakter yazilamadi:\n%s" % exc) from exc

    _ensure_path(LIT_DIR)
    if _client_mode():
        from start_litdum_client import launch_litdum_client

        proc = launch_litdum_client()
    else:
        from start_litdum_campaign import launch_litdum_campaign

        proc = launch_litdum_campaign()
    if proc is None:
        raise WarbandLaunchError(
            "LitdumSrc acilamadi.\nOnce: CampaignMP_Phase_Lityum icinde py -3 build_litdum_src.py"
        )
    return proc


def wait_pause_poc(proc) -> str:
    _ensure_path(LIT_DIR)
    client_mode = _client_mode()
    if client_mode:
        from server_access import MODULE
        from start_litdum_client import quit_flag_path, restore_shared_boot_art

        flag = quit_flag_path(MODULE)
    else:
        from start_litdum_campaign import quit_flag_path, restore_shared_boot_art

        flag = quit_flag_path()
    try:
        while proc.poll() is None:
            if flag.is_file():
                try:
                    proc.terminate()
                except OSError:
                    pass
                break
            time.sleep(0.4)
        return "Harita kapandi — launcher hazir"
    finally:
        restore_shared_boot_art()
        if client_mode:
            # The bridge runs in its own console and would otherwise outlive the map.
            try:
                (LIT_DIR / "location_bridge_stop.txt").write_text("1\n", encoding="utf-8")
            except OSError:
                pass
            from start_litdum_client import stop_sidecars

            stop_sidecars()


def restore_shared_boot_art() -> None:
    _ensure_path(LIT_DIR)
    try:
        from start_litdum_campaign import restore_shared_boot_art as _restore
    except Exception:
        return
    _restore()
