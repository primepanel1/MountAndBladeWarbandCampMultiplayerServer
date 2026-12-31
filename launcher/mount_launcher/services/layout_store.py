"""Profil ekranı UV layout — JSON load/save (sürükle-bırak kalibrasyon)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mount_launcher.config import PROFILE_DIR

LAYOUT_UV_PATH = PROFILE_DIR / "layout_uv.json"


def load_layout_uv() -> dict[str, Any]:
    if not LAYOUT_UV_PATH.is_file():
        return {"_meta": {"note": "UV 0-1, üst-sol; ekran anahtarı: party|inventory|character"}}
    try:
        data = json.loads(LAYOUT_UV_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_layout_uv(data: dict[str, Any]) -> Path:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    meta = data.setdefault(
        "_meta",
        {
            "note": "UV 0-1 üst-sol (launcher mid panel). Düzenle modunda sürükle + JSON Kaydet.",
            "format": {"x": "left", "y": "top", "w": "width", "h": "height"},
        },
    )
    if isinstance(meta, dict):
        meta["path"] = str(LAYOUT_UV_PATH)
    LAYOUT_UV_PATH.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return LAYOUT_UV_PATH


def screen_rects(data: dict[str, Any], screen: str) -> dict[str, tuple[float, float, float, float]]:
    raw = data.get(screen) or {}
    out: dict[str, tuple[float, float, float, float]] = {}
    if not isinstance(raw, dict):
        return out
    for key, val in raw.items():
        if key.startswith("_"):
            continue
        if isinstance(val, (list, tuple)) and len(val) >= 4:
            out[key] = (float(val[0]), float(val[1]), float(val[2]), float(val[3]))
        elif isinstance(val, dict) and all(k in val for k in ("x", "y", "w", "h")):
            out[key] = (float(val["x"]), float(val["y"]), float(val["w"]), float(val["h"]))
    return out


def merge_screen(
    screen: str,
    rects: dict[str, tuple[float, float, float, float]],
) -> Path:
    data = load_layout_uv()
    packed = {
        key: {
            "x": round(float(uv[0]), 5),
            "y": round(float(uv[1]), 5),
            "w": round(float(uv[2]), 5),
            "h": round(float(uv[3]), 5),
        }
        for key, uv in rects.items()
    }
    data[screen] = packed
    return save_layout_uv(data)
