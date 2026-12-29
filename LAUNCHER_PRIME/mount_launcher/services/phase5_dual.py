"""Phase 5 dual-instance test: controller + Warband A5 + Warband B5."""

from __future__ import annotations

import ctypes
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from pathlib import Path
from typing import Callable

from mount_launcher.services.warband import (
    BM_CLICK,
    HIGH_PRIORITY_CLASS,
    IDC_PLAY_BUTTON,
    SW_HIDE,
    WARBAND_WINDOW_CLASS,
    WARBAND_WINDOW_TITLE,
    WM_COMMAND,
    WarbandLaunchError,
    _user32,
    _wait_for_input_idle,
    find_warband_exe,
    set_active_mod,
    validate_mod,
)

CREATE_NEW_CONSOLE = 0x00000010
SWP_SHOWWINDOW = 0x0040
SM_CXSCREEN = 0
SM_CYSCREEN = 1
ENUM_WINDOWS_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

MOD_A = "RemotePlayerPhase5A"
MOD_B = "RemotePlayerPhase5B"
PROGRESS_CB = Callable[[str], None]


def _progress(cb: PROGRESS_CB | None, msg: str) -> None:
    if cb:
        cb(msg)


def _controller_health_urls() -> tuple[str, ...]:
    return (
        "http://127.0.0.1/health",
        "http://127.0.0.1:80/health",
        "http://127.0.0.1:27100/health",
        "http://127.0.0.1:8080/health",
    )


def controller_is_up() -> bool:
    for url in _controller_health_urls():
        try:
            with urllib.request.urlopen(url, timeout=0.6) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            continue
    return False


def _wait_controller(timeout: float = 12.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if controller_is_up():
            return
        time.sleep(0.25)
    raise WarbandLaunchError(
        "Phase 5 controller HTTP yanıt vermedi.\n"
        "CampaignMP_Phase5\\external_controller\\controller.py çalışıyor mu?"
    )


def _ensure_phase5_exes(warband_exe: Path) -> tuple[Path, Path]:
    exe_a = warband_exe.parent / "mb_warband_p5a.exe"
    exe_b = warband_exe.parent / "mb_warband_p5b.exe"
    for dst in (exe_a, exe_b):
        if not dst.is_file():
            shutil.copy2(warband_exe, dst)
    return exe_a, exe_b


def _window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    _user32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _find_dialog_for_pid(pid: int, deadline: float) -> int:
    user32 = _user32()
    found: list[int] = []

    def callback(hwnd, _lparam):
        class_buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, class_buf, 64)
        if class_buf.value != WARBAND_WINDOW_CLASS:
            return True
        title_buf = ctypes.create_unicode_buffer(128)
        user32.GetWindowTextW(hwnd, title_buf, 128)
        if title_buf.value != WARBAND_WINDOW_TITLE:
            return True
        if _window_pid(hwnd) == pid:
            found.append(int(hwnd))
        return True

    enum_cb = ENUM_WINDOWS_PROC(callback)
    while not found:
        if time.monotonic() > deadline:
            raise WarbandLaunchError(
                f"Warband launcher penceresi açılmadı (pid {pid})."
            )
        user32.EnumWindows(enum_cb, 0)
        if not found:
            time.sleep(0.05)
    return found[0]


def _click_play_hidden(h_dialog: int) -> None:
    user32 = _user32()
    user32.ShowWindow(h_dialog, SW_HIDE)
    deadline = time.monotonic() + 30.0
    h_play = 0
    while not h_play:
        if time.monotonic() > deadline:
            raise WarbandLaunchError("Oyna düğmesi bulunamadı.")
        h_play = user32.GetDlgItem(h_dialog, IDC_PLAY_BUTTON)
        if not h_play:
            time.sleep(0.05)
    user32.SendMessageW(h_play, BM_CLICK, 0, 0)
    user32.SendMessageW(h_dialog, WM_COMMAND, IDC_PLAY_BUTTON, h_play)
    time.sleep(0.2)
    user32.ShowWindow(h_dialog, SW_HIDE)


def _launch_one(exe: Path, mod: str, progress: PROGRESS_CB | None) -> subprocess.Popen:
    modules_exe = exe.parent / "mb_warband.exe"
    if not modules_exe.is_file():
        modules_exe = exe
    mod = validate_mod(modules_exe, mod)
    set_active_mod(mod)
    _progress(progress, f"Mod seçildi: {mod}")
    proc = subprocess.Popen(
        [str(exe)],
        cwd=str(exe.parent),
        creationflags=HIGH_PRIORITY_CLASS,
    )
    handle = int(proc._handle)  # noqa: SLF001
    try:
        _wait_for_input_idle(handle)
    except Exception:
        time.sleep(1.5)
    h_dialog = _find_dialog_for_pid(int(proc.pid), time.monotonic() + 120.0)
    _click_play_hidden(h_dialog)
    return proc


def _largest_window_for_pid(pid: int) -> int:
    user32 = _user32()
    best = [0, 0]

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        if _window_pid(hwnd) != pid:
            return True
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
        if area > best[1]:
            best[0] = int(hwnd)
            best[1] = area
        return True

    user32.EnumWindows(ENUM_WINDOWS_PROC(callback), 0)
    return best[0]


def _tile_windows(pid_a: int, pid_b: int) -> None:
    user32 = _user32()
    screen_w = int(user32.GetSystemMetrics(SM_CXSCREEN))
    screen_h = int(user32.GetSystemMetrics(SM_CYSCREEN))
    half = screen_w // 2
    deadline = time.monotonic() + 25.0
    hwnd_a = hwnd_b = 0
    while time.monotonic() < deadline and (not hwnd_a or not hwnd_b):
        hwnd_a = hwnd_a or _largest_window_for_pid(pid_a)
        hwnd_b = hwnd_b or _largest_window_for_pid(pid_b)
        time.sleep(0.4)
    if hwnd_a:
        user32.SetWindowPos(hwnd_a, 0, 0, 0, half, screen_h, SWP_SHOWWINDOW)
    if hwnd_b:
        user32.SetWindowPos(hwnd_b, 0, half, 0, screen_w - half, screen_h, SWP_SHOWWINDOW)


def start_phase5_controller(warband_root: Path, progress: PROGRESS_CB | None) -> None:
    if controller_is_up():
        _progress(progress, "Controller zaten çalışıyor")
        return
    controller = (
        warband_root / "CampaignMP_Phase5" / "external_controller" / "controller.py"
    )
    if not controller.is_file():
        raise WarbandLaunchError(f"controller.py yok:\n{controller}")
    _progress(progress, "GET log (controller) açılıyor…")
    subprocess.Popen(
        [sys.executable, str(controller)],
        cwd=str(controller.parent),
        creationflags=CREATE_NEW_CONSOLE,
    )
    _wait_controller()


def launch_phase5_dual(cfg: dict, progress: PROGRESS_CB | None = None) -> str:
    if sys.platform != "win32":
        raise WarbandLaunchError("Warband yalnızca Windows'ta başlatılabilir.")

    warband_exe = find_warband_exe(cfg.get("game_executable", ""))
    if not warband_exe:
        raise WarbandLaunchError("mb_warband.exe bulunamadı.")

    root = warband_exe.parent
    start_phase5_controller(root, progress)

    exe_a, exe_b = _ensure_phase5_exes(warband_exe)
    _progress(progress, "Oyuncu A5 başlatılıyor…")
    proc_a = _launch_one(exe_a, MOD_A, progress)
    time.sleep(2.0)
    _progress(progress, "Oyuncu B5 başlatılıyor…")
    proc_b = _launch_one(exe_b, MOD_B, progress)
    _progress(progress, "Pencereler yan yana yerleştiriliyor…")
    try:
        _tile_windows(int(proc_a.pid), int(proc_b.pid))
    except Exception:
        pass
    return "A5 + B5 açıldı. Nopause kapalı (siyah ekran çökmesi)."
