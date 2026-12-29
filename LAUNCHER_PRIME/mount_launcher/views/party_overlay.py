"""Party — Litdum party_window_b + sürükle-bırak UV (layout_uv.json)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QPainter, QPixmap
from PyQt5.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget

from mount_launcher.config import PROFILE_DIR
from mount_launcher.services.warband_font import WarbandLabel
from mount_launcher.styles import qss as styles
from mount_launcher.widgets.drag_layout import DraggableLayoutHost

ROW_PNG = PROFILE_DIR / "party_row_n.png"
OVAL_PNG = PROFILE_DIR / "party_oval.png"
INK = (28, 22, 16)
INK_LIGHT = (236, 226, 200)
FONT_W = 0.55

PARTY_LAYOUT_DEFAULTS = {
    "skills_btn": (0.04961, 0.01029, 0.23925, 0.05),
    "skills_body": (0.04079, 0.08824, 0.2194, 0.07941),
    "skills_foot": (0.04079, 0.61618, 0.23925, 0.05),
    "move_up": (0.44322, 0.58676, 0.11907, 0.05),
    "move_down": (0.44322, 0.64706, 0.11907, 0.05),
    "talk": (0.39912, 0.71912, 0.20948, 0.05147),
    "reset": (0.36825, 0.78971, 0.12459, 0.05),
    "done": (0.51158, 0.78824, 0.12459, 0.05),
    "company_btn": (0.70342, 0.01029, 0.24917, 0.05),
    "company_list": (0.6935, 0.09118, 0.24917, 0.275),
    "prison_btn": (0.70342, 0.61471, 0.24917, 0.05),
    "prison_body": (0.6968, 0.71618, 0.23484, 0.11912),
    "stats": (0.68908, 0.9, 0.25469, 0.07794),
}


@lru_cache(maxsize=4)
def _troop_names(troops_path: str) -> tuple[str, ...]:
    path = Path(troops_path)
    if not path.is_file():
        return ()
    names: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("trp_"):
            continue
        parts = line.split()
        names.append(parts[1].replace("_", " ") if len(parts) > 1 else parts[0])
    return tuple(names)


def resolve_troop_name(troop_id: int, game_executable: str = "") -> str:
    from mount_launcher.services.brf_reader import WORKSHOP_LITDUM
    from mount_launcher.services.warband import find_warband_exe

    candidates: list[Path] = [WORKSHOP_LITDUM / "troops.txt"]
    exe = find_warband_exe(game_executable)
    if exe:
        root = exe.parent
        candidates.append(
            root / "CampaignMP_Phase_Lityum" / "runtime" / "Modules" / "LitdumSrc" / "troops.txt"
        )
        candidates.append(root / "Modules" / "Native" / "troops.txt")
    for path in candidates:
        names = _troop_names(str(path))
        if 0 <= troop_id < len(names):
            return names[troop_id]
    return "Troop %d" % troop_id


class OvalButton(QWidget):
    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._bg = QLabel(self)
        self._bg.setScaledContents(True)
        pm = QPixmap(str(OVAL_PNG)) if OVAL_PNG.is_file() else QPixmap()
        if not pm.isNull():
            self._bg.setPixmap(pm)
        self._text = WarbandLabel(
            text, self, scale=0.22, color=INK, align=Qt.AlignCenter, weight=FONT_W
        )

    def setText(self, text: str) -> None:  # noqa: N802
        self._text.setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._bg.setGeometry(0, 0, self.width(), self.height())
        self._text.setGeometry(10, 1, max(1, self.width() - 20), max(1, self.height() - 2))


class PartyMemberRow(QWidget):
    clicked = pyqtSignal(str, int)

    def __init__(self, title: str, count: int, parent=None):
        super().__init__(parent)
        self._title = title
        self._count = count
        self.setFixedHeight(36)
        self.setCursor(Qt.PointingHandCursor)
        self._bg = QLabel(self)
        self._bg.setScaledContents(True)
        pm = QPixmap(str(ROW_PNG)) if ROW_PNG.is_file() else QPixmap()
        if not pm.isNull():
            self._bg.setPixmap(pm)
        if count > 0:
            label = "%s (%d)" % (title, count)
        else:
            label = "%s (100%%)" % title
        self._text = WarbandLabel(
            label, self, scale=0.23, color=INK, align=Qt.AlignVCenter | Qt.AlignLeft, weight=FONT_W
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._bg.setGeometry(0, 0, self.width(), self.height())
        self._text.setGeometry(28, 3, max(1, self.width() - 46), max(1, self.height() - 6))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self._title, self._count)
        super().mousePressEvent(event)


class PartyOverlay(QWidget, DraggableLayoutHost):
    def __init__(self, launcher, parent=None):
        super().__init__(parent)
        self._launcher = launcher
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setStyleSheet("background: transparent;")
        self._init_drag_layout("party", PARTY_LAYOUT_DEFAULTS)

        self._skills_btn = OvalButton("Party Skills", self)
        self._skills_foot = OvalButton("", self)
        self._skills_name = WarbandLabel(
            "", self, scale=0.24, color=INK, align=Qt.AlignLeft | Qt.AlignTop, weight=FONT_W
        )

        self._move_up = OvalButton("Move Up", self)
        self._move_down = OvalButton("Move Down", self)
        self._talk = OvalButton("Talk", self)
        self._reset = OvalButton("Reset", self)
        self._done = OvalButton("Done", self)

        self._company_btn = OvalButton("Company: 0 / 0", self)
        self._prison_btn = OvalButton("Prisoners: 0 / 0", self)

        self._members_host = QWidget()
        self._members_host.setStyleSheet("background: transparent;")
        self._members_layout = QVBoxLayout(self._members_host)
        self._members_layout.setContentsMargins(0, 2, 0, 2)
        self._members_layout.setSpacing(3)
        self._members_scroll = QScrollArea(self)
        self._members_scroll.setWidget(self._members_host)
        self._members_scroll.setWidgetResizable(True)
        self._members_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._members_scroll.setFrameShape(QScrollArea.NoFrame)
        self._members_scroll.setStyleSheet(styles.inventory_scroll())

        self._prison_msg = WarbandLabel(
            "You need to learn Prisoner Management skill\nin order to take prisoners.",
            self,
            scale=0.20,
            color=INK,
            align=Qt.AlignLeft | Qt.AlignTop,
            weight=FONT_W,
        )

        self._stats = WarbandLabel(
            "",
            self,
            scale=0.24,
            color=INK_LIGHT,
            align=Qt.AlignLeft | Qt.AlignVCenter,
            weight=FONT_W,
            outline=(8, 6, 4),
        )

        self._register_layout("skills_btn", self._skills_btn)
        self._register_layout("skills_body", self._skills_name)
        self._register_layout("skills_foot", self._skills_foot)
        self._register_layout("move_up", self._move_up)
        self._register_layout("move_down", self._move_down)
        self._register_layout("talk", self._talk)
        self._register_layout("reset", self._reset)
        self._register_layout("done", self._done)
        self._register_layout("company_btn", self._company_btn)
        self._register_layout("company_list", self._members_scroll)
        self._register_layout("prison_btn", self._prison_btn)
        self._register_layout("prison_body", self._prison_msg)
        self._register_layout("stats", self._stats)

        self._rows: list[PartyMemberRow] = []
        self.hide()

    def refresh(self) -> None:
        stacks: list[dict[str, Any]] = []
        name = ""
        gold = 0
        try:
            import sys

            poc = Path(__file__).resolve().parents[3] / "CampaignMP_PausePoC"
            if str(poc) not in sys.path:
                sys.path.insert(0, str(poc))
            from character import kit_as_profile_player, load

            kit = kit_as_profile_player(load())
            stacks = list(kit.get("party_stacks") or [])
            name = str(kit.get("name") or "")
            gold = int(kit.get("gold") or 0)
        except Exception:
            profile = self._launcher.profile or {}
            stacks = list(profile.get("party_stacks") or [])
            name = str(profile.get("name") or "")
            gold = int(profile.get("gold") or 0)

        if not name:
            name = str((self._launcher.profile or {}).get("name") or "Player")

        exe = str(self._launcher.cfg.get("game_executable") or "")
        resolved: list[tuple[str, int]] = [(name, 0)]
        troop_total = 0
        for stack in stacks:
            tid = int(stack.get("troop_id") or 0)
            count = max(0, int(stack.get("count") or 0))
            if count <= 0:
                continue
            resolved.append((resolve_troop_name(tid, exe), count))
            troop_total += count
        company = troop_total + 1

        self._skills_name.setText("%s:" % name)
        self._company_btn.setText("Company: %d / %d" % (company, company))
        self._prison_btn.setText("Prisoners: 0 / 0")

        weekly = max(0, troop_total * 35)
        self._stats.setText(
            "Morale: Excellent\nMoney: %d denars\nWeekly cost: %d denars" % (gold, weekly)
        )

        for row in self._rows:
            row.deleteLater()
        self._rows.clear()
        while self._members_layout.count():
            item = self._members_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for title, count in resolved:
            row = PartyMemberRow(title, count, self._members_host)
            self._members_layout.addWidget(row)
            self._rows.append(row)
        self._members_layout.addStretch(1)

    def layout_for(self, widget_w: int, widget_h: int) -> None:
        self._apply_layout_uv(widget_w, widget_h)

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        if self.is_edit_mode():
            painter = QPainter(self)
            self.paint_edit_overlays(painter)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.layout_for(self.width(), self.height())
