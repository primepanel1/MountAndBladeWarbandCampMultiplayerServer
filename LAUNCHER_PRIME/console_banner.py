"""ASCII banner helpers for Warband / Litdum console windows."""

from __future__ import annotations

import sys
from pathlib import Path

_LAUNCHER = Path(__file__).resolve().parent

# Dosya adları LAUNCHER_PRIME kökünde (kullanıcı buraya koyuyor).
_BANNER_FILES: dict[str, str] = {
    "location": "town-castle-village-arena-tawern-ascii.txt",
    "server": "server-ascii.txt",
    "ipc": "ipc-listener-ascii.txt",
    # İsteğe bağlı — dosya yoksa sessizce atlanır.
    "bridge": "location-bridge-ascii.txt",
    "battle": "battle-ascii.txt",
}

_TITLES: dict[str, str] = {
    "location": "Litdum · Location (köy/kale/arena)",
    "server": "Litdum · HTTP Server (pozisyon/poll)",
    "ipc": "Litdum · IPC Location Manager",
    "bridge": "Litdum · Location Bridge",
    "battle": "Litdum · Battle Dedicated (7248)",
}


def banner_path(kind: str) -> Path | None:
    name = _BANNER_FILES.get(kind)
    if not name:
        return None
    path = _LAUNCHER / name
    return path if path.is_file() else None


def set_console_title(title: str) -> None:
    if sys.platform != "win32" or not title:
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleTitleW(str(title))
    except OSError:
        pass


def _ensure_utf8_stdout() -> None:
    if sys.platform != "win32":
        return
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError, ValueError):
        pass


def print_banner(kind: str, *, title: str | None = None) -> bool:
    """Banner yazdır; dosya yoksa False."""
    path = banner_path(kind)
    win_title = title or _TITLES.get(kind, "")
    if win_title:
        set_console_title(win_title)
    if path is None:
        if win_title:
            _ensure_utf8_stdout()
            print("[%s]" % win_title, flush=True)
        return False
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    if text and not text.endswith("\n"):
        text += "\n"
    _ensure_utf8_stdout()
    print(text, end="", flush=True)
    print(flush=True)
    return True
