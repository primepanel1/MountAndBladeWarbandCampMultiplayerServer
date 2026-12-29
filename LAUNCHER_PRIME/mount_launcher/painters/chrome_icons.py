"""Pencere chrome ikonları (vektör yedek)."""

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPen

CHROME_GLYPHS = {
    "min": "\uE921",
    "close": "\uE8BB",
    "music_on": "\uE767",
    "music_off": "\uE74F",
}


class ChromeIconPainter:
    @staticmethod
    def _pen(color: QColor, width: float = 1.65) -> QPen:
        pen = QPen(color)
        pen.setWidthF(width)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        return pen

    @classmethod
    def draw(cls, p: QPainter, cx: float, cy: float, kind: str, *, on: bool = True, color: QColor):
        p.setBrush(Qt.NoBrush)
        p.setPen(cls._pen(color))

        if kind == "min":
            p.drawLine(QPointF(cx - 5, cy), QPointF(cx + 5, cy))
            return

        if kind == "close":
            d = 4.5
            p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
            return

        if kind == "music":
            p.drawLine(QPointF(cx - 5.5, cy - 2.5), QPointF(cx - 5.5, cy + 2.5))
            p.drawLine(QPointF(cx - 5.5, cy - 2.5), QPointF(cx - 2.5, cy - 4.5))
            p.drawLine(QPointF(cx - 5.5, cy + 2.5), QPointF(cx - 2.5, cy + 4.5))
            p.drawLine(QPointF(cx - 2.5, cy - 4.5), QPointF(cx - 2.5, cy + 4.5))
            if on:
                p.drawArc(QRectF(cx - 0.5, cy - 5, 6, 10), 300 * 16, 120 * 16)
                p.drawArc(QRectF(cx + 3, cy - 6, 7, 12), 300 * 16, 120 * 16)
            else:
                p.setPen(cls._pen(color, 1.8))
                p.drawLine(QPointF(cx + 1, cy - 6), QPointF(cx + 8.5, cy + 5.5))
