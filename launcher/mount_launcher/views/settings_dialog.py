"""Ayarlar (Fermanlar) penceresi."""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSlider,
    QVBoxLayout,
)

from mount_launcher.config import APP_TITLE, BASE_DIR, DEFAULT_WARBAND_MOD
from mount_launcher.services.language import available_languages
from mount_launcher.services.warband import find_warband_exe, list_installed_mods
from mount_launcher.styles import display_font, ui_font
from mount_launcher.styles import qss as styles
from mount_launcher.widgets import DividerWidget, FiligreePanel, RefinedButton


class SettingsDialog(QDialog):
    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = dict(cfg)
        self.setWindowTitle("Fermanlar")
        self.setMinimumWidth(520)
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)

        wrap = FiligreePanel(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(wrap)

        inner = QVBoxLayout(wrap)
        inner.setContentsMargins(36, 32, 36, 28)
        inner.setSpacing(12)

        t = QLabel("FERMANLAR")
        t.setFont(display_font(20))
        t.setAlignment(Qt.AlignCenter)
        t.setStyleSheet(styles.settings_title())
        inner.addWidget(t)
        inner.addWidget(DividerWidget())

        lbl_style = styles.settings_field_label()

        lb = QLabel("WARBAND YOLU (mb_warband.exe veya klasör)")
        lb.setStyleSheet(lbl_style)
        inner.addWidget(lb)
        self.path_edit = QLineEdit(self.cfg.get("game_executable", ""))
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

        lb_mod = QLabel("AKTİF MOD")
        lb_mod.setStyleSheet(lbl_style)
        inner.addWidget(lb_mod)
        self.mod_edit = QLineEdit(self.cfg.get("warband_mod", DEFAULT_WARBAND_MOD))
        self.mod_edit.setPlaceholderText(DEFAULT_WARBAND_MOD)
        self.mod_edit.setStyleSheet(styles.settings_line_edit())
        inner.addWidget(self.mod_edit)

        self.wse_check = QCheckBox("WSE (WSELoader.exe ile başlat)")
        self.wse_check.setChecked(bool(self.cfg.get("use_wse", False)))
        self.wse_check.setStyleSheet(styles.music_checkbox())
        inner.addWidget(self.wse_check)

        lb_lang = QLabel("OYUN DİLİ")
        lb_lang.setStyleSheet(lbl_style)
        inner.addWidget(lb_lang)
        self.lang_combo = QComboBox()
        self.lang_combo.setStyleSheet(styles.settings_combo())
        current_lang = str(self.cfg.get("game_language") or "en").lower()
        for code, label in available_languages():
            self.lang_combo.addItem("%s  (%s)" % (label, code), code)
        idx = self.lang_combo.findData(current_lang)
        if idx < 0:
            idx = self.lang_combo.findData("en")
        if idx >= 0:
            self.lang_combo.setCurrentIndex(idx)
        inner.addWidget(self.lang_combo)

        inner.addWidget(DividerWidget())

        self.music_check = QCheckBox("Launcher arka plan müziği")
        self.music_check.setChecked(bool(self.cfg.get("music_enabled", True)))
        self.music_check.setStyleSheet(styles.music_checkbox())
        inner.addWidget(self.music_check)

        vol_row = QHBoxLayout()
        vol_lbl = QLabel("SES")
        vol_lbl.setStyleSheet(lbl_style)
        vol_row.addWidget(vol_lbl)
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(int(self.cfg.get("music_volume", 38)))
        self.vol_slider.setStyleSheet(styles.volume_slider())
        self.vol_val = QLabel(str(self.vol_slider.value()))
        self.vol_val.setStyleSheet(styles.volume_value_label())
        self.vol_slider.valueChanged.connect(lambda v: self.vol_val.setText(str(v)))
        vol_row.addWidget(self.vol_slider, 1)
        vol_row.addWidget(self.vol_val)
        inner.addLayout(vol_row)

        detected = find_warband_exe(self.cfg.get("game_executable", ""))
        if detected:
            mods = list_installed_mods(detected)
            mod_preview = ", ".join(mods[:6])
            if len(mods) > 6:
                mod_preview += f" … (+{len(mods) - 6})"
            hint_text = f"Oyun: {detected.parent}\nModlar: {mod_preview or '—'}"
        else:
            hint_text = "mb_warband.exe henüz bulunamadı"
        hint = QLabel(hint_text)
        hint.setStyleSheet(styles.settings_hint())
        hint.setWordWrap(True)
        inner.addWidget(hint)

        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.setStyleSheet(styles.dialog_buttons())
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        inner.addWidget(box)

    def _browse_exe(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Warband Seç",
            str(BASE_DIR),
            "Warband (mb_warband.exe);;Çalıştırılabilir (*.exe);;Tüm (*.*)",
        )
        if path:
            self.path_edit.setText(path)

    def get_config(self) -> dict:
        self.cfg["game_executable"] = self.path_edit.text().strip()
        self.cfg["game_name"] = APP_TITLE
        self.cfg["warband_mod"] = self.mod_edit.text().strip() or DEFAULT_WARBAND_MOD
        self.cfg["use_wse"] = self.wse_check.isChecked()
        self.cfg["music_enabled"] = self.music_check.isChecked()
        self.cfg["music_volume"] = self.vol_slider.value()
        lang = self.lang_combo.currentData()
        self.cfg["game_language"] = str(lang or "en")
        return self.cfg
