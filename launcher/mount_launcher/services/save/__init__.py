"""Warband .sav okuma ve profile.json senkronizasyonu."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from mount_launcher.config import PROFILE_PATH, save_profile
from mount_launcher.services.save.exporter import export_profile
from mount_launcher.services.save.module_catalog import catalog_for_module
from mount_launcher.services.save.parser import parse_save


def warband_savegames_dir() -> Path:
    docs = Path(os.path.expanduser("~")) / "Documents"
    return docs / "Mount&Blade Warband Savegames"


def resolve_save_path(cfg: dict) -> Path | None:
    module = cfg.get("save_module") or cfg.get("warband_mod") or "Native"
    slot = cfg.get("save_slot", "sg00")
    if not slot.endswith(".sav"):
        slot = f"{slot}.sav"
    path = warband_savegames_dir() / module / slot
    return path if path.is_file() else None


def load_save_bytes(path: Path) -> bytes:
    return path.read_bytes()


def sync_profile_from_save(cfg: dict | None = None, *, save_path: Path | None = None) -> dict[str, Any]:
    """Aktif .sav dosyasını okur, profile.json yazar. Başarılı profil sözlüğünü döner."""
    if cfg is None:
        from mount_launcher.config import load_config

        cfg = load_config()

    path = save_path or resolve_save_path(cfg)
    if not path:
        raise FileNotFoundError(
            "Save dosyası bulunamadı. config.json içinde save_module / save_slot ayarlayın."
        )

    module = cfg.get("save_module") or cfg.get("warband_mod") or "Native"
    catalog = catalog_for_module(module, cfg.get("game_executable", ""))
    game = parse_save(load_save_bytes(path), catalog)
    profile = export_profile(game, source_path=str(path), module=module)

    existing: dict[str, Any] = {}
    if PROFILE_PATH.is_file():
        try:
            import json

            with open(PROFILE_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                existing = raw
        except (OSError, ValueError):
            pass

    if existing.get("name") and not profile.get("name"):
        profile["name"] = existing["name"]

    save_profile(profile)
    return profile
