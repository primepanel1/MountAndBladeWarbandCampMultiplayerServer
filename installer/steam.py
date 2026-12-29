"""Find Steam, Warband and the Workshop mod on this PC. Reads only."""
from __future__ import annotations

import os
import re
from pathlib import Path

WARBAND_ID = "48700"
MOD_ID = "1518700104"
GAME_PAGE = ("steam://install/" + WARBAND_ID, "https://store.steampowered.com/app/" + WARBAND_ID)
MOD_PAGE = ("steam://url/CommunityFilePage/" + MOD_ID,
            "https://steamcommunity.com/sharedfiles/filedetails/?id=" + MOD_ID)

# By full path: a damaged PATH must not stop the setup.
POWERSHELL = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0",
                          "powershell.exe")


def steam_dir() -> Path | None:
    import winreg

    for root, key, name in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath")):
        try:
            with winreg.OpenKey(root, key) as k:
                path = Path(winreg.QueryValueEx(k, name)[0])
        except OSError:
            continue
        if path.is_dir():
            return path.resolve()
    return None


def libraries(steam: Path) -> list:
    """Every Steam library folder, the one of Steam itself first."""
    out = [steam]
    try:
        text = (steam / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for raw in re.findall(r'"path"\s+"([^"]+)"', text):
        path = Path(raw.replace("\\\\", "\\"))
        if path.is_dir() and not any(os.path.normcase(path) == os.path.normcase(p) for p in out):
            out.append(path)
    return out


def is_game(path: Path) -> bool:
    return (path / "mb_warband.exe").is_file() and (path / "Modules" / "Native" / "module.ini").is_file()


def is_mod(path: Path) -> bool:
    return (path / "scripts.txt").is_file() and (path / "Resource").is_dir()


def game_in(library: Path) -> Path | None:
    apps = library / "steamapps"
    name = "MountBlade Warband"
    try:
        manifest = (apps / ("appmanifest_%s.acf" % WARBAND_ID)).read_text(encoding="utf-8", errors="replace")
        found = re.search(r'"installdir"\s+"([^"]+)"', manifest)
        name = found.group(1) if found else name
    except OSError:
        pass
    path = apps / "common" / name
    return path if is_game(path) else None


def mod_for(game: Path) -> Path | None:
    """Steam keeps a game's Workshop items in the library the game is in."""
    path = game.parent.parent / "workshop" / "content" / WARBAND_ID / MOD_ID
    return path if is_mod(path) else None


def find(steam: Path | None = None) -> tuple:
    """(game folder, Workshop mod folder); None for what is not there."""
    steam = steam or steam_dir()
    games = [g for g in map(game_in, libraries(steam)) if g] if steam else []
    for game in games:
        if mod_for(game):
            return game, mod_for(game)
    return (games[0], None) if games else (None, None)
