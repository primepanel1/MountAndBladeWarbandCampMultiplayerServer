#!/usr/bin/env python3
"""Warband character sheet — PySide6 over character_window parchment."""
from __future__ import annotations

import sys
from pathlib import Path

from character import (
    BASE_ATTR,
    BASE_PROF,
    DEFAULT,
    L1_ATTR_POINTS,
    L1_WEAPON_POINTS,
    ROOT,
    load,
    remaining_points,
    save,
    skill_cap,
)
from start_pause_poc import launch_pause_poc, quit_flag_path

try:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QFont, QPixmap
    from PySide6.QtWidgets import (
        QApplication,
        QButtonGroup,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QMessageBox,
        QPushButton,
        QRadioButton,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )
except ImportError:
    sys.stderr.write("PySide6 yok. Kur: py -3 -m pip install PySide6\n")
    raise

from PIL import Image

WARBAND = ROOT.parent
UI_DIR = ROOT / "ui"
CHAR_PNG = UI_DIR / "character_window.png"
MENU_PNG = UI_DIR / "menu_background.png"
CHAR_DDS = (
    WARBAND / "TexturesHD" / "character_window.dds",
    WARBAND / "Textures" / "character_window.dds",
)
MENU_SRC = (
    WARBAND / "LAUNCHER_PRIME" / "warband_swadian_charge.png",
    WARBAND / "LAUNCHER_PRIME" / "bacground-3.jpeg",
    WARBAND / "LAUNCHER_PRIME" / "bacground-1.jpeg",
    WARBAND / "LAUNCHER_PRIME" / "bacground-2.jpeg",
    WARBAND / "LAUNCHER_PRIME" / "warband_calradia_landscape.png",
    WARBAND / "LAUNCHER_PRIME" / "warband_nord_siege.png",
)

# character_window.dds is 2048x1024. Window is 0.625 scale.
BOOK_W, BOOK_H = 1280, 640
# Flourish bands on the parchment (scaled). Content stays out of these.
# left blue y 624-691, center green y 260-332, right red y 364-470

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

QSS = """
QWidget#root { background: #120e0a; }
QWidget#overlay, QWidget#panel { background: transparent; }
QLabel {
    background: transparent;
    color: #2b1d12;
    font-family: Georgia, "Times New Roman", serif;
}
QLabel#title {
    font-size: 15px;
    font-weight: 600;
    letter-spacing: 1px;
    color: #3a2818;
}
QLabel#points {
    font-size: 12px;
    font-weight: 700;
    color: #3a2818;
}
QLabel#points[over="true"] { color: #8a1818; }
QLabel#ink { font-size: 13px; }
QLabel#value {
    font-size: 13px;
    font-weight: 700;
    min-width: 36px;
    qproperty-alignment: AlignCenter;
}
QLineEdit {
    background: rgba(70, 50, 24, 35);
    color: #2b1d12;
    border: none;
    border-bottom: 1px solid #8a6a32;
    padding: 4px 6px;
    font-family: Georgia, "Times New Roman", serif;
    font-size: 18px;
    font-weight: 600;
    selection-background-color: #8a6a32;
}
QRadioButton {
    background: transparent;
    color: #2b1d12;
    font-family: Georgia, "Times New Roman", serif;
    font-size: 13px;
    spacing: 6px;
}
QRadioButton::indicator {
    width: 12px; height: 12px;
    border: 1px solid #8a6a32;
    border-radius: 6px;
    background: rgba(80, 60, 30, 40);
}
QRadioButton::indicator:checked { background: #c4a24a; }
QPushButton#step {
    background: #3a2a18;
    color: #ead38a;
    border: 1px solid #8a6a32;
    border-radius: 2px;
    font-weight: 700;
    font-size: 12px;
    min-width: 22px;
    max-width: 22px;
    min-height: 22px;
    max-height: 22px;
}
QPushButton#step:hover { background: #5a4020; color: #fff6d0; }
QPushButton#step:disabled { background: #24180e; color: #6a5840; }
QPushButton#game {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #3a2a16, stop:1 #1e140c);
    color: #f0e6d2;
    border: 1px solid #c4a24a;
    border-radius: 2px;
    padding: 7px 16px;
    font-family: Georgia, "Times New Roman", serif;
    font-size: 12px;
    font-weight: 600;
    min-height: 28px;
}
QPushButton#game:hover { color: #fff6d0; border: 1px solid #ead38a; }
QPushButton#game:disabled { color: #8a7a60; border: 1px solid #6a5a32; }
QPushButton#game[accent="true"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #5a4020, stop:1 #2a1c10);
}
QWidget#menu {
    background: transparent;
}
QLabel#logo {
    color: #c4a24a;
    font-size: 28px;
    font-weight: 700;
    letter-spacing: 2px;
    font-family: Georgia, "Times New Roman", serif;
}
QLabel#logoSub {
    color: #8a6a32;
    font-size: 13px;
    letter-spacing: 3px;
}
QPushButton#menuItem {
    background: transparent;
    color: #c45a4a;
    border: none;
    text-align: left;
    font-family: Georgia, "Times New Roman", serif;
    font-size: 20px;
    padding: 8px 4px;
}
QPushButton#menuItem:hover { color: #ffdd00; }
QPushButton#menuItem:pressed { color: #fff6d0; }
"""


def ensure_book_png() -> Path:
    UI_DIR.mkdir(parents=True, exist_ok=True)
    if CHAR_PNG.is_file() and CHAR_PNG.stat().st_size > 1000:
        return CHAR_PNG
    for dds in CHAR_DDS:
        if dds.is_file():
            Image.open(dds).convert("RGBA").save(CHAR_PNG)
            return CHAR_PNG
    raise FileNotFoundError("character_window.dds not found")


def ensure_menu_png() -> Path:
    UI_DIR.mkdir(parents=True, exist_ok=True)
    if MENU_PNG.is_file() and MENU_PNG.stat().st_size > 1000:
        return MENU_PNG
    for src in MENU_SRC:
        if src.is_file():
            Image.open(src).convert("RGBA").save(MENU_PNG)
            return MENU_PNG
    raise FileNotFoundError("menu background not found")


class Stepper(QWidget):
    def __init__(self, lo: int, hi: int, value: int, parent=None, compact: bool = False, on_change=None):
        super().__init__(parent)
        self.setObjectName("panel")
        self.lo = lo
        self.hi = hi
        self._value = int(value)
        self._on_change = on_change
        self._can_plus = None
        self._can_minus = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3 if compact else 4)
        side = 18 if compact else 22
        self.minus = QPushButton("−")
        self.minus.setObjectName("step")
        self.plus = QPushButton("+")
        self.plus.setObjectName("step")
        for b in (self.minus, self.plus):
            b.setFixedSize(side, side)
        self.label = QLabel(str(self._value))
        self.label.setObjectName("value")
        if compact:
            self.label.setStyleSheet("font-size: 11px;")
        self.minus.clicked.connect(lambda: self._nudge(-1))
        self.plus.clicked.connect(lambda: self._nudge(1))
        lay.addWidget(self.minus)
        lay.addWidget(self.label)
        lay.addWidget(self.plus)
        self.setFixedWidth(86 if compact else 92)
        self.setFixedHeight(side + 2)

    def set_gates(self, can_plus, can_minus) -> None:
        self._can_plus = can_plus
        self._can_minus = can_minus

    def value(self) -> int:
        return self._value

    def set_value(self, n: int, notify: bool = False) -> None:
        self._value = max(self.lo, min(self.hi, int(n)))
        self.label.setText(str(self._value))
        if notify and self._on_change:
            self._on_change()

    def refresh_enabled(self) -> None:
        plus_ok = self._value < self.hi and (self._can_plus is None or self._can_plus())
        minus_ok = self._value > self.lo and (self._can_minus is None or self._can_minus())
        self.plus.setEnabled(plus_ok)
        self.minus.setEnabled(minus_ok)

    def _nudge(self, d: int) -> None:
        if d > 0 and self._can_plus and not self._can_plus():
            return
        if d < 0 and self._can_minus and not self._can_minus():
            return
        self.set_value(self._value + d, notify=True)


def _title(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("title")
    return lab


def _ink(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("ink")
    return lab


def _rows(parent: QWidget, items: list[tuple[str, str, Stepper]]) -> None:
    grid = QGridLayout(parent)
    grid.setContentsMargins(8, 4, 8, 4)
    grid.setHorizontalSpacing(8)
    grid.setVerticalSpacing(1 if len(items) > 10 else 4)
    grid.setColumnStretch(0, 1)
    for i, (_key, label, step) in enumerate(items):
        lab = _ink(label)
        lab.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        grid.addWidget(lab, i, 0)
        grid.addWidget(step, i, 1, Qt.AlignRight | Qt.AlignVCenter)


class CharLauncher(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("Mount & Blade: Warband")
        self.setFixedSize(BOOK_W + 40, BOOK_H + 40)
        self._refreshing = False
        data = load()

        bg = QLabel(self)
        pix = QPixmap(str(ensure_book_png())).scaled(
            BOOK_W, BOOK_H, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
        )
        bg.setPixmap(pix)
        bg.setGeometry(20, 20, BOOK_W, BOOK_H)

        overlay = QWidget(self)
        overlay.setObjectName("overlay")
        overlay.setGeometry(20, 20, BOOK_W, BOOK_H)

        self.name = QLineEdit(data["name"])
        self.male = QRadioButton("Male")
        self.female = QRadioButton("Female")
        genders = QButtonGroup(self)
        genders.addButton(self.male)
        genders.addButton(self.female)
        if int(data["gender"]):
            self.female.setChecked(True)
        else:
            self.male.setChecked(True)

        self.attr: dict[str, Stepper] = {}
        self.skill: dict[str, Stepper] = {}
        self.prof: dict[str, Stepper] = {}
        for key, _ in ATTRS:
            self.attr[key] = Stepper(BASE_ATTR, BASE_ATTR + L1_ATTR_POINTS, int(data[key]), overlay, on_change=self._on_change)
        for key, _ in SKILLS:
            self.skill[key] = Stepper(
                0, 10, int(data["skills"].get(key, 0)), overlay, compact=True, on_change=self._on_change
            )
        for key, _ in PROFS:
            self.prof[key] = Stepper(
                BASE_PROF, BASE_PROF + L1_WEAPON_POINTS, int(data["proficiencies"].get(key, BASE_PROF)), overlay, on_change=self._on_change
            )
        self._bind_gates()

        # Left page: identity ABOVE blue flourish (~y 390-432)
        left_top = QWidget(overlay)
        left_top.setObjectName("panel")
        left_top.setGeometry(48, 28, 360, 340)
        lt = QVBoxLayout(left_top)
        lt.setContentsMargins(10, 8, 10, 8)
        lt.addWidget(_title("Name"))
        lt.addWidget(self.name)
        g = QHBoxLayout()
        g.addWidget(self.male)
        g.addWidget(self.female)
        g.addStretch()
        lt.addLayout(g)
        lt.addStretch()

        # Left page: attributes BELOW blue flourish
        left_bot = QWidget(overlay)
        left_bot.setObjectName("panel")
        left_bot.setGeometry(48, 444, 360, 170)
        lb = QVBoxLayout(left_bot)
        lb.setContentsMargins(4, 0, 4, 0)
        lb.setSpacing(0)
        lb.addWidget(_title("Attributes"))
        self.attr_pts = QLabel()
        self.attr_pts.setObjectName("points")
        lb.addWidget(self.attr_pts)
        attr_box = QWidget(left_bot)
        attr_box.setObjectName("panel")
        _rows(attr_box, [(k, lab, self.attr[k]) for k, lab in ATTRS])
        lb.addWidget(attr_box)

        # Center page: skills BELOW green flourish (~y 162-208)
        mid = QWidget(overlay)
        mid.setObjectName("panel")
        mid.setGeometry(430, 214, 400, 400)
        mv = QVBoxLayout(mid)
        mv.setContentsMargins(4, 0, 4, 0)
        mv.setSpacing(0)
        mv.addWidget(_title("Skills"))
        self.skill_pts = QLabel()
        self.skill_pts.setObjectName("points")
        mv.addWidget(self.skill_pts)
        skill_box = QWidget(mid)
        skill_box.setObjectName("panel")
        _rows(skill_box, [(k, lab, self.skill[k]) for k, lab in SKILLS])
        mv.addWidget(skill_box, 1)

        # Right page: proficiencies BELOW red flourish (orig y 364-470 -> scaled ~228-294)
        right_profs = QWidget(overlay)
        right_profs.setObjectName("panel")
        right_profs.setGeometry(860, 308, 390, 230)
        rv = QVBoxLayout(right_profs)
        rv.setContentsMargins(4, 0, 4, 0)
        rv.setSpacing(0)
        rv.addWidget(_title("Proficiencies"))
        self.weap_pts = QLabel()
        self.weap_pts.setObjectName("points")
        rv.addWidget(self.weap_pts)
        prof_box = QWidget(right_profs)
        prof_box.setObjectName("panel")
        _rows(prof_box, [(k, lab, self.prof[k]) for k, lab in PROFS])
        rv.addWidget(prof_box)

        right_bot = QWidget(overlay)
        right_bot.setObjectName("panel")
        right_bot.setGeometry(860, 548, 390, 70)
        hb = QHBoxLayout(right_bot)
        hb.setContentsMargins(4, 8, 4, 8)
        reset = QPushButton("Reset Changes")
        back = QPushButton("Back")
        self.save_btn = QPushButton("Kaydet")
        self.done = QPushButton("Done")
        for b in (back, reset, self.save_btn, self.done):
            b.setObjectName("game")
            b.setCursor(Qt.PointingHandCursor)
        self.done.setProperty("accent", True)
        back.clicked.connect(self._show_menu)
        reset.clicked.connect(self._reset)
        self.save_btn.clicked.connect(self._save)
        self.done.clicked.connect(self._play)
        hb.addWidget(back)
        hb.addWidget(reset)
        hb.addWidget(self.save_btn)
        hb.addStretch()
        hb.addWidget(self.done)
        self._refreshing = False
        self._on_change()
        self._build_menu()
        self._show_menu()

    def _build_menu(self) -> None:
        self.menu_root = QWidget(self)
        self.menu_root.setObjectName("menu")
        self.menu_root.setGeometry(0, 0, BOOK_W + 40, BOOK_H + 40)
        bg = QLabel(self.menu_root)
        pix = QPixmap(str(ensure_menu_png())).scaled(
            BOOK_W + 40, BOOK_H + 40, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation
        )
        bg.setPixmap(pix)
        bg.setGeometry(0, 0, BOOK_W + 40, BOOK_H + 40)
        dim = QWidget(self.menu_root)
        dim.setGeometry(0, 0, BOOK_W + 40, BOOK_H + 40)
        dim.setStyleSheet("background: rgba(8, 6, 4, 90);")
        panel = QWidget(self.menu_root)
        panel.setGeometry(0, 0, BOOK_W + 40, BOOK_H + 40)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(56, 48, 56, 48)
        logo = QLabel("Mount & Blade")
        logo.setObjectName("logo")
        sub = QLabel("WARBAND")
        sub.setObjectName("logoSub")
        lay.addWidget(logo)
        lay.addWidget(sub)
        lay.addSpacing(28)
        items = (
            ("Play Tutorial", self._soon),
            ("Start a New Game", self._show_character),
            ("Load Game", self._soon),
            ("Multiplayer", self._soon),
            ("Custom Battle", self._soon),
            ("Options", self._soon),
            ("Credits", self._credits),
            ("Exit", self.close),
        )
        for label, fn in items:
            btn = QPushButton(label)
            btn.setObjectName("menuItem")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedWidth(320)
            btn.clicked.connect(fn)
            lay.addWidget(btn)
        lay.addStretch()
        self._game_proc = None

    def _show_menu(self) -> None:
        self.menu_root.show()
        self.menu_root.raise_()

    def _show_character(self) -> None:
        self.menu_root.hide()

    def _soon(self) -> None:
        QMessageBox.information(self, "Warband", "Bu menu sonra bizim launcher'dan baglanacak.")

    def _credits(self) -> None:
        QMessageBox.information(self, "Warband", "PausePoC launcher\nMount & Blade: Warband")

    def _bind_gates(self) -> None:
        for key, _ in ATTRS:
            self.attr[key].set_gates(lambda: remaining_points(self._collect())["attr"] > 0, lambda: True)
        for key, _ in SKILLS:
            self.skill[key].set_gates(lambda k=key: self._can_plus_skill(k), lambda: True)
        for key, _ in PROFS:
            self.prof[key].set_gates(lambda: remaining_points(self._collect())["weapon"] > 0, lambda: True)

    def _can_plus_skill(self, key: str) -> bool:
        data = self._collect()
        if remaining_points(data)["skill"] <= 0:
            return False
        attrs = {k: int(data[k]) for k in ("str", "agi", "int", "cha")}
        return self.skill[key].value() < skill_cap(key, attrs)

    def _clamp_skills_to_caps(self) -> None:
        data = self._collect()
        attrs = {k: int(data[k]) for k in ("str", "agi", "int", "cha")}
        for key, _ in SKILLS:
            cap = skill_cap(key, attrs)
            if self.skill[key].value() > cap:
                self.skill[key].set_value(cap)

    def _set_points(self, lab: QLabel, title: str, n: int) -> None:
        lab.setText("%s: %d" % (title, n))
        lab.setProperty("over", "true" if n < 0 else "false")
        lab.style().unpolish(lab)
        lab.style().polish(lab)

    def _on_change(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        try:
            self._clamp_skills_to_caps()
            rem = remaining_points(self._collect())
            self._set_points(self.attr_pts, "Attribute points", rem["attr"])
            self._set_points(self.skill_pts, "Skill points", rem["skill"])
            self._set_points(self.weap_pts, "Weapon points", rem["weapon"])
            legal = rem["attr"] >= 0 and rem["skill"] >= 0 and rem["weapon"] >= 0
            self.save_btn.setEnabled(legal)
            self.done.setEnabled(legal)
            for step in (*self.attr.values(), *self.skill.values(), *self.prof.values()):
                step.refresh_enabled()
        finally:
            self._refreshing = False

    def _collect(self) -> dict:
        return {
            "name": self.name.text(),
            "gender": 1 if self.female.isChecked() else 0,
            "level": 1,
            "str": self.attr["str"].value(),
            "agi": self.attr["agi"].value(),
            "int": self.attr["int"].value(),
            "cha": self.attr["cha"].value(),
            "skills": {k: self.skill[k].value() for k, _ in SKILLS},
            "proficiencies": {k: self.prof[k].value() for k, _ in PROFS},
        }

    def _over_budget(self) -> bool:
        rem = remaining_points(self._collect())
        return rem["attr"] < 0 or rem["skill"] < 0 or rem["weapon"] < 0

    def _save(self) -> None:
        if self._over_budget():
            QMessageBox.warning(self, "Warband", "Puan limiti asildi. Yeni karakter gibi puan dusur.")
            return
        save(self._collect())
        QMessageBox.information(self, "Warband", "Karakter kaydedildi.")

    def _reset(self) -> None:
        data = dict(DEFAULT)
        data["name"] = self.name.text() or data["name"]
        data["gender"] = 1 if self.female.isChecked() else 0
        self.female.setChecked(bool(int(data["gender"])))
        self.male.setChecked(not bool(int(data["gender"])))
        for k, _ in ATTRS:
            self.attr[k].set_value(int(data[k]))
        for k, _ in SKILLS:
            self.skill[k].set_value(0)
        for k, _ in PROFS:
            self.prof[k].set_value(BASE_PROF)
        self._on_change()

    def _play(self) -> None:
        if self._over_budget():
            QMessageBox.warning(self, "Warband", "Puan limiti asildi. Yeni karakter gibi puan dusur.")
            return
        save(self._collect())
        self.hide()
        QApplication.processEvents()
        proc = launch_pause_poc()
        if proc is None:
            self.show()
            QMessageBox.critical(self, "Warband", "WSE2 acilamadi. Once: py -3 build_pause_poc.py")
            return
        self._game_proc = proc
        self._poll_game()

    def _poll_game(self) -> None:
        proc = self._game_proc
        if proc is None:
            return
        flag = quit_flag_path()
        if flag.is_file() and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
        if proc.poll() is None:
            QTimer.singleShot(400, self._poll_game)
            return
        self._game_proc = None
        from start_pause_poc import restore_shared_boot_art
        restore_shared_boot_art()
        self._show_menu()
        self.show()
        self.raise_()
        self.activateWindow()


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont("Georgia", 11))
    app.setStyleSheet(QSS)
    win = CharLauncher()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
