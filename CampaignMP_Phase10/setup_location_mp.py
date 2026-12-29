#!/usr/bin/env python3
"""Build LocationMP from compiled LitdumSrc. Does not touch live Litdum modules."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

P10 = Path(__file__).resolve().parent
LIT = P10.parent / "CampaignMP_Phase_Lityum"
SRC = LIT / "runtime" / "Modules" / "LitdumSrc"
OUT = P10 / "runtime" / "Modules" / "LocationMP"
# Same Steam library as this install; the default Steam path otherwise.
WORKSHOP = Path(__file__).resolve().parent.joinpath(
    "../../../../workshop/content/48700/1518700104").resolve()
if not WORKSHOP.is_dir():
    WORKSHOP = Path(
        r"C:\Program Files (x86)\Steam\steamapps\workshop\content\48700\1518700104"
    )
JUNCTION_DIRS = (
    "Data",
    "languages",
    "Music",
    "Resource",
    "SceneObj",
    "Sounds",
    "Textures",
)
SKIP_COPY = {"lua", "Resource", "Textures", "SceneObj", "Music", "Sounds", "Data", "languages"}


def _junction(src: Path, dst: Path) -> None:
    if dst.exists():
        return
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dst), str(src)])
    if rc != 0:
        raise RuntimeError("mklink failed %s -> %s" % (dst, src))


def install_registry_lua(lua_dir: Path) -> None:
    lua_dir.mkdir(parents=True, exist_ok=True)
    for name in ("location_registry.lua", "spawn_profiles.lua"):
        src = P10 / name
        if src.is_file():
            shutil.copy2(src, lua_dir / name)


def setup_location_mp() -> Path:
    if not (SRC / "mission_templates.txt").is_file():
        raise FileNotFoundError("Compile LitdumSrc first: py -3 build_litdum_src.py")
    OUT.mkdir(parents=True, exist_ok=True)
    for item in SRC.iterdir():
        if item.name in SKIP_COPY or item.name.endswith(".log"):
            continue
        dst = OUT / item.name
        if item.is_file():
            shutil.copy2(item, dst)
    for name in JUNCTION_DIRS:
        src = WORKSHOP / name
        if src.is_dir():
            _junction(src, OUT / name)
    ini = OUT / "module.ini"
    lines = []
    seen_mp = False
    seen_ver = False
    for line in ini.read_text(encoding="ascii", errors="ignore").splitlines():
        if line.startswith("module_name = "):
            lines.append("module_name = LocationMP Generic")
        elif line.startswith("has_multiplayer"):
            lines.append("has_multiplayer = 1")
            seen_mp = True
        elif line.startswith("compatible_multiplayer_version_no"):
            lines.append("compatible_multiplayer_version_no = 1170")
            seen_ver = True
        else:
            lines.append(line)
    if not seen_mp:
        lines.append("has_multiplayer = 1")
    if not seen_ver:
        lines.append("compatible_multiplayer_version_no = 1170")
    ini.write_text("\n".join(lines) + "\n", encoding="ascii")
    install_registry_lua(OUT / "lua")
    print("LocationMP ready at", OUT)
    return OUT


def main() -> int:
    try:
        setup_location_mp()
    except Exception as exc:
        sys.stderr.write("%s\n" % exc)
        return 1
    from patch_location_mp import patch_all

    return patch_all(OUT)


if __name__ == "__main__":
    raise SystemExit(main())
