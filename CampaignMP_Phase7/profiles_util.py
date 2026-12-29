"""Write WSE2 profiles.dat. Two local clients must share one live file."""
from __future__ import annotations

import os
import struct
import time
from pathlib import Path

# 84-byte body copied from a working WSE2 profiles.dat (banner/face/skin).
_BODY84 = bytes.fromhex(
    "00000000ffffffff0100008001000000dbb66ddbb66ddb36dbb61d00000000"
    "00000000000000000000000000010000000000000000000000000000000000"
    "00000000000000000000000000000000000000000000"
)


def write_profiles(path: Path, names: tuple[str, ...] | list[str], selected: int = 0) -> None:
    records = []
    for name in names:
        name_b = name.encode("ascii")
        if not name_b or len(name_b) > 32:
            raise ValueError("bad profile name")
        records.append(name_b)
    if not records:
        raise ValueError("need at least one profile")
    selected = max(0, min(int(selected), len(records) - 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = struct.pack("<III", 10, selected, len(records))
    for name_b in records:
        blob += struct.pack("<I", len(name_b)) + name_b + _BODY84
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(blob)
    os.replace(tmp, path)


def write_single_profile(path: Path, name: str) -> None:
    write_profiles(path, (name,), 0)


def live_profiles_path() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Mount&Blade Warband WSE2" / "profiles.dat"


def backup_live_profiles(bak: Path) -> None:
    src = live_profiles_path()
    if src.is_file() and not bak.is_file():
        import shutil

        bak.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, bak)


def install_live_profiles(names: tuple[str, ...] | list[str], selected: int = 0) -> Path:
    """WSE2 ignores per-process APPDATA. Keep both names in the real Roaming file."""
    path = live_profiles_path()
    last: OSError | None = None
    for _ in range(12):
        try:
            write_profiles(path, names, selected)
            return path
        except OSError as exc:
            last = exc
            time.sleep(0.25)
    if last:
        raise last
    return path


def install_live_profile(name: str) -> Path:
    selected = 1 if name == "PlayerB" else 0
    other = "PlayerA" if name == "PlayerB" else "PlayerB"
    if name in ("PlayerA", "PlayerB"):
        return install_live_profiles(("PlayerA", "PlayerB"), selected)
    return install_live_profiles((name, other), 0)


def prepare_isolated_appdata(root: Path, name: str) -> Path:
    appdata = root
    prf = appdata / "Mount&Blade Warband WSE2" / "profiles.dat"
    write_profiles(prf, ("PlayerA", "PlayerB"), 1 if name == "PlayerB" else 0)
    return appdata
