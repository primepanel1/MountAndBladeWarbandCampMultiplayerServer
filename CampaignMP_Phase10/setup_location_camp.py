#!/usr/bin/env python3
"""Phase 10 campaign copies from LitdumSrc (rp_enabled=0). Does not touch LitdumSrcA/B."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

P10 = Path(__file__).resolve().parent
LIT = P10.parent / "CampaignMP_Phase_Lityum"
SRC = LIT / "runtime" / "Modules" / "LitdumSrc"
RT = P10 / "runtime"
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
CAMPS = (
    ("LocationCampA", "LocationCamp A", "PlayerA"),
    ("LocationCampB", "LocationCamp B", "PlayerB"),
)

# Mission templates that run while player is inside a location scene.
LOCATION_MISSION_PATCHES = (
    ("mst_visit_town_castle visit_town_castle", "mst_back_alley_kill_local_merchant"),
    ("mst_castle_visit castle_visit", "mst_training_ground_trainer_talk"),
    ("mst_town_center town_center", "mst_village_center"),
    ("mst_village_center village_center", "mst_visit_town_castle"),
)


def _junction(src: Path, dst: Path) -> None:
    if dst.exists():
        return
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dst), str(src)])
    if rc != 0:
        raise RuntimeError("mklink failed %s -> %s" % (dst, src))


def copy_module(out: Path, module_name: str) -> None:
    if not (SRC / "mission_templates.txt").is_file():
        raise FileNotFoundError("Compile LitdumSrc first")
    out.mkdir(parents=True, exist_ok=True)
    for item in SRC.iterdir():
        if item.name in SKIP_COPY or item.name.endswith(".log"):
            continue
        dst = out / item.name
        if item.is_file():
            shutil.copy2(item, dst)
    for name in JUNCTION_DIRS:
        src = WORKSHOP / name
        if src.is_dir():
            _junction(src, out / name)
    ini = out / "module.ini"
    lines = []
    for line in ini.read_text(encoding="ascii", errors="ignore").splitlines():
        if line.startswith("module_name = "):
            lines.append("module_name = %s" % module_name)
        else:
            lines.append(line)
    ini.write_text("\n".join(lines) + "\n", encoding="ascii")


def install_camp_lua(mod: Path, player_slot: str) -> None:
    lua_dir = mod / "lua"
    lua_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(P10 / "lua_camp.lua", lua_dir / "main.lua")
    for name in ("location_registry.lua", "spawn_profiles.lua"):
        src = P10 / name
        if src.is_file():
            shutil.copy2(src, lua_dir / name)
    hdr = LIT / "litdum_src" / "header_operations.py"
    if hdr.is_file():
        msfiles = lua_dir / "msfiles"
        msfiles.mkdir(parents=True, exist_ok=True)
        shutil.copy2(hdr, msfiles / "header_operations.py")
    src_lua = SRC / "lua"
    for name in ("character.txt",):
        src = src_lua / name
        if src.is_file():
            shutil.copy2(src, lua_dir / name)
    (lua_dir / "player_slot.txt").write_text("%s\n" % player_slot, encoding="ascii")
    (lua_dir / "poc_status.txt").write_text("reset\n", encoding="ascii")
    pres = lua_dir / "location_presence.txt"
    if pres.is_file():
        pres.unlink()


def patch_camp(mod: Path) -> None:
    from patch_location_mp import patch_mission_lua_tick, patch_simple_triggers

    qs = mod / "quick_strings.txt"
    qstr = patch_simple_triggers(mod / "simple_triggers.txt", qs, "location_tick")
    mt = mod / "mission_templates.txt"
    for marker, end_marker in LOCATION_MISSION_PATCHES:
        patch_mission_lua_tick(mt, marker, end_marker, qstr)


def setup_location_camp() -> None:
    for folder, name, slot in CAMPS:
        out = RT / "Modules" / folder
        copy_module(out, name)
        install_camp_lua(out, slot)
        patch_camp(out)
        print("camp ready", folder, slot)


def main() -> int:
    try:
        setup_location_camp()
    except Exception as exc:
        sys.stderr.write("%s\n" % exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
