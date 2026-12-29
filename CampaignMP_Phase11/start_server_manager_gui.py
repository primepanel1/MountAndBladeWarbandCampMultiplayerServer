#!/usr/bin/env python3
"""PySide6 Server Manager GUI for Phase 11 Location Manager."""
from __future__ import annotations

import sys
from pathlib import Path

P11 = Path(__file__).resolve().parent
if str(P11) not in sys.path:
    sys.path.insert(0, str(P11))

from location_manager.manager import load_config
from location_manager.ipc import ManagerIpcClient


def main() -> int:
    try:
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtGui import QBrush, QColor, QFont
        from PySide6.QtWidgets import (
            QApplication,
            QHBoxLayout,
            QLabel,
            QMainWindow,
            QMessageBox,
            QPushButton,
            QTreeWidget,
            QTreeWidgetItem,
            QVBoxLayout,
            QWidget,
        )
    except ImportError:
        print("PySide6 required: py -3 -m pip install PySide6")
        return 1

    # Status column colors
    STATUS_COLORS = {
        "READY": QColor(230, 126, 34),      # orange — warm / waiting
        "RUNNING": QColor(39, 174, 96),     # green — players connected
        "STOPPED": QColor(192, 57, 43),     # red — down
        "CRASHED": QColor(192, 57, 43),
        "STARTING": QColor(241, 196, 15),   # yellow
        "STOPPING": QColor(149, 165, 166),  # gray
    }

    cfg = load_config()
    client = ManagerIpcClient(cfg.get("ipc_host", "127.0.0.1"), int(cfg.get("ipc_port", 8765)))

    class Win(QMainWindow):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle("Phase 11 – Location Server Manager")
            self.resize(980, 640)
            root = QWidget()
            self.setCentralWidget(root)
            lay = QVBoxLayout(root)
            self.status = QLabel("Connecting…")
            lay.addWidget(self.status)
            self.tree = QTreeWidget()
            self.tree.setHeaderLabels(
                ["Location", "Status", "Players", "Port", "PID", "Uptime", "CPU", "RAM", "Error"]
            )
            self.tree.setColumnWidth(0, 260)
            lay.addWidget(self.tree)
            row = QHBoxLayout()
            for label, slot in (
                ("Refresh", self.refresh),
                ("Start", self.start_sel),
                ("Stop", self.stop_sel),
                ("Restart", self.restart_sel),
                ("Start Category", self.start_cat),
                ("Stop Category", self.stop_cat),
                ("Start All", self.start_all),
                ("Stop All", self.stop_all),
                ("Prewarm", self.prewarm),
            ):
                b = QPushButton(label)
                b.clicked.connect(slot)
                row.addWidget(b)
            lay.addLayout(row)
            self._cats: dict[str, QTreeWidgetItem] = {}
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.refresh)
            self.timer.start(2000)
            self.refresh()

        def _call(self, msg: dict) -> dict:
            try:
                return client.request(msg)
            except OSError as exc:
                self.status.setText("IPC error: %s (is manager running?)" % exc)
                return {"ok": False, "error": str(exc)}

        def _selected_key(self) -> str | None:
            item = self.tree.currentItem()
            if not item:
                return None
            key = item.data(0, Qt.ItemDataRole.UserRole)
            return str(key) if key else None

        def _selected_category(self) -> str | None:
            item = self.tree.currentItem()
            if not item:
                return None
            if item.parent() is None:
                return item.text(0)
            return item.parent().text(0)

        def refresh(self) -> None:
            resp = self._call({"cmd": "snapshot"})
            if not resp.get("ok"):
                return
            data = resp.get("data") or {}
            locs = data.get("locations") or []
            self.status.setText(
                "mode=%s locations=%s ipc=%s:%s"
                % (data.get("mode"), len(locs), cfg.get("ipc_host"), cfg.get("ipc_port"))
            )
            self.tree.clear()
            self._cats.clear()
            for loc in locs:
                cat = {
                    "keep": "CASTLES",
                    "keep_alt": "CASTLES",
                    "town_center": "TOWN CENTERS",
                    "tavern": "TAVERNS",
                    "arena": "ARENAS",
                    "arena_alt": "ARENAS",
                    "village": "VILLAGES",
                    "prison": "PRISONS",
                    "store": "STORES",
                    "walls": "WALLS",
                    "alley": "ALLEYS",
                    "castle_interior": "CASTLE INTERIORS",
                    "castle_interiora": "CASTLE INTERIORS",
                    "castle_prison": "CASTLE PRISONS",
                }.get(loc.get("kind") or "", "OTHER")
                if cat not in self._cats:
                    parent = QTreeWidgetItem([cat])
                    self.tree.addTopLevelItem(parent)
                    parent.setExpanded(True)
                    self._cats[cat] = parent
                parent = self._cats[cat]
                name = "%s  (%s)" % (loc.get("mp_scene"), loc.get("location_id"))
                players = "%s/%s" % (loc.get("player_count", 0), loc.get("max_players", 0))
                st = str(loc.get("status") or "STOPPED")
                child = QTreeWidgetItem(
                    [
                        name,
                        st,
                        players,
                        str(loc.get("port") or ""),
                        str(loc.get("process_id") or ""),
                        "%ss" % loc.get("uptime_sec", 0),
                        "-",
                        "-",
                        str(loc.get("last_error") or ""),
                    ]
                )
                child.setData(0, Qt.ItemDataRole.UserRole, loc.get("instance_key"))
                color = STATUS_COLORS.get(st.upper())
                if color is not None:
                    brush = QBrush(color)
                    bold = QFont()
                    bold.setBold(True)
                    for col in range(9):
                        child.setForeground(col, brush)
                    child.setFont(1, bold)
                parent.addChild(child)

        def start_sel(self) -> None:
            key = self._selected_key()
            if not key:
                return
            self._call({"cmd": "start", "key": key})
            self.refresh()

        def stop_sel(self) -> None:
            key = self._selected_key()
            if not key:
                return
            self._call({"cmd": "stop", "key": key})
            self.refresh()

        def restart_sel(self) -> None:
            key = self._selected_key()
            if not key:
                return
            self._call({"cmd": "restart", "key": key})
            self.refresh()

        def start_cat(self) -> None:
            cat = self._selected_category()
            if not cat:
                return
            self._call({"cmd": "start_category", "category": cat})
            self.refresh()

        def stop_cat(self) -> None:
            cat = self._selected_category()
            if not cat:
                return
            self._call({"cmd": "stop_category", "category": cat})
            self.refresh()

        def start_all(self) -> None:
            if QMessageBox.question(self, "Start All", "Start every location dedicated?") != QMessageBox.StandardButton.Yes:
                return
            self._call({"cmd": "start_all"})
            self.refresh()

        def stop_all(self) -> None:
            self._call({"cmd": "stop_all"})
            self.refresh()

        def prewarm(self) -> None:
            self._call({"cmd": "prewarm"})
            self.refresh()

    app = QApplication(sys.argv)
    w = Win()
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
