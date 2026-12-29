#!/usr/bin/env python3
"""Build LitdumBattle from compiled LitdumSrc (rp_enabled=0). Workshop art is junctioned.

Do not copy LitdumSrcA/B: those bake remote-player HTTP (rp_enabled=1) and would
poll/Accept inside dedicated battle clients.
Does not write Workshop, Phase 4/5/6/7/8 sources, or campaign LitdumSrcA/B.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P8 = WARBAND / "CampaignMP_Phase8"
SRC = LIT / "runtime" / "Modules" / "LitdumSrc"
OUT = LIT / "runtime" / "Modules" / "LitdumBattle"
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


def setup_litdum_battle() -> Path:
    src_ready = (SRC / "mission_templates.txt").is_file()
    out_ready = (OUT / "mission_templates.txt").is_file()
    # A packaged server ships LitdumBattle already compiled and does not
    # include LitdumSrc. Rebuilding from source is only for the dev tree.
    if not src_ready and not out_ready:
        raise FileNotFoundError("Compile LitdumSrc first: py -3 build_litdum_src.py")
    OUT.mkdir(parents=True, exist_ok=True)
    if src_ready:
        for item in SRC.iterdir():
            if item.name in SKIP_COPY or item.name.endswith(".log"):
                continue
            dst = OUT / item.name
            if item.is_file():
                shutil.copy2(item, dst)
    for name in JUNCTION_DIRS:
        src = WORKSHOP / name
        dst = OUT / name
        if dst.exists():
            continue
        if src.is_dir():
            _junction(src, dst)
    ini = OUT / "module.ini"
    if not ini.is_file():
        raise FileNotFoundError(ini)
    lines = []
    seen_mp = False
    seen_ver = False
    for line in ini.read_text(encoding="ascii", errors="ignore").splitlines():
        if line.startswith("module_name = "):
            lines.append("module_name = Diplomacy_4.litdum Battle")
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
    p8_mod = P8 / "runtime" / "Modules" / "LitdumBattle"
    p8_mod.parent.mkdir(parents=True, exist_ok=True)
    _junction(OUT, p8_mod)
    print("LitdumBattle ready at", OUT)
    return OUT


def main() -> int:
    try:
        setup_litdum_battle()
    except Exception as exc:
        sys.stderr.write("%s\n" % exc)
        return 1
    from patch_litdum_battle import patch_all

    return patch_all(OUT)


if __name__ == "__main__":
    raise SystemExit(main())
