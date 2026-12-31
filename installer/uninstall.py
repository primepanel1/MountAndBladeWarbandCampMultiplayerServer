#!/usr/bin/env python3
"""Remove this installation. Steam's own files are only linked here: the links
go first, so that nothing behind them is touched."""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path

import steam

ROOT = Path(__file__).resolve().parent.parent


def ask(text: str, flags: int) -> int:
    return ctypes.windll.user32.MessageBoxW(None, text, "War Of Realms", flags | 0x10000)


def unlink_folders(root: Path) -> int:
    """Remove every junction below root, never what it points to."""
    count = 0
    with os.scandir(root) as entries:
        for entry in list(entries):
            if entry.is_dir(follow_symlinks=False) or entry.is_symlink() or os.path.isdir(entry.path):
                if os.lstat(entry.path).st_file_attributes & 0x400:
                    os.rmdir(entry.path)
                    count += 1
                else:
                    count += unlink_folders(Path(entry.path))
    return count


def forget(role: str) -> None:
    """Shortcuts and the Windows entry, if they are this folder's and not another copy's."""
    import winreg

    entry = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\WarOfRealms-" + role
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, entry) as key:
            if Path(winreg.QueryValueEx(key, "InstallLocation")[0]) != ROOT:
                return
    except OSError:
        return
    name = "War Of Realms" + (" Server" if role == "server" else "")
    code = ("foreach ($d in 'Desktop','Programs') { Remove-Item -ErrorAction SilentlyContinue "
            "-LiteralPath (Join-Path ([Environment]::GetFolderPath($d)) ($env:WOR_NAME + '.lnk')) }")
    subprocess.run([steam.POWERSHELL, "-NoProfile", "-Command", code],
                   env=dict(os.environ, WOR_NAME=name), creationflags=0x08000000)
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, entry)


def main() -> int:
    try:
        info = json.loads((ROOT / "install.json").read_text(encoding="utf-8"))
        role = info["role"]
    except (OSError, ValueError, KeyError):
        ask("Bu klasör bir War Of Realms kurulumu değil. / Not an installation:\n%s" % ROOT, 0x10)
        return 1
    if (ROOT / ".git").exists():
        return 1
    text = "War Of Realms kaldırılsın mı? Bu klasör silinir:\nRemove War Of Realms? This folder is deleted:\n\n%s" % ROOT
    if role == "server":
        text += ("\n\nHesaplar ve dünya da silinir (server\\campaign\\pgdata). Saklamak istiyorsan önce yedekle: accounts.bat backup, sonra server\\campaign\\backups klasörünü kopyala."
                 "\nThe accounts and the world are deleted too.")
    if "--yes" not in sys.argv and ask(text, 0x134) != 6:       # yes/no, warning, "no" is the default
        return 1
    if role == "server" and (ROOT / "server/campaign/pgdata").is_dir():
        subprocess.run([sys.executable, str(ROOT / "server/campaign/external_controller/pg_server.py"), "stop"],
                       creationflags=0x08000000)
    try:
        unlink_folders(ROOT)
    except OSError as exc:
        ask("Oyun veya sunucu hâlâ açık olabilir. / Still running?\n%s" % exc, 0x10)
        return 1
    forget(role)
    # Python itself runs from this folder: the rest goes when it has ended.
    subprocess.Popen('cmd /d /c "ping -n 4 127.0.0.1 >nul & rmdir /s /q "%s""' % ROOT, cwd=os.environ["SystemRoot"],
                     creationflags=0x08000000)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
