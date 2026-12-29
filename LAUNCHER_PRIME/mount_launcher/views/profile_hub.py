"""Profil hub — karakter, envanter, party."""

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QMessageBox, QSizePolicy, QWidget

from mount_launcher.config import (
    PROFILE_DIR,
    PROFILE_FOOTER_H,
    PROFILE_NAV_BTN_H,
    PROFILE_SCREENS,
    PROFILE_TITLE_H,
    save_profile,
)
from mount_launcher.views.character_portrait import CharacterPortraitWidget
from mount_launcher.views.character_sheet import CharacterSheetOverlay
from mount_launcher.views.inventory_overlay import InventoryOverlay
from mount_launcher.views.item_viewer import ItemViewerOverlay
from mount_launcher.views.party_overlay import PartyOverlay
from mount_launcher.styles import display_font, ui_font
from mount_launcher.styles import qss as styles
from mount_launcher.widgets import (
    ChromeDot,
    FiligreePanel,
    GhostLinkButton,
    LanguageDot,
    MusicToggle,
    RefinedButton,
    StaticBackgroundWidget,
)
from mount_launcher.widgets.geometry import compute_43_rect, compute_profile_bar_heights


class ProfileHubView(QWidget):
    SCREEN_TITLES = {
        "face": "Karakter",
        "inventory": "Envanter",
        "party": "Party",
        "items": "3D Eşya Görüntüleyici",
    }

    def __init__(self, launcher, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet(styles.profile_hub_root())
        self._launcher = launcher
        self._current = "face"
        self._title_h = 72
        self._footer_h = 94

        self.title_bar = FiligreePanel(compact=True, parent=self)
        tb = QHBoxLayout(self.title_bar)
        tb.setContentsMargins(20, 0, 16, 0)
        tb.setSpacing(10)

        self.title_label = QLabel("KARAKTER")
        self.title_label.setFont(display_font(16))
        self.title_label.setStyleSheet(styles.profile_title())
        tb.addWidget(self.title_label)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Karakter adı…")
        self.name_edit.setFont(ui_font(11))
        self.name_edit.setMaximumWidth(220)
        self.name_edit.setStyleSheet(styles.character_name_input())
        self.name_edit.editingFinished.connect(self._save_character_name)
        self.name_edit.hide()
        tb.addWidget(self.name_edit)
        tb.addStretch()

        self.btn_music = MusicToggle()
        self.btn_music.set_on(launcher.cfg.get("music_enabled", True))
        self.btn_music.clicked.connect(launcher._toggle_music)
        tb.addWidget(self.btn_music)
        self.btn_lang = LanguageDot(str(launcher.cfg.get("game_language") or "en"))
        self.btn_lang.language_picked.connect(launcher._set_game_language)
        tb.addWidget(self.btn_lang)
        self.btn_min = ChromeDot("min")
        self.btn_close = ChromeDot("close")
        self.btn_min.clicked.connect(launcher.showMinimized)
        self.btn_close.clicked.connect(launcher.close)
        tb.addWidget(self.btn_min)
        tb.addWidget(self.btn_close)

        face_path = PROFILE_DIR / PROFILE_SCREENS["face"]
        self.bg = StaticBackgroundWidget(face_path, self)

        self.inventory_overlay = InventoryOverlay(launcher, self)
        self.inventory_overlay.hide()

        self.party_overlay = PartyOverlay(launcher, self)
        self.party_overlay.hide()

        self.item_viewer = ItemViewerOverlay(launcher, self)
        self.item_viewer.hide()

        self.character_portrait = CharacterPortraitWidget(self)
        self.character_portrait.hide()

        try:
            self.character_sheet = CharacterSheetOverlay(launcher, self)
            self.character_sheet.hide()
        except Exception:
            self.character_sheet = None

        self.footer_bar = FiligreePanel(compact=True, parent=self)
        fb = QHBoxLayout(self.footer_bar)
        fb.setContentsMargins(16, 6, 16, 6)
        fb.setSpacing(6)

        self.btn_inventory = RefinedButton("ENVANTER", parent=self.footer_bar)
        self.btn_inventory.clicked.connect(lambda: self.show_screen("inventory"))
        self.btn_party = RefinedButton("PARTY", parent=self.footer_bar)
        self.btn_party.clicked.connect(lambda: self.show_screen("party"))
        self.btn_face = RefinedButton("KARAKTER", parent=self.footer_bar)
        self.btn_face.clicked.connect(lambda: self.show_screen("face"))
        self.btn_items = RefinedButton("EŞYALAR", parent=self.footer_bar)
        self.btn_items.clicked.connect(lambda: self.show_screen("items"))

        for btn in (self.btn_inventory, self.btn_party, self.btn_face, self.btn_items):
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.setMinimumHeight(PROFILE_NAV_BTN_H)
            btn.setMaximumHeight(PROFILE_NAV_BTN_H)

        fb.addWidget(self.btn_inventory, 1)
        fb.addWidget(self.btn_party, 1)
        fb.addWidget(self.btn_face, 1)
        fb.addWidget(self.btn_items, 1)

        self.btn_battle = RefinedButton("HARİTAYA ÇIK", accent=True, parent=self.footer_bar)
        self.btn_battle.setMinimumWidth(132)
        self.btn_battle.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.btn_battle.setMinimumHeight(PROFILE_NAV_BTN_H)
        self.btn_battle.setMaximumHeight(PROFILE_NAV_BTN_H)
        self.btn_battle.clicked.connect(launcher._launch_warband)
        fb.addWidget(self.btn_battle, 0)

        self.btn_phase5 = GhostLinkButton("A5+B5", parent=self.footer_bar)
        self.btn_phase5.setFixedWidth(64)
        self.btn_phase5.setFixedHeight(28)
        self.btn_phase5.clicked.connect(launcher._launch_phase5_dual)
        fb.addWidget(self.btn_phase5, 0)

        self.btn_phase7 = GhostLinkButton("A7+B7", parent=self.footer_bar)
        self.btn_phase7.setFixedWidth(64)
        self.btn_phase7.setFixedHeight(28)
        self.btn_phase7.clicked.connect(launcher._launch_phase7_dual)
        fb.addWidget(self.btn_phase7, 0)

        self.btn_litdum_dual = GhostLinkButton("LA+B", parent=self.footer_bar)
        self.btn_litdum_dual.setFixedWidth(56)
        self.btn_litdum_dual.setFixedHeight(28)
        self.btn_litdum_dual.clicked.connect(launcher._launch_litdum_dual)
        fb.addWidget(self.btn_litdum_dual, 0)

        self.btn_hub_settings = GhostLinkButton("Ayarlar", parent=self.footer_bar)
        self.btn_hub_settings.setFixedWidth(76)
        self.btn_hub_settings.setFixedHeight(28)
        self.btn_hub_settings.clicked.connect(launcher._open_settings)
        fb.addWidget(self.btn_hub_settings, 0)

        # Title bar: sürükle-bırak layout
        self.btn_layout_edit = GhostLinkButton("Düzenle", parent=self.title_bar)
        self.btn_layout_edit.setFixedWidth(72)
        self.btn_layout_edit.setFixedHeight(26)
        self.btn_layout_edit.clicked.connect(self._toggle_layout_edit)
        tb.insertWidget(tb.count() - 4, self.btn_layout_edit)

        self.btn_layout_save = GhostLinkButton("JSON Kaydet", parent=self.title_bar)
        self.btn_layout_save.setFixedWidth(96)
        self.btn_layout_save.setFixedHeight(26)
        self.btn_layout_save.clicked.connect(self._save_layout_json)
        self.btn_layout_save.setEnabled(False)
        tb.insertWidget(tb.count() - 4, self.btn_layout_save)

        self._layout_edit = False
        self.hide()

    def _apply_layout(self) -> None:
        w, h = self.width(), self.height()
        if w < 10:
            return

        use_cover = self._current == "face"
        use_stretch = self._current in ("inventory", "party")
        use_char_full = self._current == "face" and self.character_sheet is not None
        self._title_h, self._footer_h = compute_profile_bar_heights(
            w, h, self.bg._pixmap, cover=use_cover or use_stretch
        )
        if use_stretch or use_char_full:
            # Chrome arası mid — pencere zaten 4:3 içerik genişliğinde (yan boşluk yok)
            self._title_h = PROFILE_TITLE_H
            self._footer_h = PROFILE_FOOTER_H
            self.title_bar.setGeometry(0, 0, w, self._title_h)
            self.footer_bar.setGeometry(0, h - self._footer_h, w, self._footer_h)
            mid_y = self._title_h
            mid_h = max(1, h - self._title_h - self._footer_h)
            cx, cy, cw, ch = compute_43_rect(0, mid_y, w, mid_h)
            self.bg.setGeometry(cx, cy, cw, ch)
            self.inventory_overlay.setGeometry(cx, cy, cw, ch)
            self.party_overlay.setGeometry(cx, cy, cw, ch)
            self.item_viewer.setGeometry(0, mid_y, w, mid_h)
            if self.character_sheet is not None:
                self.character_sheet.setGeometry(cx, cy, cw, ch)
            if self._current == "inventory":
                self.inventory_overlay.layout_for(cw, ch, self.bg._pixmap)
            if self._current == "party":
                self.party_overlay.layout_for(cw, ch)
        else:
            self.title_bar.setGeometry(0, 0, w, self._title_h)
            self.footer_bar.setGeometry(0, h - self._footer_h, w, self._footer_h)
            mid_y = self._title_h
            mid_h = max(1, h - self._title_h - self._footer_h)
            self.bg.setGeometry(0, mid_y, w, mid_h)
            self.inventory_overlay.setGeometry(0, mid_y, w, mid_h)
            self.party_overlay.setGeometry(0, mid_y, w, mid_h)
            self.item_viewer.setGeometry(0, mid_y, w, mid_h)
            if self.character_sheet is not None:
                self.character_sheet.setGeometry(0, mid_y, w, mid_h)
            if self._current == "face" and self.character_sheet is None:
                self.character_portrait.update_geometry(w, mid_h, origin_y=mid_y)

        self.title_bar.raise_()
        self.footer_bar.raise_()
        if self._current == "inventory":
            self.inventory_overlay.raise_()
            self.title_bar.raise_()
            self.footer_bar.raise_()
        if self._current == "party":
            self.party_overlay.raise_()
            self.title_bar.raise_()
            self.footer_bar.raise_()
        if self._current == "items":
            self.item_viewer.raise_()
        if self._current == "face":
            if self.character_sheet is not None:
                self.character_sheet.raise_()
            else:
                self.character_portrait.raise_()
            self.title_bar.raise_()
            self.footer_bar.raise_()

    def _active_layout_overlay(self):
        if self._current == "inventory":
            return self.inventory_overlay
        if self._current == "party":
            return self.party_overlay
        if self._current == "face" and self.character_sheet is not None:
            return self.character_sheet
        return None

    def _toggle_layout_edit(self) -> None:
        overlay = self._active_layout_overlay()
        if overlay is None:
            QMessageBox.information(
                self,
                "Düzenle",
                "Sürükle-bırak şu an ENVANTER, PARTY ve KARAKTER ekranlarında çalışır.",
            )
            return
        self._layout_edit = not self._layout_edit
        overlay.set_edit_mode(self._layout_edit)
        self.btn_layout_edit.setText("Bitir" if self._layout_edit else "Düzenle")
        self.btn_layout_save.setEnabled(self._layout_edit)
        self.title_label.setToolTip(
            "Sürükle = taşı · Shift+sürükle = boyut · JSON Kaydet"
            if self._layout_edit
            else ""
        )

    def _save_layout_json(self) -> None:
        overlay = self._active_layout_overlay()
        if overlay is None:
            return
        if not overlay.is_edit_mode():
            overlay.set_edit_mode(True)
            self._layout_edit = True
            self.btn_layout_edit.setText("Bitir")
            self.btn_layout_save.setEnabled(True)
        path = overlay.save_layout_uv()
        QMessageBox.information(self, "JSON Kaydet", "Kaydedildi:\n%s" % path)

    def show_screen(self, key: str) -> None:
        if key not in PROFILE_SCREENS:
            return
        # Ekran değişince düzenlemeyi kapat
        if self._layout_edit:
            for ov in (self.inventory_overlay, self.party_overlay):
                ov.set_edit_mode(False)
            if self.character_sheet is not None:
                self.character_sheet.set_edit_mode(False)
            self._layout_edit = False
            self.btn_layout_edit.setText("Düzenle")
            self.btn_layout_save.setEnabled(False)
        path = PROFILE_DIR / PROFILE_SCREENS[key]
        if not path.is_file():
            QMessageBox.warning(self, "Eksik Dosya", f"Bulunamadı:\n{path}")
            return
        self._current = key
        self.title_label.setText(self.SCREEN_TITLES.get(key, key).upper())
        self.bg.set_image(path)
        self.bg.set_cover_mode(key == "face")
        self.bg.set_stretch_mode(key in ("inventory", "party"))
        on_inventory = key == "inventory"
        self.inventory_overlay.setVisible(on_inventory)
        if on_inventory:
            self.inventory_overlay.refresh()
        on_party = key == "party"
        self.party_overlay.setVisible(on_party)
        if on_party:
            self.party_overlay.refresh()
        on_items = key == "items"
        self.item_viewer.setVisible(on_items)
        if on_items:
            self.item_viewer.refresh()
        on_face = key == "face"
        use_sheet = on_face and self.character_sheet is not None
        self.bg.setVisible(not use_sheet)
        self.character_portrait.setVisible(on_face and not use_sheet)
        if on_face and not use_sheet:
            self._load_character_portrait()
        if self.character_sheet is not None:
            self.character_sheet.setVisible(use_sheet)
        self._sync_name_field()
        self._apply_layout()
        self._update_nav_highlight()
        can_edit = key in ("inventory", "party", "face") and (
            key != "face" or self.character_sheet is not None
        )
        self.btn_layout_edit.setVisible(can_edit)
        self.btn_layout_save.setVisible(can_edit)

    def _load_character_portrait(self) -> None:
        """Load the character meshes into the portrait widget (once per profile)."""
        if self.character_portrait._body_layers or self.character_portrait._head_layers:
            return   # already loaded
        cfg = self._launcher.cfg
        profile = self._launcher.profile
        if not profile:
            return
        try:
            from mount_launcher.services.warband import find_warband_exe
            from mount_launcher.services.brf_reader import WarbandBrfCatalog
            exe = find_warband_exe(str(cfg.get("game_executable") or ""))
            if not exe:
                return
            game_root = exe.parent
            module_name = str(cfg.get("save_module") or cfg.get("warband_mod") or "Native")
            brf = WarbandBrfCatalog(game_root, module_name)
            textures_dir = game_root / "Textures"
            self.character_portrait.load_character(profile, brf, textures_dir)
        except Exception:
            import traceback; traceback.print_exc()

    def _sync_name_field(self) -> None:
        on_face = self._current == "face"
        use_sheet = on_face and self.character_sheet is not None
        self.name_edit.setVisible(on_face and not use_sheet)
        self.title_label.setVisible(not on_face or use_sheet)
        if on_face and not use_sheet:
            self.name_edit.blockSignals(True)
            self.name_edit.setText(self._launcher.profile.get("name", ""))
            self.name_edit.blockSignals(False)

    def _save_character_name(self) -> None:
        name = self.name_edit.text().strip()
        self._launcher.profile["name"] = name
        save_profile(self._launcher.profile)

    def _update_nav_highlight(self) -> None:
        self.btn_inventory.set_active(self._current == "inventory")
        self.btn_party.set_active(self._current == "party")
        self.btn_face.set_active(self._current == "face")
        self.btn_items.set_active(self._current == "items")
        self.btn_face.setVisible(self._current != "face")

    def show_hub(self) -> None:
        if self.character_sheet is not None:
            self.character_sheet.reload()
        self.show_screen("face")
        self.show()
        self.raise_()
        self._apply_layout()

    def refresh_inventory(self) -> None:
        if self._current == "inventory" and self.isVisible():
            self.inventory_overlay.refresh()
            ow = max(1, self.inventory_overlay.width())
            oh = max(1, self.inventory_overlay.height())
            self.inventory_overlay.layout_for(ow, oh, self.bg._pixmap)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_layout()
