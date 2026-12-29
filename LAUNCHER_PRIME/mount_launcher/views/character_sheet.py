"""Litdum karakter ekranı — oyun skill/attr/prof düzeni."""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QPainter, QPixmap
from PyQt5.QtWidgets import (
    QFrame,
    QGraphicsProxyWidget,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from mount_launcher.config import PROFILE_DIR, save_profile
from mount_launcher.services.warband_font import WarbandLabel
from mount_launcher.widgets.drag_layout import DraggableLayoutHost

BOOK_W, BOOK_H = 1200, 900
# character_window.dds 2048×1024 — süs bantları (UV → BOOK)
ATTR_TITLE_Y = 540
ATTR_LIST_Y = 630
SKILL_TITLE_Y = 228
SKILL_LIST_Y = 312
PROF_TITLE_Y = 330
PROF_LIST_Y = 430

def _px(*xywh: float) -> tuple[float, float, float, float]:
    """BOOK piksel → UV 0-1."""
    x, y, w, h = xywh
    return (x / BOOK_W, y / BOOK_H, w / BOOK_W, h / BOOK_H)


CHARACTER_LAYOUT_DEFAULTS = {
    "name_bg": _px(380, 18, 440, 44),
    "name": _px(400, 22, 400, 36),
    "meta": _px(430, 78, 340, 110),
    "panel_attr": _px(55, ATTR_TITLE_Y, 340, BOOK_H - ATTR_TITLE_Y - 40),
    "panel_skills": _px(405, SKILL_TITLE_Y, 385, BOOK_H - SKILL_TITLE_Y - 50),
    "panel_profs": _px(815, PROF_TITLE_Y, 350, BOOK_H - PROF_TITLE_Y - 40),
    "done_bg": _px(900, 820, 220, 44),
    "done": _px(910, 824, 200, 36),
}
INK = (26, 20, 16)
INK_ATTR = (26, 40, 70)
INK_SKILL = (26, 70, 40)
INK_PROF = (90, 24, 32)
ATTRS = (("str", "STR"), ("agi", "AGI"), ("int", "INT"), ("cha", "CHA"))
SKILLS = (
    ("ironflesh", "Ironflesh"),
    ("power_strike", "Power Strike"),
    ("power_throw", "Power Throw"),
    ("power_draw", "Power Draw"),
    ("weapon_master", "Weapon Master"),
    ("shield", "Shield"),
    ("athletics", "Athletics"),
    ("riding", "Riding"),
    ("horse_archery", "Horse Archery"),
    ("looting", "Looting"),
    ("trainer", "Trainer"),
    ("tracking", "Tracking"),
    ("tactics", "Tactics"),
    ("pathfinding", "Path-finding"),
    ("spotting", "Spotting"),
    ("inventory_management", "Inventory Management"),
    ("wound_treatment", "Wound Treatment"),
    ("surgery", "Surgery"),
    ("first_aid", "First Aid"),
    ("engineer", "Engineer"),
    ("persuasion", "Persuasion"),
    ("prisoner_management", "Prisoner Management"),
    ("leadership", "Leadership"),
    ("trade", "Trade"),
)
PROFS = (
    ("one_handed", "One Handed Weapons"),
    ("two_handed", "Two Handed Weapons"),
    ("polearms", "Polearms"),
    ("archery", "Archery"),
    ("crossbows", "Crossbows"),
    ("throwing", "Throwing"),
)

SHEET_QSS = """
QWidget#charInner { background: #0a0806; }
QWidget#overlay, QWidget#panel { background: transparent; }
QLabel {
    background: transparent;
}
QLineEdit#nameEdit {
    background: transparent;
    color: #1a1410;
    border: none;
    font-family: "Book Antiqua", Georgia, serif;
    font-size: 15px;
    font-weight: 700;
    qproperty-alignment: AlignCenter;
}
QPushButton#plus {
    background: #6a6a70;
    color: #111;
    border: 1px solid #3a3a40;
    border-radius: 2px;
    font-weight: 800;
    font-size: 12px;
    min-width: 18px; max-width: 18px;
    min-height: 18px; max-height: 18px;
    padding: 0;
}
QPushButton#plus:hover { background: #8a8a90; }
QPushButton#plus:disabled { background: #3a3a40; color: #666; }
"""

OVAL_PNG = PROFILE_DIR / "party_oval.png"


def _poc_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "CampaignMP_PausePoC"


def _ensure_poc() -> Path:
    root = _poc_dir()
    path = str(root)
    if path not in sys.path:
        sys.path.insert(0, path)
    return root


def ensure_book_png() -> Path:
    from PIL import Image

    root = _ensure_poc()
    ui_dir = root / "ui"
    ui_dir.mkdir(parents=True, exist_ok=True)
    png = ui_dir / "character_window.png"
    warband = root.parent
    from ..services.brf_reader import WORKSHOP_LITDUM

    litdum_dds = WORKSHOP_LITDUM / "Textures" / "character_window.dds"
    prime_png = warband / "LAUNCHER_PRIME" / "profile" / "character_window_litdum.png"
    for src in (prime_png, litdum_dds):
        if not src.is_file():
            continue
        try:
            if src.suffix.lower() == ".png":
                Image.open(src).convert("RGBA").save(png)
            else:
                from mount_launcher.services.mesh_renderer import _load_dds_rgba

                arr = _load_dds_rgba(src)
                if arr is not None:
                    Image.fromarray(arr, "RGBA").save(png)
            if png.is_file() and png.stat().st_size > 1000:
                return png
        except Exception:
            continue
    if png.is_file() and png.stat().st_size > 1000:
        return png
    for dds in (
        warband / "TexturesHD" / "character_window.dds",
        warband / "Textures" / "character_window.dds",
    ):
        if dds.is_file():
            Image.open(dds).convert("RGBA").save(png)
            return png
    raise FileNotFoundError("character_window.dds not found")


class PlusStepper(QWidget):
    def __init__(self, lo: int, hi: int, value: int, parent=None, on_change=None, ink: str = "inkAttr"):
        super().__init__(parent)
        self.setObjectName("panel")
        self.lo = lo
        self.hi = hi
        self._value = int(value)
        self._on_change = on_change
        self._can_plus = None
        color = {"inkAttr": INK_ATTR, "inkSkill": INK_SKILL, "inkProf": INK_PROF}.get(ink, INK)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.label = WarbandLabel(
            str(self._value), self, scale=0.22, color=color, align=Qt.AlignRight | Qt.AlignVCenter
        )
        self.label.setFixedWidth(36)
        self.plus = QPushButton("+")
        self.plus.setObjectName("plus")
        self.plus.setCursor(Qt.PointingHandCursor)
        self.plus.clicked.connect(lambda: self._nudge(1))
        lay.addWidget(self.label)
        lay.addWidget(self.plus)
        self.setFixedHeight(22)

    def set_gates(self, can_plus, can_minus=None) -> None:
        del can_minus
        self._can_plus = can_plus

    def value(self) -> int:
        return self._value

    def set_value(self, n: int, notify: bool = False) -> None:
        self._value = max(self.lo, min(self.hi, int(n)))
        self.label.setText(str(self._value))
        if notify and self._on_change:
            self._on_change()

    def refresh_enabled(self) -> None:
        ok = self._value < self.hi and (self._can_plus is None or self._can_plus())
        self.plus.setEnabled(ok)

    def _nudge(self, d: int) -> None:
        if d > 0 and self._can_plus and not self._can_plus():
            return
        self.set_value(self._value + d, notify=True)


def _rows(parent: QWidget, items: list, ink: str, tight: bool = False, label_w: int = 160) -> None:
    color = {"inkAttr": INK_ATTR, "inkSkill": INK_SKILL, "inkProf": INK_PROF}.get(ink, INK)
    scale = 0.22 if tight else 0.24
    grid = QGridLayout(parent)
    grid.setContentsMargins(2, 2, 2, 2)
    grid.setHorizontalSpacing(8)
    grid.setVerticalSpacing(0 if tight else 2)
    grid.setColumnStretch(0, 0)
    grid.setColumnStretch(1, 0)
    grid.setColumnStretch(2, 1)
    for i, (_key, label, step) in enumerate(items):
        lab = WarbandLabel(
            label, parent, scale=scale, color=color, align=Qt.AlignVCenter | Qt.AlignLeft
        )
        lab.setFixedWidth(label_w)
        grid.addWidget(lab, i, 0)
        grid.addWidget(step, i, 1, Qt.AlignLeft | Qt.AlignVCenter)
        spacer = QWidget(parent)
        spacer.setObjectName("panel")
        grid.addWidget(spacer, i, 2)


class CharacterSheetInner(QWidget, DraggableLayoutHost):
    def __init__(self, overlay: "CharacterSheetOverlay"):
        super().__init__()
        self.setObjectName("charInner")
        self.setFixedSize(BOOK_W, BOOK_H)
        self.setStyleSheet(SHEET_QSS)
        self._overlay = overlay
        self._refreshing = False
        self._gender = 0
        self._init_drag_layout("character", CHARACTER_LAYOUT_DEFAULTS)
        _ensure_poc()
        from character import (
            BASE_ATTR,
            BASE_PROF,
            DEFAULT,
            L1_ATTR_POINTS,
            L1_WEAPON_POINTS,
            load,
            remaining_points,
            skill_cap,
        )

        self._BASE_ATTR = BASE_ATTR
        self._BASE_PROF = BASE_PROF
        self._DEFAULT = DEFAULT
        self._load = load
        self._remaining_points = remaining_points
        self._skill_cap = skill_cap
        data = load()
        profile_name = (overlay._launcher.profile.get("name") or "").strip()
        if profile_name and str(data.get("name") or "") in ("", "Test"):
            data["name"] = profile_name
        self._gender = 1 if int(data.get("gender") or 0) else 0

        bg = QLabel(self)
        pix = QPixmap(str(ensure_book_png())).scaled(
            BOOK_W, BOOK_H, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
        )
        bg.setPixmap(pix)
        bg.setGeometry(0, 0, BOOK_W, BOOK_H)

        overlay_w = QWidget(self)
        overlay_w.setObjectName("overlay")
        overlay_w.setGeometry(0, 0, BOOK_W, BOOK_H)

        # Üst isim bandı (oyun oval)
        self._name_bg = QLabel(overlay_w)
        self._name_bg.setScaledContents(True)
        if OVAL_PNG.is_file():
            self._name_bg.setPixmap(QPixmap(str(OVAL_PNG)))
        self.name = QLineEdit(data["name"], overlay_w)
        self.name.setObjectName("nameEdit")
        self.name.setAlignment(Qt.AlignCenter)

        # Orta üst meta
        self._meta = WarbandLabel(
            "", overlay_w, scale=0.24, color=INK, align=Qt.AlignLeft | Qt.AlignTop
        )

        self.attr = {}
        self.skill = {}
        self.prof = {}
        for key, _ in ATTRS:
            self.attr[key] = PlusStepper(
                BASE_ATTR,
                BASE_ATTR + L1_ATTR_POINTS,
                int(data[key]),
                overlay_w,
                on_change=self._on_change,
                ink="inkAttr",
            )
        for key, _ in SKILLS:
            self.skill[key] = PlusStepper(
                0,
                10,
                int(data["skills"].get(key, 0)),
                overlay_w,
                on_change=self._on_change,
                ink="inkSkill",
            )
        for key, _ in PROFS:
            self.prof[key] = PlusStepper(
                BASE_PROF,
                BASE_PROF + L1_WEAPON_POINTS,
                int(data["proficiencies"].get(key, BASE_PROF)),
                overlay_w,
                on_change=self._on_change,
                ink="inkProf",
            )
        self._bind_gates()

        # Attributes — mavi süsün ALTINDA (kayma yok)
        left = QWidget(overlay_w)
        left.setObjectName("panel")
        self._panel_attr = left
        lv = QVBoxLayout(left)
        lv.setContentsMargins(6, 0, 6, 4)
        lv.setSpacing(2)
        t = WarbandLabel("Attributes", left, scale=0.26, color=INK_ATTR, align=Qt.AlignLeft)
        t.setFixedHeight(28)
        lv.addWidget(t)
        lv.addSpacing(max(0, ATTR_LIST_Y - ATTR_TITLE_Y - 28))
        box = QWidget(left)
        box.setObjectName("panel")
        _rows(box, [(k, lab, self.attr[k]) for k, lab in ATTRS], "inkAttr", label_w=70)
        lv.addWidget(box)
        lv.addStretch(1)
        self.attr_pts = WarbandLabel("", left, scale=0.22, color=INK_ATTR, align=Qt.AlignLeft)
        lv.addWidget(self.attr_pts)

        # Skills — yeşil süsün ALTINDA
        mid = QWidget(overlay_w)
        mid.setObjectName("panel")
        self._panel_skills = mid
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(4, 0, 4, 4)
        mv.setSpacing(1)
        t2 = WarbandLabel("Skills", mid, scale=0.26, color=INK_SKILL, align=Qt.AlignLeft)
        t2.setFixedHeight(26)
        mv.addWidget(t2)
        mv.addSpacing(max(0, SKILL_LIST_Y - SKILL_TITLE_Y - 26))
        sbox = QWidget(mid)
        sbox.setObjectName("panel")
        _rows(sbox, [(k, lab, self.skill[k]) for k, lab in SKILLS], "inkSkill", tight=True, label_w=175)
        mv.addWidget(sbox, 1)
        self.skill_pts = WarbandLabel("", mid, scale=0.22, color=INK_SKILL, align=Qt.AlignLeft)
        mv.addWidget(self.skill_pts)

        # Proficiencies — kırmızı süsün ALTINDA
        right = QWidget(overlay_w)
        right.setObjectName("panel")
        self._panel_profs = right
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 0, 6, 4)
        rv.setSpacing(2)
        t3 = WarbandLabel("Proficiencies", right, scale=0.26, color=INK_PROF, align=Qt.AlignLeft)
        t3.setFixedHeight(26)
        rv.addWidget(t3)
        rv.addSpacing(max(0, PROF_LIST_Y - PROF_TITLE_Y - 26))
        pbox = QWidget(right)
        pbox.setObjectName("panel")
        _rows(pbox, [(k, lab, self.prof[k]) for k, lab in PROFS], "inkProf", label_w=170)
        rv.addWidget(pbox)
        rv.addStretch(1)
        self.weap_pts = WarbandLabel("", right, scale=0.22, color=INK_PROF, align=Qt.AlignLeft)
        rv.addWidget(self.weap_pts)

        # Done oval
        self._done_bg = QLabel(overlay_w)
        self._done_bg.setScaledContents(True)
        if OVAL_PNG.is_file():
            self._done_bg.setPixmap(QPixmap(str(OVAL_PNG)))
        self.done = QPushButton("Done", overlay_w)
        self.done.setCursor(Qt.PointingHandCursor)
        self.done.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: rgba(0,0,0,0); }"
        )
        self._done_label = WarbandLabel(
            "Done", overlay_w, scale=0.28, color=INK, align=Qt.AlignCenter
        )
        self._done_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.done.clicked.connect(self._play)
        self.save_btn = self.done  # _on_change uyumu
        self._overlay_w = overlay_w

        self._register_layout("name_bg", self._name_bg)
        self._register_layout("name", self.name)
        self._register_layout("meta", self._meta)
        self._register_layout("panel_attr", self._panel_attr)
        self._register_layout("panel_skills", self._panel_skills)
        self._register_layout("panel_profs", self._panel_profs)
        self._register_layout("done_bg", self._done_bg)
        self._register_layout("done", self.done)
        self._apply_char_layout()
        self._on_change()

    def _apply_char_layout(self) -> None:
        self._apply_layout_uv(BOOK_W, BOOK_H)
        self._done_label.setGeometry(self.done.geometry())

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        if self.is_edit_mode():
            painter = QPainter(self)
            self.paint_edit_overlays(painter)

    def eventFilter(self, obj, event):  # noqa: N802
        from PyQt5.QtCore import QEvent

        handled = DraggableLayoutHost.eventFilter(self, obj, event)
        if (
            self.is_edit_mode()
            and event.type() in (QEvent.MouseMove, QEvent.MouseButtonRelease)
        ):
            self._done_label.setGeometry(self.done.geometry())
            self.update()
        return handled

    def _bind_gates(self) -> None:

        for key, _ in ATTRS:
            self.attr[key].set_gates(lambda: self._remaining_points(self._collect())["attr"] > 0)
        for key, _ in SKILLS:
            self.skill[key].set_gates(lambda k=key: self._can_plus_skill(k))
        for key, _ in PROFS:
            self.prof[key].set_gates(lambda: self._remaining_points(self._collect())["weapon"] > 0)

    def _can_plus_skill(self, key: str) -> bool:
        data = self._collect()
        if self._remaining_points(data)["skill"] <= 0:
            return False
        attrs = {k: int(data[k]) for k in ("str", "agi", "int", "cha")}
        return self.skill[key].value() < self._skill_cap(key, attrs)

    def _clamp_skills_to_caps(self) -> None:
        data = self._collect()
        attrs = {k: int(data[k]) for k in ("str", "agi", "int", "cha")}
        for key, _ in SKILLS:
            cap = self._skill_cap(key, attrs)
            if self.skill[key].value() > cap:
                self.skill[key].set_value(cap)

    def _set_points(self, lab: WarbandLabel, title: str, n: int, ok_color: tuple[int, int, int]) -> None:
        lab.set_color((138, 24, 24) if n < 0 else ok_color)
        lab.setText("%s: %d" % (title, n))

    def _on_change(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            self._clamp_skills_to_caps()
            rem = self._remaining_points(self._collect())
            self._set_points(self.attr_pts, "Attribute points", rem["attr"], INK_ATTR)
            self._set_points(self.skill_pts, "Skill points", rem["skill"], INK_SKILL)
            self._set_points(self.weap_pts, "Weapon points", rem["weapon"], INK_PROF)
            hp = 35 + int(self.attr["str"].value())
            self._meta.setText(
                "Level: 1\nHealth: %d/%d\nExperience: 0\nNext level at: 600" % (hp, hp)
            )
            legal = rem["attr"] >= 0 and rem["skill"] >= 0 and rem["weapon"] >= 0
            self.done.setEnabled(legal)
            for step in (*self.attr.values(), *self.skill.values(), *self.prof.values()):
                step.refresh_enabled()
        finally:
            self._refreshing = False

    def _collect(self) -> dict:
        return {
            "name": self.name.text(),
            "gender": self._gender,
            "level": 1,
            "str": self.attr["str"].value(),
            "agi": self.attr["agi"].value(),
            "int": self.attr["int"].value(),
            "cha": self.attr["cha"].value(),
            "skills": {k: self.skill[k].value() for k, _ in SKILLS},
            "proficiencies": {k: self.prof[k].value() for k, _ in PROFS},
        }

    def _over_budget(self) -> bool:
        rem = self._remaining_points(self._collect())
        return rem["attr"] < 0 or rem["skill"] < 0 or rem["weapon"] < 0

    def save_for_launch(self) -> bool:
        if self._over_budget():
            QMessageBox.warning(
                self,
                "Karakter",
                "Puan limiti asildi. Yeni karakter gibi puan dusur.",
            )
            return False
        _ensure_poc()
        from character import save

        data = save(self._collect())
        launcher = self._overlay._launcher
        launcher.profile["name"] = data["name"]
        save_profile(launcher.profile)
        return True

    def _play(self) -> None:
        if self.save_for_launch():
            self._overlay._launcher._launch_warband()

    def reload(self) -> None:
        data = self._load()
        profile_name = (self._overlay._launcher.profile.get("name") or "").strip()
        if profile_name and str(data.get("name") or "") in ("", "Test"):
            data["name"] = profile_name
        self.name.setText(data["name"])
        self._gender = 1 if int(data.get("gender") or 0) else 0
        for k, _ in ATTRS:
            self.attr[k].set_value(int(data[k]))
        for k, _ in SKILLS:
            self.skill[k].set_value(int(data["skills"].get(k, 0)))
        for k, _ in PROFS:
            self.prof[k].set_value(int(data["proficiencies"].get(k, self._BASE_PROF)))
        self._on_change()


class CharacterSheetOverlay(QWidget):
    def __init__(self, launcher, parent=None):
        super().__init__(parent)
        self._launcher = launcher
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("background: #0a0806;")
        self._inner = CharacterSheetInner(self)
        self._scene = QGraphicsScene(self)
        self._proxy: QGraphicsProxyWidget = self._scene.addWidget(self._inner)
        self._view = QGraphicsView(self._scene, self)
        self._view.setFrameShape(QFrame.NoFrame)
        self._view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._view.setAlignment(Qt.AlignCenter)
        self._view.setStyleSheet("background: #0a0806; border: none;")
        self._view.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

    def set_edit_mode(self, on: bool) -> None:
        self._inner.set_edit_mode(on)

    def is_edit_mode(self) -> bool:
        return self._inner.is_edit_mode()

    def save_layout_uv(self) -> str:
        return self._inner.save_layout_uv()

    def save_for_launch(self) -> bool:
        return self._inner.save_for_launch()

    def reload(self) -> None:
        self._inner.reload()

    def _fit(self) -> None:
        if self.width() < 10 or self.height() < 10:
            return
        self._view.setGeometry(self.rect())
        # Yan boşluk yok — mid alanı doldur
        self._view.fitInView(self._proxy, Qt.IgnoreAspectRatio)

    def showEvent(self, event):
        super().showEvent(event)
        self._fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()
