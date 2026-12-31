"""Pencere chrome düğmeleri."""

from PyQt5.QtCore import QPropertyAnimation, QRectF, Qt, pyqtProperty, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PyQt5.QtWidgets import QAction, QMenu, QPushButton

from mount_launcher.painters.chrome_icons import CHROME_GLYPHS, ChromeIconPainter
from mount_launcher.painters.flags import draw_flag
from mount_launcher.services.language import available_languages, language_label
from mount_launcher.styles.colors import C_GOLD_HI, C_MUTED
from mount_launcher.styles.fonts import chrome_icon_font
from mount_launcher.styles.pens import pen_gold


class ChromeDot(QPushButton):
    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self._kind = kind
        self.setFixedSize(32, 32)
        self.setCursor(Qt.PointingHandCursor)
        self._h = 0.0
        self._anim = QPropertyAnimation(self, b"hov")
        self._anim.setDuration(200)

    def get_hov(self):
        return self._h

    def set_hov(self, v):
        self._h = v
        self.update()

    hov = pyqtProperty(float, get_hov, set_hov)

    def _icon_color(self, hov: float) -> QColor:
        if self._kind == "close" and hov > 0.5:
            return QColor(230, 120, 100)
        if hov > 0.25:
            return C_GOLD_HI
        return C_MUTED

    def _icon_glyph(self) -> str:
        return CHROME_GLYPHS.get(self._kind, "")

    def _icon_on(self) -> bool:
        return True

    def enterEvent(self, e):
        self._anim.stop()
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._anim.stop()
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(e)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        hov = self._h
        r = QRectF(2, 2, 28, 28)
        p.setPen(pen_gold(0.85, int(80 + 60 * hov)))
        p.setBrush(QColor(20, 16, 12, int(140 + 60 * hov)))
        p.drawEllipse(r)

        cx, cy = self.width() / 2, self.height() / 2
        color = self._icon_color(hov)
        glyph = self._icon_glyph()
        icon_font = chrome_icon_font()

        if glyph and icon_font is not None:
            p.setFont(icon_font)
            p.setPen(color)
            p.drawText(self.rect(), Qt.AlignCenter, glyph)
        else:
            ChromeIconPainter.draw(
                p, cx, cy, self._kind, on=self._icon_on(), color=color
            )


class MusicToggle(ChromeDot):
    def __init__(self, parent=None):
        super().__init__("music", parent)
        self._on = True

    def set_on(self, on: bool):
        self._on = on
        self.update()

    def _icon_glyph(self) -> str:
        key = "music_on" if self._on else "music_off"
        return CHROME_GLYPHS.get(key, "")

    def _icon_on(self) -> bool:
        return self._on


def _flag_icon(code: str, size: int = 18) -> QIcon:
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    path = QPainterPath()
    path.addEllipse(QRectF(0.5, 0.5, size - 1, size - 1))
    p.setClipPath(path)
    draw_flag(p, QRectF(0, 0, size, size), code)
    p.end()
    return QIcon(pix)


class LanguageDot(ChromeDot):
    language_picked = pyqtSignal(str)

    def __init__(self, code: str = "en", parent=None):
        super().__init__("lang", parent)
        self._code = (code or "en").lower()
        self.setToolTip(language_label(self._code))

    def set_code(self, code: str) -> None:
        self._code = (code or "en").lower()
        self.setToolTip(language_label(self._code))
        self.update()

    def _icon_glyph(self) -> str:
        return ""

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._open_menu()
            event.accept()
            return
        super().mousePressEvent(event)

    def _open_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #160f0a; color: #f0e6d2; border: 1px solid rgba(212,175,55,90); padding: 4px; }"
            "QMenu::item { padding: 6px 18px 6px 8px; }"
            "QMenu::item:selected { background: rgba(212,175,55,55); }"
        )
        for code, label in available_languages():
            action = QAction(_flag_icon(code), label, menu)
            action.setData(code)
            action.setCheckable(True)
            action.setChecked(code == self._code)
            menu.addAction(action)
        chosen = menu.exec_(self.mapToGlobal(self.rect().bottomLeft()))
        if chosen is None:
            return
        code = str(chosen.data() or "")
        if code and code != self._code:
            self.language_picked.emit(code)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hov = self._h
        r = QRectF(2, 2, 28, 28)
        clip = QPainterPath()
        clip.addEllipse(r)
        p.setClipPath(clip)
        draw_flag(p, r, self._code)
        p.setClipping(False)
        p.setPen(pen_gold(0.85, int(90 + 80 * hov)))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(r)
