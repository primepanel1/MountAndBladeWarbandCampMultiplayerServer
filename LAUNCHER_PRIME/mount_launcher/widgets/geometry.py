"""Profil görseli yerleşim hesapları."""

from PyQt5.QtCore import QRectF
from PyQt5.QtGui import QPixmap

from mount_launcher.config import PROFILE_FOOTER_MIN


def compute_fit_rect(widget_w: int, widget_h: int, pixmap: QPixmap) -> QRectF:
    if pixmap.isNull() or widget_w < 1 or widget_h < 1:
        return QRectF()
    pw, ph = pixmap.width(), pixmap.height()
    scale = min(widget_w / pw, widget_h / ph)
    sw, sh = int(pw * scale), int(ph * scale)
    x = (widget_w - sw) // 2
    y = (widget_h - sh) // 2
    return QRectF(x, y, sw, sh)


def compute_cover_rect(widget_w: int, widget_h: int, pixmap: QPixmap) -> QRectF:
    if pixmap.isNull() or widget_w < 1 or widget_h < 1:
        return QRectF()
    pw, ph = pixmap.width(), pixmap.height()
    scale = max(widget_w / pw, widget_h / ph)
    sw, sh = int(pw * scale), int(ph * scale)
    x = (widget_w - sw) // 2
    y = (widget_h - sh) // 2
    return QRectF(x, y, sw, sh)


def compute_43_rect(area_x: int, area_y: int, area_w: int, area_h: int) -> tuple[int, int, int, int]:
    """Header/footer arasındaki alana ortalanmış 4:3 dikdörtgen (oyun UI mesh oranı)."""
    if area_w < 1 or area_h < 1:
        return area_x, area_y, max(1, area_w), max(1, area_h)
    target = 4.0 / 3.0
    if area_w / area_h > target:
        h = area_h
        w = max(1, int(round(h * target)))
        x = area_x + (area_w - w) // 2
        y = area_y
    else:
        w = area_w
        h = max(1, int(round(w / target)))
        x = area_x
        y = area_y + (area_h - h) // 2
    return x, y, w, h


def compute_profile_bar_heights(
    w: int, h: int, pixmap: QPixmap, *, cover: bool = False
) -> tuple[int, int]:
    min_title, min_footer = 72, PROFILE_FOOTER_MIN
    if cover:
        return min_title, min_footer
    if pixmap.isNull() or w < 1 or h < 1:
        return min_title, min_footer

    pw, ph = pixmap.width(), pixmap.height()
    mid_h = max(1, h - min_title - min_footer)
    scale = min(w / pw, mid_h / ph)
    img_h = int(ph * scale)
    leftover = max(0, h - img_h)

    if leftover <= min_title + min_footer:
        return min_title, min_footer

    title_h = max(min_title, int(leftover * 0.48))
    footer_h = leftover - title_h
    footer_h = max(min_footer, footer_h)
    if title_h + footer_h > leftover:
        title_h = leftover - footer_h
    return title_h, footer_h
