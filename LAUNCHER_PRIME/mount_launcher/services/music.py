"""Arka plan müziği (pygame)."""

from PyQt5.QtCore import QTimer

from mount_launcher.config import get_music_path


class AmbientMusic:
    def __init__(self, cfg: dict, parent=None):
        self.cfg = cfg
        self._enabled = bool(cfg.get("music_enabled", True))
        self._target = max(0.0, min(1.0, int(cfg.get("music_volume", 38)) / 100.0))
        self._current = 0.0
        self._ready = False
        self._error = ""
        self._path = get_music_path()
        self._fade_timer = QTimer(parent)
        self._fade_timer.timeout.connect(self._fade_step)

        if not self._path:
            self._error = "hall.mp3 bulunamadı"
            return

        try:
            import pygame

            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=2048)
            pygame.mixer.music.load(str(self._path.resolve()))
            self._ready = True
        except Exception as exc:
            self._error = str(exc)
            self._ready = False

    def start(self) -> bool:
        if not self._enabled or not self._ready:
            return False
        import pygame

        pygame.mixer.music.set_volume(0.0)
        pygame.mixer.music.play(-1)
        self._current = 0.0
        self._fade_timer.start(40)
        return True

    def _fade_step(self):
        import pygame

        self._current = min(self._target, self._current + 0.012)
        pygame.mixer.music.set_volume(self._current)
        if self._current >= self._target:
            self._fade_timer.stop()

    def stop(self):
        self._fade_timer.stop()
        if not self._ready:
            return
        import pygame

        if pygame.mixer.get_init():
            pygame.mixer.music.stop()

    def toggle(self) -> bool:
        import pygame

        self._enabled = not self._enabled
        if not self._ready:
            return self._enabled
        if self._enabled:
            if pygame.mixer.music.get_busy():
                pygame.mixer.music.unpause()
                pygame.mixer.music.set_volume(self._target)
                self._current = self._target
            else:
                self.start()
        else:
            pygame.mixer.music.pause()
        return self._enabled

    def set_volume(self, vol: int):
        import pygame

        self._target = max(0.0, min(1.0, vol / 100.0))
        if self._ready and self._enabled:
            pygame.mixer.music.set_volume(self._target)
            self._current = self._target

    def is_enabled(self) -> bool:
        return self._enabled

    def audio_label(self) -> str:
        if not self._path:
            return "ses yok"
        return self._path.name

    def error_message(self) -> str:
        return self._error or "çalınamadı"
