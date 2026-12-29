"""3-D Eşya Görüntüleyici — tüm item'ları döndürülebilir 3D olarak gösterir."""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from mount_launcher.config import BASE_DIR
from mount_launcher.services.brf_reader import resolve_module_dir
from mount_launcher.services.item_icons import (
    ItemIconProvider,
    _load_item_mesh_map,
    _load_item_type_map,
    _ITEM_TYPE_HORSE,
    _ITEM_TYPE_1H_WPN,
    _ITEM_TYPE_2H_WPN,
    _ITEM_TYPE_POLEARM,
    _ITEM_TYPE_ARROWS,
    _ITEM_TYPE_BOLTS,
    _ITEM_TYPE_SHIELD,
    _ITEM_TYPE_BOW,
    _ITEM_TYPE_CROSSBOW,
    _ITEM_TYPE_THROWN,
    _ITEM_TYPE_GOODS,
    _ITEM_TYPE_HEAD_ARMOR,
    _ITEM_TYPE_BODY_ARMOR,
    _ITEM_TYPE_FOOT_ARMOR,
    _ITEM_TYPE_HAND_ARMOR,
    pil_to_qpixmap,
)
from mount_launcher.services.mesh_renderer import _load_dds_rgba
from mount_launcher.services.warband import find_warband_exe
from mount_launcher.styles import ui_font
from mount_launcher.styles.colors import C_GLASS, C_GOLD, C_GOLD_HI, C_IVORY, C_MUTED

if TYPE_CHECKING:
    from mount_launcher.services.brf_reader import BrfMeshData

# ── Render size for the 3-D viewer (larger than the inventory icon cache) ─────
VIEWER_SIZE = 420

# ── Rotation step per button click (degrees) ─────────────────────────────────
ROT_STEP = 20

# ── Category definitions: (label, frozenset_of_type_ints or None=all) ─────────
_CATEGORIES: list[tuple[str, frozenset[int] | None]] = [
    ("Tümü",          None),
    ("Yakın Dövüş",   frozenset({_ITEM_TYPE_1H_WPN, _ITEM_TYPE_2H_WPN, _ITEM_TYPE_POLEARM})),
    ("Menzilli",      frozenset({_ITEM_TYPE_BOW, _ITEM_TYPE_CROSSBOW, _ITEM_TYPE_THROWN})),
    ("Oklar",         frozenset({_ITEM_TYPE_ARROWS, _ITEM_TYPE_BOLTS})),
    ("Kalkanlar",     frozenset({_ITEM_TYPE_SHIELD})),
    ("Zırhlar",       frozenset({_ITEM_TYPE_BODY_ARMOR})),
    ("Kasklar",       frozenset({_ITEM_TYPE_HEAD_ARMOR})),
    ("Eldivenler",    frozenset({_ITEM_TYPE_HAND_ARMOR})),
    ("Çizmeler",      frozenset({_ITEM_TYPE_FOOT_ARMOR})),
    ("Binekler",      frozenset({_ITEM_TYPE_HORSE})),
    ("Mallar",        frozenset({_ITEM_TYPE_GOODS})),
]


def _pretty_name(item_id: str) -> str:
    """itm_bastard_sword_b → Bastard Sword B"""
    return item_id.removeprefix("itm_").replace("_", " ").title()


# ── Dark glass panel drawn in paintEvent ──────────────────────────────────────

class _GlassPanel(QWidget):
    """Dark semi-transparent panel with a gold border, painted directly."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, False)

    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        p.fillRect(r, C_GLASS)
        pen = QPen(QColor(C_GOLD.red(), C_GOLD.green(), C_GOLD.blue(), 100))
        pen.setWidth(1)
        p.setPen(pen)
        p.drawRect(r)


# ── Small icon control button ─────────────────────────────────────────────────

class _RotBtn(QPushButton):
    def __init__(self, label: str, parent=None):
        super().__init__(label, parent)
        self.setFixedSize(42, 32)
        self.setFont(QFont("Segoe UI", 11))
        self.setStyleSheet(
            "QPushButton {"
            "  background: rgba(28,22,16,200);"
            "  color: #d4b43b;"
            "  border: 1px solid rgba(170,130,35,140);"
            "  border-radius: 4px;"
            "}"
            "QPushButton:hover {"
            "  background: rgba(50,40,25,220);"
            "  color: #f5e6b8;"
            "}"
            "QPushButton:pressed { background: rgba(80,60,30,240); }"
        )


# ── Main viewer overlay ───────────────────────────────────────────────────────

class ItemViewerOverlay(QWidget):
    """Full-area overlay that shows a searchable item list + live 3-D render."""

    def __init__(self, launcher, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, True)
        # Slightly opaque dark backdrop so the party-bg PNG shows faintly
        self.setStyleSheet("background: rgba(14,11,9,210);")

        self._launcher = launcher
        self._catalog = "LitdumSrc"
        self._provider: ItemIconProvider | None = None
        self._item_map: dict[str, list[str]] = {}   # item_id → mesh names
        self._type_map: dict[str, int] = {}          # item_id → type int
        self._active_types: frozenset[int] | None = None   # None = all
        self._current_id: str | None = None
        self._mesh: BrfMeshData | None = None
        self._texture = None                         # numpy RGBA or None
        self._angle_y: float = 22.0
        self._angle_x: float = 18.0
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(80)           # debounce re-renders
        self._render_timer.timeout.connect(self._do_render)

        self._cat_buttons: list[QPushButton] = []
        self._catalog_buttons: list[QPushButton] = []

        self._build_ui()
        self._init_provider()

    # ── UI construction ───────────────────────────────────────────────────────

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(12)

        # ── Left panel: category buttons + search + item list ───────────────
        left = _GlassPanel(self)
        left.setMinimumWidth(220)
        left.setMaximumWidth(280)
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(8, 8, 8, 8)
        left_lay.setSpacing(4)

        cat_src = QWidget()
        cat_src.setStyleSheet("background: transparent;")
        src_row = QHBoxLayout(cat_src)
        src_row.setContentsMargins(0, 0, 0, 4)
        src_row.setSpacing(4)
        for key, label in (("LitdumSrc", "Litdum"), ("Native", "Native")):
            btn = QPushButton(label)
            btn.setFont(ui_font(8))
            btn.setCheckable(True)
            btn.setChecked(key == self._catalog)
            btn.setStyleSheet(
                "QPushButton {"
                "  background: rgba(28,22,16,180);"
                "  color: #b0a070;"
                "  border: 1px solid rgba(130,100,25,100);"
                "  border-radius: 3px;"
                "  padding: 3px 8px;"
                "}"
                "QPushButton:hover { color: #f5e6b8; border-color: rgba(170,130,35,160); }"
                "QPushButton:checked {"
                "  background: rgba(100,75,25,200);"
                "  color: #f5e6b8;"
                "  border: 1px solid rgba(170,130,35,200);"
                "}"
            )
            btn.clicked.connect(lambda _c, k=key: self._on_catalog(k))
            src_row.addWidget(btn)
            self._catalog_buttons.append(btn)
        src_row.addStretch()
        left_lay.addWidget(cat_src)

        # Category buttons — two rows using a grid-like flow
        cat_widget = QWidget()
        cat_widget.setStyleSheet("background: transparent;")
        cat_grid = QGridLayout(cat_widget)
        cat_grid.setContentsMargins(0, 0, 0, 0)
        cat_grid.setSpacing(3)
        cols = 3
        for i, (label, types) in enumerate(_CATEGORIES):
            btn = QPushButton(label)
            btn.setFont(ui_font(7))
            btn.setCheckable(True)
            btn.setChecked(i == 0)
            btn.setStyleSheet(
                "QPushButton {"
                "  background: rgba(28,22,16,180);"
                "  color: #b0a070;"
                "  border: 1px solid rgba(130,100,25,100);"
                "  border-radius: 3px;"
                "  padding: 2px 4px;"
                "}"
                "QPushButton:hover { color: #f5e6b8; border-color: rgba(170,130,35,160); }"
                "QPushButton:checked {"
                "  background: rgba(100,75,25,200);"
                "  color: #f5e6b8;"
                "  border: 1px solid rgba(170,130,35,200);"
                "}"
            )
            btn.clicked.connect(lambda checked, t=types, b=btn: self._on_category(b, t))
            cat_grid.addWidget(btn, i // cols, i % cols)
            self._cat_buttons.append(btn)
        left_lay.addWidget(cat_widget)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Eşya ara…")
        self._search.setFont(ui_font(9))
        self._search.setStyleSheet(
            "QLineEdit {"
            "  background: rgba(20,15,10,200);"
            "  color: #f0e6d2;"
            "  border: 1px solid rgba(170,130,35,130);"
            "  border-radius: 4px;"
            "  padding: 4px 8px;"
            "}"
        )
        self._search.textChanged.connect(self._filter_list)
        left_lay.addWidget(self._search)

        self._list = QListWidget()
        self._list.setFont(ui_font(8))
        self._list.setStyleSheet(
            "QListWidget {"
            "  background: rgba(14,11,9,0);"
            "  color: #d4c8a8;"
            "  border: none;"
            "  outline: none;"
            "}"
            "QListWidget::item { padding: 3px 6px; border-radius: 3px; }"
            "QListWidget::item:hover { background: rgba(60,45,20,160); color: #f5e6b8; }"
            "QListWidget::item:selected {"
            "  background: rgba(100,75,25,200);"
            "  color: #f5e6b8;"
            "}"
            "QScrollBar:vertical { background: rgba(14,11,9,0); width: 6px; }"
            "QScrollBar::handle:vertical { background: rgba(170,130,35,100); border-radius: 3px; }"
        )
        self._list.currentRowChanged.connect(self._on_list_select)
        left_lay.addWidget(self._list, 1)

        root.addWidget(left)

        # ── Right panel: 3-D render + controls + info ────────────────────────
        right = _GlassPanel(self)
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(12, 12, 12, 12)
        right_lay.setSpacing(8)

        # Render display
        self._render_label = QLabel()
        self._render_label.setAlignment(Qt.AlignCenter)
        self._render_label.setMinimumSize(200, 200)
        self._render_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._render_label.setStyleSheet("background: transparent; border: none;")
        right_lay.addWidget(self._render_label, 1)

        # Rotation controls row
        ctrl_row = QWidget()
        ctrl_row.setStyleSheet("background: transparent;")
        ctrl_lay = QHBoxLayout(ctrl_row)
        ctrl_lay.setContentsMargins(0, 0, 0, 0)
        ctrl_lay.setSpacing(6)

        btn_left   = _RotBtn("←")
        btn_right  = _RotBtn("→")
        btn_up     = _RotBtn("↑")
        btn_down   = _RotBtn("↓")
        btn_reset  = _RotBtn("⟳")
        btn_reset.setFixedWidth(54)

        btn_left.clicked.connect(lambda: self._rotate(0, -ROT_STEP))
        btn_right.clicked.connect(lambda: self._rotate(0, +ROT_STEP))
        btn_up.clicked.connect(lambda: self._rotate(-ROT_STEP, 0))
        btn_down.clicked.connect(lambda: self._rotate(+ROT_STEP, 0))
        btn_reset.clicked.connect(self._reset_angles)

        ctrl_lay.addStretch()
        for btn in (btn_left, btn_right, btn_up, btn_down, btn_reset):
            ctrl_lay.addWidget(btn)
        ctrl_lay.addStretch()
        right_lay.addWidget(ctrl_row)

        # Angle readout
        self._angle_label = QLabel("Y=0°  X=0°")
        self._angle_label.setAlignment(Qt.AlignCenter)
        self._angle_label.setFont(ui_font(8))
        self._angle_label.setStyleSheet(
            f"color: {C_GOLD.name()}; background: transparent; border: none;"
        )
        right_lay.addWidget(self._angle_label)

        # Item info
        self._info_label = QLabel("← Bir eşya seçin")
        self._info_label.setFont(ui_font(9))
        self._info_label.setStyleSheet(f"color: {C_MUTED.name()}; background: transparent;")
        self._info_label.setWordWrap(True)
        self._info_label.setAlignment(Qt.AlignCenter)
        right_lay.addWidget(self._info_label)

        root.addWidget(right, 1)

    # ── Initialisation ────────────────────────────────────────────────────────

    def _init_provider(self):
        cfg = self._launcher.cfg
        exe = find_warband_exe(str(cfg.get("game_executable") or ""))
        if not exe:
            return
        game_root = exe.parent
        module_name = self._catalog
        module_dir = resolve_module_dir(game_root, module_name)
        if not (module_dir / "item_kinds1.txt").is_file() and module_name != "Native":
            module_name = "Native"
            self._catalog = "Native"
            module_dir = resolve_module_dir(game_root, module_name)
        module_dir_str = str(module_dir)
        self._item_map = _load_item_mesh_map(module_dir_str)
        self._type_map = _load_item_type_map(module_dir_str)
        self._provider = ItemIconProvider(
            module_name=module_name,
            game_executable=str(exe),
        )
        for btn, (key, _label) in zip(
            self._catalog_buttons, (("LitdumSrc", "Litdum"), ("Native", "Native"))
        ):
            btn.setChecked(key == self._catalog)

    def _on_catalog(self, key: str):
        if key == self._catalog and self._item_map:
            for btn, (k, _label) in zip(
                self._catalog_buttons, (("LitdumSrc", "Litdum"), ("Native", "Native"))
            ):
                btn.setChecked(k == self._catalog)
            return
        self._catalog = key
        self._current_id = None
        self._mesh = None
        self._texture = None
        self._init_provider()
        self.refresh()

    # ── Public API called by ProfileHubView ──────────────────────────────────

    def refresh(self):
        """Populate the list widget from the loaded item map."""
        self._list.blockSignals(True)
        self._list.clear()
        for item_id in sorted(self._item_map):
            it = QListWidgetItem(_pretty_name(item_id))
            it.setData(Qt.UserRole, item_id)
            self._list.addItem(it)
        self._list.blockSignals(False)
        self._filter_list(self._search.text())

    # ── Search / list interaction ─────────────────────────────────────────────

    def _on_category(self, clicked_btn: "QPushButton", types: "frozenset[int] | None"):
        self._active_types = types
        for btn in self._cat_buttons:
            btn.setChecked(btn is clicked_btn)
        self._filter_list(self._search.text())

    def _filter_list(self, query: str):
        q = query.strip().lower()
        for i in range(self._list.count()):
            it = self._list.item(i)
            iid = str(it.data(Qt.UserRole))
            text_ok = not q or q in iid or q in it.text().lower()
            cat_ok = (
                self._active_types is None
                or self._type_map.get(iid, 0) in self._active_types
            )
            it.setHidden(not (text_ok and cat_ok))

    def _on_list_select(self, _row: int):
        it = self._list.currentItem()
        if it is None:
            return
        item_id = str(it.data(Qt.UserRole))
        if item_id == self._current_id:
            return
        self._current_id = item_id
        self._load_mesh(item_id)
        self._reset_angles()

    # ── Mesh / texture loading ────────────────────────────────────────────────

    def _load_mesh(self, item_id: str):
        self._mesh = None
        self._texture = None
        if self._provider is None or not self._item_map.get(item_id):
            self._info_label.setText(f"{_pretty_name(item_id)}\n(mesh bulunamadı)")
            self._render_label.clear()
            return

        brf = self._provider._brf
        if brf is None:
            return

        for mesh_name in self._item_map[item_id]:
            m = brf.load_mesh(mesh_name)
            if m:
                self._mesh = m
                break

        tex_path_str = ""
        if self._mesh and getattr(self._provider, "_texture_dirs", None):
            tex_name = brf.texture_for_material(
                self._mesh.material, brf.mesh_path(self._mesh.name)
            )
            if tex_name:
                from mount_launcher.services.item_icons import _resolve_texture_path
                tex_path = _resolve_texture_path(self._provider._texture_dirs, tex_name)
                if tex_path:
                    self._texture = _load_dds_rgba(tex_path)
                    tex_path_str = tex_path.name

        # Info text — look up source BRF from the index
        mesh_name = self._mesh.name if self._mesh else "—"
        mesh_src = "—"
        if self._mesh and brf:
            p = brf.mesh_path(mesh_name)
            if p:
                mesh_src = p.name
        self._info_label.setText(
            f"{_pretty_name(item_id)}\n"
            f"Mesh: {mesh_name}  ({mesh_src})\n"
            f"Texture: {tex_path_str or '—'}"
        )

    # ── Angle / render ────────────────────────────────────────────────────────

    def _update_angle_label(self):
        self._angle_label.setText(f"Y={int(self._angle_y)}°  X={int(self._angle_x)}°")

    def _rotate(self, dx: float, dy: float):
        self._angle_x = (self._angle_x + dx) % 360
        self._angle_y = (self._angle_y + dy) % 360
        self._update_angle_label()
        self._render_timer.start()

    def _reset_angles(self):
        if self._mesh is not None:
            from mount_launcher.services.gl_renderer import _view_angles
            import numpy as np
            pos = np.array(self._mesh.positions, dtype=np.float32)
            itype = self._type_map.get(self._current_id or "", 0)
            self._angle_y, self._angle_x = _view_angles(pos, item_type=itype)
        else:
            self._angle_y, self._angle_x = 22.0, 18.0
        self._update_angle_label()
        self._do_render()

    def _do_render(self):
        if self._mesh is None:
            self._render_label.setPixmap(QPixmap())
            return

        size = min(
            max(200, self._render_label.width()),
            max(200, self._render_label.height()),
            VIEWER_SIZE,
        )

        try:
            from mount_launcher.services.gl_renderer import render_item_icon_gl
            img = render_item_icon_gl(
                self._mesh,
                self._texture,
                size=size,
                angle_y=self._angle_y,
                angle_x=self._angle_x,
            )
        except Exception:
            img = None

        if img is None:
            # Fallback: show the cached small icon scaled up
            if self._current_id and self._provider:
                item = {"item_id": self._current_id, "item_name": self._current_id}
                pm = self._provider.pixmap_for(item)
                self._render_label.setPixmap(
                    pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )
            return

        # Composite dark bg + item (same as _composite_on_slot but for the viewer)
        from PIL import Image, ImageDraw as ID
        canvas = Image.new("RGBA", (size, size), (16, 12, 8, 255))
        draw = ID.Draw(canvas)
        draw.rectangle([0, 0, size - 1, size - 1], outline=(170, 130, 35, 180), width=1)
        inner = int(size * 0.82)
        scaled_item = img.resize((inner, inner), Image.LANCZOS)
        off = (size - inner) // 2
        canvas.paste(scaled_item, (off, off), scaled_item)

        pm = pil_to_qpixmap(canvas)
        self._render_label.setPixmap(pm)

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if self._list.count() == 0:
            self.refresh()
        self._do_render()
