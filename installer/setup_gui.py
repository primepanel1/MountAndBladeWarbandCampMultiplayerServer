#!/usr/bin/env python3
"""The setup window. It lies in the unpacked setup file, copies the program to
the chosen folder and runs installer/install.py there."""
from __future__ import annotations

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
sys.path[:0] = [str(HERE), str(PAYLOAD / "tools"), str(PAYLOAD / "CampaignMP_Phase7" / "external_controller")]

from PyQt5.QtCore import QProcess, QProcessEnvironment, Qt, QThread, QTimer  # noqa: E402
from PyQt5.QtGui import QIcon  # noqa: E402
from PyQt5.QtWidgets import (QApplication, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,  # noqa: E402
                             QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QVBoxLayout, QWidget)

import steam  # noqa: E402
from wor_version import VERSION  # noqa: E402

WSE2_SHA256 = "2fca0da4928e97ac241ea15d6667155823995fb774ee977907387c6242ed05da"
WSE2_PAGE = "https://forums.taleworlds.com/index.php/topic,384882.0.html"
NEED_GB = 5
STEPS = 11                    # "=== " lines of a complete install.py run, about
TURKISH = (locale.getdefaultlocale()[0] or "").lower().startswith("tr")

STYLE = """
QWidget { background: #17120c; color: #e8dcc0; font-size: 13px; }
QLabel#title { color: #d4af37; font-size: 22px; }
QLabel#ok { color: #9fd08a; } QLabel#bad { color: #ff9a86; }
QLineEdit, QPlainTextEdit { background: #241c12; color: #f4ead2; border: 1px solid #6b5426; padding: 5px; }
QRadioButton::indicator { width: 12px; height: 12px; border: 1px solid #8a6d2f; border-radius: 7px; background: #241c12; }
QRadioButton::indicator:checked { background: #d9b04a; }
QPushButton { background: #3a2c14; color: #f4ead2; border: 1px solid #8a6d2f; border-radius: 3px; padding: 6px 14px; }
QPushButton:hover { background: #55401c; } QPushButton:disabled { color: #8d8168; }
QProgressBar { border: 1px solid #6b5426; text-align: center; } QProgressBar::chunk { background: #6e5420; }
"""


def t(tr: str, en: str) -> str:
    return tr if TURKISH else en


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


class Window(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.game = self.mod = self.zip = None
        self.picked_game = None
        self.copy = self.process = None
        self.done = False
        self.setWindowTitle("War Of Realms %s" % VERSION)
        self.setWindowIcon(QIcon(str(PAYLOAD / "LAUNCHER_PRIME" / "launcher.ico")))
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(720)

        title = QLabel(t("War Of Realms kurulumu", "War Of Realms setup"))
        title.setObjectName("title")
        self.player = QRadioButton(t("Oyuncu: bir sunucuya bağlanıp oynayacağım", "Player: I will join a server"))
        self.server = QRadioButton(t("Sunucu: oyunu bu bilgisayarda ben açacağım",
                                     "Server: I will host the game on this PC"))
        self.player.setChecked(True)
        self.rows = {}
        grid = QGridLayout()
        for n, (key, name, buttons) in enumerate((
                ("game", "Mount & Blade: Warband",
                 ((t("Steam'de aç", "Open in Steam"), lambda: self.open(steam.GAME_PAGE)),
                  (t("Klasör seç", "Choose folder"), self.pick_game))),
                ("mod", "Diplomacy 4.litdum",
                 ((t("Steam'de aç", "Open in Steam"), lambda: self.open(steam.MOD_PAGE)),)),
                ("zip", "WSE2 1.1.5.0 (WSE2.zip)",
                 ((t("İndirme sayfası", "Download page"), lambda: webbrowser.open(WSE2_PAGE)),
                  (t("Dosyayı seç", "Choose file"), self.pick_zip))))):
            self.rows[key] = QLabel()
            self.rows[key].setWordWrap(True)
            grid.addWidget(QLabel(name), n, 0)
            grid.addWidget(self.rows[key], n, 1)
            for col, (text, action) in enumerate(buttons):
                button = QPushButton(text)
                button.clicked.connect(lambda _=False, run=action: run())
                grid.addWidget(button, n, 2 + col)
        grid.setColumnStretch(1, 1)

        self.folder = QLineEdit()
        browse = QPushButton(t("Klasör seç", "Choose folder"))
        browse.clicked.connect(self.pick_folder)
        where = QHBoxLayout()
        where.addWidget(QLabel(t("Kurulacak klasör", "Install to")))
        where.addWidget(self.folder)
        where.addWidget(browse)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, STEPS)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(170)
        self.go = QPushButton(t("Kur", "Install"))
        self.go.clicked.connect(self.start)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        for w in (title, self.player, self.server):
            lay.addWidget(w)
        lay.addLayout(grid)
        lay.addLayout(where)
        for w in (self.note, self.bar, self.log, self.go):
            lay.addWidget(w)
        self.bar.hide()
        self.log.hide()

        self.player.toggled.connect(self.suggest_folder)
        self.folder.textChanged.connect(self.check)
        self.timer = QTimer(self)               # Steam may still be downloading
        self.timer.timeout.connect(self.look)
        self.timer.start(3000)
        for name in ("WSE2.zip", "WSE2 (1).zip"):
            if is_wse2(Path.home() / "Downloads" / name):
                self.zip = Path.home() / "Downloads" / name
                break
        self.look()
        self.suggest_folder()

    def role(self) -> str:
        return "player" if self.player.isChecked() else "server"

    # ---- what is there ----
    def look(self) -> None:
        if self.picked_game:
            self.game, self.mod = self.picked_game, steam.mod_for(self.picked_game)
        else:
            self.game, self.mod = steam.find()
        self.check()

    def suggest_folder(self) -> None:
        drive = Path(self.game.anchor if self.game else os.environ.get("SystemDrive", "C:") + "\\")
        self.folder.setText(str(drive / ("WarOfRealms" if self.role() == "player" else "WarOfRealmsServer")))

    def mark(self, key: str, good: bool, text: str) -> None:
        label = self.rows[key]
        if len(text) > 60 and "\\" in text:        # a long path: its two ends say enough
            label.setToolTip(text)
            text = label.fontMetrics().elidedText(text, Qt.ElideMiddle, 250)
        label.setText(text)
        self.rows[key].setObjectName("ok" if good else "bad")
        self.rows[key].setStyleSheet("")

    def check(self) -> None:
        if self.busy() or self.done:
            return
        folder = Path(self.folder.text().strip() or ".")
        have_wse2 = (folder / "CampaignMP_WSE2_PoC" / "wse2_dist" / "mb_warband_wse2.exe").is_file()
        self.mark("game", bool(self.game), str(self.game) if self.game else
                  t("Bulunamadı. Steam'den kur.", "Not found. Install it in Steam."))
        self.mark("mod", bool(self.mod), t("Bulundu", "Found") if self.mod else
                  t("Bulunamadı. Atölye'de abone ol; inince burası kendiliğinden değişir.",
                    "Not found. Subscribe in the Workshop; this line changes when it is there."))
        self.mark("zip", bool(self.zip or have_wse2), str(self.zip) if self.zip else
                  t("Kurulu", "Installed") if have_wse2 else
                  t("Sayfasından indir, sonra dosyayı seç.", "Download it from its page, then choose the file."))
        problem = folder_problem(folder, self.role())
        self.note.setText(problem)
        self.go.setEnabled(bool(self.game and self.mod and (self.zip or have_wse2) and not problem))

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

    def start(self) -> None:
        if self.done:
            self.close()
            return
        self.timer.stop()
        self.target = Path(self.folder.text().strip())
        for w in (self.go, self.folder, self.player, self.server):
            w.setEnabled(False)
        self.bar.setValue(0)
        self.bar.show()
        self.log.clear()
        self.log.show()
        self.note.setText(t("Dosyalar kopyalanıyor…", "Copying files…"))
        self.copy = Copy(self.target, self)
        self.copy.finished.connect(self.copied)
        self.copy.start()

    def copied(self) -> None:
        if self.copy.error:
            return self.failed(t("Dosyalar yazılamadı. Oyun veya sunucu açıksa kapat.\n",
                                 "The files could not be written. Close the game or server if it is running.\n")
                               + self.copy.error)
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
        self.note.setText(t("Kuruluyor. Birkaç dakika sürer.", "Installing. This takes a few minutes."))
        self.process.start(str(self.target / "python" / "python.exe"), args)

    def read(self) -> None:
        while self.process.canReadLine():
            line = bytes(self.process.readLine()).decode("utf-8", errors="replace").rstrip()
            if line.startswith("WARNING: Global variable"):
                continue
            self.log.appendPlainText(line)
            if line.startswith("=== "):
                self.bar.setValue(min(STEPS - 1, self.bar.value() + 1))

    def finished(self, code: int, _status) -> None:
        rest = bytes(self.process.readAll()).decode("utf-8", errors="replace").strip()
        if rest:
            self.log.appendPlainText(rest)
        if code:
            return self.failed(t("Kurulum tamamlanamadı. Son satırlar nedenini söyler; düzeltip yeniden dene.",
                                 "Setup did not finish. The last lines say why; fix it and try again."))
        self.done = True
        self.bar.setValue(STEPS)
        self.note.setText(
            t("Kuruldu. Masaüstündeki War Of Realms kısayolunu aç.", "Done. Open War Of Realms on the desktop.")
            if self.role() == "player" else
            t("Kuruldu. Masaüstündeki War Of Realms Server kısayolunu aç.\nBaşka bilgisayarlardan girilecekse "
              "modemde şu kapıları aç: ", "Done. Open War Of Realms Server on the desktop.\nFor players on other PCs "
              "open these ports: ") + "TCP 27101, UDP 7241-7248, UDP 7250-7749")
        self.go.setText(t("Kapat", "Close"))
        self.go.setEnabled(True)

    def failed(self, text: str) -> None:
        self.note.setText(text)
        for w in (self.go, self.folder, self.player, self.server):
            w.setEnabled(True)

    def closeEvent(self, event) -> None:
        if self.busy():
            event.ignore()
        else:
            event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Window()
    window.show()
    raise SystemExit(app.exec_())
