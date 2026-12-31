"""Düğmeler."""

from PyQt5.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, pyqtProperty
from PyQt5.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QGraphicsDropShadowEffect, QPushButton, QSizePolicy

from mount_launcher.styles.colors import C_IVORY
from mount_launcher.styles.fonts import ui_font
from mount_launcher.styles.pens import pen_gold


class RefinedButton(QPushButton):
    def __init__(self, label: str, accent: bool = False, parent=None):
        super().__init__(label, parent)
        self._accent = accent
        self._hover = 0.0
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(46)
        self.setFont(ui_font(10, QFont.DemiBold))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        eff = QGraphicsDropShadowEffect(self)
        eff.setBlurRadius(28)
        eff.setOffset(0, 6)
        eff.setColor(QColor(0, 0, 0, 100))
        self.setGraphicsEffect(eff)

        self._anim = QPropertyAnimation(self, b"hover")
        self._anim.setDuration(280)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def get_hover(self) -> float:
        return self._hover

    def set_hover(self, v: float):
        self._hover = v
        self.update()

    hover = pyqtProperty(float, get_hover, set_hover)

    def set_active(self, on: bool) -> None:
        self._accent = on
        self.update()

    def enterEvent(self, e):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        r = QRectF(1, 1, w - 2, h - 2)
        t = self._hover

        if self._accent:
            fill = QLinearGradient(0, 0, 0, h)
            fill.setColorAt(0, QColor(58, 42, 22, int(200 + 40 * t)))
            fill.setColorAt(1, QColor(32, 22, 12, int(220 + 30 * t)))
        else:
            fill = QLinearGradient(0, 0, 0, h)
            fill.setColorAt(0, QColor(24, 18, 12, int(160 + 50 * t)))
            fill.setColorAt(1, QColor(14, 10, 7, int(180 + 40 * t)))

        path = QPainterPath()
        path.addRoundedRect(r, 2, 2)
        p.fillPath(path, fill)

        border_alpha = int(140 + 90 * t)
        p.setPen(pen_gold(0.75 if not self._accent else 1.0, border_alpha))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, 2, 2)
        p.setPen(pen_gold(0.4, int(60 + 50 * t)))
        p.drawRoundedRect(r.adjusted(5, 5, -5, -5), 1, 1)

        if self._accent and t > 0.01:
            glow = QLinearGradient(0, 0, w * 0.4, 0)
            glow.setColorAt(0, QColor(212, 175, 55, int(35 * t)))
            glow.setColorAt(1, QColor(212, 175, 55, 0))
            p.fillPath(path, glow)

        p.setPen(C_IVORY if self._accent else QColor(220, 210, 190))
        p.setFont(self.font())
        p.drawText(self.rect(), Qt.AlignCenter, self.text())


class GhostLinkButton(QPushButton):
    def __init__(self, label: str, parent=None):
        super().__init__(label, parent)
        self._hover = 0.0
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(30)
        self.setFont(ui_font(9))
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._anim = QPropertyAnimation(self, b"hover")
        self._anim.setDuration(220)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def get_hover(self) -> float:
        return self._hover

    def set_hover(self, v: float):
        self._hover = v
        self.update()

    hover = pyqtProperty(float, get_hover, set_hover)

    def enterEvent(self, e):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._hover
        color = QColor(212, 175, 55, int(150 + 90 * t))
        p.setPen(color)
        p.setFont(self.font())
        p.drawText(self.rect(), Qt.AlignCenter, self.text())
        if t > 0.05:
            y = self.height() - 5
            w = min(self.width() * 0.7, p.fontMetrics().horizontalAdvance(self.text()) + 8)
            x0 = (self.width() - w) / 2
            p.setPen(pen_gold(0.6, int(100 + 100 * t)))
            p.drawLine(QPointF(x0, y), QPointF(x0 + w, y))
