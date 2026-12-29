"""Uygulama giriş noktası."""

import sys

from PyQt5.QtGui import QColor, QPalette
from PyQt5.QtWidgets import QApplication

from mount_launcher.app import MedievalLauncher
from mount_launcher.config import APP_TITLE
from mount_launcher.services.app_icon import load_qicon, set_app_user_model_id
from mount_launcher.styles.colors import C_IVORY


def apply_app_style(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(12, 10, 8))
    pal.setColor(QPalette.WindowText, C_IVORY)
    app.setPalette(pal)


def main() -> int:
    set_app_user_model_id()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    icon = load_qicon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    apply_app_style(app)
    win = MedievalLauncher()
    if not icon.isNull():
        win.setWindowIcon(icon)
    win.show()
    return app.exec_()
