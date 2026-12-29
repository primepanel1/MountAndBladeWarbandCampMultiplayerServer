"""Warband başlatmayı arka planda çalıştır (UI donmasın)."""

from PyQt5.QtCore import QThread, pyqtSignal

from mount_launcher.services.warband import WarbandLaunchError, launch_warband
from mount_launcher.services.phase5_dual import launch_phase5_dual
from mount_launcher.services.phase7_dual import launch_phase7_dual
from mount_launcher.services.litdum_dual import launch_litdum_dual
from mount_launcher.services.pause_poc import start_pause_poc_process, wait_pause_poc
from mount_launcher.services.language import apply_language


class WarbandLaunchWorker(QThread):
    succeeded = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = dict(cfg)

    def run(self) -> None:
        try:
            message = launch_warband(self.cfg)
        except WarbandLaunchError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Beklenmeyen hata: {exc}")
        else:
            self.succeeded.emit(message)


class PausePoCLaunchWorker(QThread):
    """HARITAYA CIK: LitdumSrc kampanya. A/B Native testlerine dokunmaz."""

    succeeded = pyqtSignal(str)
    failed = pyqtSignal(str)
    game_started = pyqtSignal()

    def __init__(self, cfg: dict, character_name: str = "", parent=None):
        super().__init__(parent)
        self.cfg = dict(cfg)
        self.character_name = character_name or ""

    def run(self) -> None:
        try:
            apply_language(str(self.cfg.get("game_language") or "en"))
            proc = start_pause_poc_process(self.character_name)
        except WarbandLaunchError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:
            self.failed.emit(f"Beklenmeyen hata: {exc}")
            return
        self.game_started.emit()
        try:
            message = wait_pause_poc(proc)
        except Exception as exc:
            self.failed.emit(f"Beklenmeyen hata: {exc}")
        else:
            self.succeeded.emit(message)


class Phase5DualWorker(QThread):
    succeeded = pyqtSignal(str)
    failed = pyqtSignal(str)
    progress = pyqtSignal(str)

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = dict(cfg)

    def run(self) -> None:
        try:
            message = launch_phase5_dual(self.cfg, progress=self.progress.emit)
        except WarbandLaunchError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Beklenmeyen hata: {exc}")
        else:
            self.succeeded.emit(message)


class Phase7DualWorker(QThread):
    succeeded = pyqtSignal(str)
    failed = pyqtSignal(str)
    progress = pyqtSignal(str)

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = dict(cfg)

    def run(self) -> None:
        try:
            apply_language(str(self.cfg.get("game_language") or "en"))
            message = launch_phase7_dual(self.cfg, progress=self.progress.emit)
        except WarbandLaunchError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Beklenmeyen hata: {exc}")
        else:
            self.succeeded.emit(message)


class LitdumDualWorker(QThread):
    succeeded = pyqtSignal(str)
    failed = pyqtSignal(str)
    progress = pyqtSignal(str)

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = dict(cfg)

    def run(self) -> None:
        try:
            apply_language(str(self.cfg.get("game_language") or "en"))
            message = launch_litdum_dual(self.cfg, progress=self.progress.emit)
        except WarbandLaunchError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Beklenmeyen hata: {exc}")
        else:
            self.succeeded.emit(message)
