"""Filigran ve süsleme çizimleri."""

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QBrush, QColor, QPainter, QPainterPath

from mount_launcher.styles.colors import C_GOLD
from mount_launcher.styles.pens import pen_gold


class OrnamentPainter:
    @staticmethod
    def corner_flourish(painter: QPainter, x: float, y: float, size: float, mirror_x: bool, mirror_y: bool):
        painter.save()
        painter.translate(x, y)
        sx = -1 if mirror_x else 1
        sy = -1 if mirror_y else 1
        painter.scale(sx, sy)

        path = QPainterPath()
        path.moveTo(0, size * 0.55)
        path.cubicTo(0, size * 0.12, size * 0.12, 0, size * 0.55, 0)
        path.moveTo(size * 0.08, size * 0.38)
        path.quadTo(size * 0.22, size * 0.18, size * 0.42, size * 0.08)
        path.moveTo(size * 0.18, size * 0.48)
        path.lineTo(size * 0.48, size * 0.18)

        painter.setPen(pen_gold(0.75, 200))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)

        painter.setPen(pen_gold(0.5, 140))
        painter.drawEllipse(QPointF(size * 0.28, size * 0.28), 1.8, 1.8)
        painter.restore()

    @staticmethod
    def draw_all_corners(painter: QPainter, rect: QRectF, inset: float = 14, size: float = 36):
        r = rect.adjusted(inset, inset, -inset, -inset)
        OrnamentPainter.corner_flourish(painter, r.left(), r.top(), size, False, False)
        OrnamentPainter.corner_flourish(painter, r.right(), r.top(), size, True, False)
        OrnamentPainter.corner_flourish(painter, r.left(), r.bottom(), size, False, True)
        OrnamentPainter.corner_flourish(painter, r.right(), r.bottom(), size, True, True)

    @staticmethod
    def horizontal_divider(painter: QPainter, cx: float, cy: float, half_width: float):
        painter.setPen(pen_gold(0.6, 160))
        painter.drawLine(QPointF(cx - half_width, cy), QPointF(cx - 28, cy))
        painter.drawLine(QPointF(cx + 28, cy), QPointF(cx + half_width, cy))

        d = 5
        path = QPainterPath()
        path.moveTo(cx, cy - d)
        path.lineTo(cx + d, cy)
        path.lineTo(cx, cy + d)
        path.lineTo(cx - d, cy)
        path.closeSubpath()
        painter.setBrush(QBrush(QColor(C_GOLD.red(), C_GOLD.green(), C_GOLD.blue(), 60)))
        painter.setPen(pen_gold(0.65, 200))
        painter.drawPath(path)

        painter.setPen(pen_gold(0.4, 100))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), 9, 9)

    @staticmethod
    def heraldic_crest(painter: QPainter, cx: float, cy: float, scale: float = 1.0):
        painter.save()
        painter.translate(cx, cy)
        painter.scale(scale, scale)
        painter.setPen(pen_gold(0.7, 210))
        painter.setBrush(Qt.NoBrush)

        shield = QPainterPath()
        shield.moveTo(0, -34)
        shield.lineTo(26, -24)
        shield.lineTo(26, 6)
        shield.quadTo(0, 38, -26, 6)
        shield.lineTo(-26, -24)
        shield.closeSubpath()
        painter.drawPath(shield)

        inner = QPainterPath()
        inner.moveTo(0, -28)
        inner.lineTo(20, -20)
        inner.lineTo(20, 4)
        inner.quadTo(0, 30, -20, 4)
        inner.lineTo(-20, -20)
        inner.closeSubpath()
        painter.setPen(pen_gold(0.45, 120))
        painter.drawPath(inner)

        painter.setPen(pen_gold(0.55, 180))
        painter.drawLine(0, -18, 0, 14)
        painter.drawLine(-10, -4, 10, -4)

        crown = QPainterPath()
        crown.moveTo(-14, -38)
        crown.lineTo(-8, -48)
        crown.lineTo(0, -42)
        crown.lineTo(8, -48)
        crown.lineTo(14, -38)
        painter.setPen(pen_gold(0.5, 170))
        painter.drawPath(crown)

        painter.restore()
