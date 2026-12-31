"""Show/hide Warband windows by PID. Do not subclass WndProc (that black-screened)."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import List, Tuple

SW_HIDE = 0
SW_MINIMIZE = 6
SW_SHOW = 5
SW_RESTORE = 9

user32 = ctypes.windll.user32
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

# WSE2 registers class "WSE2_Window" (CreateWindowExW in FUN_004875b0).
# Vanilla/legacy also exposes "DlEmWin"; a tiny second HWND (loading strip)
# produces the orange "closed tab" if we ShowWindow it.
_MAIN_CLASSES = ("WSE2_Window", "DlEmWin")
_MIN_MAIN_AREA = 80_000  # ~400x200 — ignore splash / progress strips


def _window_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(int(hwnd), buf, 256)
    return buf.value or ""


def _window_title(hwnd: int) -> str:
    n = user32.GetWindowTextLengthW(int(hwnd))
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(int(hwnd), buf, n + 1)
    return buf.value or ""


def _window_area(hwnd: int) -> int:
    rect = wintypes.RECT()
    if not user32.GetWindowRect(int(hwnd), ctypes.byref(rect)):
        return 0
    return max(0, int(rect.right - rect.left)) * max(0, int(rect.bottom - rect.top))


def hwnds_for_pid(pid: int) -> List[int]:
    found: List[int] = []

    @WNDENUMPROC
    def callback(hwnd, _lparam):
        proc = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc))
        if int(proc.value) == int(pid) and user32.IsWindow(hwnd):
            found.append(int(hwnd))
        return True

    user32.EnumWindows(callback, 0)
    return found


def main_hwnds_for_pid(pid: int) -> List[int]:
    """Real game windows only — drop tiny loading strips."""
    scored: List[Tuple[int, int]] = []
    for hwnd in hwnds_for_pid(pid):
        cls = _window_class(hwnd)
        area = _window_area(hwnd)
        title = _window_title(hwnd)
        # Prefer WSE2_Window over legacy DlEmWin when both exist.
        bonus = 10_000_000 if cls == "WSE2_Window" else 0
        if cls in _MAIN_CLASSES and area >= _MIN_MAIN_AREA:
            scored.append((bonus + area, hwnd))
        elif title and ("Mount" in title or "WSE2" in title) and area >= _MIN_MAIN_AREA:
            scored.append((area, hwnd))
    scored.sort(reverse=True)
    return [h for _, h in scored]


def hide_aux_hwnds_for_pid(pid: int) -> int:
    """Hide tiny splash/progress windows; leave the main view alone."""
    mains = set(main_hwnds_for_pid(pid))
    n = 0
    for hwnd in hwnds_for_pid(pid):
        if hwnd in mains:
            continue
        cls = _window_class(hwnd)
        area = _window_area(hwnd)
        if cls in _MAIN_CLASSES and area < _MIN_MAIN_AREA:
            if user32.IsWindowVisible(hwnd):
                user32.ShowWindow(hwnd, SW_HIDE)
                n += 1
    return n


def nudge_hwnd_redraw(hwnd: int) -> None:
    """Bring WSE2 (DlEmWin) to front without minimize — minimize blacks the 3D view."""
    try:
        HWND_TOPMOST = -1
        HWND_NOTOPMOST = -2
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_SHOWWINDOW = 0x0040
        user32.ShowWindow(int(hwnd), SW_SHOW)
        if user32.IsIconic(int(hwnd)):
            user32.ShowWindow(int(hwnd), SW_RESTORE)
        user32.SetWindowPos(
            int(hwnd),
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
        )
        user32.SetForegroundWindow(int(hwnd))
        user32.BringWindowToTop(int(hwnd))
        user32.InvalidateRect(int(hwnd), None, True)
        user32.UpdateWindow(int(hwnd))
        user32.SetWindowPos(
            int(hwnd),
            HWND_NOTOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
        )
        user32.SetForegroundWindow(int(hwnd))
    except Exception:
        pass


def nudge_pid_redraw(pid: int) -> int:
    hide_aux_hwnds_for_pid(pid)
    targets = main_hwnds_for_pid(pid) or hwnds_for_pid(pid)
    n = 0
    for hwnd in targets:
        nudge_hwnd_redraw(hwnd)
        n += 1
    return n


def set_pid_visible(pid: int, visible: bool) -> int:
    """Idempotent — only touches a window whose state actually differs.

    SW_RESTORE un-maximizes, so unconditionally restoring on every poll fights
    the player over the window size. When showing, only the main game window
    is revealed; tiny DlEmWin strips stay hidden.
    """
    if visible:
        hide_aux_hwnds_for_pid(pid)
        targets = main_hwnds_for_pid(pid) or hwnds_for_pid(pid)
    else:
        targets = hwnds_for_pid(pid)
    n = 0
    for hwnd in targets:
        if visible:
            if not user32.IsWindowVisible(hwnd):
                user32.ShowWindow(hwnd, SW_SHOW)
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
                user32.InvalidateRect(hwnd, None, True)
                user32.UpdateWindow(hwnd)
        elif user32.IsWindowVisible(hwnd):
            user32.ShowWindow(hwnd, SW_HIDE)
        n += 1
    return n
