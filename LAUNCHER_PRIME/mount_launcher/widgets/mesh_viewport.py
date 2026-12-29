"""Envanter karakter viewport — zırhlı tam vücut render."""

from __future__ import annotations

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import QLabel, QWidget

from mount_launcher.views.character_portrait import (
    _DEFAULT_ANGLE_X,
    _DEFAULT_ANGLE_Y,
    _DEFAULT_HEAD_X,
    _DEFAULT_HEAD_Y,
    _rot_verts,
)

# Düşük slack = karakter çerçevede daha büyük (0.92 küçük kalıyordu)
_INVENTORY_FIT_SLACK = 0.78


class MeshViewport(QWidget):
    """Envanter orta panel — zırhlı karakter önizlemesi."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet("background: transparent; border: none;")

        self._lbl = QLabel(self)
        self._lbl.setAlignment(Qt.AlignCenter)
        self._lbl.setStyleSheet("background: transparent; border: none;")
        self._lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self._body_layers: list = []
        self._head_layers: list = []
        self._profile_cache: dict | None = None
        self._launcher_cache = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._do_render)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        w, h = self.width(), self.height()
        self._lbl.setGeometry(0, 0, w, h)
        if self._body_layers or self._head_layers:
            self._timer.start()

    def has_mesh(self) -> bool:
        return bool(self._body_layers or self._head_layers)

    def load_profile(self, profile: dict, launcher, *, for_inventory: bool = True) -> None:
        del for_inventory
        self._profile_cache = profile
        self._launcher_cache = launcher
        self._reload_layers()
        self._timer.start()

    def load_from_launcher(self, launcher) -> None:
        self.load_profile({}, launcher)

    def _reload_layers(self) -> None:
        profile = self._profile_cache or {}
        launcher = self._launcher_cache
        if launcher is None:
            return

        cfg = launcher.cfg or {}
        base = dict(launcher.profile or {})
        merged = dict(base)
        merged.update(profile or {})
        player = dict(base.get("player") or {})
        player.update((profile or {}).get("player") or {})
        if not player.get("face_keys"):
            player["face_keys"] = (base.get("player") or {}).get("face_keys") or [0, 0, 0, 0]
        merged["player"] = player
        merged.setdefault(
            "module",
            str(base.get("module") or cfg.get("save_module") or cfg.get("warband_mod") or "LitdumSrc"),
        )

        try:
            from mount_launcher.services.brf_reader import WarbandBrfCatalog
            from mount_launcher.services.character_service import build_character_layers
            from mount_launcher.services.warband import find_warband_exe

            exe = find_warband_exe(str(cfg.get("game_executable") or ""))
            if not exe:
                return
            game_root = exe.parent
            module_name = str(merged.get("module") or "LitdumSrc")
            brf = WarbandBrfCatalog(game_root, module_name)
            textures_dir = game_root / "Textures"
            layers = build_character_layers(
                merged,
                brf,
                textures_dir,
                for_inventory=True,
            )
            self._body_layers = [L for L in layers if L[2] is None]
            self._head_layers = [L for L in layers if L[2] is not None]
        except Exception:
            import traceback

            traceback.print_exc()
            self._body_layers = []
            self._head_layers = []

    def _do_render(self) -> None:
        if not self.has_mesh():
            self._lbl.clear()
            return

        lbl_w = max(100, self.width())
        lbl_h = max(100, self.height())

        try:
            from mount_launcher.services.gl_renderer import render_character_gl
            from mount_launcher.services.item_icons import pil_to_qpixmap

            head = _rot_verts(self._head_layers, _DEFAULT_HEAD_Y, _DEFAULT_HEAD_X)
            combined = self._body_layers + head
            img = render_character_gl(
                combined,
                angle_y=_DEFAULT_ANGLE_Y,
                angle_x=_DEFAULT_ANGLE_X,
                ortho_bounds=None,
                render_w=lbl_w,
                render_h=lbl_h,
                fit_slack=_INVENTORY_FIT_SLACK,
            )
            if img is None:
                return
            pm = pil_to_qpixmap(img)
            self._lbl.setPixmap(
                pm.scaled(lbl_w, lbl_h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            )
        except Exception:
            import traceback

            traceback.print_exc()
