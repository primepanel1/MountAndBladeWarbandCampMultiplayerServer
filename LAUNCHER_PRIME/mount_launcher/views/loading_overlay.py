"""Oyun acilirken launcher uzerinde ayni kampanya gorseli."""
from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QColor, QFont, QPainter, QPixmap
from PyQt5.QtWidgets import QWidget


class LoadingOverlay(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._pixmap = QPixmap()
        self._caption = "Yükleniyor"

    def set_image(self, path: Path) -> None:
        self._pixmap = QPixmap(str(path)) if path and path.is_file() else QPixmap()
        self.update()

    def set_caption(self, text: str) -> None:
        self._caption = text
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.fillRect(self.rect(), QColor(12, 10, 8))
        if not self._pixmap.isNull():
            # Cover/fill — yan boşluk yok
            scaled = self._pixmap.scaled(
                self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
            )
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            p.drawPixmap(x, y, scaled)
        p.fillRect(self.rect(), QColor(8, 6, 4, 90))
        # Caption: Warband bitmap font
        try:
            from mount_launcher.services.warband_font import render_warband_text

            pm = render_warband_text(
                self._caption, scale=0.50, color=(234, 211, 138)
            )
            if not pm.isNull():
                px = (self.width() - pm.width()) // 2
                py = (self.height() - pm.height()) // 2
                p.drawPixmap(px, py, pm)
                return
        except Exception:
            pass
        p.setPen(QColor(234, 211, 138))
        font = QFont("Georgia", 18)
        font.setLetterSpacing(QFont.AbsoluteSpacing, 3)
        p.setFont(font)
        p.drawText(self.rect(), Qt.AlignCenter, self._caption)
