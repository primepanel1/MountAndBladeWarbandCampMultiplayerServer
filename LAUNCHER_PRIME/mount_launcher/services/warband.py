"""Mount & Blade: Warband — launcher penceresini atla, moda direkt gir.

Kayıt defteri mod seçimi + gizli Oyna tıklaması (warband-launcher-kit mantığı).
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
import time
from pathlib import Path

from mount_launcher.config import BASE_DIR

WARBAND_WINDOW_CLASS = "#32770"
WARBAND_WINDOW_TITLE = "Mount&Blade Warband"
IDC_PLAY_BUTTON = 1029
WM_COMMAND = 0x0111
BM_CLICK = 0x00F5
SW_HIDE = 0
HIGH_PRIORITY_CLASS = 0x00000080
INFINITE = 0xFFFFFFFF

WARBAND_REG_PATHS = (
    r"SOFTWARE\Mount&Blade Warband",
    r"SOFTWARE\WOW6432Node\Mount&Blade Warband",
)

DEFAULT_WARBAND_MOD = "Diplomacy 4.litdum"


class WarbandLaunchError(Exception):
    pass


def _is_windows() -> bool:
    return sys.platform == "win32"


def _user32():
    return ctypes.windll.user32


def _read_registry_install_path() -> str:
    if not _is_windows():
        return ""
    import winreg

    for reg_path in WARBAND_REG_PATHS:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path) as key:
                for name in ("Install_Path",):
                    try:
                        val, _ = winreg.QueryValueEx(key, name)
                        if val:
                            return str(val).strip()
                    except OSError:
                        pass
                try:
                    val, _ = winreg.QueryValueEx(key, "")
                    if val:
                        return str(val).strip()
                except OSError:
                    pass
        except OSError:
            continue
    return ""


def set_active_mod(mod: str) -> None:
    if not _is_windows():
        raise WarbandLaunchError("Warband yalnızca Windows'ta başlatılabilir.")
    import winreg

    mod = (mod or DEFAULT_WARBAND_MOD).strip() or DEFAULT_WARBAND_MOD
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER,
        r"Software\MountAndBladeWarbandKeys",
        0,
        winreg.KEY_SET_VALUE,
    ) as key:
        winreg.SetValueEx(key, "last_module_warband", 0, winreg.REG_SZ, mod)


def find_warband_exe(configured: str = "") -> Path | None:
    candidates: list[Path] = []

    raw = (configured or "").strip()
    if raw:
        p = Path(raw)
        if p.is_file():
            candidates.append(p)
        elif p.is_dir():
            candidates.append(p / "mb_warband.exe")

    candidates.append(BASE_DIR / "mb_warband.exe")

    install = _read_registry_install_path()
    if install:
        candidates.append(Path(install) / "mb_warband.exe")

    for path in candidates:
        if path.is_file() and path.name.lower() == "mb_warband.exe":
            return path.resolve()
    return None


def list_installed_mods(warband_exe: Path) -> list[str]:
    modules_dir = warband_exe.parent / "Modules"
    if not modules_dir.is_dir():
        return []
    return sorted(
        d.name
        for d in modules_dir.iterdir()
        if d.is_dir() and not d.name.startswith(".")
    )


def resolve_mod_name(warband_exe: Path, requested: str) -> str:
    """Modules klasöründeki gerçek klasör adını bul."""
    requested = (requested or DEFAULT_WARBAND_MOD).strip() or DEFAULT_WARBAND_MOD
    mods = list_installed_mods(warband_exe)
    if not mods:
        return requested
    if requested in mods:
        return requested

    req_lower = requested.lower()
    for name in mods:
        if name.lower() == req_lower:
            return name

    for name in mods:
        if req_lower in name.lower() or name.lower() in req_lower:
            return name

    for name in mods:
        if "diplomacy" in name.lower():
            return name

    return requested


def validate_mod(warband_exe: Path, mod: str) -> str:
    resolved = resolve_mod_name(warband_exe, mod)
    mods = list_installed_mods(warband_exe)
    if mods and resolved not in mods:
        sample = ", ".join(mods[:8])
        more = f" … (+{len(mods) - 8})" if len(mods) > 8 else ""
        raise WarbandLaunchError(
            f"Mod bulunamadı: {mod!r}\n"
            f"Modules klasöründeki modlar: {sample}{more}"
        )
    return resolved


def find_wse_loader(warband_exe: Path) -> Path | None:
    game_dir = warband_exe.parent
    for candidate in (BASE_DIR / "WSELoader.exe", game_dir / "WSELoader.exe"):
        if candidate.is_file():
            return candidate.resolve()
    return None


def _wait_for_input_idle(process_handle: int) -> None:
    """WaitForInputIdle user32.dll içindedir (kernel32 değil)."""
    rc = _user32().WaitForInputIdle(process_handle, INFINITE)
    if rc != 0:
        time.sleep(1.0)


def _find_launcher_dialog(deadline: float) -> int:
    user32 = _user32()
    h_dialog = 0
    while not h_dialog:
        if time.monotonic() > deadline:
            raise WarbandLaunchError("Warband launcher penceresi açılmadı.")
        h_dialog = user32.FindWindowW(WARBAND_WINDOW_CLASS, WARBAND_WINDOW_TITLE)
        if not h_dialog:
            time.sleep(0.05)
    return h_dialog


def _click_play_hidden(h_dialog: int) -> None:
    """Launcher'ı gizle ve Oyna'ya bas — kullanıcı pencereyi görmez."""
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
    time.sleep(0.15)
    user32.ShowWindow(h_dialog, SW_HIDE)


def launch_warband(cfg: dict) -> str:
    if not _is_windows():
        raise WarbandLaunchError("Warband yalnızca Windows'ta başlatılabilir.")

    use_wse = bool(cfg.get("use_wse", False))
    requested_mod = str(cfg.get("warband_mod", DEFAULT_WARBAND_MOD)).strip() or DEFAULT_WARBAND_MOD

    warband_exe = find_warband_exe(cfg.get("game_executable", ""))
    if not warband_exe:
        raise WarbandLaunchError(
            "mb_warband.exe bulunamadı.\n"
            "Ayarlar'dan oyun yolunu seçin veya mb_warband.exe'yi launcher klasörüne koyun."
        )

    mod = validate_mod(warband_exe, requested_mod)
    set_active_mod(mod)

    if use_wse:
        wse = find_wse_loader(warband_exe)
        if not wse:
            raise WarbandLaunchError("WSELoader.exe bulunamadı.")
        cmd = f'"{wse}" --path "{warband_exe}"'
        proc = subprocess.Popen(cmd, shell=True, creationflags=HIGH_PRIORITY_CLASS)
    else:
        proc = subprocess.Popen(
            [str(warband_exe)],
            cwd=str(warband_exe.parent),
            creationflags=HIGH_PRIORITY_CLASS,
        )

    handle = int(proc._handle)  # noqa: SLF001
    try:
        _wait_for_input_idle(handle)
    except Exception:
        time.sleep(1.5)

    deadline = time.monotonic() + 120.0
    h_dialog = _find_launcher_dialog(deadline)
    _click_play_hidden(h_dialog)

    mode = "WSE" if use_wse else "Warband"
    return f"{mode} · {mod}"
