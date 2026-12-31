"""Ambient efekt katmanları."""

import math
import random

from PyQt5.QtCore import QPointF, Qt, QTimer
from PyQt5.QtGui import QColor, QPainter
from PyQt5.QtWidgets import QWidget


class GoldDustLayer(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._particles = [
            {
                "x": random.uniform(0, 1),
                "y": random.uniform(0, 1),
                "r": random.uniform(0.4, 1.4),
                "spd": random.uniform(0.00008, 0.00025),
                "phase": random.uniform(0, 6.28),
            }
            for _ in range(48)
        ]
        self._t = 0.0
        t = QTimer(self)
        t.timeout.connect(self._tick)
        t.start(32)

    def _tick(self):
        self._t += 1
        for p in self._particles:
            p["y"] -= p["spd"]
            if p["y"] < -0.05:
                p["y"] = 1.05
                p["x"] = random.uniform(0, 1)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        for pt in self._particles:
            x = pt["x"] * w + math.sin(self._t * 0.02 + pt["phase"]) * 6
            y = pt["y"] * h
            alpha = int(40 + 50 * (0.5 + 0.5 * math.sin(self._t * 0.03 + pt["phase"])))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(212, 175, 55, alpha))
            p.drawEllipse(QPointF(x, y), pt["r"], pt["r"])
