"""Launcher'dan senkronize edilen sunucu ayarlarını oku."""

from __future__ import annotations

import json
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
RUNTIME_PATH = LIT / "launcher_server.json"
# In a packaged bundle the bundle root itself carries config.json; the legacy
# layout kept it under client\ or LAUNCHER_PRIME\.
_CONFIG_CANDIDATES = (
    WARBAND / "config.json",
    WARBAND / "client" / "config.json",
    WARBAND / "LAUNCHER_PRIME" / "config.json",
)
LAUNCHER_CONFIG = next(
    (path for path in _CONFIG_CANDIDATES if path.is_file()),
    _CONFIG_CANDIDATES[-1],
)

DEFAULTS = {
    "controller_host": "127.0.0.1",
    "controller_port": 80,
    "controller_alt_ports": "27100,8080",
    "battle_host": "127.0.0.1",
    "battle_port": 7248,
    "location_host": "127.0.0.1",
    "location_port": 7250,
    "ipc_host": "127.0.0.1",
    "ipc_port": 8765,
    "player_slot": 0,
}


def _read(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return data if isinstance(data, dict) else {}


def load_launcher_server() -> dict:
    """Defaults < launcher_server.json (cache) < config.json (hand-edited)."""
    out = dict(DEFAULTS)
    for source in (_read(RUNTIME_PATH), _read(LAUNCHER_CONFIG)):
        for key in DEFAULTS:
            if key in source and source[key] not in (None, ""):
                out[key] = source[key]
    return out
