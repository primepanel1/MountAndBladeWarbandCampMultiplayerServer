"""Ana menü katmanı (logo, düğmeler, durum çubuğu)."""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from mount_launcher.config import APP_TITLE
from mount_launcher.styles import ui_font
from mount_launcher.styles import qss as styles
from mount_launcher.widgets import (
    ChromeDot,
    DividerWidget,
    FiligreePanel,
    GhostLinkButton,
    LanguageDot,
    LogoWidget,
    MusicToggle,
    RefinedButton,
)


class MainMenuOverlay(QWidget):
    """Ana menü UI — launcher referansı ile sinyal bağlantıları."""

    def __init__(self, launcher, parent=None):
        super().__init__(parent)
        self._launcher = launcher
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet(styles.overlay_transparent())

        root = QVBoxLayout(self)
        root.setContentsMargins(48, 36, 48, 28)
        root.setSpacing(0)

        top = QHBoxLayout()
        brand = QLabel(APP_TITLE)
        brand.setFont(ui_font(8))
        brand.setStyleSheet(styles.brand_label())
        top.addWidget(brand)
        top.addStretch()

        self.btn_music = MusicToggle()
        self.btn_music.set_on(launcher.cfg.get("music_enabled", True))
        self.btn_music.clicked.connect(launcher._toggle_music)
        top.addWidget(self.btn_music)

        self.btn_lang = LanguageDot(str(launcher.cfg.get("game_language") or "en"))
        self.btn_lang.language_picked.connect(launcher._set_game_language)
        top.addWidget(self.btn_lang)

        self.btn_min = ChromeDot("min")
        self.btn_close = ChromeDot("close")
        self.btn_min.clicked.connect(launcher.showMinimized)
        self.btn_close.clicked.connect(launcher.close)
        top.addWidget(self.btn_min)
        top.addWidget(self.btn_close)
        root.addLayout(top)

        root.addStretch(2)

        panel = FiligreePanel()
        panel.setFixedWidth(540)
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(32, 36, 32, 36)
        pl.setSpacing(6)

        pl.addWidget(LogoWidget(), 0, Qt.AlignHCenter)

        sub = QLabel("Karakter, özel menü ve kampanya haritası")
        sub.setAlignment(Qt.AlignCenter)
        sub.setFont(ui_font(9))
        sub.setStyleSheet(styles.subtitle_label())
        pl.addWidget(sub)

        pl.addWidget(DividerWidget())
        pl.addSpacing(8)

        self.btn_play = RefinedButton("OYUNA BAŞLA", accent=True)
        self.btn_play.clicked.connect(launcher._launch_game)
        pl.addWidget(self.btn_play)
        pl.addSpacing(14)

        test_row = QHBoxLayout()
        test_row.setSpacing(16)
        self.btn_phase5 = GhostLinkButton("A5+B5 test")
        self.btn_phase5.clicked.connect(launcher._launch_phase5_dual)
        test_row.addWidget(self.btn_phase5)
        self.btn_phase7 = GhostLinkButton("A7+B7 test")
        self.btn_phase7.clicked.connect(launcher._launch_phase7_dual)
        test_row.addWidget(self.btn_phase7)
        self.btn_litdum_dual = GhostLinkButton("Litdum A+B")
        self.btn_litdum_dual.clicked.connect(launcher._launch_litdum_dual)
        test_row.addWidget(self.btn_litdum_dual)
        test_row.addStretch()
        pl.addLayout(test_row)
        pl.addSpacing(8)

        link_row = QHBoxLayout()
        link_row.setSpacing(20)
        self.btn_settings = GhostLinkButton("Ayarlar")
        self.btn_settings.clicked.connect(launcher._open_settings)
        self.btn_quit = GhostLinkButton("Çıkış")
        self.btn_quit.clicked.connect(launcher.close)
        link_row.addStretch()
        link_row.addWidget(self.btn_settings)
        sep = QLabel("·")
        sep.setStyleSheet(styles.link_separator())
        sep.setFont(ui_font(9))
        link_row.addWidget(sep)
        link_row.addWidget(self.btn_quit)
        link_row.addStretch()
        pl.addLayout(link_row)

        root.addWidget(panel, 0, Qt.AlignHCenter)
        root.addStretch(3)

        status_wrap = QWidget()
        status_wrap.setFixedHeight(36)
        sl = QVBoxLayout(status_wrap)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(6)
        line = DividerWidget()
        line.setFixedHeight(16)
        sl.addWidget(line)

        self.status_label = QLabel("Hazır")
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setFont(ui_font(9))
        self.status_label.setStyleSheet(styles.status_label())
        sl.addWidget(self.status_label)

        ver = QLabel("I · MMXXVI")
        ver.setAlignment(Qt.AlignRight)
        ver.setFont(ui_font(7))
        ver.setStyleSheet(styles.version_label())
        sl.addWidget(ver)
        root.addWidget(status_wrap)

    def set_language_code(self, code: str) -> None:
        self.btn_lang.set_code(code)
