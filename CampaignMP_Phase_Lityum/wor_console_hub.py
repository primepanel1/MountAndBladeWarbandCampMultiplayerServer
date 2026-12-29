#!/usr/bin/env python3
"""WoR Console Hub — run server/client scripts inside one Qt window (no CMD spam).

Uses QProcess pipes instead of CREATE_NEW_CONSOLE. Each process gets a tab.
When WOR_EMBEDDED=1 (set by this hub), Battle/LOC dedicated exes run hidden and
their Python log lines stay in these tabs. Warband game clients stay as separate
game windows (cannot embed DirectX into Qt safely).

  py -3 wor_console_hub.py
  py -3 wor_console_hub.py --role server
  py -3 wor_console_hub.py --role client

Requires PyQt5 (LAUNCHER_PRIME already uses it) or PySide6.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUNDLE = HERE.parent  # server\ or client_a\ when placed in CampaignMP_Phase_Lityum

try:
    from PyQt5.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
    from PyQt5.QtGui import QFont, QTextCursor
    from PyQt5.QtWidgets import (
        QApplication,
        QHBoxLayout,
        QLabel,
        QMainWindow,
        QPushButton,
        QPlainTextEdit,
        QTabWidget,
        QVBoxLayout,
        QWidget,
    )
except ImportError:
    try:
        from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
        from PySide6.QtGui import QFont, QTextCursor
        from PySide6.QtWidgets import (
            QApplication,
            QHBoxLayout,
            QLabel,
            QMainWindow,
            QPushButton,
            QPlainTextEdit,
            QTabWidget,
            QVBoxLayout,
            QWidget,
        )
    except ImportError:
        print("Need PyQt5 or PySide6:  pip install PyQt5")
        raise SystemExit(1)


# (tab title, script relative to bundle, cwd relative to bundle, extra argv)
SERVER_JOBS = (
    ("HTTP controller", "CampaignMP_Phase_Lityum/external_controller/controller.py",
     "CampaignMP_Phase_Lityum/external_controller", []),
    ("Location manager", "CampaignMP_Phase11/start_location_manager.py",
     "CampaignMP_Phase11", []),
    ("Battle daemon", "CampaignMP_Phase_Lityum/start_battle_daemon.py",
     "CampaignMP_Phase_Lityum", []),
    # Non-player campaign that simulates the world (slot 2); runs only where
    # setup_world_host.py installed it.
    ("World host", "CampaignMP_Phase_Lityum/start_world_host.py",
     "CampaignMP_Phase_Lityum", []),
)


class ProcessTab(QWidget):
    def __init__(self, title: str, script: Path, cwd: Path, argv: list[str], parent=None):
        super().__init__(parent)
        self.title = title
        self.script = script
        self.cwd = cwd
        self.argv = list(argv)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._on_out)
        self.proc.finished.connect(self._on_done)

        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(8000)
        self.view.setFont(QFont("Consolas", 10))
        self.view.setStyleSheet(
            "QPlainTextEdit { background:#0b1220; color:#d7e0ea; border:none; }"
        )

        self.status = QLabel("idle")
        self.btn_start = QPushButton("Start")
        self.btn_stop = QPushButton("Stop")
        self.btn_start.clicked.connect(self.start)
        self.btn_stop.clicked.connect(self.stop)

        bar = QHBoxLayout()
        bar.addWidget(self.btn_start)
        bar.addWidget(self.btn_stop)
        bar.addWidget(self.status, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(bar)
        lay.addWidget(self.view, 1)

    def start(self) -> None:
        if self.proc.state() != QProcess.NotRunning:
            return
        if not self.script.is_file():
            self._append("MISSING %s\n" % self.script)
            return
        self.view.clear()
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        # Battle/LOC children skip CREATE_NEW_CONSOLE + hide dedicated windows.
        env.insert("WOR_EMBEDDED", "1")
        if os.environ.get("WOR_SESSION_TOKEN"):      # a login that is not remembered
            env.insert("WOR_SESSION_TOKEN", os.environ["WOR_SESSION_TOKEN"])
        self.proc.setProcessEnvironment(env)
        self.proc.setWorkingDirectory(str(self.cwd))
        # Prefer pythonw.exe so Windows never allocates an empty console window.
        exe = sys.executable
        if sys.platform == "win32":
            pw = Path(exe).with_name("pythonw.exe")
            if pw.is_file():
                exe = str(pw)
            if hasattr(self.proc, "setCreateProcessArgumentsModifier"):
                CREATE_NO_WINDOW = 0x08000000

                def _no_console(args) -> None:
                    try:
                        cur = args.flags() if callable(getattr(args, "flags", None)) else args.flags
                        cur = int(cur)
                        if hasattr(args, "setFlags"):
                            args.setFlags(cur | CREATE_NO_WINDOW)
                        else:
                            args.flags = cur | CREATE_NO_WINDOW
                    except Exception:
                        pass

                self.proc.setCreateProcessArgumentsModifier(_no_console)
        args = [str(self.script)] + self.argv
        self._append("$ %s %s\n" % (exe, " ".join(args)))
        self.proc.start(exe, args)
        self.status.setText("running pid=?")
        QTimer.singleShot(200, self._update_pid)

    def _update_pid(self) -> None:
        if self.proc.state() != QProcess.NotRunning:
            self.status.setText("running pid=%s" % self.proc.processId())

    def stop(self) -> None:
        if self.proc.state() == QProcess.NotRunning:
            return
        self.proc.kill()
        self.proc.waitForFinished(3000)

    def _on_out(self) -> None:
        data = bytes(self.proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        self._append(data)

    def _on_done(self, code: int, _status) -> None:
        self.status.setText("exited %s" % code)
        self._append("\n[exit %s]\n" % code)
        hub = self.window()
        if hub is not None and hasattr(hub, "on_panel_exit"):
            hub.on_panel_exit(self)

    def _append(self, text: str) -> None:
        self.view.moveCursor(QTextCursor.End)
        self.view.insertPlainText(text)
        self.view.moveCursor(QTextCursor.End)


class FileTailTab(QWidget):
    """Live-tail a log file (battle / LOC dedicated stdout)."""

    def __init__(self, title: str, path: Path, parent=None):
        super().__init__(parent)
        self.title = title
        self.path = path
        self._pos = 0
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(8000)
        self.view.setFont(QFont("Consolas", 10))
        self.view.setStyleSheet(
            "QPlainTextEdit { background:#0b1220; color:#9fd4a8; border:none; }"
        )
        self.status = QLabel(str(path))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(self.status)
        lay.addWidget(self.view, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(400)

    def _tick(self) -> None:
        try:
            if not self.path.is_file():
                return
            size = self.path.stat().st_size
            if size < self._pos:
                self._pos = 0
            if size == self._pos:
                return
            with self.path.open("r", encoding="utf-8", errors="replace") as f:
                f.seek(self._pos)
                chunk = f.read()
                self._pos = f.tell()
            if chunk:
                self.view.moveCursor(QTextCursor.End)
                self.view.insertPlainText(chunk)
                self.view.moveCursor(QTextCursor.End)
        except OSError:
            pass


class LocLogsTab(QWidget):
    """Tail LOC dedicated stdout files + shared dedicated_rgl_log.txt."""

    def __init__(self, log_dir: Path, runtime: Path, parent=None):
        super().__init__(parent)
        self.log_dir = log_dir
        self.runtime = runtime
        self._pos: dict[str, int] = {}
        self._hinted = False
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(8000)
        self.view.setFont(QFont("Consolas", 10))
        self.view.setStyleSheet(
            "QPlainTextEdit { background:#0b1220; color:#c9b87a; border:none; }"
        )
        self.status = QLabel("%s  +  dedicated_rgl_log.txt" % log_dir)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(self.status)
        lay.addWidget(self.view, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(500)
        self.view.insertPlainText(
            "(LOC dedicated rarely writes to stdout — watching loc_logs/*.log "
            "and dedicated_rgl_log.txt. Start/ready lines are in Location manager tab.)\n\n"
        )

    def _append(self, label: str, chunk: str) -> None:
        if not chunk:
            return
        self.view.moveCursor(QTextCursor.End)
        self.view.insertPlainText("[%s]\n%s" % (label, chunk))
        if not chunk.endswith("\n"):
            self.view.insertPlainText("\n")
        self.view.moveCursor(QTextCursor.End)

    def _tick(self) -> None:
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            paths = list(sorted(self.log_dir.glob("*.log")))
            rgl = self.runtime / "dedicated_rgl_log.txt"
            if rgl.is_file():
                paths.append(rgl)
            for path in paths:
                key = str(path)
                pos = self._pos.get(key, 0)
                size = path.stat().st_size
                if size < pos:
                    pos = 0
                if size == pos:
                    continue
                with path.open("r", encoding="utf-8", errors="replace") as f:
                    f.seek(pos)
                    chunk = f.read()
                    self._pos[key] = f.tell()
                self._append(path.name, chunk)
        except OSError:
            pass


class Hub(QMainWindow):
    def __init__(self, bundle: Path, role: str, auto_start: bool = True):
        super().__init__()
        self.bundle = bundle
        self.role = role
        self._stopping = False
        self.setWindowTitle("WoR Console Hub — %s" % bundle.name)
        self.resize(1100, 720)

        self.tabs = QTabWidget()
        root = QWidget()
        lay = QVBoxLayout(root)
        top = QHBoxLayout()
        self.btn_all = QPushButton("Start all")
        self.btn_stop_all = QPushButton("Stop all")
        self.btn_all.clicked.connect(self.start_all)
        self.btn_stop_all.clicked.connect(self.stop_all)
        top.addWidget(QLabel("Bundle: %s" % bundle))
        top.addStretch(1)
        if role == "client":
            self.btn_logout = QPushButton("Log out and close")
            self.btn_logout.clicked.connect(self._log_out)
            top.addWidget(self.btn_logout)
        top.addWidget(self.btn_all)
        top.addWidget(self.btn_stop_all)
        lay.addLayout(top)
        lay.addWidget(self.tabs, 1)
        self.setCentralWidget(root)

        self.panels: list[ProcessTab] = []
        jobs = list(SERVER_JOBS) if role == "server" else []
        if role == "client":
            slot = 0
            cfg = bundle / "config.json"
            if cfg.is_file():
                try:
                    import json
                    slot = 1 if int(json.loads(cfg.read_text()).get("player_slot", 0)) == 1 else 0
                except Exception:
                    slot = 0
            jobs = [
                # Campaign first — bridges need campaign pid on disk.
                ("Campaign", "CampaignMP_Phase_Lityum/start_litdum_client.py",
                 "CampaignMP_Phase_Lityum", ["--no-sidecars", str(slot)]),
                ("Battle stack sync", "CampaignMP_Phase_Lityum/start_battle_stack_sync.py",
                 "CampaignMP_Phase_Lityum", [str(slot)]),
                ("Battle bridge", "CampaignMP_Phase_Lityum/start_battle_bridge.py",
                 "CampaignMP_Phase_Lityum", [str(slot)]),
                ("Net link", "CampaignMP_Phase_Lityum/start_net_link.py",
                 "CampaignMP_Phase_Lityum", [str(slot)]),
                ("Location bridge", "CampaignMP_Phase_Lityum/start_location_bridge.py",
                 "CampaignMP_Phase_Lityum", [str(slot)]),
                # Nopause WndProc subclass crashes Warband — do not auto-start.
            ]

        for title, rel, cwd_rel, argv in jobs:
            panel = ProcessTab(
                title,
                bundle / rel,
                bundle / cwd_rel,
                argv,
            )
            self.panels.append(panel)
            self.tabs.addTab(panel, title)

        # Extra log tabs (dedicated exes have no useful console under WOR_EMBEDDED)
        if role == "server":
            battle_log = bundle / "CampaignMP_Phase_Lityum" / "litdum_battle.log"
            self.tabs.addTab(FileTailTab("Battle log", battle_log), "Battle log")
            loc_dir = bundle / "CampaignMP_Phase10" / "runtime" / "loc_logs"
            loc_rt = bundle / "CampaignMP_Phase10" / "runtime"
            self.tabs.addTab(LocLogsTab(loc_dir, loc_rt), "LOC logs")

        note = QLabel(
            "Python + LOC/Battle logs live here (WOR_EMBEDDED). "
            "Game window stays separate. Client bat opens this hub + campaign."
        )
        note.setWordWrap(True)
        lay.addWidget(note)

        if auto_start:
            QTimer.singleShot(400, self.start_all)

    def start_all(self) -> None:
        if self.role == "client":
            # Launch game first; bridges need phase7_pids / campaign process.
            ready = self.bundle / "CampaignMP_Phase_Lityum" / "campaign_hub_ready.txt"
            try:
                ready.unlink()
            except OSError:
                pass
            for p in self.panels:
                if p.title == "Campaign":
                    p.start()
            self._sidecar_deadline = 0
            QTimer.singleShot(1000, self._wait_campaign_then_sidecars)
            return
        for p in self.panels:
            p.start()

    def _wait_campaign_then_sidecars(self) -> None:
        ready = self.bundle / "CampaignMP_Phase_Lityum" / "campaign_hub_ready.txt"
        self._sidecar_deadline = getattr(self, "_sidecar_deadline", 0) + 1
        if ready.is_file() or self._sidecar_deadline >= 90:
            self._start_client_sidecars()
            return
        QTimer.singleShot(1000, self._wait_campaign_then_sidecars)

    def _start_client_sidecars(self) -> None:
        for p in self.panels:
            if p.title != "Campaign":
                p.start()

    def on_panel_exit(self, panel: "ProcessTab") -> None:
        if self._stopping or self.role != "client":
            return
        if panel.title != "Location bridge":
            return
        camp = next((p for p in self.panels if p.title == "Campaign"), None)
        if camp is None or camp.proc.state() == QProcess.NotRunning:
            return
        self._append_bridge_note("Location bridge exited — restarting in 2s...")
        QTimer.singleShot(2000, panel.start)

    def _append_bridge_note(self, msg: str) -> None:
        for p in self.panels:
            if p.title == "Location bridge":
                p._append("\n[hub] %s\n" % msg)
                return

    def stop_all(self) -> None:
        self._stopping = True
        for p in self.panels:
            p.stop()

    def _log_out(self) -> None:
        import server_access

        server_access.forget_session()
        self.close()

    def closeEvent(self, event) -> None:
        # spontaneous=True: the window system asked (user clicked X, or another
        # process sent WM_CLOSE). False: this app closed itself.
        _exit_log("closeEvent spontaneous=%s" % event.spontaneous())
        self._stopping = True
        self.stop_all()
        super().closeEvent(event)


_CTRL_HANDLER = None


def _exit_log(msg: str) -> None:
    """Why did the hub go away? Appended to hub_exit.log next to this file."""
    try:
        import time

        with (HERE / "hub_exit.log").open("a", encoding="utf-8") as f:
            f.write("%s pid=%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), __import__("os").getpid(), msg))
    except OSError:
        pass


def _watch_console_events() -> None:
    """Log console close / logoff / shutdown signals (they kill the hub hard)."""
    global _CTRL_HANDLER
    try:
        import ctypes

        names = {0: "CTRL_C", 1: "CTRL_BREAK", 2: "CTRL_CLOSE (console window closed)", 5: "LOGOFF", 6: "SHUTDOWN"}

        @ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)
        def handler(kind):
            _exit_log("console event %s" % names.get(int(kind), kind))
            return 0

        _CTRL_HANDLER = handler
        ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, 1)
    except Exception as exc:  # noqa: BLE001
        _exit_log("console watch failed: %s" % exc)


_JOB = None


def _children_die_with_hub() -> None:
    """Put the hub in a Windows job that kills every process in it when the
    last handle closes, i.e. when the hub dies in any way. Everything the hub
    starts afterwards (controller, world host, games, sidecars) is in it.
    12.12.2026: closing the console windows killed the hubs hard and left the
    controller, the world host supervisor and three link sidecars running;
    the next start fought them for the port and slot 2."""
    global _JOB
    try:
        import ctypes
        from ctypes import wintypes

        class BASIC(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps",
                                                        "ReadBytes", "WriteBytes", "OtherBytes")]

        class EXTENDED(ctypes.Structure):
            _fields_ = [("Basic", BASIC), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        job = k32.CreateJobObjectW(None, None)
        info = EXTENDED()
        info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = k32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info))
        ok = ok and k32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(k32.GetCurrentProcess()))
        if ok:
            _JOB = job  # never closed: the handle goes when the hub process does
            _exit_log("children die with the hub (job object)")
        else:
            _exit_log("job object failed: error %s" % ctypes.get_last_error())
    except Exception as exc:  # noqa: BLE001
        _exit_log("job object failed: %s" % exc)


def main() -> int:
    _exit_log("hub start argv=%s" % " ".join(sys.argv[1:]))
    _watch_console_events()
    _children_die_with_hub()
    import atexit

    atexit.register(lambda: _exit_log("hub python exit (atexit)"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=("server", "client", "auto"), default="auto")
    ap.add_argument("--bundle", default="", help="server/ or client_a/ path")
    ap.add_argument("--no-auto", action="store_true", help="do not Start all on open")
    args = ap.parse_args()

    bundle = Path(args.bundle).resolve() if args.bundle else BUNDLE
    if (HERE / "start_server.py").is_file():
        bundle = HERE
    elif (HERE.parent / "start_server.bat").is_file() or (HERE.parent / "start_client.bat").is_file():
        bundle = HERE.parent

    role = args.role
    if role == "auto":
        if (bundle / "start_server.bat").is_file() or (bundle / "start_server.py").is_file():
            role = "server"
        else:
            role = "client"

    app = QApplication(sys.argv)
    if role == "client":
        from login_dialog import ensure_login

        app.setQuitOnLastWindowClosed(False)     # the login window closes first
        if ensure_login() is None:
            return 0
        app.setQuitOnLastWindowClosed(True)
    win = Hub(bundle, role, auto_start=not args.no_auto)
    win.show()
    return app.exec_() if hasattr(app, "exec_") else app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
