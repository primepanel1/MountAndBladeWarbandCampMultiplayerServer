"""Character portrait widget — renders the player's 3-D character model
inside the portrait window on the Karakter screen."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

# ── Transparent inner area of face_gen_window.png (1980×1080 image pixels) ───
_IMG_W, _IMG_H = 1980, 1080
_INNER_X1, _INNER_Y1 = 138, 90
_INNER_X2, _INNER_Y2 = 992, 659

_DEFAULT_ANGLE_Y: float = 20.0
_DEFAULT_ANGLE_X: float = 0.0
_DEFAULT_HEAD_Y:  float = 180.0
_DEFAULT_HEAD_X:  float = 100.0
_ROT_STEP: float = 20.0

_PORTRAIT_ORTHO = (-0.35, 0.35, 0.20, 0.92)

_BTN_SS = (
    "QPushButton {"
    "  background: rgba(20,15,10,180);"
    "  color: #c9a84c;"
    "  border: 1px solid rgba(150,115,30,120);"
    "  border-radius: 3px;"
    "  font-size: 12px;"
    "}"
    "QPushButton:hover  { background: rgba(50,38,18,200); color: #f0d870; }"
    "QPushButton:pressed{ background: rgba(80,60,28,240); }"
)


def _rot_verts(layers: list, deg_y: float, deg_x: float) -> list:
    """Pre-rotate layer vertices around Y then X.  Used for head layers."""
    if abs(deg_y % 360) < 0.01 and abs(deg_x % 360) < 0.01:
        return layers

    ry = math.radians(deg_y)
    cy, sy = math.cos(ry), math.sin(ry)
    rx = math.radians(deg_x)
    cx, sx = math.cos(rx), math.sin(rx)

    result = []
    for entry in layers:
        mesh, tex = entry[0], entry[1]
        offset    = entry[2] if len(entry) > 2 else None
        pos = np.array(mesh.positions, dtype=np.float32).copy()
        nor = np.array(mesh.normals,   dtype=np.float32).copy()

        for arr in (pos, nor):
            # Y-rotation
            new_x = arr[:, 0] * cy + arr[:, 2] * sy
            new_z = -arr[:, 0] * sy + arr[:, 2] * cy
            arr[:, 0], arr[:, 2] = new_x, new_z
            # X-rotation
            new_y = arr[:, 1] * cx - arr[:, 2] * sx
            new_z2 = arr[:, 1] * sx + arr[:, 2] * cx
            arr[:, 1], arr[:, 2] = new_y, new_z2

        class _M:
            positions = pos.tolist()
            normals   = nor.tolist()
            uvs       = mesh.uvs
            faces     = mesh.faces
            material  = mesh.material

        result.append((_M(), tex, offset))
    return result


class CharacterPortraitWidget(QWidget):
    """Positioned over the transparent inner window of the face background image."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_StyledBackground, False)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)

        self._angle_y  = _DEFAULT_ANGLE_Y
        self._angle_x  = _DEFAULT_ANGLE_X
        self._head_y   = _DEFAULT_HEAD_Y
        self._head_x   = _DEFAULT_HEAD_X

        # layers split: body (no head_offset) and head (with head_offset)
        self._body_layers: list = []
        self._head_layers: list = []

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(60)
        self._render_timer.timeout.connect(self._do_render)

        self._build_ui()

    # ── UI ────────────────────────────────────────────────────────────────────

    def _mk_btn(self, label: str, w: int = 32) -> QPushButton:
        b = QPushButton(label)
        b.setFixedSize(w, 24)
        b.setStyleSheet(_BTN_SS)
        return b

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._lbl = QLabel()
        self._lbl.setAlignment(Qt.AlignCenter)
        self._lbl.setStyleSheet("background: transparent; border: none;")
        self._lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        root.addWidget(self._lbl, 1)

        # ── Angle readout ────────────────────────────────────────────────────
        self._info = QLabel()
        self._info.setAlignment(Qt.AlignCenter)
        self._info.setStyleSheet(
            "color: #c9a84c; font-size: 10px; background: transparent; border: none;"
        )
        self._info.setFixedHeight(14)
        root.addWidget(self._info)

        # ── Row 1: character (body) rotation ─────────────────────────────────
        row1 = QWidget(); row1.setStyleSheet("background: transparent;")
        row1.setFixedHeight(28)
        r1 = QHBoxLayout(row1); r1.setContentsMargins(0, 2, 0, 0); r1.setSpacing(3)

        lbl_body = QLabel("GÖV:")
        lbl_body.setStyleSheet("color:#a08040; font-size:10px; background:transparent; border:none;")
        r1.addStretch()
        r1.addWidget(lbl_body)

        b_l = self._mk_btn("←")
        b_r = self._mk_btn("→")
        b_u = self._mk_btn("↑")
        b_d = self._mk_btn("↓")
        b_rst = self._mk_btn("⟳", 36)
        b_l.clicked.connect(lambda: self._rotate_body(0, -_ROT_STEP))
        b_r.clicked.connect(lambda: self._rotate_body(0, +_ROT_STEP))
        b_u.clicked.connect(lambda: self._rotate_body(-_ROT_STEP, 0))
        b_d.clicked.connect(lambda: self._rotate_body(+_ROT_STEP, 0))
        b_rst.clicked.connect(self._reset_angles)
        for b in (b_l, b_r, b_u, b_d, b_rst):
            r1.addWidget(b)
        r1.addStretch()
        root.addWidget(row1)

        # ── Row 2: head-only rotation ─────────────────────────────────────────
        row2 = QWidget(); row2.setStyleSheet("background: transparent;")
        row2.setFixedHeight(28)
        r2 = QHBoxLayout(row2); r2.setContentsMargins(0, 0, 0, 2); r2.setSpacing(3)

        lbl_head = QLabel("KAFA:")
        lbl_head.setStyleSheet("color:#a08040; font-size:10px; background:transparent; border:none;")
        r2.addStretch()
        r2.addWidget(lbl_head)

        h_l = self._mk_btn("←")
        h_r = self._mk_btn("→")
        h_u = self._mk_btn("↑")
        h_d = self._mk_btn("↓")
        h_rst = self._mk_btn("⟳", 36)
        h_l.clicked.connect(lambda: self._rotate_head(0,          -_ROT_STEP))
        h_r.clicked.connect(lambda: self._rotate_head(0,          +_ROT_STEP))
        h_u.clicked.connect(lambda: self._rotate_head(-_ROT_STEP, 0))
        h_d.clicked.connect(lambda: self._rotate_head(+_ROT_STEP, 0))
        h_rst.clicked.connect(self._reset_head)
        for b in (h_l, h_r, h_u, h_d, h_rst):
            r2.addWidget(b)
        r2.addStretch()
        root.addWidget(row2)

    # ── Public API ────────────────────────────────────────────────────────────

    def load_character(self, profile: dict, brf, textures_dir: Path) -> None:
        try:
            from mount_launcher.services.character_service import build_character_layers
            all_layers = build_character_layers(profile, brf, textures_dir)
            # Split: layers without offset = body; layers with offset = head
            self._body_layers = [L for L in all_layers if L[2] is None]
            self._head_layers = [L for L in all_layers if L[2] is not None]
        except Exception:
            import traceback; traceback.print_exc()
            self._body_layers = []
            self._head_layers = []
        self._reset_angles()

    def update_geometry(self, content_w: int, content_h: int,
                        origin_y: int = 0) -> None:
        scale = max(content_w / _IMG_W, content_h / _IMG_H)
        off_x = (content_w - _IMG_W * scale) / 2
        off_y = (content_h - _IMG_H * scale) / 2

        wx1 = int(_INNER_X1 * scale + off_x)
        wy1 = int(_INNER_Y1 * scale + off_y)
        wx2 = int(_INNER_X2 * scale + off_x)
        wy2 = int(_INNER_Y2 * scale + off_y)

        wx1 = max(0, wx1);  wy1 = max(0, wy1)
        wx2 = min(content_w, wx2); wy2 = min(content_h, wy2)

        self.setGeometry(wx1, origin_y + wy1, wx2 - wx1, wy2 - wy1)
        if self._body_layers or self._head_layers:
            self._render_timer.start()

    # ── Rotation helpers ──────────────────────────────────────────────────────

    def _rotate_body(self, dx: float, dy: float) -> None:
        self._angle_x = (self._angle_x + dx) % 360
        self._angle_y = (self._angle_y + dy) % 360
        self._update_info()
        self._render_timer.start()

    def _rotate_head(self, dx: float, dy: float) -> None:
        self._head_x = (self._head_x + dx) % 360
        self._head_y = (self._head_y + dy) % 360
        self._update_info()
        self._render_timer.start()

    def _reset_head(self) -> None:
        self._head_y = _DEFAULT_HEAD_Y
        self._head_x = _DEFAULT_HEAD_X
        self._update_info()
        self._render_timer.start()

    def _reset_angles(self) -> None:
        self._angle_y = _DEFAULT_ANGLE_Y
        self._angle_x = _DEFAULT_ANGLE_X
        self._head_y  = _DEFAULT_HEAD_Y
        self._head_x  = _DEFAULT_HEAD_X
        self._update_info()
        self._do_render()

    def _update_info(self) -> None:
        self._info.setText(
            f"Gövde  Y={int(self._angle_y)}°  X={int(self._angle_x)}°   |   "
            f"Kafa  Y={int(self._head_y)}°  X={int(self._head_x)}°"
        )

    # ── Rendering ─────────────────────────────────────────────────────────────

    def _do_render(self) -> None:
        layers = self._body_layers + self._head_layers
        if not layers:
            self._lbl.setPixmap(QPixmap())
            return

        lbl_w = max(100, self._lbl.width())
        lbl_h = max(100, self._lbl.height())

        # Apply independent head pre-rotation before combining with body layers
        head = _rot_verts(self._head_layers, self._head_y, self._head_x)
        combined = self._body_layers + head

        try:
            from mount_launcher.services.gl_renderer import render_character_gl
            img = render_character_gl(
                combined,
                angle_y=self._angle_y,
                angle_x=self._angle_x,
                ortho_bounds=_PORTRAIT_ORTHO,
                render_w=lbl_w,
                render_h=lbl_h,
            )
        except Exception:
            import traceback; traceback.print_exc()
            img = None

        if img is None:
            return

        from mount_launcher.services.item_icons import pil_to_qpixmap
        pm = pil_to_qpixmap(img)
        pm = pm.scaled(lbl_w, lbl_h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self._lbl.setPixmap(pm)
