"""Yuvarlak dil butonu için küçük bayrak çizimleri."""

from __future__ import annotations

from PyQt5.QtCore import QPointF, QRectF, Qt
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF


def _stripes(p: QPainter, r: QRectF, colors: list[QColor], vertical: bool = False) -> None:
    n = max(1, len(colors))
    for i, color in enumerate(colors):
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        if vertical:
            w = r.width() / n
            p.drawRect(QRectF(r.x() + i * w, r.y(), w + 0.5, r.height()))
        else:
            h = r.height() / n
            p.drawRect(QRectF(r.x(), r.y() + i * h, r.width(), h + 0.5))


def _star(cx: float, cy: float, r_out: float, r_in: float, points: int = 5) -> QPolygonF:
    from math import cos, pi, sin

    poly = QPolygonF()
    for i in range(points * 2):
        ang = -pi / 2 + i * pi / points
        rad = r_out if i % 2 == 0 else r_in
        poly.append(QPointF(cx + cos(ang) * rad, cy + sin(ang) * rad))
    return poly


def draw_flag(p: QPainter, r: QRectF, code: str) -> None:
    code = (code or "en").lower()
    p.setPen(Qt.NoPen)
    if code == "tr":
        p.setBrush(QColor(227, 10, 23))
        p.drawRect(r)
        p.setBrush(QColor(255, 255, 255))
        outer = QRectF(r.x() + r.width() * 0.22, r.y() + r.height() * 0.22, r.width() * 0.42, r.height() * 0.56)
        p.drawEllipse(outer)
        p.setBrush(QColor(227, 10, 23))
        inner = outer.adjusted(r.width() * 0.08, r.height() * 0.06, r.width() * 0.04, -r.height() * 0.06)
        p.drawEllipse(inner)
        cx = r.x() + r.width() * 0.62
        cy = r.center().y()
        p.setBrush(QColor(255, 255, 255))
        p.drawPolygon(_star(cx, cy, r.width() * 0.14, r.width() * 0.055))
        return
    if code == "en":
        p.setBrush(QColor(1, 33, 105))
        p.drawRect(r)
        pen = QPen(QColor(255, 255, 255))
        pen.setWidthF(max(2.2, r.width() * 0.18))
        p.setPen(pen)
        p.drawLine(r.topLeft(), r.bottomRight())
        p.drawLine(r.topRight(), r.bottomLeft())
        p.drawLine(QPointF(r.center().x(), r.top()), QPointF(r.center().x(), r.bottom()))
        p.drawLine(QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y()))
        pen.setColor(QColor(200, 16, 46))
        pen.setWidthF(max(1.2, r.width() * 0.08))
        p.setPen(pen)
        p.drawLine(r.topLeft(), r.bottomRight())
        p.drawLine(r.topRight(), r.bottomLeft())
        p.drawLine(QPointF(r.center().x(), r.top()), QPointF(r.center().x(), r.bottom()))
        p.drawLine(QPointF(r.left(), r.center().y()), QPointF(r.right(), r.center().y()))
        return
    if code == "de":
        _stripes(p, r, [QColor(0, 0, 0), QColor(221, 0, 0), QColor(255, 206, 0)])
        return
    if code == "es":
        _stripes(p, r, [QColor(198, 11, 30), QColor(255, 196, 0), QColor(198, 11, 30)])
        return
    if code == "fr":
        _stripes(p, r, [QColor(0, 85, 164), QColor(255, 255, 255), QColor(239, 65, 53)], vertical=True)
        return
    if code == "pl":
        _stripes(p, r, [QColor(255, 255, 255), QColor(220, 20, 60)])
        return
    if code == "hu":
        _stripes(p, r, [QColor(206, 41, 57), QColor(255, 255, 255), QColor(67, 111, 77)])
        return
    if code == "cz":
        p.setBrush(QColor(255, 255, 255))
        p.drawRect(QRectF(r.x(), r.y(), r.width(), r.height() / 2))
        p.setBrush(QColor(215, 20, 26))
        p.drawRect(QRectF(r.x(), r.center().y(), r.width(), r.height() / 2))
        tri = QPainterPath()
        tri.moveTo(r.topLeft())
        tri.lineTo(QPointF(r.x() + r.width() * 0.48, r.center().y()))
        tri.lineTo(r.bottomLeft())
        tri.closeSubpath()
        p.fillPath(tri, QColor(17, 69, 126))
        return
    if code == "cns":
        p.setBrush(QColor(222, 41, 16))
        p.drawRect(r)
        p.setBrush(QColor(255, 222, 0))
        p.drawPolygon(_star(r.x() + r.width() * 0.28, r.y() + r.height() * 0.32, r.width() * 0.16, r.width() * 0.06))
        return
    if code == "cnt":
        p.setBrush(QColor(254, 0, 0))
        p.drawRect(r)
        canton = QRectF(r.x(), r.y(), r.width() * 0.5, r.height() * 0.55)
        p.setBrush(QColor(0, 0, 149))
        p.drawRect(canton)
        p.setBrush(QColor(255, 255, 255))
        p.drawPolygon(
            _star(canton.center().x(), canton.center().y(), canton.width() * 0.28, canton.width() * 0.12, 12)
        )
        return
    if code == "ru":
        _stripes(p, r, [QColor(255, 255, 255), QColor(0, 57, 166), QColor(213, 43, 30)])
        return
    p.setBrush(QColor(40, 32, 24))
    p.drawRect(r)
    p.setPen(QColor(212, 175, 55))
    p.drawText(r, Qt.AlignCenter, code.upper()[:2])
