"""The login window, used by the console hub and by the launcher.

ensure_login() is quiet when the remembered session still works. The password
only goes to the server, over the encrypted link; it is never written down.
"""
from __future__ import annotations

import sys
import webbrowser
from pathlib import Path

try:
    from PyQt5.QtCore import Qt, QThread
    from PyQt5.QtWidgets import (QApplication, QCheckBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                                 QPushButton, QVBoxLayout)
except ImportError:
    from PySide6.QtCore import Qt, QThread
    from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                                   QPushButton, QVBoxLayout)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server_access as sa  # noqa: E402
from wor_version import RELEASES_URL, VERSION  # noqa: E402

TEXT = {
    "wrong": "Ad veya şifre yanlış.",
    "wait": "Çok fazla yanlış deneme oldu. On dakika sonra yine dene.",
    "banned": "Bu hesap sunucudan yasaklandı.",
    "bad_invite": "Davet kodu geçersiz veya kullanılmış. Sunucu sahibinden yeni kod iste.",
    "bad_name": "Ad 3 ile 24 karakter arasında olmalı. Harf, rakam, boşluk, nokta, tire ve alt çizgi kullanabilirsin.",
    "weak_password": "Şifre en az 8 karakter olmalı.",
    "name_taken": "Bu ad alınmış.",
    "full": "Sunucuda boş oyuncu yeri yok.",
    "session": "Oturumun bitti. Yeniden giriş yap.",
    "old_client": "Oyunun sürümü (%s) sunucununkinden eski. Yeni kurulum dosyasını indirip çalıştır." % VERSION,
    "old_server": "Sunucunun sürümü seninkinden (%s) eski. Sunucu sahibi sunucuyu güncellemeli." % VERSION,
    "changed": "Bu adresteki sunucunun kimliği tanıdığımızdan farklı. Araya giren biri olabilir. Şifren gönderilmedi. "
               "Karşına çıkan sunucunun kodu: %s. Sunucu sahibine sor. Sunucuyu yeniden kurduysa ve kod aynıysa "
               "aşağıdaki kutuyu işaretleyip tekrar dene.",
    "unknown": "Bu sunucuya bu bilgisayardan ilk kez bağlanıyorsun. Şifren henüz gönderilmedi. Sunucunun kodu: %s. "
               "Sunucu sahibinin söylediği kodla (davet kodunun son üç grubu) aynıysa aşağıdaki kutuyu işaretleyip "
               "tekrar dene. Farklıysa bağlanma.",
}
UNREACHABLE = "Sunucuya ulaşılamadı. Adresi ve sunucunun açık olduğunu kontrol et."

STYLE = """
QDialog { background: #17120c; }
QLabel, QCheckBox { color: #e8dcc0; font-size: 13px; }
QLabel#title { color: #d4af37; font-size: 20px; }
QLabel#error { color: #ff9a86; }
QLineEdit { background: #241c12; color: #f4ead2; border: 1px solid #6b5426; border-radius: 3px; padding: 6px; }
QLineEdit:focus { border-color: #d4af37; }
QPushButton { background: #3a2c14; color: #f4ead2; border: 1px solid #8a6d2f; border-radius: 3px; padding: 7px 18px; }
QPushButton:hover { background: #55401c; }
QPushButton:disabled { color: #8d8168; }
"""


class _Call(QThread):
    """The login itself, so that a dead address does not freeze the window."""

    def __init__(self, run, parent=None) -> None:
        super().__init__(parent)
        self._run = run
        self.who, self.code, self.seen = None, "", ""

    def run(self) -> None:
        try:
            self.who = self._run()
        except sa.LoginError as exc:
            self.code, self.seen = exc.code, exc.seen
        except Exception:  # noqa: BLE001  not reachable, or not our server
            self.code = "unreachable"


class LoginDialog(QDialog):
    def __init__(self, parent=None, code: str = "", seen: str = "") -> None:
        super().__init__(parent)
        self.who = None
        self._asked = ("", 0, "")        # address and fingerprint the box is about
        self._call = None
        self.setWindowTitle("War Of Realms %s - Giriş" % VERSION)
        self.setMinimumWidth(430)
        self.setStyleSheet(STYLE)
        host, port = sa.server_address()

        title = QLabel("War Of Realms")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignCenter)
        self.server = QLineEdit(host if port == 27101 else "%s:%d" % (host, port - 1))
        self.name = QLineEdit(sa.last_name())
        self.password = QLineEdit()
        self.again = QLineEdit()
        self.invite = QLineEdit()
        for edit in (self.password, self.again):
            edit.setEchoMode(QLineEdit.Password)
        self.new_player = QCheckBox("İlk kez giriyorum, davet kodum var")
        self.remember = QCheckBox("Beni hatırla")
        self.remember.setChecked(True)
        self.trust = QCheckBox("Kod aynı, bu sunucuya güveniyorum")
        self.error = QLabel("")
        self.error.setObjectName("error")
        self.error.setWordWrap(True)

        self.form = QFormLayout()
        self.form.setSpacing(10)
        for label, edit in (("Sunucu adresi", self.server), ("Ad", self.name), ("Şifre", self.password),
                            ("Şifre tekrar", self.again), ("Davet kodu", self.invite)):
            self.form.addRow(label, edit)
        self.update_page = QPushButton("Güncellemeyi indir")
        self.update_page.setAutoDefault(False)
        self.update_page.clicked.connect(lambda: webbrowser.open(RELEASES_URL))
        self.go = QPushButton("Bağlan")
        self.go.setDefault(True)
        cancel = QPushButton("Vazgeç")
        buttons = QHBoxLayout()
        buttons.addWidget(self.update_page)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.go)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(12)
        lay.addWidget(title)
        lay.addLayout(self.form)
        for w in (self.new_player, self.remember, self.trust, self.error):
            lay.addWidget(w)
        lay.addLayout(buttons)

        self.new_player.toggled.connect(self._show_fields)
        self.go.clicked.connect(self._start)
        cancel.clicked.connect(self.reject)
        self._show_fields(False)
        self._ask_trust(code, host, port, seen)
        (self.password if self.name.text() else self.name).setFocus()

    def _show_fields(self, new: bool) -> None:
        for edit in (self.again, self.invite):
            edit.setVisible(new)
            self.form.labelForField(edit).setVisible(new)
        self.go.setText("Hesap aç ve bağlan" if new else "Bağlan")
        self.adjustSize()

    def _show_error(self, code: str, text: str = "") -> None:
        self.error.setText(text or (TEXT.get(code, UNREACHABLE) if code else ""))
        self.error.setVisible(bool(self.error.text()))
        self.trust.setChecked(False)
        self.trust.setVisible(code in ("changed", "unknown"))
        self.update_page.setVisible(code == "old_client")
        self.adjustSize()

    def _ask_trust(self, code: str, host: str, port: int, seen: str) -> None:
        self._asked = (host, port, seen)
        self._show_error(code, TEXT[code] % sa.wor_tls.server_code(seen) if seen else "")

    def _start(self) -> None:
        new = self.new_player.isChecked()
        host, _, port_text = self.server.text().strip().partition(":")
        port = (int(port_text) if port_text.isdigit() else 27100) + 1
        name, password = self.name.text().strip(), self.password.text()
        if not host or not name or not password:
            return self._show_error("empty", "Sunucu adresi, ad ve şifre gerekli.")
        if new and password != self.again.text():
            return self._show_error("empty", "İki şifre aynı değil.")
        if new and not self.invite.text().strip():
            return self._show_error("empty", "Davet kodunu yaz.")
        if self.trust.isChecked() and self._asked[:2] == (host, port) and self._asked[2]:
            sa.trust_server(*self._asked)
        invite, remember = self.invite.text().strip() if new else "", self.remember.isChecked()
        self._show_error("")
        self._asked = (host, port, "")
        self.go.setEnabled(False)
        self._call = _Call(lambda: sa.login(host, port, name, password, invite, remember), self)
        self._call.finished.connect(self._done)
        self._call.start()

    def _done(self) -> None:
        self.go.setEnabled(True)
        if self._call.who:
            self.who = self._call.who
            self.password.clear()
            self.again.clear()
            self.accept()
        else:
            self._ask_trust(self._call.code, *self._asked[:2], self._call.seen)

    def reject(self) -> None:
        if self._call is None or not self._call.isRunning():
            super().reject()


def ensure_login(parent=None) -> dict | None:
    """{"slot", "name", ...} of the logged-in player, None when he gave up."""
    code = seen = ""
    try:
        return sa.check_session()
    except sa.LoginError as exc:
        code, seen = (exc.code if sa.session_token() else ""), exc.seen
        if code in ("session", "banned"):
            sa.forget_session()
    except Exception:  # noqa: BLE001
        code = "unreachable"
    dialog = LoginDialog(parent, code, seen)
    (dialog.exec_ if hasattr(dialog, "exec_") else dialog.exec)()
    return dialog.who


if __name__ == "__main__":
    app = QApplication(sys.argv)
    raise SystemExit(0 if ensure_login() else 1)
