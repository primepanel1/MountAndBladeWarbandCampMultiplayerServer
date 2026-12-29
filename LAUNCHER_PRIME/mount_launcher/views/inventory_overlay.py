"""Envanter — Litdum inventory_window_b (oyun 4:3 mesh UV)."""

from __future__ import annotations

from collections import OrderedDict
from typing import Any

from PyQt5.QtCore import Qt, pyqtSignal, QEvent
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QGridLayout,
    QLabel,
    QScrollArea,
    QWidget,
)

from mount_launcher.services.item_icons import ItemIconProvider
from mount_launcher.services.warband_font import WarbandLabel
from mount_launcher.styles import qss as styles
from mount_launcher.widgets.drag_layout import DraggableLayoutHost
from mount_launcher.widgets.mesh_viewport import MeshViewport

INVENTORY_LAYOUT_DEFAULTS: dict[str, tuple[float, float, float, float]] = {
    "discard_hdr": (0.03087, 0.02353, 0.25799, 0.04118),
    "discard_grid": (0.05182, 0.10882, 0.2194, 0.28382),
    "bag": (0.70232, 0.1, 0.24697, 0.71912),
    "name": (0.71224, 0.02353, 0.24476, 0.04118),
    "stats": (0.49945, 0.62206, 0.21279, 0.15441),
    "gold": (0.74201, 0.90294, 0.16648, 0.06176),
    # Merkez siluet — Düzenle ile kaydır
    "model": (0.378, 0.085, 0.230, 0.400),
    "equip_head": (0.45314, 0.075, 0.08269, 0.11324),
    "equip_item_0": (0.55347, 0.075, 0.08269, 0.11324),
    "equip_gloves": (0.36604, 0.19412, 0.08269, 0.11324),
    "equip_body": (0.45424, 0.19412, 0.08269, 0.11324),
    "equip_item_1": (0.55347, 0.19412, 0.08269, 0.11324),
    "equip_foot": (0.45314, 0.31324, 0.08269, 0.11324),
    "equip_item_2": (0.55347, 0.31029, 0.08269, 0.11324),
    "equip_horse": (0.36714, 0.46618, 0.08269, 0.11324),
    "equip_item_3": (0.55347, 0.42794, 0.08269, 0.11324),
}
# EQUIP_SLOT_LAYOUT — texture referansı (default UV yukarıda kilitli)
EQUIP_SLOT_LAYOUT: dict[str, tuple[float, float, float, float]] = {
    k.replace("equip_", ""): v
    for k, v in INVENTORY_LAYOUT_DEFAULTS.items()
    if k.startswith("equip_")
}
BAG_COLS = 3
BAG_CELL_GAP = 4
DISCARD_COLS = 3
BAG_ROWS_VISIBLE = 5
ICON_INSET = 0.92
INK = (28, 22, 16)
INK_GOLD = (24, 18, 12)


def format_item_label(item: dict[str, Any]) -> str:
    name = str(item.get("item_name", "???")).replace("_", " ")
    mod = str(item.get("modifier_name") or "plain")
    if mod not in ("plain", "imod_0"):
        mod_text = mod.replace("_", " ").title()
        if mod_text.startswith("Imod"):
            mod_text = mod.replace("imod_", "+").upper()
        name = f"{mod_text} {name}"
    count = int(item.get("count") or 1)
    if count > 1:
        return f"×{count}  {name}"
    return name


def group_inventory(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: OrderedDict[tuple[str, int], dict[str, Any]] = OrderedDict()
    for raw in items:
        key = (str(raw.get("item_id", "")), int(raw.get("modifier") or 0))
        if key not in grouped:
            grouped[key] = {**raw, "count": 0}
        grouped[key]["count"] += 1
    return list(grouped.values())


class ItemIconCell(QWidget):
    clicked = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._item: dict[str, Any] | None = None
        self._source = QPixmap()
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet("background: transparent; border: none;")
        self._icon = QLabel(self)
        self._icon.setAlignment(Qt.AlignCenter)
        self._icon.setScaledContents(False)
        self._icon.setAttribute(Qt.WA_TranslucentBackground, True)
        self._icon.setStyleSheet("background: transparent; border: none;")
        self._badge = WarbandLabel(
            "", self, scale=0.20, color=INK, align=Qt.AlignBottom | Qt.AlignRight
        )

    def set_item(self, item: dict[str, Any] | None, pixmap: QPixmap) -> None:
        self._item = item
        self._source = pixmap if pixmap and not pixmap.isNull() else QPixmap()
        self._apply_pixmap()
        count = int(item.get("count") or 0) if item else 0
        self._badge.setText(str(count) if count > 1 else "")
        self._badge.setVisible(count > 1)

    def _apply_pixmap(self) -> None:
        if self._source.isNull():
            self._icon.clear()
            return
        side = max(1, int(min(self.width(), self.height()) * ICON_INSET))
        pm = self._source.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._icon.setPixmap(pm)
        x = (self.width() - pm.width()) // 2
        y = (self.height() - pm.height()) // 2
        self._icon.setGeometry(x, y, pm.width(), pm.height())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._item:
            self.clicked.emit(self._item)
        super().mousePressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._badge.setGeometry(0, 0, self.width(), self.height())
        self._apply_pixmap()


class SlotGrid(QWidget):
    """Boş envanter/discard ızgarası (oyun slot kareleri)."""

    def __init__(self, cols: int, rows: int, parent=None):
        super().__init__(parent)
        self._cols = cols
        self._rows = rows
        self.setAttribute(Qt.WA_TranslucentBackground, True)

    def paintEvent(self, event):  # noqa: N802
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        cols, rows = self._cols, self._rows
        gap = 3
        cell_w = (self.width() - gap * (cols - 1)) // cols
        cell_h = (self.height() - gap * (rows - 1)) // rows
        cell = min(cell_w, cell_h)
        if cell < 8:
            return
        pen = QPen(QColor(32, 32, 38, 210))
        pen.setWidth(1)
        p.setPen(pen)
        p.setBrush(QColor(55, 56, 62, 110))
        for i in range(cols * rows):
            r, c = divmod(i, cols)
            x = c * (cell + gap)
            y = r * (cell + gap)
            p.drawRect(x, y, cell - 1, cell - 1)


class InventoryOverlay(QWidget, DraggableLayoutHost):
    def __init__(self, launcher, parent=None):
        super().__init__(parent)
        self._launcher = launcher
        self._char_name = "Player"
        self._icon_module = ""
        self._icons = self._make_icon_provider(launcher)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet("background: transparent;")
        self._init_drag_layout("inventory", INVENTORY_LAYOUT_DEFAULTS)

        self._discard_hdr = WarbandLabel(
            "Discard", self, scale=0.24, color=INK, align=Qt.AlignCenter
        )

        self._discard_grid = SlotGrid(DISCARD_COLS, DISCARD_COLS, self)
        self._bag_slots = SlotGrid(BAG_COLS, BAG_ROWS_VISIBLE, self)

        self._gold_label = WarbandLabel(
            "",
            self,
            scale=0.26,
            color=INK_GOLD,
            align=Qt.AlignRight | Qt.AlignVCenter,
        )

        self._name_label = WarbandLabel(
            "", self, scale=0.24, color=INK, align=Qt.AlignCenter
        )

        self._stats = WarbandLabel(
            "", self, scale=0.24, color=INK, align=Qt.AlignLeft | Qt.AlignVCenter
        )

        self._bag_host = QWidget()
        self._bag_host.setStyleSheet("background: transparent;")
        self._bag_grid = QGridLayout(self._bag_host)
        self._bag_grid.setContentsMargins(0, 0, 0, 0)
        self._bag_grid.setHorizontalSpacing(BAG_CELL_GAP)
        self._bag_grid.setVerticalSpacing(BAG_CELL_GAP)
        self._bag_grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._bag_scroll = QScrollArea(self)
        self._bag_scroll.setWidget(self._bag_host)
        self._bag_scroll.setWidgetResizable(False)
        self._bag_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._bag_scroll.setFrameShape(QScrollArea.NoFrame)
        self._bag_scroll.setStyleSheet(styles.inventory_scroll())

        self._equip_slots: dict[str, ItemIconCell] = {}
        for slot_id in EQUIP_SLOT_LAYOUT:
            cell = ItemIconCell(self)
            cell.clicked.connect(self._on_item_click)
            self._equip_slots[slot_id] = cell

        self._model = MeshViewport(self)

        self._register_layout("discard_hdr", self._discard_hdr)
        self._register_layout("discard_grid", self._discard_grid)
        self._register_layout("bag", self._bag_scroll)
        self._register_layout("name", self._name_label)
        self._register_layout("stats", self._stats)
        self._register_layout("gold", self._gold_label)
        self._register_layout("model", self._model)
        for slot_id, cell in self._equip_slots.items():
            self._register_layout("equip_%s" % slot_id, cell)

        self._bag_items: list[dict[str, Any]] = []
        self._bag_cells: list[ItemIconCell] = []
        self._bag_cell_side = 48
        self.hide()

    def _make_icon_provider(self, launcher) -> ItemIconProvider:
        profile = launcher.profile or {}
        cfg = launcher.cfg or {}
        module = str(
            profile.get("module")
            or cfg.get("save_module")
            or cfg.get("warband_mod")
            or "Native"
        )
        self._icon_module = module
        return ItemIconProvider(
            module_name=module,
            game_executable=str(cfg.get("game_executable") or ""),
        )

    def refresh(self) -> None:
        profile = self._launcher.profile or {}
        module = str(
            profile.get("module")
            or (self._launcher.cfg or {}).get("save_module")
            or (self._launcher.cfg or {}).get("warband_mod")
            or "Native"
        )
        if module != self._icon_module:
            self._icons = self._make_icon_provider(self._launcher)
        player: dict[str, Any] = dict(profile.get("player") or {})
        gold = int(profile.get("gold") or player.get("gold") or 0)
        name = str(profile.get("name") or "")
        renown = int(profile.get("renown") or 0)

        if not player.get("equipped_items"):
            try:
                import sys
                from pathlib import Path

                poc = Path(__file__).resolve().parents[3] / "CampaignMP_PausePoC"
                if str(poc) not in sys.path:
                    sys.path.insert(0, str(poc))
                from character import kit_as_profile_player, load

                kit = kit_as_profile_player(load())
                player = dict(kit.get("player") or {})
                if not gold:
                    gold = int(kit.get("gold") or 0)
                if not name:
                    name = str(kit.get("name") or "")
                if not renown:
                    renown = int(kit.get("renown") or 0)
            except Exception:
                pass

        if not name:
            name = "Player"
        self._char_name = name

        self._gold_label.setText("Money: %d denars" % gold)
        self._name_label.setText(name)
        self._stats.setText(
            "Head Armor: ?\nBody Armor: ?\nLeg Armor: ?\nEncumbrance: ?\nNam: %d" % renown
        )

        self._bag_items = group_inventory(player.get("inventory_items") or [])
        equipped = player.get("equipped_items") or {}
        for slot_id, cell in self._equip_slots.items():
            item = equipped.get(slot_id)
            if item:
                cell.set_item(item, self._icons.pixmap_for(item))
                cell.show()
            else:
                cell.set_item(None, QPixmap())
                cell.hide()

        self._model.load_profile(
            {
                "name": name,
                "gold": gold,
                "renown": renown,
                "module": str(profile.get("module") or "LitdumSrc"),
                "player": {
                    "equipped_items": equipped,
                    "inventory_items": self._bag_items,
                    "face_keys": player.get("face_keys") or [0, 0, 0, 0],
                },
            },
            self._launcher,
            for_inventory=True,
        )

    def _rebuild_bag_grid(self) -> None:
        for cell in self._bag_cells:
            cell.deleteLater()
        self._bag_cells.clear()
        while self._bag_grid.count():
            item = self._bag_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self._bag_items:
            self._bag_host.setFixedSize(1, 1)
            return

        cell = self._bag_cell_side
        for i, item in enumerate(self._bag_items):
            icon_cell = ItemIconCell(self._bag_host)
            icon_cell.setFixedSize(cell, cell)
            icon_cell.set_item(item, self._icons.pixmap_for(item))
            icon_cell.clicked.connect(self._on_item_click)
            row, col = divmod(i, BAG_COLS)
            self._bag_grid.addWidget(icon_cell, row, col)
            self._bag_cells.append(icon_cell)

        rows = (len(self._bag_items) + BAG_COLS - 1) // BAG_COLS
        host_w = BAG_COLS * cell + (BAG_COLS - 1) * BAG_CELL_GAP
        host_h = rows * cell + max(0, rows - 1) * BAG_CELL_GAP
        self._bag_host.setFixedSize(host_w, host_h)

    def _on_item_click(self, item: dict[str, Any]) -> None:
        self._name_label.setText(self._char_name)
        self._stats.setText(format_item_label(item))

    def layout_for(self, widget_w: int, widget_h: int, pixmap: QPixmap | None = None) -> None:
        del pixmap
        if widget_w < 10 or widget_h < 10:
            return
        self._apply_layout_uv(widget_w, widget_h)
        self._sync_bag_from_scroll()
        self._model.raise_()
        self._gold_label.raise_()
        self._bag_scroll.raise_()
        for cell in self._equip_slots.values():
            if cell._item:
                cell.set_item(cell._item, self._icons.pixmap_for(cell._item))
            cell.raise_()
        if self._model.has_mesh():
            self._model._timer.start()

    def eventFilter(self, obj, event):  # noqa: N802
        handled = DraggableLayoutHost.eventFilter(self, obj, event)
        if (
            self.is_edit_mode()
            and getattr(self, "_drag_key", None) == "bag"
            and event.type() in (QEvent.MouseMove, QEvent.MouseButtonRelease)
        ):
            self._sync_bag_from_scroll()
        if (
            self.is_edit_mode()
            and getattr(self, "_drag_key", None) == "model"
            and event.type() == QEvent.MouseButtonRelease
        ):
            self._model._timer.start()
        return handled

    def _sync_bag_from_scroll(self) -> None:
        g = self._bag_scroll.geometry()
        bw, bh = max(1, g.width()), max(1, g.height())
        self._bag_slots.setGeometry(g)
        cell = max(24, (bw - (BAG_COLS - 1) * BAG_CELL_GAP) // BAG_COLS)
        cell = min(
            cell,
            max(24, (bh - (BAG_ROWS_VISIBLE - 1) * BAG_CELL_GAP) // max(1, BAG_ROWS_VISIBLE)),
        )
        self._bag_cell_side = cell
        self._rebuild_bag_grid()

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        if self.is_edit_mode():
            painter = QPainter(self)
            self.paint_edit_overlays(painter)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        parent = self.parent()
        pm = parent.bg._pixmap if parent and hasattr(parent, "bg") else QPixmap()
        self.layout_for(self.width(), self.height(), pm)
