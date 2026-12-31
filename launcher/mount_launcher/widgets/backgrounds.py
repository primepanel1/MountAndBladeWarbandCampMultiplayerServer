"""Arka plan widget'ları."""

import math
from pathlib import Path

from PyQt5.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer, pyqtProperty
from PyQt5.QtGui import QColor, QLinearGradient, QPainter, QPixmap, QRadialGradient
from PyQt5.QtWidgets import QWidget

from mount_launcher.styles.colors import PROFILE_BG
from mount_launcher.widgets.geometry import compute_cover_rect, compute_fit_rect


class StaticBackgroundWidget(QWidget):
    """Profil PNG — fit / cover / stretch (oyun 4:3 envanter)."""

    def __init__(self, image_path: Path, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self._pixmap = QPixmap(str(image_path)) if image_path.exists() else QPixmap()
        self._cover = False
        self._stretch = False

    def set_cover_mode(self, cover: bool) -> None:
        self._cover = cover
        if cover:
            self._stretch = False
        self.update()

    def set_stretch_mode(self, stretch: bool) -> None:
        """Ignore aspect — fill widget (matches Warband inventory mesh mapping)."""
        self._stretch = stretch
        if stretch:
            self._cover = False
        self.update()

    def set_image(self, image_path: Path) -> None:
        self._pixmap = QPixmap(str(image_path)) if image_path.exists() else QPixmap()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.fillRect(self.rect(), PROFILE_BG)
        if self._pixmap.isNull():
            return
        if self._stretch:
            p.drawPixmap(self.rect(), self._pixmap)
            return
        if self._cover:
            fr = compute_cover_rect(self.width(), self.height(), self._pixmap)
        else:
            fr = compute_fit_rect(self.width(), self.height(), self._pixmap)
        if fr.isEmpty():
            return
        scaled = self._pixmap.scaled(
            int(fr.width()), int(fr.height()), Qt.IgnoreAspectRatio, Qt.SmoothTransformation
        )
        p.drawPixmap(int(fr.x()), int(fr.y()), scaled)


class BackgroundWidget(QWidget):
    """Ana menü JPEG — Ken Burns zoom."""

    ZOOM_PEAK = 1.14
    ZOOM_SPEED = 0.00055
    HEADROOM = 1.18

    def __init__(self, image_path: Path, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)
        self._pixmap = QPixmap(str(image_path)) if image_path.exists() else QPixmap()
        self._pixmap_next = QPixmap()
        self._blend = 0.0
        self._reveal = 1.0
        self._zoom = 1.0
        self._zoom_phase = 0.0
        self._scale_cache: dict[int, QPixmap] = {}
        self._cache_size = (0, 0)
        self._crossfade = None
        self._reveal_anim = None
        self._zoom_timer = QTimer(self)
        self._zoom_timer.setInterval(16)
        self._zoom_timer.timeout.connect(self._zoom_tick)

    def start_ken_burns(self) -> None:
        if not self._zoom_timer.isActive():
            self._zoom_timer.start()
        self._zoom_tick()

    def _zoom_tick(self) -> None:
        self._zoom_phase += self.ZOOM_SPEED
        mid = (1.0 + self.ZOOM_PEAK) * 0.5
        amp = (self.ZOOM_PEAK - 1.0) * 0.5
        self._zoom = mid + amp * math.sin(self._zoom_phase)
        self.update()

    def get_blend(self) -> float:
        return self._blend

    def set_blend(self, v: float):
        self._blend = v
        self.update()

    blend = pyqtProperty(float, get_blend, set_blend)

    def get_reveal(self) -> float:
        return self._reveal

    def set_reveal(self, v: float):
        self._reveal = v
        self.update()

    reveal = pyqtProperty(float, get_reveal, set_reveal)

    def _scaled_cover(self, pixmap: QPixmap) -> QPixmap:
        w, h = self.width(), self.height()
        if w < 1 or h < 1:
            return pixmap
        key = id(pixmap)
        size = (w, h)
        if self._cache_size != size:
            self._scale_cache.clear()
            self._cache_size = size
        cached = self._scale_cache.get(key)
        if cached is not None:
            return cached
        cover_w = int(w * self.HEADROOM) + 4
        cover_h = int(h * self.HEADROOM) + 4
        scaled = pixmap.scaled(
            cover_w, cover_h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )
        self._scale_cache[key] = scaled
        return scaled

    def _draw_pixmap(self, painter: QPainter, pixmap: QPixmap, opacity: float) -> None:
        if pixmap.isNull() or opacity <= 0:
            return
        base = self._scaled_cover(pixmap)
        w, h = self.width(), self.height()
        painter.save()
        painter.setOpacity(opacity * self._reveal)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.translate(w * 0.5, h * 0.5)
        painter.scale(self._zoom, self._zoom)
        painter.translate(-w * 0.5, -h * 0.5)
        x = (w - base.width()) // 2
        y = (h - base.height()) // 2
        painter.drawPixmap(x, y, base)
        painter.restore()

    def set_background(self, image_path: Path, crossfade: bool = True) -> None:
        new_pix = QPixmap(str(image_path)) if image_path.exists() else QPixmap()
        if not crossfade or self._pixmap.isNull() or new_pix.isNull():
            self._pixmap = new_pix
            self._pixmap_next = QPixmap()
            self._blend = 0.0
            self._scale_cache.clear()
            self.update()
            return
        self._pixmap_next = new_pix
        self._blend = 0.0
        if self._crossfade:
            self._crossfade.stop()
        self._crossfade = QPropertyAnimation(self, b"blend")
        self._crossfade.setDuration(1100)
        self._crossfade.setStartValue(0.0)
        self._crossfade.setEndValue(1.0)
        self._crossfade.setEasingCurve(QEasingCurve.InOutCubic)

        def _finish():
            self._pixmap = self._pixmap_next
            self._pixmap_next = QPixmap()
            self._blend = 0.0
            self._scale_cache.clear()
            self.update()

        try:
            self._crossfade.finished.disconnect()
        except TypeError:
            pass
        self._crossfade.finished.connect(_finish)
        self._crossfade.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._scale_cache.clear()

    def showEvent(self, event):
        super().showEvent(event)
        self.start_ken_burns()
        if self._reveal_anim:
            self._reveal_anim.stop()
        self._reveal = 0.0
        self._reveal_anim = QPropertyAnimation(self, b"reveal")
        self._reveal_anim.setDuration(1400)
        self._reveal_anim.setStartValue(0.0)
        self._reveal_anim.setEndValue(1.0)
        self._reveal_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._reveal_anim.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        if not self._pixmap.isNull() or not self._pixmap_next.isNull():
            self._draw_pixmap(p, self._pixmap, 1.0 - self._blend)
            if not self._pixmap_next.isNull():
                self._draw_pixmap(p, self._pixmap_next, self._blend)
        else:
            g = QLinearGradient(0, 0, 0, self.height())
            g.setColorAt(0, QColor(18, 14, 10))
            g.setColorAt(1, QColor(8, 6, 4))
            p.fillRect(self.rect(), g)

        rad = QRadialGradient(self.width() / 2, self.height() * 0.45, self.width() * 0.72)
        rad.setColorAt(0, QColor(0, 0, 0, 30))
        rad.setColorAt(0.55, QColor(0, 0, 0, 80))
        rad.setColorAt(1, QColor(0, 0, 0, 210))
        p.fillRect(self.rect(), rad)

        top = QLinearGradient(0, 0, 0, self.height() * 0.35)
        top.setColorAt(0, QColor(0, 0, 0, 160))
        top.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), top)

        bottom = QLinearGradient(0, self.height() * 0.6, 0, self.height())
        bottom.setColorAt(0, QColor(0, 0, 0, 0))
        bottom.setColorAt(1, QColor(0, 0, 0, 200))
        p.fillRect(self.rect(), bottom)
