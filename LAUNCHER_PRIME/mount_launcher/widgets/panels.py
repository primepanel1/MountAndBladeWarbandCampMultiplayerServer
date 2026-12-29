"""Filigran paneller ve logo."""

import math
from io import BytesIO
from pathlib import Path

from PyQt5.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, pyqtProperty
from PyQt5.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPixmap
from PyQt5.QtWidgets import QWidget

from mount_launcher.config import find_logo_path
from mount_launcher.painters.ornament import OrnamentPainter
from mount_launcher.styles.colors import C_GLASS, C_GLASS_HI
from mount_launcher.styles.pens import pen_gold


def _load_tight_logo(path: Path) -> QPixmap:
    """Crop transparent padding so a small wordmark on a huge canvas fills the slot."""
    try:
        from PIL import Image

        im = Image.open(path).convert("RGBA")
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
        buf = BytesIO()
        im.save(buf, format="PNG")
        pm = QPixmap()
        pm.loadFromData(buf.getvalue())
        if not pm.isNull():
            return pm
    except Exception:
        pass
    return QPixmap(str(path))


class FiligreePanel(QWidget):
    def __init__(self, parent=None, compact: bool = False):
        super().__init__(parent)
        self._compact = compact
        self._shimmer = 0.0
        self._anim = QPropertyAnimation(self, b"shimmer")
        self._anim.setDuration(4000)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setLoopCount(-1)
        self._anim.setEasingCurve(QEasingCurve.InOutSine)

    def get_shimmer(self) -> float:
        return self._shimmer

    def set_shimmer(self, v: float):
        self._shimmer = v
        self.update()

    shimmer = pyqtProperty(float, get_shimmer, set_shimmer)

    def showEvent(self, event):
        super().showEvent(event)
        self._anim.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        shadow_path = QPainterPath()
        shadow_path.addRoundedRect(r.translated(0, 6), 2, 2)
        p.fillPath(shadow_path, QColor(0, 0, 0, 90))

        body = QPainterPath()
        body.addRoundedRect(r, 2, 2)
        glass = QLinearGradient(0, r.top(), 0, r.bottom())
        glass.setColorAt(0, C_GLASS_HI)
        glass.setColorAt(0.45, C_GLASS)
        glass.setColorAt(1, QColor(10, 8, 6, 210))
        p.fillPath(body, glass)

        p.setPen(pen_gold(0.85, int(160 + 50 * self._shimmer)))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 2, 2)
        p.setPen(pen_gold(0.5, 90))
        p.drawRoundedRect(r.adjusted(8, 8, -8, -8), 1, 1)
        p.setPen(pen_gold(0.35, 50))
        p.drawRoundedRect(r.adjusted(14, 14, -14, -14), 1, 1)

        shine = QLinearGradient(r.left(), r.top(), r.right(), r.top() + 40)
        alpha = int(25 + 35 * abs(math.sin(self._shimmer * math.pi * 2)))
        shine.setColorAt(0, QColor(255, 240, 200, alpha))
        shine.setColorAt(1, QColor(255, 240, 200, 0))
        p.fillPath(body, shine)

        if self._compact:
            OrnamentPainter.draw_all_corners(p, r, inset=6, size=20)
            OrnamentPainter.horizontal_divider(
                p, r.center().x(), r.center().y(), min(r.width() * 0.18, 120)
            )
        else:
            OrnamentPainter.draw_all_corners(p, r, inset=10, size=42)
            OrnamentPainter.horizontal_divider(p, r.center().x(), r.top() + 22, r.width() * 0.22)


class LogoWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        path = find_logo_path()
        self._pixmap = _load_tight_logo(path) if path else QPixmap()
        if self._pixmap.isNull():
            self.setFixedHeight(100)
            self.setMinimumWidth(400)
            return
        # Cropped wordmark aspect is ~2.9:1. Keep it inside the gold panel,
        # similar width to the "Mount & Blade" line — not the full inner width.
        inner_w = 318
        self.setFixedWidth(inner_w)
        ratio = self._pixmap.height() / max(1, self._pixmap.width())
        self.setFixedHeight(int(inner_w * ratio) + 6)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        if self._pixmap.isNull():
            OrnamentPainter.heraldic_crest(p, self.width() / 2, self.height() / 2 + 4, 1.0)
            return
        scaled = self._pixmap.scaled(
            self.width() - 8,
            self.height() - 4,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        x = (self.width() - scaled.width()) // 2
        y = (self.height() - scaled.height()) // 2
        p.drawPixmap(x, y, scaled)


class DividerWidget(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(22)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        OrnamentPainter.horizontal_divider(p, self.width() / 2, self.height() / 2, self.width() * 0.38)
