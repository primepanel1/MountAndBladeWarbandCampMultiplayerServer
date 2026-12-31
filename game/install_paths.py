"""Where the Steam game and the Workshop mod are.

A developer's clone lies inside the game folder and finds them by itself. An
installed copy can be anywhere; its installer writes install.json at the root.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INFO_FILE = ROOT / "install.json"
WORKSHOP_ITEM = "1518700104"


def info() -> dict:
    try:
        data = json.loads(INFO_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def installed() -> bool:
    return bool(info().get("game"))


def game_dir() -> Path:
    return Path(info().get("game") or ROOT.parent)


def workshop_dir() -> Path:
    if info().get("workshop"):
        return Path(info()["workshop"])
    return (game_dir() / ".." / ".." / "workshop" / "content" / "48700" / WORKSHOP_ITEM).resolve()
