"""Which battle server this process belongs to.

Several battles can run at the same time, each on a server of its own. Server
0 is always up (start_battle_daemon.py). The controller starts join_battle.py
with WOR_BATTLE_SERVER set for the others: they open for one battle and close
after it. Each has its own port (7248, 7247, ...), runtime folder (runtime,
runtime1, ...), config, logs and folder in battle_cache.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

LIT = Path(__file__).resolve().parent
P8 = LIT.parent / "server/battle"
FIRST_RT = P8 / "runtime"


def _index() -> int:
    raw = os.environ.get("WOR_BATTLE_SERVER", "0")
    return int(raw) if raw.isdigit() and int(raw) < 8 else 0


INDEX = _index()
TAG = str(INDEX) if INDEX else ""
# The same name everywhere: a game can only join a server of its own module.
MODULE_NAME = "LitdumBattle"
RT = P8 / ("runtime" + TAG)
CONFIG_NAME = "LitdumBattle%s.txt" % TAG
BASE_CACHE = LIT / "runtime" / "battle_cache"
CACHE = BASE_CACHE / ("server" + TAG) if INDEX else BASE_CACHE
CAMPAIGN_STATE = CACHE / "campaign_state.txt" if INDEX else LIT / "campaign_state.txt"


def own_file(name: str) -> Path:
    """litdum_battle.log -> litdum_battle2.log for server 2."""
    stem, dot, end = name.partition(".")
    return LIT / (stem + TAG + dot + end)


def _link(dst: Path, src: Path) -> None:
    if not dst.exists():
        subprocess.check_call(["cmd", "/c", "mklink", "/J", str(dst), str(src.resolve())], stdout=subprocess.DEVNULL)


def _copy(src: Path, dst: Path) -> None:
    if not dst.is_file() or src.stat().st_mtime != dst.stat().st_mtime or src.stat().st_size != dst.stat().st_size:
        shutil.copy2(src, dst)


def ensure_runtime() -> None:
    """This server's runtime: copies of the first one's small files, links to
    its game data. The game writes and reads the module's lua folder, so two
    servers cannot share one."""
    if not INDEX:
        return
    mod, first = RT / "Modules" / MODULE_NAME, FIRST_RT / "Modules" / MODULE_NAME
    mod.mkdir(parents=True, exist_ok=True)
    for item in FIRST_RT.iterdir():
        if item.is_dir():
            if item.name not in ("Modules", "Logs", "Dumps", "appdata"):
                _link(RT / item.name, item)
        elif item.suffix in (".dll", ".fx", ".fxo", ".h", ".pp", ".ini", ".bmp") or "dedicated.exe" in item.name \
                or item.name == "steam_appid.txt":
            _copy(item, RT / item.name)
    for item in first.iterdir():
        if item.is_file():
            _copy(item, mod / item.name)
        elif item.name == "lua":
            shutil.copytree(item, mod / "lua", dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("*.log", "battle_result.txt", "battle_now.txt", "native_*"))
        else:
            _link(mod / item.name, item)
