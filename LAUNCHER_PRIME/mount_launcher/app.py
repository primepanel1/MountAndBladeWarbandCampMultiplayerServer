"""Ana pencere — katmanları bir araya getirir."""

import sys
from datetime import datetime

from PyQt5.QtCore import QPropertyAnimation, QEasingCurve, Qt, QTimer
from PyQt5.QtWidgets import QMainWindow, QMessageBox, QWidget

from mount_launcher.config import (
    APP_TITLE,
    BASE_DIR,
    PROFILE_DIR,
    PROFILE_SCREENS,
    PROFILE_WIN_H,
    PROFILE_WIN_W,
    discover_backgrounds,
    load_config,
    load_profile,
    pick_launch_background,
    save_config,
    save_profile,
)
from mount_launcher.services import (
    AmbientMusic,
    PausePoCLaunchWorker,
    Phase5DualWorker,
    Phase7DualWorker,
    LitdumDualWorker,
)
from mount_launcher.services.pause_poc import restore_shared_boot_art
from mount_launcher.services.language import apply_language, language_label
from mount_launcher.services.app_icon import load_qicon
from mount_launcher.services.save import sync_profile_from_save
from mount_launcher.services.server_sync import LIT_DIR, sync_runtime_configs
from mount_launcher.views import (
    LoadingOverlay,
    MainMenuOverlay,
    ProfileHubView,
    SettingsPageView,
)
from mount_launcher.widgets import BackgroundWidget, GoldDustLayer


class MedievalLauncher(QMainWindow):
    WIN_W, WIN_H = 1080, 680

    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.profile = load_profile()
        self._backgrounds = discover_backgrounds()
        self._bg_index, bg_name = pick_launch_background(self.cfg)
        self.cfg["last_background"] = bg_name
        save_config(self.cfg)
        self._drag_pos = None

        self.setWindowTitle(APP_TITLE)
        self.setFixedSize(self.WIN_W, self.WIN_H)
        self.setWindowFlags(Qt.FramelessWindowHint)
        icon = load_qicon()
        if not icon.isNull():
            self.setWindowIcon(icon)

        central = QWidget()
        self.setCentralWidget(central)

        bg_path = BASE_DIR / bg_name
        self.bg = BackgroundWidget(bg_path, central)
        self.bg.setGeometry(0, 0, self.WIN_W, self.WIN_H)
        self.bg.lower()

        self.dust = GoldDustLayer(central)
        self.dust.setGeometry(0, 0, self.WIN_W, self.WIN_H)

        self._overlay = MainMenuOverlay(self, central)
        self._overlay.setGeometry(0, 0, self.WIN_W, self.WIN_H)

        self.status_label = self._overlay.status_label
        self.btn_music = self._overlay.btn_music

        self.profile_hub = ProfileHubView(self, central)
        self.profile_hub.setGeometry(0, 0, self.WIN_W, self.WIN_H)
        self.profile_hub.hide()

        self.settings_page = SettingsPageView(self, central)
        self.settings_page.setGeometry(0, 0, self.WIN_W, self.WIN_H)
        self.settings_page.hide()

        self.loading = LoadingOverlay(central)
        self.loading.setGeometry(0, 0, self.WIN_W, self.WIN_H)
        self.loading.hide()

        restore_shared_boot_art()

        self._fade = QPropertyAnimation(self, b"windowOpacity")
        self._fade.setDuration(700)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.setEasingCurve(QEasingCurve.OutCubic)

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self._rotate_status)
        self._status_timer.start(4500)
        self._status_i = 0

        self.music = AmbientMusic(self.cfg, self)
        self.btn_music.set_on(self.music.is_enabled())
        apply_language(str(self.cfg.get("game_language") or "en"))
        self._warband_worker = None
        self._phase5_worker: Phase5DualWorker | None = None
        self._phase7_worker: Phase7DualWorker | None = None
        self._litdum_dual_worker: LitdumDualWorker | None = None
        self._sync_save_profile(quiet=True)

    def _sync_save_profile(self, quiet: bool = False) -> None:
        try:
            self.profile = sync_profile_from_save(self.cfg)
            if hasattr(self, "profile_hub"):
                self.profile_hub.refresh_inventory()
            if not quiet and hasattr(self, "status_label"):
                name = self.profile.get("name") or "Karakter"
                gold = self.profile.get("gold", 0)
                self.status_label.setText(f"Save okundu · {name} · {gold} altın")
        except (FileNotFoundError, OSError, ValueError):
            if not quiet and hasattr(self, "status_label"):
                self.status_label.setText("Save bulunamadı — profil manuel")

    def showEvent(self, event):
        super().showEvent(event)
        self.setWindowOpacity(0)
        self._fade.start()
        QTimer.singleShot(80, self.bg.start_ken_burns)
        if not getattr(self, "_music_started", False):
            self._music_started = True
            if self.cfg.get("music_enabled", True):
                if self.music.start():
                    self.status_label.setText(f"Hazır · {self.music.audio_label()}")
                else:
                    self.status_label.setText(f"Hazır · {self.music.error_message()}")

    def closeEvent(self, event):
        if hasattr(self, "music"):
            self.music.stop()
        restore_shared_boot_art()
        super().closeEvent(event)

    def _toggle_music(self):
        on = self.music.toggle()
        self.btn_music.set_on(on)
        self.profile_hub.btn_music.set_on(on)
        self.cfg["music_enabled"] = on
        save_config(self.cfg)
        self.status_label.setText("Müzik açık" if on else "Müzik kapalı")

    def _rotate_status(self):
        msgs = [
            "Sistem hazır",
            "Şövalyeler nöbette",
            "Kale kapıları açık",
            "Taht salonu bekliyor",
        ]
        self._status_i = (self._status_i + 1) % len(msgs)
        self.status_label.setText(msgs[self._status_i])

    def _set_game_language(self, code: str) -> None:
        applied = apply_language(code)
        self.cfg["game_language"] = applied
        save_config(self.cfg)
        if hasattr(self, "_overlay"):
            self._overlay.set_language_code(applied)
        if hasattr(self, "profile_hub") and hasattr(self.profile_hub, "btn_lang"):
            self.profile_hub.btn_lang.set_code(applied)
        if hasattr(self, "status_label"):
            self.status_label.setText("Oyun dili: %s" % language_label(applied))

    def _open_settings(self):
        self._enter_settings()

    def _enter_settings(self) -> None:
        self._settings_from_hub = self.profile_hub.isVisible()
        if self._settings_from_hub:
            self.profile_hub.hide()
        self._overlay.hide()
        self._status_timer.stop()
        self.setFixedSize(self.WIN_W, self.WIN_H)
        r = self.centralWidget().rect()
        self.bg.setGeometry(r)
        self.dust.setGeometry(r)
        self.bg.show()
        self.bg.lower()
        self.dust.show()
        self.settings_page.load_from_config(self.cfg)
        self.settings_page.setGeometry(r)
        self.settings_page.show()
        self.settings_page.raise_()

    def _exit_settings(self) -> None:
        self.settings_page.hide()
        if getattr(self, "_settings_from_hub", False):
            self._settings_from_hub = False
            self._enter_profile()
            return
        self._exit_profile()

    def _save_settings(self) -> None:
        self.cfg = self.settings_page.get_config()
        save_config(self.cfg)

        # The phase scripts read launcher_server.json, not this config, so the
        # new addresses only take effect once they are mirrored out.
        synced = True
        try:
            sync_runtime_configs(self.cfg)
        except OSError:
            synced = False

        name = str(self.cfg.get("player_name") or "").strip()
        if name and name != str(self.profile.get("name") or ""):
            self.profile["name"] = name
            save_profile(self.profile)

        self._set_game_language(str(self.cfg.get("game_language") or "en"))
        self.music.cfg = self.cfg
        self.music.set_volume(int(self.cfg.get("music_volume", 38)))
        want_music = bool(self.cfg.get("music_enabled", True))
        if want_music != self.music.is_enabled():
            self.music.toggle()
        self.btn_music.set_on(self.music.is_enabled())
        self._exit_settings()
        slot = "B" if int(self.cfg.get("player_slot", 0)) == 1 else "A"
        note = "Fermanlar kaydedildi · Player %s · %s" % (
            slot,
            self.cfg.get("controller_host", "127.0.0.1"),
        )
        if not synced:
            note += " (sunucu dosyası yazılamadı)"
        self.status_label.setText(note)

    def _log_in(self) -> bool:
        """The server's login window, unless the remembered session still works."""
        if str(LIT_DIR) not in sys.path:
            sys.path.insert(0, str(LIT_DIR))
        from login_dialog import ensure_login

        who = ensure_login(self)
        if who is None:
            self.status_label.setText("Giriş yapılmadı")
            return False
        self.cfg = load_config()      # the login wrote the server and the character
        self.status_label.setText("Giriş yapıldı · %s" % who["name"])
        return True

    def _log_out(self) -> None:
        if str(LIT_DIR) not in sys.path:
            sys.path.insert(0, str(LIT_DIR))
        import server_access

        server_access.forget_session()
        self.status_label.setText("Oturum kapandı")
        QMessageBox.information(self, "Oturum", "Oturum kapandı. Bir sonraki açılışta giriş ekranı gelir.")

    def _launch_warband(self) -> None:
        if self._warband_worker and self._warband_worker.isRunning():
            return
        if self._phase5_worker and self._phase5_worker.isRunning():
            return
        if self._phase7_worker and self._phase7_worker.isRunning():
            return
        sheet = getattr(self.profile_hub, "character_sheet", None)
        if sheet is not None and not sheet.save_for_launch():
            return

        if self.cfg.get("client_mode") and not self._log_in():
            return

        self.profile_hub.btn_battle.setEnabled(False)
        if hasattr(self, "status_label"):
            self.status_label.setText("Harita açılıyor…")
        if self.music.is_enabled():
            self.music.stop()
        self._show_loading("Yükleniyor")

        name = str(self.profile.get("name") or "")
        apply_language(str(self.cfg.get("game_language") or "en"))
        self._warband_worker = PausePoCLaunchWorker(self.cfg, name, self)
        self._warband_worker.game_started.connect(self._on_pause_poc_started)
        self._warband_worker.succeeded.connect(self._on_warband_launched)
        self._warband_worker.failed.connect(self._on_warband_failed)
        self._warband_worker.finished.connect(self._on_warband_worker_finished)
        self._warband_worker.start()

    def _start_phase7_campaign(self, confirm: bool) -> None:
        if self._phase7_worker and self._phase7_worker.isRunning():
            return
        if self._phase5_worker and self._phase5_worker.isRunning():
            return
        if self._warband_worker and self._warband_worker.isRunning():
            return
        if getattr(self, "_litdum_dual_worker", None) and self._litdum_dual_worker.isRunning():
            return
        if confirm:
            ask = QMessageBox.question(
                self,
                "A7 + B7 test",
                "İki kampanya açılır (A ve B).\n\n"
                "Haritaya çık, birbirine yaklaş, Attack / Accept.\n"
                "Native Battle başlar; bitince ölen askerler ordudan düşer, kampanya geri gelir.\n\n"
                "Açilsin mı?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if ask != QMessageBox.Yes:
                return
        sheet = getattr(self.profile_hub, "character_sheet", None)
        if sheet is not None and not sheet.save_for_launch():
            return
        self._set_phase7_buttons_enabled(False)
        if hasattr(self, "status_label"):
            self.status_label.setText("İki kampanya açılıyor…")
        if self.music.is_enabled():
            self.music.stop()
        apply_language(str(self.cfg.get("game_language") or "en"))
        self._phase7_worker = Phase7DualWorker(self.cfg, self)
        self._phase7_worker.progress.connect(self._on_phase7_progress)
        self._phase7_worker.succeeded.connect(self._on_phase7_launched)
        self._phase7_worker.failed.connect(self._on_phase7_failed)
        self._phase7_worker.finished.connect(self._on_phase7_finished)
        self._phase7_worker.start()

    def _prepare_launch_window(self) -> None:
        """Profil 4:3 boyutu yükleme ekranına bulaşmasın — ana menü 1080×680."""
        if self.profile_hub.isVisible():
            self.profile_hub.hide()
        if hasattr(self, "_overlay") and self._overlay.isVisible():
            self._overlay.hide()
        self.setFixedSize(self.WIN_W, self.WIN_H)
        r = self.centralWidget().rect()
        self.bg.setGeometry(r)
        self.dust.setGeometry(r)
        self.loading.setGeometry(r)
        self.loading.raise_()

    def _show_loading(self, caption: str) -> None:
        self._prepare_launch_window()
        bg_name = str(self.cfg.get("last_background") or "")
        path = BASE_DIR / bg_name
        self.loading.set_image(path)
        self.loading.set_caption(caption)
        self.loading.setGeometry(self.centralWidget().rect())
        self.loading.show()
        self.loading.raise_()
        self.loading.update()

    def _hide_loading(self) -> None:
        if hasattr(self, "loading"):
            self.loading.hide()

    def _on_pause_poc_started(self) -> None:
        self.profile = load_profile()
        self.profile["last_played"] = datetime.now().isoformat(timespec="seconds")
        save_profile(self.profile)
        self._hide_loading()
        self.hide()

    def _on_warband_launched(self, message: str) -> None:
        if hasattr(self, "status_label"):
            self.status_label.setText(message)
        self._sync_save_profile(quiet=True)

    def _on_warband_failed(self, message: str) -> None:
        self._hide_loading()
        if not self.isVisible():
            self.show()
            self.raise_()
            self.activateWindow()
        self._exit_profile()
        QMessageBox.warning(self, "Harita", message)
        if hasattr(self, "status_label"):
            self.status_label.setText("Harita açılamadı")

    def _on_warband_worker_finished(self) -> None:
        self._hide_loading()
        self.profile_hub.btn_battle.setEnabled(True)
        self._warband_worker = None
        if not self.isVisible():
            self.show()
            self.raise_()
            self.activateWindow()
        # Launching hid the hub, the background and the overlay; without this the
        # window comes back empty (black).
        self._exit_profile()
        if self.cfg.get("music_enabled", True):
            self.music.start()

    def _set_phase5_buttons_enabled(self, on: bool) -> None:
        if hasattr(self, "_overlay") and hasattr(self._overlay, "btn_phase5"):
            self._overlay.btn_phase5.setEnabled(on)
        if hasattr(self, "profile_hub") and hasattr(self.profile_hub, "btn_phase5"):
            self.profile_hub.btn_phase5.setEnabled(on)

    def _launch_phase5_dual(self) -> None:
        if self._phase5_worker and self._phase5_worker.isRunning():
            return
        if self._warband_worker and self._warband_worker.isRunning():
            return
        self._set_phase5_buttons_enabled(False)
        if hasattr(self, "status_label"):
            self.status_label.setText("A5 + B5 testi başlatılıyor…")
        if self.music.is_enabled():
            self.music.stop()
        self._phase5_worker = Phase5DualWorker(self.cfg, self)
        self._phase5_worker.progress.connect(self._on_phase5_progress)
        self._phase5_worker.succeeded.connect(self._on_phase5_launched)
        self._phase5_worker.failed.connect(self._on_phase5_failed)
        self._phase5_worker.finished.connect(self._on_phase5_finished)
        self._phase5_worker.start()

    def _on_phase5_progress(self, message: str) -> None:
        if hasattr(self, "status_label"):
            self.status_label.setText(message)

    def _on_phase5_launched(self, message: str) -> None:
        if hasattr(self, "status_label"):
            self.status_label.setText(message)

    def _on_phase5_failed(self, message: str) -> None:
        QMessageBox.warning(self, "A5 + B5 testi", message)
        if hasattr(self, "status_label"):
            self.status_label.setText("Paylaşılan dünya testi başlatılamadı")
        if self.cfg.get("music_enabled", True):
            self.music.start()

    def _on_phase5_finished(self) -> None:
        self._set_phase5_buttons_enabled(True)
        self._phase5_worker = None

    def _set_phase7_buttons_enabled(self, on: bool) -> None:
        if hasattr(self, "_overlay") and hasattr(self._overlay, "btn_phase7"):
            self._overlay.btn_phase7.setEnabled(on)
        if hasattr(self, "profile_hub") and hasattr(self.profile_hub, "btn_phase7"):
            self.profile_hub.btn_phase7.setEnabled(on)

    def _launch_phase7_dual(self) -> None:
        self._start_phase7_campaign(confirm=True)

    def _on_phase7_progress(self, message: str) -> None:
        if hasattr(self, "status_label"):
            self.status_label.setText(message)

    def _on_phase7_launched(self, message: str) -> None:
        if hasattr(self, "status_label"):
            self.status_label.setText(message)

    def _on_phase7_failed(self, message: str) -> None:
        QMessageBox.warning(self, "A7 + B7 testi", message)
        if hasattr(self, "status_label"):
            self.status_label.setText("Phase 7 başlatılamadı")
        if self.cfg.get("music_enabled", True):
            self.music.start()

    def _on_phase7_finished(self) -> None:
        self._set_phase7_buttons_enabled(True)
        self._phase7_worker = None

    def _set_litdum_dual_buttons_enabled(self, on: bool) -> None:
        if hasattr(self, "_overlay") and hasattr(self._overlay, "btn_litdum_dual"):
            self._overlay.btn_litdum_dual.setEnabled(on)
        if hasattr(self, "profile_hub") and hasattr(self.profile_hub, "btn_litdum_dual"):
            self.profile_hub.btn_litdum_dual.setEnabled(on)

    def _launch_litdum_dual(self) -> None:
        if self._litdum_dual_worker and self._litdum_dual_worker.isRunning():
            return
        if self._phase7_worker and self._phase7_worker.isRunning():
            return
        if self._phase5_worker and self._phase5_worker.isRunning():
            return
        if self._warband_worker and self._warband_worker.isRunning():
            return
        ask = QMessageBox.question(
            self,
            "Litdum A+B",
            "İki Litdum kampanyası açılır (A ve B).\n\n"
            "Haritaya çık, birbirine yaklaş, Attack / Accept.\n"
            "Savaş Litdum Battle. A7+B7 Native düğmesi duruyor.\n\n"
            "Açılsın mı?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ask != QMessageBox.Yes:
            return
        sheet = getattr(self.profile_hub, "character_sheet", None)
        if sheet is not None and not sheet.save_for_launch():
            return
        self._set_litdum_dual_buttons_enabled(False)
        if hasattr(self, "status_label"):
            self.status_label.setText("Litdum A+B açılıyor…")
        if self.music.is_enabled():
            self.music.stop()
        apply_language(str(self.cfg.get("game_language") or "en"))
        self._litdum_dual_worker = LitdumDualWorker(self.cfg, self)
        self._litdum_dual_worker.progress.connect(self._on_litdum_dual_progress)
        self._litdum_dual_worker.succeeded.connect(self._on_litdum_dual_launched)
        self._litdum_dual_worker.failed.connect(self._on_litdum_dual_failed)
        self._litdum_dual_worker.finished.connect(self._on_litdum_dual_finished)
        self._litdum_dual_worker.start()

    def _on_litdum_dual_progress(self, message: str) -> None:
        if hasattr(self, "status_label"):
            self.status_label.setText(message)

    def _on_litdum_dual_launched(self, message: str) -> None:
        if hasattr(self, "status_label"):
            self.status_label.setText(message)

    def _on_litdum_dual_failed(self, message: str) -> None:
        QMessageBox.warning(self, "Litdum A+B", message)
        if hasattr(self, "status_label"):
            self.status_label.setText("Litdum A+B başlatılamadı")
        if self.cfg.get("music_enabled", True):
            self.music.start()

    def _on_litdum_dual_finished(self) -> None:
        self._set_litdum_dual_buttons_enabled(True)
        self._litdum_dual_worker = None

    def _launch_game(self):
        face = PROFILE_DIR / PROFILE_SCREENS["face"]
        if not face.is_file():
            QMessageBox.warning(
                self,
                "Eksik Dosya",
                f"Profil arka planı bulunamadı:\n{face}",
            )
            return
        self._enter_profile()

    def _enter_profile(self) -> None:
        self._sync_save_profile(quiet=True)
        self.profile = load_profile()
        self.profile["last_played"] = datetime.now().isoformat(timespec="seconds")
        save_profile(self.profile)
        self._status_timer.stop()
        if self.bg._zoom_timer.isActive():
            self.bg._zoom_timer.stop()
        self.bg.hide()
        self.dust.hide()
        self._overlay.hide()
        # 4:3 profil (envanter/party/karakter) — oyun client oranı
        self.setFixedSize(PROFILE_WIN_W, PROFILE_WIN_H)
        self.profile_hub.setGeometry(0, 0, PROFILE_WIN_W, PROFILE_WIN_H)
        self.profile_hub.show_hub()
        self.profile_hub.refresh_inventory()
        self.profile_hub.raise_()

    def _exit_profile(self) -> None:
        self.profile = load_profile()
        self.profile_hub.hide()
        self.setFixedSize(self.WIN_W, self.WIN_H)
        self.bg.setGeometry(0, 0, self.WIN_W, self.WIN_H)
        self.dust.setGeometry(0, 0, self.WIN_W, self.WIN_H)
        self._overlay.setGeometry(0, 0, self.WIN_W, self.WIN_H)
        self.loading.setGeometry(0, 0, self.WIN_W, self.WIN_H)
        self.bg.show()
        self.bg.lower()
        self._overlay.show()
        self._overlay.raise_()
        self.dust.show()
        self.dust.raise_()
        self._status_timer.start(4500)
        self.bg.start_ken_burns()
        self.status_label.setText("Ana menü")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        r = self.centralWidget().rect()
        if hasattr(self, "bg"):
            self.bg.setGeometry(r)
            self.bg.lower()
        if hasattr(self, "dust"):
            self.dust.setGeometry(r)
        if hasattr(self, "_overlay"):
            self._overlay.setGeometry(r)
            self._overlay.raise_()
        if hasattr(self, "profile_hub"):
            self.profile_hub.setGeometry(r)
            if self.profile_hub.isVisible():
                self.profile_hub.raise_()
                self.profile_hub._apply_layout()
        if hasattr(self, "settings_page"):
            self.settings_page.setGeometry(r)
            if self.settings_page.isVisible():
                self.settings_page.raise_()
        if hasattr(self, "loading") and self.loading.isVisible():
            self.loading.setGeometry(r)
            self.loading.raise_()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_pos and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag_pos)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
