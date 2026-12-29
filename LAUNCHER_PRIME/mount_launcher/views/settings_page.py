"""Ayarlar (Fermanlar) — tam sayfa görünüm."""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from mount_launcher.config import APP_TITLE, BASE_DIR, DEFAULT_WARBAND_MOD
from mount_launcher.services.language import available_languages
from mount_launcher.services.warband import find_warband_exe, list_installed_mods
from mount_launcher.styles import display_font, ui_font
from mount_launcher.styles import qss as styles
from mount_launcher.widgets import (
    ChromeDot,
    DividerWidget,
    FiligreePanel,
    GhostLinkButton,
    LanguageDot,
    MusicToggle,
    RefinedButton,
)


class SettingsPageView(QWidget):
    """Ana menü yerine gösterilen ayarlar sayfası."""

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

        root.addStretch(1)

        panel = FiligreePanel()
        panel.setFixedWidth(640)
        panel_lay = QVBoxLayout(panel)
        panel_lay.setContentsMargins(32, 28, 32, 24)
        panel_lay.setSpacing(10)

        title = QLabel("FERMANLAR")
        title.setFont(display_font(20))
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(styles.settings_title())
        panel_lay.addWidget(title)
        panel_lay.addWidget(DividerWidget())

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet(styles.inventory_scroll())
        scroll.setMaximumHeight(420)

        form_host = QWidget()
        form_host.setStyleSheet("background: transparent;")
        inner = QVBoxLayout(form_host)
        inner.setContentsMargins(4, 4, 12, 4)
        inner.setSpacing(12)

        lbl_style = styles.settings_field_label()
        self._lbl_style = lbl_style

        self._add_section_title(inner, "OYUNCU KİMLİĞİ")
        self._add_label(inner, "OYUNCU SLOT (aynı sunucuda her client farklı olmalı)")
        self.player_slot_combo = QComboBox()
        self.player_slot_combo.setStyleSheet(styles.settings_combo())
        self.player_slot_combo.addItem("Player A — slot 0", 0)
        self.player_slot_combo.addItem("Player B — slot 1", 1)
        pslot = int(launcher.cfg.get("player_slot", 0))
        pidx = self.player_slot_combo.findData(pslot)
        if pidx >= 0:
            self.player_slot_combo.setCurrentIndex(pidx)
        inner.addWidget(self.player_slot_combo)

        self._add_label(inner, "OYUNCU ADI (karakter adı)")
        self.player_name = QLineEdit(str(launcher.cfg.get("player_name") or ""))
        self.player_name.setPlaceholderText("Boş bırakılırsa profildeki ad kullanılır")
        self.player_name.setStyleSheet(styles.settings_line_edit())
        inner.addWidget(self.player_name)

        inner.addWidget(DividerWidget())
        self._add_section_title(inner, "WARBAND")

        self._add_label(inner, "WARBAND YOLU (mb_warband.exe veya klasör)")
        self.path_edit = QLineEdit(launcher.cfg.get("game_executable", ""))
        self.path_edit.setPlaceholderText("Boş bırakılırsa kayıt defteri / launcher klasörü aranır")
        self.path_edit.setStyleSheet(styles.settings_line_edit())
        path_row = QHBoxLayout()
        path_row.addWidget(self.path_edit)
        browse_exe = RefinedButton("Gözat", accent=False)
        browse_exe.setMaximumWidth(100)
        browse_exe.setMinimumHeight(38)
        browse_exe.clicked.connect(self._browse_exe)
        path_row.addWidget(browse_exe)
        inner.addLayout(path_row)

        self.mod_label = QLabel("AKTİF MOD")
        self.mod_label.setStyleSheet(lbl_style)
        inner.addWidget(self.mod_label)
        self.mod_edit = QLineEdit(launcher.cfg.get("warband_mod", DEFAULT_WARBAND_MOD))
        self.mod_edit.setPlaceholderText(DEFAULT_WARBAND_MOD)
        self.mod_edit.setStyleSheet(styles.settings_line_edit())
        inner.addWidget(self.mod_edit)

        self.wse_check = QCheckBox("WSE (WSELoader.exe ile başlat)")
        self.wse_check.setChecked(bool(launcher.cfg.get("use_wse", False)))
        self.wse_check.setStyleSheet(styles.music_checkbox())
        inner.addWidget(self.wse_check)

        inner.addWidget(DividerWidget())
        self._add_section_title(inner, "SUNUCU / AĞ")

        self._add_label(inner, "SUNUCU IP (tek adres — hepsine uygula)")
        ip_row = QHBoxLayout()
        self.server_ip = QLineEdit("")
        self.server_ip.setPlaceholderText("Örn. 192.168.1.50 veya sunucu.alanadi.com")
        self.server_ip.setStyleSheet(styles.settings_line_edit())
        ip_row.addWidget(self.server_ip)
        apply_ip = RefinedButton("Uygula", accent=False)
        apply_ip.setMaximumWidth(100)
        apply_ip.setMinimumHeight(38)
        apply_ip.clicked.connect(self._apply_server_ip)
        ip_row.addWidget(apply_ip)
        inner.addLayout(ip_row)

        self._add_label(inner, "CONTROLLER HOST")
        self.controller_host = QLineEdit(str(launcher.cfg.get("controller_host", "127.0.0.1")))
        self.controller_host.setStyleSheet(styles.settings_line_edit())
        inner.addWidget(self.controller_host)

        port_row1 = QHBoxLayout()
        self.controller_port = QLineEdit(str(launcher.cfg.get("controller_port", 27100)))
        self.controller_alt_ports = QLineEdit(str(launcher.cfg.get("controller_alt_ports", "8080,80")))
        port_row1.addWidget(self._field_col("CONTROLLER PORT", self.controller_port))
        port_row1.addWidget(self._field_col("ALT PORTLAR (virgülle)", self.controller_alt_ports))
        inner.addLayout(port_row1)

        port_row2 = QHBoxLayout()
        self.battle_host = QLineEdit(str(launcher.cfg.get("battle_host", "127.0.0.1")))
        self.battle_port = QLineEdit(str(launcher.cfg.get("battle_port", 7248)))
        port_row2.addWidget(self._field_col("BATTLE HOST", self.battle_host))
        port_row2.addWidget(self._field_col("BATTLE PORT", self.battle_port))
        inner.addLayout(port_row2)

        port_row3 = QHBoxLayout()
        self.location_host = QLineEdit(str(launcher.cfg.get("location_host", "127.0.0.1")))
        self.location_port = QLineEdit(str(launcher.cfg.get("location_port", 7250)))
        port_row3.addWidget(self._field_col("LOCATION HOST", self.location_host))
        port_row3.addWidget(self._field_col("LOCATION PORT", self.location_port))
        inner.addLayout(port_row3)

        port_row4 = QHBoxLayout()
        self.ipc_host = QLineEdit(str(launcher.cfg.get("ipc_host", "127.0.0.1")))
        self.ipc_port = QLineEdit(str(launcher.cfg.get("ipc_port", 8765)))
        port_row4.addWidget(self._field_col("IPC HOST", self.ipc_host))
        port_row4.addWidget(self._field_col("IPC PORT", self.ipc_port))
        inner.addLayout(port_row4)

        inner.addWidget(DividerWidget())
        self._add_section_title(inner, "DİL VE SES")

        self._add_label(inner, "OYUN DİLİ")
        self.lang_combo = QComboBox()
        self.lang_combo.setStyleSheet(styles.settings_combo())
        current_lang = str(launcher.cfg.get("game_language") or "en").lower()
        for code, label in available_languages():
            self.lang_combo.addItem("%s  (%s)" % (label, code), code)
        lang_idx = self.lang_combo.findData(current_lang)
        if lang_idx < 0:
            lang_idx = self.lang_combo.findData("en")
        if lang_idx >= 0:
            self.lang_combo.setCurrentIndex(lang_idx)
        inner.addWidget(self.lang_combo)

        self.music_check = QCheckBox("Launcher arka plan müziği")
        self.music_check.setChecked(bool(launcher.cfg.get("music_enabled", True)))
        self.music_check.setStyleSheet(styles.music_checkbox())
        inner.addWidget(self.music_check)

        vol_row = QHBoxLayout()
        vol_lbl = QLabel("SES")
        vol_lbl.setStyleSheet(lbl_style)
        vol_row.addWidget(vol_lbl)
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(int(launcher.cfg.get("music_volume", 38)))
        self.vol_slider.setStyleSheet(styles.volume_slider())
        self.vol_val = QLabel(str(self.vol_slider.value()))
        self.vol_val.setStyleSheet(styles.volume_value_label())
        self.vol_slider.valueChanged.connect(lambda v: self.vol_val.setText(str(v)))
        vol_row.addWidget(self.vol_slider, 1)
        vol_row.addWidget(self.vol_val)
        inner.addLayout(vol_row)

        self.hint = QLabel("")
        self.hint.setStyleSheet(styles.settings_hint())
        self.hint.setWordWrap(True)
        inner.addWidget(self.hint)

        scroll.setWidget(form_host)
        panel_lay.addWidget(scroll)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(16)
        self.btn_back = GhostLinkButton("← Geri")
        self.btn_back.clicked.connect(launcher._exit_settings)
        btn_row.addWidget(self.btn_back)
        btn_row.addStretch()
        self.btn_save = RefinedButton("Kaydet", accent=True)
        self.btn_save.setMinimumWidth(120)
        self.btn_save.clicked.connect(launcher._save_settings)
        btn_row.addWidget(self.btn_save)
        panel_lay.addLayout(btn_row)

        root.addWidget(panel, 0, Qt.AlignHCenter)
        root.addStretch(2)

        self._refresh_hint()

    def _add_section_title(self, lay: QVBoxLayout, text: str) -> None:
        t = QLabel(text)
        t.setFont(ui_font(9))
        t.setStyleSheet("color: #d4af37; letter-spacing: 2px; background: transparent;")
        lay.addWidget(t)

    def _add_label(self, lay: QVBoxLayout, text: str) -> None:
        lb = QLabel(text)
        lb.setStyleSheet(self._lbl_style)
        lay.addWidget(lb)

    def _field_col(self, label: str, edit: QLineEdit) -> QWidget:
        wrap = QWidget()
        wrap.setStyleSheet("background: transparent;")
        col = QVBoxLayout(wrap)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(4)
        lb = QLabel(label)
        lb.setStyleSheet(self._lbl_style)
        edit.setStyleSheet(styles.settings_line_edit())
        col.addWidget(lb)
        col.addWidget(edit)
        return wrap

    def _apply_server_ip(self) -> None:
        host = self.server_ip.text().strip()
        if not host:
            return
        for edit in (self.controller_host, self.battle_host, self.location_host, self.ipc_host):
            edit.setText(host)

    def _browse_exe(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Warband Seç",
            str(BASE_DIR),
            "Warband (mb_warband.exe);;Çalıştırılabilir (*.exe);;Tüm (*.*)",
        )
        if path:
            self.path_edit.setText(path)
            self._refresh_hint()

    def _refresh_hint(self) -> None:
        detected = find_warband_exe(self.path_edit.text().strip())
        if detected:
            mods = list_installed_mods(detected)
            mod_preview = ", ".join(mods[:6])
            if len(mods) > 6:
                mod_preview += f" … (+{len(mods) - 6})"
            self.hint.setText(f"Oyun: {detected.parent}\nModlar: {mod_preview or '—'}")
        else:
            self.hint.setText("mb_warband.exe henüz bulunamadı")

    def load_from_config(self, cfg: dict) -> None:
        self.path_edit.setText(str(cfg.get("game_executable") or ""))
        self.mod_edit.setText(str(cfg.get("warband_mod") or DEFAULT_WARBAND_MOD))
        self.wse_check.setChecked(bool(cfg.get("use_wse", False)))
        pslot = int(cfg.get("player_slot", 0))
        pidx = self.player_slot_combo.findData(pslot)
        if pidx >= 0:
            self.player_slot_combo.setCurrentIndex(pidx)
        self.player_name.setText(str(cfg.get("player_name") or ""))
        self.controller_host.setText(str(cfg.get("controller_host", "127.0.0.1")))
        self.controller_port.setText(str(cfg.get("controller_port", 27100)))
        self.controller_alt_ports.setText(str(cfg.get("controller_alt_ports", "8080,80")))
        self.battle_host.setText(str(cfg.get("battle_host", "127.0.0.1")))
        self.battle_port.setText(str(cfg.get("battle_port", 7248)))
        self.location_host.setText(str(cfg.get("location_host", "127.0.0.1")))
        self.location_port.setText(str(cfg.get("location_port", 7250)))
        self.ipc_host.setText(str(cfg.get("ipc_host", "127.0.0.1")))
        self.ipc_port.setText(str(cfg.get("ipc_port", 8765)))
        lang = str(cfg.get("game_language") or "en").lower()
        lang_idx = self.lang_combo.findData(lang)
        if lang_idx >= 0:
            self.lang_combo.setCurrentIndex(lang_idx)
        self.music_check.setChecked(bool(cfg.get("music_enabled", True)))
        self.vol_slider.setValue(int(cfg.get("music_volume", 38)))
        self.btn_music.set_on(bool(cfg.get("music_enabled", True)))
        self.btn_lang.set_code(lang)
        self._refresh_hint()

    def get_config(self) -> dict:
        cfg = dict(self._launcher.cfg)
        cfg["game_executable"] = self.path_edit.text().strip()
        cfg["game_name"] = APP_TITLE
        cfg["player_slot"] = int(self.player_slot_combo.currentData() or 0)
        cfg["player_name"] = self.player_name.text().strip()
        cfg["warband_mod"] = self.mod_edit.text().strip() or DEFAULT_WARBAND_MOD
        cfg["use_wse"] = self.wse_check.isChecked()
        cfg["music_enabled"] = self.music_check.isChecked()
        cfg["music_volume"] = self.vol_slider.value()
        lang = self.lang_combo.currentData()
        cfg["game_language"] = str(lang or "en")
        cfg["controller_host"] = self.controller_host.text().strip() or "127.0.0.1"
        cfg["controller_port"] = int(self.controller_port.text().strip() or "27100")
        cfg["controller_alt_ports"] = self.controller_alt_ports.text().strip() or "8080,80"
        cfg["battle_host"] = self.battle_host.text().strip() or "127.0.0.1"
        cfg["battle_port"] = int(self.battle_port.text().strip() or "7248")
        cfg["location_host"] = self.location_host.text().strip() or "127.0.0.1"
        cfg["location_port"] = int(self.location_port.text().strip() or "7250")
        cfg["ipc_host"] = self.ipc_host.text().strip() or "127.0.0.1"
        cfg["ipc_port"] = int(self.ipc_port.text().strip() or "8765")
        return cfg

    def set_language_code(self, code: str) -> None:
        self.btn_lang.set_code(code)
