"""Launcher ayarlarından runtime sunucu dosyalarını senkronize et."""

from __future__ import annotations

import json
from pathlib import Path

from mount_launcher.config import BASE_DIR, CONFIG_PATH

WARBAND_ROOT = BASE_DIR.parent
LIT_DIR = WARBAND_ROOT / "CampaignMP_Phase_Lityum"
P11_DIR = WARBAND_ROOT / "CampaignMP_Phase11"
RUNTIME_SERVER_PATH = LIT_DIR / "launcher_server.json"
LOCATION_MGR_CONFIG = P11_DIR / "location_manager_config.json"
CLIENT_CONFIG_PATH = WARBAND_ROOT / "client" / "config.json"
# Only exists inside a packaged bundle, where it is the file start_client.py
# mirrors into the launcher config on every start.
BUNDLE_CONFIG_PATH = WARBAND_ROOT / "config.json"

SERVER_DEFAULTS = {
    "controller_host": "127.0.0.1",
    "controller_port": 27100,
    "battle_host": "127.0.0.1",
    "battle_port": 7248,
    "location_host": "127.0.0.1",
    "location_port": 7250,
}


def merge_server_settings(cfg: dict) -> dict:
    out = dict(SERVER_DEFAULTS)
    for key in SERVER_DEFAULTS:
        if key in cfg and cfg[key] not in (None, ""):
            out[key] = cfg[key]
    return out


def sync_runtime_configs(cfg: dict) -> None:
    """launcher_server.json ve location manager port ayarlarını güncelle."""
    s = merge_server_settings(cfg)
    payload = {
        "controller_host": str(s["controller_host"]),
        "controller_port": int(s["controller_port"]),
        "battle_host": str(s["battle_host"]),
        "battle_port": int(s["battle_port"]),
        "location_host": str(s["location_host"]),
        "location_port": int(s["location_port"]),
    }
    LIT_DIR.mkdir(parents=True, exist_ok=True)
    RUNTIME_SERVER_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if LOCATION_MGR_CONFIG.is_file():
        try:
            mgr = json.loads(LOCATION_MGR_CONFIG.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            mgr = {}
        mgr["base_port"] = payload["location_port"]
        LOCATION_MGR_CONFIG.write_text(
            json.dumps(mgr, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    sync_bundle_config(cfg)


def sync_bundle_config(cfg: dict) -> None:
    """Write identity + server keys back to the bundle-root config.json.

    start_client.py mirrors that file into the launcher config on every start,
    so skipping this would let the next launch undo what was just saved here.
    """
    if not BUNDLE_CONFIG_PATH.is_file():
        return
    try:
        raw = json.loads(BUNDLE_CONFIG_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return
    if not isinstance(raw, dict):
        return
    s = merge_server_settings(cfg)
    for key in SERVER_DEFAULTS:
        raw[key] = s[key]
    try:
        raw["player_slot"] = 1 if int(cfg.get("player_slot", 0)) == 1 else 0
    except (TypeError, ValueError):
        raw["player_slot"] = 0
    name = str(cfg.get("player_name") or "").strip()
    if name:
        raw["player_name"] = name
    try:
        BUNDLE_CONFIG_PATH.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def load_runtime_server(path: Path | None = None) -> dict:
    """Oyun scriptleri için — launcher_server.json veya config.json."""
    path = path or RUNTIME_SERVER_PATH
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return {**SERVER_DEFAULTS, **raw}
        except (json.JSONDecodeError, OSError):
            pass
    if CONFIG_PATH.is_file():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            return merge_server_settings(raw)
        except (json.JSONDecodeError, OSError):
            pass
    if CLIENT_CONFIG_PATH.is_file():
        try:
            raw = json.loads(CLIENT_CONFIG_PATH.read_text(encoding="utf-8"))
            return merge_server_settings(raw)
        except (json.JSONDecodeError, OSError):
            pass
    return dict(SERVER_DEFAULTS)
