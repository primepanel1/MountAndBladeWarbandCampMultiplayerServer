"""Yazı tipleri."""

from __future__ import annotations

from PyQt5.QtGui import QFont, QFontDatabase

_CHROME_ICON_FONT: QFont | None = None


def _pick_family(candidates: list[str]) -> str:
    families = set(QFontDatabase().families())
    for name in candidates:
        if name in families:
            return name
    return candidates[-1]


def display_font(size: int) -> QFont:
    name = _pick_family(["Cinzel", "Trajan Pro", "Old English Text MT", "Georgia"])
    f = QFont(name, size)
    f.setLetterSpacing(QFont.AbsoluteSpacing, 3)
    return f


def ui_font(size: int, weight: int = QFont.Normal) -> QFont:
    name = _pick_family(["Segoe UI", "Inter", "Arial"])
    f = QFont(name, size, weight)
    f.setLetterSpacing(QFont.AbsoluteSpacing, 0.8)
    return f


def inventory_font(size: int, weight: int = QFont.Normal) -> QFont:
    """Yedek sistem fontu. Profil UI tercihen warband_font.WarbandLabel kullanır."""
    name = _pick_family(
        ["Book Antiqua", "Palatino Linotype", "Georgia", "Times New Roman"]
    )
    f = QFont(name, size, weight)
    f.setStyleStrategy(QFont.PreferAntialias)
    return f


def chrome_icon_font() -> QFont | None:
    global _CHROME_ICON_FONT
    if _CHROME_ICON_FONT is not None:
        return _CHROME_ICON_FONT
    if "Segoe MDL2 Assets" in QFontDatabase().families():
        f = QFont("Segoe MDL2 Assets", 11)
        f.setStyleStrategy(QFont.PreferAntialias)
        _CHROME_ICON_FONT = f
        return f
    return None
