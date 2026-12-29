"""Warband / WSE2 oyun dili. language.txt yazar; CSV paketleri Native'den gelir."""

from __future__ import annotations

import os
from pathlib import Path

WARBAND_ROOT = Path(__file__).resolve().parents[3]
P7_RUNTIME = WARBAND_ROOT / "CampaignMP_Phase7" / "runtime"
POC_LANG = (
    WARBAND_ROOT
    / "CampaignMP_PausePoC"
    / "runtime"
    / "Modules"
    / "PausePoCWait"
    / "languages"
)
LIT_LANG = (
    WARBAND_ROOT
    / "CampaignMP_Phase_Lityum"
    / "runtime"
    / "Modules"
    / "LitdumSrc"
    / "languages"
)

LANGUAGE_NAMES = {
    "en": "English",
    "tr": "Türkçe",
    "de": "Deutsch",
    "es": "Español",
    "fr": "Français",
    "pl": "Polski",
    "hu": "Magyar",
    "cz": "Čeština",
    "ru": "Русский",
    "cns": "简体中文",
    "cnt": "繁體中文",
    "ko": "한국어",
    "ja": "日本語",
    "it": "Italiano",
}

PREFERRED_ORDER = ("tr", "en", "de", "es", "fr", "pl", "hu", "cz", "ru", "cns", "cnt")


def _appdata() -> Path:
    return Path(os.environ.get("APPDATA") or "")


def language_txt_paths() -> list[Path]:
    home = Path.home()
    return [
        _appdata() / "Mount&Blade Warband WSE2" / "language.txt",
        _appdata() / "Mount&Blade Warband" / "language.txt",
        home / "Documents" / "Mount&Blade Warband" / "language.txt",
        P7_RUNTIME / "language.txt",
    ]


def _scan_codes(root: Path) -> set[str]:
    found: set[str] = set()
    if not root.is_dir():
        return found
    for child in root.iterdir():
        if child.is_dir() and child.name.lower() not in ("en",):
            found.add(child.name.lower())
    return found


def available_languages() -> list[tuple[str, str]]:
    codes = {"en"}
    codes.update(_scan_codes(WARBAND_ROOT / "languages"))
    codes.update(_scan_codes(POC_LANG))
    codes.update(_scan_codes(LIT_LANG))
    codes.update(_scan_codes(LIT_LANG.parent / "LitdumSrcA" / "languages"))
    codes.update(_scan_codes(LIT_LANG.parent / "LitdumSrcB" / "languages"))
    codes.update(_scan_codes(P7_RUNTIME / "languages"))
    ordered: list[str] = []
    for code in PREFERRED_ORDER:
        if code in codes:
            ordered.append(code)
    for code in sorted(codes):
        if code not in ordered:
            ordered.append(code)
    return [(c, LANGUAGE_NAMES.get(c, c.upper())) for c in ordered]


def read_language() -> str:
    for path in language_txt_paths():
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace").strip().lower()
        except OSError:
            continue
        code = text.split()[0] if text else ""
        if code:
            return code
    return "en"


def apply_language(code: str) -> str:
    code = (code or "en").strip().lower() or "en"
    known = {c for c, _ in available_languages()}
    if code not in known:
        code = "en"
    payload = code + "\n"
    for path in language_txt_paths():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(payload, encoding="ascii")
        except OSError:
            continue
    return code


def language_label(code: str) -> str:
    return LANGUAGE_NAMES.get((code or "en").lower(), (code or "en").upper())
