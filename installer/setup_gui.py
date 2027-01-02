#!/usr/bin/env python3
"""The setup window. It lies in the unpacked setup file, copies the program to
the chosen folder and runs installer/install.py there.

It looks like the launcher (launcher_new/ui/index.html): change both together.
fonts/ holds the launcher's fonts in the three weights used here, because Qt 5
cannot set the weight of a variable font."""
from __future__ import annotations

import ctypes
import hashlib
import json
import locale
import os
import shutil
import sys
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAYLOAD = HERE.parent
sys.path[:0] = [str(HERE), str(PAYLOAD / "tools"), str(PAYLOAD / "server/campaign" / "external_controller")]

from PyQt5.QtCore import (QPointF, QProcess, QProcessEnvironment, QRectF, Qt, QThread, QTimer,  # noqa: E402
                          QVariantAnimation)
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPen  # noqa: E402
from PyQt5.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,  # noqa: E402
                             QPlainTextEdit, QPushButton, QRadioButton, QSizePolicy, QStackedWidget, QVBoxLayout,
                             QWidget)

import steam  # noqa: E402
from wor_version import VERSION  # noqa: E402

WSE2_SHA256 = "2fca0da4928e97ac241ea15d6667155823995fb774ee977907387c6242ed05da"
WSE2_PAGE = "https://forums.taleworlds.com/index.php/topic,384882.0.html"
NEED_GB = 5
TURKISH = (locale.getdefaultlocale()[0] or "").lower().startswith("tr")

WIDTH, HEIGHT = 900, 680
INK, INK_SOFT, PAGE, LIGHT, DARK = "#201C18", "#342E28", "#EBE3CE", "#F7F1E3", "#D9C8AA"
BRONZE, OLIVE, TAUPE, LINE, SAGE, TERRACOTTA = "#8C7A5B", "#665A44", "#A79B86", "#C2B299", "#71765C", "#9E4A37"
TEXT, TITLE = "Manrope WoR", "Cinzel WoR"
STYLE = """
QWidget#window { background: %(PAGE)s; border: 1px solid %(BRONZE)s; }
QLabel { background: transparent; }
QPushButton { color: %(INK)s; background: transparent; border: 1px solid %(BRONZE)s; border-radius: 4px;
              padding: 0 16px; min-height: 38px; }
QPushButton:hover { background: %(LIGHT)s; } QPushButton:focus { border: 2px solid %(OLIVE)s; }
QPushButton#big { color: %(LIGHT)s; background: %(INK)s; border: 0; padding: 0 22px; min-width: 76px; min-height: 48px; }
QPushButton#big:hover { background: %(INK_SOFT)s; } QPushButton#big:disabled { background: %(TAUPE)s; }
QPushButton#big:focus { border: 2px solid %(BRONZE)s; }
QPushButton#dot { background: %(LIGHT)s; border-radius: 18px; padding: 0; min-height: 34px; min-width: 34px; }
QPushButton#dot:hover { background: %(DARK)s; }
QPushButton#link { color: %(OLIVE)s; border: 0; padding: 0; min-height: 48px; text-align: left; }
QPushButton#link:hover, QPushButton#link:focus { color: %(INK)s; background: transparent; text-decoration: underline; }
QRadioButton { color: %(TAUPE)s; background: transparent; spacing: 0; padding: 6px 0 8px 0; border: 0;
               border-bottom: 2px solid transparent; }
QRadioButton::indicator { width: 0; height: 0; } QRadioButton:hover { color: %(OLIVE)s; }
QRadioButton:checked { color: %(INK)s; border-bottom-color: %(BRONZE)s; } QRadioButton:focus { color: %(OLIVE)s; }
QFrame#box { background: %(DARK)s; border: 1px solid %(LINE)s; border-radius: 4px; }
QFrame#line { background: %(LINE)s; border: 0; }
QLineEdit { color: %(INK)s; background: %(DARK)s; border: 0; border-bottom: 1px solid %(BRONZE)s; padding: 0 14px;
            border-top-left-radius: 4px; border-top-right-radius: 4px; min-height: 53px;
            selection-background-color: %(BRONZE)s; }
QLineEdit:focus { background: %(LIGHT)s; border-bottom-color: %(OLIVE)s; }
QPlainTextEdit { color: %(INK_SOFT)s; background: %(DARK)s; border: 1px solid %(LINE)s; border-radius: 4px; padding: 6px 8px;
                 selection-background-color: %(BRONZE)s; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }
QScrollBar::handle:vertical { background: %(TAUPE)s; border-radius: 4px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; }
QToolTip { color: %(INK)s; background: %(LIGHT)s; border: 1px solid %(BRONZE)s; }
""" % globals()

def t(tr: str, en: str) -> str:
    return tr if TURKISH else en


# What the window shows of install.py's "=== " lines: the line's beginning -> a step.
COPY = ("", t("Dosyalar kopyalanıyor", "Copying files"))
INSTALL = (
    (("New folder names", "Unpacking WSE2", "Decompiling the Workshop mod", "Reading Native item ids"),
     t("WSE2 ve mod açılıyor", "Unpacking WSE2 and the mod")),
    (("Applying our patches", "Preparing the WSE2 runtimes"),
     t("Oyun dosyaları hazırlanıyor", "Preparing the game files")),
    (("Compiling ", "Building "), t("Modüller derleniyor", "Compiling the modules")),
    (("Texts and pictures",), t("Yazılar ve resimler ekleniyor", "Adding texts and pictures")),
    (("Setting up the world host",), t("Dünya hazırlanıyor", "Preparing the world")),
    (("Finishing",), t("Kısayollar oluşturuluyor", "Making the shortcuts")))


def steps_for(role: str) -> list[tuple]:
    return [COPY] + [s for s in INSTALL if role == "server" or s[0][0] != "Setting up the world host"]


def is_wse2(path: Path) -> bool:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest() == WSE2_SHA256
    except OSError:
        return False


def folder_problem(folder: Path, role: str) -> str:
    """Why this folder cannot be used, "" if it can."""
    if not folder.is_absolute() or folder.parent == folder:
        return t("Bir klasör seç.", "Choose a folder.")
    if not str(folder).isascii():
        return t("Klasör yolunda Türkçe karakter olmasın; oyun böyle yolları açamıyor.",
                 "Use a path with plain English letters only; the game cannot open others.")
    if folder.is_dir() and any(folder.iterdir()):
        try:
            old = json.loads((folder / "install.json").read_text(encoding="utf-8")).get("role")
        except (OSError, ValueError):
            return t("Bu klasör boş değil. Boş veya yeni bir klasör seç.",
                     "This folder is not empty. Choose an empty or a new one.")
        if old != role:
            return t("Bu klasörde öteki kurulum var. Başka klasör seç.",
                     "The other installation is in this folder. Choose another one.")
        return ""
    drive = folder
    while not drive.exists() and drive.parent != drive:
        drive = drive.parent
    try:
        free = shutil.disk_usage(drive).free
    except OSError:
        return t("Bu sürücüye ulaşılamıyor.", "This drive cannot be reached.")
    return "" if free > NEED_GB << 30 else t("En az %d GB boş yer gerekli.", "At least %d GB must be free.") % NEED_GB


class Copy(QThread):
    def __init__(self, target: Path, parent=None) -> None:
        super().__init__(parent)
        self.target, self.error = target, ""

    def run(self) -> None:
        try:
            shutil.copytree(PAYLOAD, self.target, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
        except (OSError, shutil.Error) as exc:
            self.error = str(exc)[:600]


def font(px: float, bold: bool = False, spacing: float = 0, family: str = TEXT) -> QFont:
    f = QFont(family)
    f.setPixelSize(int(px))
    f.setBold(bold)
    f.setLetterSpacing(QFont.AbsoluteSpacing, spacing * px)
    f.setHintingPreference(QFont.PreferNoHinting)       # with it letters stand on whole pixels: "say fası"
    return f


def label(text: str = "", px: float = 14, colour: str = INK, bold: bool = False, spacing: float = 0,
          family: str = TEXT, wrap: bool = False) -> QLabel:
    w = QLabel(text)
    w.setFont(font(px, bold, spacing, family))
    w.setStyleSheet("color: " + colour)
    w.setWordWrap(wrap)
    return w


def line() -> QFrame:
    w = QFrame(objectName="line")
    w.setFixedHeight(1)
    return w


def column(*parts, parent: QWidget = None) -> QVBoxLayout:
    """Widgets and layouts below each other; a number is a gap, None takes the room that is left."""
    lay = QVBoxLayout(parent) if parent else QVBoxLayout()
    fill(lay, parts)
    return lay


def row(*parts, parent: QWidget = None) -> QHBoxLayout:
    lay = QHBoxLayout(parent) if parent else QHBoxLayout()
    fill(lay, parts)
    return lay


def fill(lay, parts) -> None:
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    for p in parts:
        if p is None:
            lay.addStretch(1)
        elif isinstance(p, int):
            lay.addSpacing(p)
        elif isinstance(p, QWidget):
            lay.addWidget(p)
        else:
            lay.addLayout(p)


class PathLabel(QLabel):
    """One line that loses its middle, not its end, when it is too long."""

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text if self.fontMetrics().horizontalAdvance(text) > self.width() else "")

    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        size.setWidth(40)
        return size

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), Qt.AlignVCenter, self.fontMetrics().elidedText(self.text(), Qt.ElideMiddle, self.width()))


class Mark(QWidget):
    """The sign in front of a line: round for what is needed, a diamond for a step."""

    def __init__(self, diamond: bool = False) -> None:
        super().__init__()
        self.setFixedSize(17, 17)
        self.diamond, self.edge, self.inside = diamond, TAUPE, ""
        self.turn = QVariantAnimation(self, startValue=0.0, endValue=360.0, duration=1600, loopCount=-1)
        self.turn.valueChanged.connect(lambda _: self.update())

    def show_as(self, edge: str, inside: str = "", turning: bool = False) -> None:
        self.edge, self.inside = edge, inside
        self.turn.start() if turning else self.turn.stop()
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(self.edge), 1))
        p.setBrush(QColor(self.inside) if self.inside else Qt.NoBrush)
        p.translate(8.5, 8.5)
        if self.diamond:
            moving = self.turn.state() == QVariantAnimation.Running
            p.rotate(45 + (self.turn.currentValue() if moving else 0))
            p.drawRect(QRectF(-5, -5, 10, 10))
        else:
            p.drawEllipse(QPointF(0, 0), 4.2, 4.2)


class Tabs(QWidget):
    def paintEvent(self, _event) -> None:
        QPainter(self).fillRect(0, self.height() - 1, self.width(), 1, QColor(LINE))


class Dot(QPushButton):
    """A round button of the window itself, drawn like the launcher's."""

    def __init__(self, name: str, lines: tuple) -> None:
        super().__init__(objectName="dot", toolTip=name, accessibleName=name)
        self.lines = lines
        self.setFixedSize(36, 36)
        self.setFocusPolicy(Qt.TabFocus)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(INK_SOFT if self.isEnabled() else TAUPE), 1.2, Qt.SolidLine, Qt.RoundCap))
        for x1, y1, x2, y2 in self.lines:
            p.drawLine(QPointF(18 + x1, 18 + y1), QPointF(18 + x2, 18 + y2))


class Window(QWidget):
    def __init__(self) -> None:
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowSystemMenuHint
                         | Qt.WindowMinimizeButtonHint)
        self.game = self.mod = self.zip = None
        self.picked_game = None
        self.copy = self.process = None
        self.done = False
        self.steps, self.at = [], -1
        self.setObjectName("window")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setWindowTitle("War Of Realms %s" % VERSION)
        self.setWindowIcon(QIcon(str(PAYLOAD / "launcher" / "launcher.ico")))
        self.setStyleSheet(STYLE)
        self.setFont(font(14))
        self.setFixedSize(WIDTH, HEIGHT)

        small = Dot(t("Küçült", "Minimize"), ((-4.5, 0, 4.5, 0),))
        small.clicked.connect(self.showMinimized)
        self.shut = Dot(t("Kapat", "Close"), ((-3.8, -3.8, 3.8, 3.8), (3.8, -3.8, -3.8, 3.8)))
        self.shut.clicked.connect(self.close)
        title = label("WAR OF REALMS", 28, spacing=.12, family=TITLE)
        title.setAlignment(Qt.AlignCenter)
        self.pages = QStackedWidget()
        self.pages.addWidget(self.make_form())
        self.pages.addWidget(self.make_work())
        self.state = label(px=12, colour=TAUPE)
        column(row(label(t("Kurulum", "Setup"), 12, OLIVE), None, small, 8, self.shut), 14, title, self.pages, 12,
               row(self.state, None, label(t("Sürüm ", "Version ") + VERSION, 12, TAUPE)),
               parent=self).setContentsMargins(56, 32, 56, 24)

        self.player.toggled.connect(self.role_changed)
        self.folder.textChanged.connect(self.check)
        self.timer = QTimer(self)               # Steam may still be downloading
        self.timer.timeout.connect(self.look)
        self.timer.start(3000)
        for name in ("WSE2.zip", "WSE2 (1).zip"):
            if is_wse2(Path.home() / "Downloads" / name):
                self.zip = Path.home() / "Downloads" / name
                break
        self.look()
        self.role_changed()
        self.setFocus()                 # not the first button

    @staticmethod
    def button(text: str, action, kind: str = "") -> QPushButton:
        b = QPushButton(text, objectName=kind)
        b.setFont(font(14, kind != "", .04 if kind == "big" else 0))
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.TabFocus)           # the frame is for the keyboard, not after a click
        b.clicked.connect(lambda _=False: action())
        return b

    def make_form(self) -> QWidget:
        self.player = QRadioButton(t("Oyuncu", "Player"))
        self.server = QRadioButton(t("Sunucu", "Server"))
        for b in (self.player, self.server):
            b.setFont(font(14, True))
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.TabFocus)
        self.player.setChecked(True)
        tabs = Tabs()
        row(self.player, 26, self.server, None, parent=tabs)
        self.about = label(colour=INK_SOFT)
        self.rows = {}
        boxes = []
        for key, name, buttons in (
                ("game", "Mount & Blade: Warband",
                 ((t("Steam'de aç", "Open in Steam"), lambda: self.open(steam.GAME_PAGE)),
                  (t("Klasör seç", "Choose folder"), self.pick_game))),
                ("mod", "Diplomacy 4.litdum",
                 ((t("Steam'de aç", "Open in Steam"), lambda: self.open(steam.MOD_PAGE)),)),
                ("zip", "WSE2 1.1.5.0 (WSE2.zip)",
                 ((t("İndirme sayfası", "Download page"), lambda: webbrowser.open(WSE2_PAGE)),
                  (t("Dosyayı seç", "Choose file"), self.pick_zip)))):
            box = QFrame(objectName="box")
            box.setFixedHeight(60)
            mark, said = Mark(), PathLabel()
            said.setFont(font(12))
            said.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.rows[key] = (mark, said)
            title = label(name, 14, bold=True)
            title.setTextFormat(Qt.PlainText)
            parts = [mark, 11, column(None, title, 1, said, None)]
            for text, action in buttons:
                parts += [8, self.button(text, action)]
            row(*parts, parent=box).setContentsMargins(14, 0, 10, 0)
            boxes += [8, box]
        self.folder = QLineEdit()
        self.folder.setFont(font(15))
        self.folder.setAccessibleName(t("Kurulacak klasör", "Install to"))
        self.note = label(px=13, colour=TERRACOTTA, bold=True, wrap=True)
        self.go = self.button(t("Kur", "Install"), self.start, "big")
        page = QWidget()
        column(14, tabs, 14, self.about, 16, label(t("GEREKENLER", "NEEDED"), 11, BRONZE, True, .14), *boxes, 16,
               label(t("KURULACAK KLASÖR", "INSTALL TO"), 11, BRONZE, True, .14), 5,
               row(self.folder, 8, self.button(t("Klasör seç", "Choose folder"), self.pick_folder)), 10, self.note,
               None, row(None, self.go), parent=page)
        return page

    def make_work(self) -> QWidget:
        self.list = QVBoxLayout()
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(font(12, family="Consolas"))
        self.said = label(wrap=True)
        self.code = label(px=16, bold=True, family="Consolas")
        self.code.setAlignment(Qt.AlignCenter)
        self.code.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.code_box = QFrame(objectName="box")
        column(14, self.code, 14, parent=self.code_box)
        self.more = self.button("", lambda: self.show_log(self.log.isHidden()), "link")
        self.back = self.button(t("← Geri", "← Back"), self.to_form, "link")
        self.next = self.button("", self.start, "big")
        page = QWidget()
        lay = column(12, line(), 18, self.list, 14, self.said, 12, self.code_box, self.log, parent=page)
        lay.setStretchFactor(self.log, 1)
        lay.addStretch(0)
        links = row(self.back, self.more)
        links.setSpacing(18)            # only between two that are shown
        lay.addLayout(column(14, row(links, None, self.next)))
        return page

    def mousePressEvent(self, event) -> None:       # the window has no frame to hold it by
        if event.button() == Qt.LeftButton and event.y() < 110:
            self.windowHandle().startSystemMove()

    def role(self) -> str:
        return "player" if self.player.isChecked() else "server"

    # ---- what is there ----
    def look(self) -> None:
        if self.picked_game:
            self.game, self.mod = self.picked_game, steam.mod_for(self.picked_game)
        else:
            self.game, self.mod = steam.find()
        self.check()

    def role_changed(self) -> None:
        self.about.setText(t("Bir sunucuya bağlanıp oynayacağım.", "I will join a server.") if self.role() == "player"
                           else t("Oyunu bu bilgisayarda ben açacağım.", "I will host the game on this PC."))
        drive = Path(self.game.anchor if self.game else os.environ.get("SystemDrive", "C:") + "\\")
        self.folder.setText(str(drive / ("WarOfRealms" if self.role() == "player" else "WarOfRealmsServer")))

    def mark(self, key: str, good: bool, text: str) -> None:
        mark, said = self.rows[key]
        mark.show_as(*(SAGE, SAGE) if good else (TERRACOTTA, TERRACOTTA))
        said.setStyleSheet("color: " + (OLIVE if good else TERRACOTTA))
        said.setText(text)

    def check(self) -> None:
        if self.busy() or self.done:
            return
        folder = Path(self.folder.text().strip() or ".")
        have_wse2 = (folder / "engine" / "wse2_dist" / "mb_warband_wse2.exe").is_file()
        self.mark("game", bool(self.game), str(self.game) if self.game else
                  t("Bulunamadı. Steam'den kur.", "Not found. Install it in Steam."))
        self.mark("mod", bool(self.mod), t("Bulundu", "Found") if self.mod else
                  t("Bulunamadı. Atölye'de abone ol; inince burası kendiliğinden değişir.",
                    "Not found. Subscribe in the Workshop; this line changes when it is there."))
        self.mark("zip", bool(self.zip or have_wse2), str(self.zip) if self.zip else
                  t("Kurulu", "Installed") if have_wse2 else
                  t("Sayfasından indir, sonra dosyayı seç.", "Download it from its page, then choose the file."))
        problem = folder_problem(folder, self.role())
        ready = bool(self.game and self.mod and (self.zip or have_wse2))
        self.note.setText(problem)
        self.go.setEnabled(ready and not problem)
        self.state.setText(t("Hazır", "Ready") if ready and not problem else
                           t("Eksikler var", "Something is missing") if not ready else "")

    @staticmethod
    def open(page: tuple) -> None:
        try:
            os.startfile(page[0])               # the Steam program
        except OSError:
            webbrowser.open(page[1])

    def pick_game(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "MountBlade Warband")
        if path and steam.is_game(Path(path)):
            self.picked_game = Path(path)
            self.look()
        elif path:
            self.note.setText(t("Bu klasörde mb_warband.exe yok.", "There is no mb_warband.exe in this folder."))

    def pick_zip(self) -> None:
        path = QFileDialog.getOpenFileName(self, "WSE2.zip", str(Path.home() / "Downloads"), "WSE2 (*.zip)")[0]
        if not path:
            return
        good = is_wse2(Path(path))
        self.zip = Path(path) if good else None
        self.check()
        if not good:
            self.mark("zip", False, t("Bu dosya WSE2 1.1.5.0 değil. Tam bu sürüm gerekli.",
                                      "This file is not WSE2 1.1.5.0. Exactly this version is needed."))

    def pick_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, t("Kurulacak klasör", "Install to"))
        if path:
            self.folder.setText(str(Path(path)))

    # ---- the installation ----
    def busy(self) -> bool:
        return bool((self.copy and self.copy.isRunning())
                    or (self.process and self.process.state() != QProcess.NotRunning))

    def to_form(self) -> None:
        self.pages.setCurrentIndex(0)
        self.setFocus()
        self.timer.start(3000)
        self.look()

    def show_log(self, shown: bool) -> None:
        self.log.setVisible(shown)
        self.more.setText(t("Ayrıntıları gizle", "Hide details") if shown else t("Ayrıntılar", "Details"))
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def step(self, n: int, bad: bool = False) -> None:
        """Step n runs (or failed), the ones before it are done."""
        self.at = n
        for i, (mark, text, _) in enumerate(self.steps):
            edge, inside = (BRONZE, BRONZE) if i < n else (TAUPE, "") if i > n else \
                (TERRACOTTA, TERRACOTTA) if bad else (INK, "")
            mark.show_as(edge, inside, i == n and not bad)
            text.setStyleSheet("color: " + (INK_SOFT if i < n else edge))

    def start(self) -> None:
        if self.done:
            self.close()
            return
        self.timer.stop()
        self.target = Path(self.folder.text().strip())
        self.start_steps()
        self.copy = Copy(self.target, self)
        self.copy.finished.connect(self.copied)
        self.copy.start()

    def start_steps(self) -> None:
        while self.list.count():
            old = self.list.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.steps = []
        for begins, text in steps_for(self.role()):
            one, mark, words = QWidget(), Mark(True), label(text, 14, bold=True)
            row(mark, 13, words, None, parent=one).setContentsMargins(0, 8, 0, 8)
            self.list.addWidget(one)
            self.steps.append((mark, words, begins))
        self.step(0)
        self.log.clear()
        self.show_log(False)
        for w in (self.said, self.code_box, self.back, self.next):
            w.hide()
        self.shut.setEnabled(False)
        self.state.setText(t("Kuruluyor. Birkaç dakika sürer.", "Installing. This takes a few minutes."))
        self.pages.setCurrentIndex(1)
        self.setFocus()

    def copied(self) -> None:
        if self.copy.error:
            self.log.appendPlainText(self.copy.error)
            return self.failed(t("Dosyalar yazılamadı. Oyun veya sunucu açıksa kapat.",
                                 "The files could not be written. Close the game or server if it is running."))
        args = ["-u", "-X", "utf8", str(self.target / "installer" / "install.py"), "--role", self.role(),
                "--game", str(self.game), "--workshop", str(self.mod)]
        if self.zip:
            args += ["--wse2-zip", str(self.zip)]
        env = QProcessEnvironment.systemEnvironment()
        for name in ("PYTHONHOME", "PYTHONPATH"):
            env.remove(name)
        self.process = QProcess(self)
        self.process.setProcessEnvironment(env)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.setWorkingDirectory(str(self.target))
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.finished.connect(self.finished)
        self.step(1)
        self.process.start(str(self.target / "python" / "python.exe"), args)

    def read(self) -> None:
        while self.process.canReadLine():
            line = bytes(self.process.readLine()).decode("utf-8", errors="replace").rstrip()
            if line.startswith("WARNING: Global variable"):
                continue
            self.log.appendPlainText(line)
            if line.startswith("=== "):
                for n, (_, _, begins) in enumerate(self.steps):
                    if n > self.at and line[4:].startswith(begins or "\0"):
                        self.step(n)

    def finished(self, code: int, _status) -> None:
        rest = bytes(self.process.readAll()).decode("utf-8", errors="replace").strip()
        if rest:
            self.log.appendPlainText(rest)
        if code:
            return self.failed(t("Kurulum tamamlanamadı. Son satırlar nedenini söyler; düzeltip yeniden dene.",
                                 "Setup did not finish. The last lines say why; fix it and try again."))
        self.done = True
        self.step(len(self.steps))
        self.ended(t("Kuruldu. Masaüstündeki War Of Realms kısayolunu aç.", "Done. Open War Of Realms on the desktop.")
                   if self.role() == "player" else
                   t("Kuruldu. Masaüstündeki War Of Realms Server kısayolunu aç.\nBaşka bilgisayarlardan girilecekse "
                     "modemde şu kapıları aç:", "Done. Open War Of Realms Server on the desktop.\nFor players on other "
                     "PCs open these ports:"), INK, t("Kapat", "Close"), t("Kuruldu", "Installed"))
        self.code.setText("TCP 27101, UDP 7241-7248, UDP 7250-7749")
        self.code_box.setVisible(self.role() == "server")

    def failed(self, text: str) -> None:
        self.step(self.at, bad=True)
        self.ended(text, TERRACOTTA, t("Tekrar dene", "Try again"), t("Kurulamadı", "Not installed"))
        self.back.show()
        self.show_log(True)

    def ended(self, text: str, colour: str, button: str, state: str) -> None:
        self.said.setText(text)
        self.said.setStyleSheet("color: " + colour)
        self.said.show()
        self.next.setText(button)
        self.next.show()
        self.state.setText(state)
        self.shut.setEnabled(True)

    def closeEvent(self, event) -> None:
        if self.busy():
            event.ignore()
        else:
            event.accept()


def scale() -> float:
    """Windows' own scaling, less where the window would not fit on the screen."""
    user = ctypes.windll.user32
    user.SetProcessDPIAware()
    dc = user.GetDC(None)
    dpi = ctypes.windll.gdi32.GetDeviceCaps(dc, 88)
    user.ReleaseDC(None, dc)
    work = (ctypes.c_long * 4)()
    user.SystemParametersInfoW(0x30, 0, work, 0)
    return min(dpi / 96, (work[2] - work[0]) / WIDTH, (work[3] - work[1]) / HEIGHT)


def load_fonts() -> None:
    for path in sorted((HERE / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))
    QFont.insertSubstitution(TEXT, "Segoe UI")
    QFont.insertSubstitution(TITLE, "Georgia")


if __name__ == "__main__":
    os.environ["QT_SCALE_FACTOR"] = "%.3f" % scale()
    os.environ["QT_QPA_PLATFORM"] = "windows:dpiawareness=1"
    app = QApplication(sys.argv)
    load_fonts()
    window = Window()
    window.show()
    raise SystemExit(app.exec_())
