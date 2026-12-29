"""Çizim kalemleri."""

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QPen

from mount_launcher.styles.colors import C_GOLD


def pen_gold(width: float = 1.0, alpha: int = 220) -> QPen:
    p = QPen(QColor(C_GOLD.red(), C_GOLD.green(), C_GOLD.blue(), alpha))
    p.setWidthF(width)
    p.setCapStyle(Qt.RoundCap)
    p.setJoinStyle(Qt.RoundJoin)
    return p
