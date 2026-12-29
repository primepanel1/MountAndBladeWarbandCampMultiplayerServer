"""Yol sabitleri, yapılandırma ve kayıt dosyası işlemleri."""

from __future__ import annotations

import json
import random
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.json"
SAVE_DIR = BASE_DIR / "save"
PROFILE_PATH = SAVE_DIR / "profile.json"
AUDIO_DIR = BASE_DIR / "audio"
PROFILE_DIR = BASE_DIR / "profile"

PROFILE_FOOTER_MIN = 48
PROFILE_NAV_BTN_H = 32
# Profil chrome + 4:3 içerik — yan letterbox yok (içerik tam genişlik)
PROFILE_TITLE_H = 36
PROFILE_FOOTER_H = 52
PROFILE_CONTENT_H = 680
PROFILE_WIN_W = int(round(PROFILE_CONTENT_H * 4 / 3))  # 907
PROFILE_WIN_H = PROFILE_TITLE_H + PROFILE_CONTENT_H + PROFILE_FOOTER_H  # 768
PROFILE_SCREENS = {
    "face": "face_gen_window.png",
    "inventory": "inventory_window_b.png",
    "party": "party_window_b.png",
    "items": "party_window_b.png",   # item 3-D viewer reuses party background
}

DEFAULT_WARBAND_MOD = "Native"
MUSIC_FILE = "hall.mp3"
LOGO_FILE = "Mount_&_Blade_Warband_logo.png"
APP_ICON_FILE = "launcher_logo.png"
APP_TITLE = "Mount And Blade : War Of Realms"
DEFAULT_BACKGROUNDS = ["bacground-1.jpeg", "bacground-2.jpeg", "bacground-3.jpeg"]


def find_logo_path() -> Path | None:
    for candidate in (
        BASE_DIR / LOGO_FILE,
        BASE_DIR / LOGO_FILE.lower(),
        BASE_DIR / "mount_&_blade_warband_logo.png",
    ):
        if candidate.is_file():
            return candidate
    for path in BASE_DIR.glob("*[Ww]arband*logo*"):
        if path.is_file():
            return path
    return None


def discover_backgrounds() -> list[str]:
    found = sorted(
        {p.name for p in BASE_DIR.glob("bacground-*.jpeg")}
        | {p.name for p in BASE_DIR.glob("bacground-*.jpg")}
        | {p.name for p in BASE_DIR.glob("background-*.jpeg")}
        | {p.name for p in BASE_DIR.glob("background-*.jpg")}
    )
    return found if found else list(DEFAULT_BACKGROUNDS)


def pick_launch_background(cfg: dict) -> tuple[int, str]:
    backgrounds = discover_backgrounds()
    last = cfg.get("last_background", "")
    pool = [b for b in backgrounds if b != last]
    if not pool:
        pool = backgrounds
    choice = random.choice(pool)
    return backgrounds.index(choice), choice


def get_music_path() -> Path | None:
    for candidate in (AUDIO_DIR / MUSIC_FILE, BASE_DIR / MUSIC_FILE):
        if candidate.is_file():
            return candidate
    return None


def load_config() -> dict:
    defaults = {
        "game_executable": "",
        "game_name": APP_TITLE,
        "warband_mod": DEFAULT_WARBAND_MOD,
        "save_module": DEFAULT_WARBAND_MOD,
        "save_slot": "sg00",
        "use_wse": False,
        "last_background": "bacground-3.jpeg",
        "music_enabled": True,
        "music_volume": 38,
        "game_language": "en",
    }
    if not CONFIG_PATH.exists():
        from mount_launcher.services.language import read_language

        defaults["game_language"] = read_language()
        return defaults
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        data = {**defaults, **raw}
        if "game_language" not in raw:
            from mount_launcher.services.language import read_language

            data["game_language"] = read_language()
        return data
    except (json.JSONDecodeError, OSError):
        return defaults


def save_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def default_profile() -> dict:
    return {
        "name": "",
        "level": 1,
        "gold": 0,
        "last_played": "",
    }


def load_profile() -> dict:
    defaults = default_profile()
    if not PROFILE_PATH.is_file():
        return defaults
    try:
        with open(PROFILE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return defaults
        return {**defaults, **data}
    except (json.JSONDecodeError, OSError):
        return defaults


def save_profile(profile: dict) -> None:
    SAVE_DIR.mkdir(parents=True, exist_ok=True)
    with open(PROFILE_PATH, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)
