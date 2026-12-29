"""Compile decompiled Litdum source into CampaignMP_Phase_Lityum/runtime only.

Uses Workshop Litdum BRF/textures (junction, no write to Workshop).
Does not write Phase 4/5/6, PausePoC, or backups.
Usage: py -3 build_litdum_src.py
"""
from __future__ import print_function

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MS = ROOT / "litdum_src"
OUT = ROOT / "runtime" / "Modules" / "LitdumSrc"
# Same Steam library as this install; the default Steam path otherwise.
WORKSHOP = Path(__file__).resolve().parent.joinpath(
    "../../../../workshop/content/48700/1518700104").resolve()
if not WORKSHOP.is_dir():
    WORKSHOP = Path(
        r"C:\Program Files (x86)\Steam\steamapps\workshop\content\48700\1518700104"
    )
MOD_TITLE = "Diplomacy_4.litdum src"

JUNCTION_DIRS = (
    "Data",
    "languages",
    "Music",
    "Resource",
    "SceneObj",
    "Sounds",
    "Textures",
)

COPY_FILES = (
    "module.ini",
    "map.txt",
    "game_variables.txt",
    "main.bmp",
)

STEPS = (
    "process_init.py",
    "process_global_variables.py",
    "process_strings.py",
    "process_skills.py",
    "process_music.py",
    "process_animations.py",
    "process_meshes.py",
    "process_sounds.py",
    "process_skins.py",
    "process_map_icons.py",
    "process_factions.py",
    "process_items.py",
    "process_scenes.py",
    "process_troops.py",
    "process_particle_sys.py",
    "process_scene_props.py",
    "process_tableau_materials.py",
    "process_presentations.py",
    "process_party_tmps.py",
    "process_parties.py",
    "process_quests.py",
    "process_info_pages.py",
    "process_scripts.py",
    "process_mission_tmps.py",
    "process_game_menus.py",
    "process_simple_triggers.py",
    "process_dialogs.py",
    "process_global_variables_unused.py",
    "process_postfx.py",
)


def _junction(src, dst):
    if dst.exists():
        return
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dst), str(src)])
    if rc != 0:
        sys.stderr.write("junction failed %s -> %s (rc %s)\n" % (src, dst, rc))


def prepare_runtime():
    if not WORKSHOP.is_dir():
        sys.stderr.write("Missing Workshop Litdum: %s\n" % WORKSHOP)
        return 1
    if not (MS / "module_scripts.py").is_file():
        sys.stderr.write("Decompile first: py -3 decompile_litdum.py\n")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    for name in COPY_FILES:
        src = WORKSHOP / name
        dst = OUT / name
        if src.is_file():
            shutil.copy2(str(src), str(dst))
    ini = OUT / "module.ini"
    if not ini.is_file():
        sys.stderr.write("Missing %s\n" % ini)
        return 1
    lines = []
    for line in ini.read_text(encoding="ascii", errors="ignore").splitlines():
        if line.startswith("module_name = "):
            lines.append("module_name = %s" % MOD_TITLE)
        else:
            lines.append(line)
    ini.write_text("\n".join(lines) + "\n", encoding="ascii")
    for name in JUNCTION_DIRS:
        src = WORKSHOP / name
        if src.is_dir():
            _junction(src, OUT / name)
    export = str(OUT).replace("\\", "/")
    if not export.endswith("/"):
        export += "/"
    MS.joinpath("module_info.py").write_text(
        "\nexport_dir = %r\n" % export, encoding="ascii"
    )
    # LitdumSrc is the slot-0 multiplayer module (start_litdum_client SLOT_MODULES[0]),
    # so the remote-player triggers must stay compiled in. rp_enabled is a
    # compile-time constant: a 0 here silently strips polling, duel upload and the
    # other player's party from client A while client B keeps working.
    MS.joinpath("module_rp_slot.py").write_text(
        "rp_local_slot = 0\nrp_enabled = 1\n", encoding="ascii"
    )
    return 0


def main():
    rc = prepare_runtime()
    if rc:
        return rc
    print("Compiling LitdumSrc ->", OUT)
    for step in STEPS:
        print("==== %s ====" % step)
        rc = subprocess.call(["py", "-2", step], cwd=str(MS))
        if rc != 0:
            sys.stderr.write("FAILED %s rc=%s\n" % (step, rc))
            return rc
    for pyc in MS.glob("*.pyc"):
        try:
            pyc.unlink()
        except OSError:
            pass
    print("Compile finished: LitdumSrc")
    lua_src = ROOT / "lua_main.lua"
    lua_dst = OUT / "lua" / "main.lua"
    lua_dst.parent.mkdir(parents=True, exist_ok=True)
    if lua_src.is_file():
        lua_dst.write_bytes(lua_src.read_bytes())
        print("installed lua", lua_dst)
    msfiles = lua_dst.parent / "msfiles"
    msfiles.mkdir(parents=True, exist_ok=True)
    hdr = MS / "header_operations.py"
    if hdr.is_file():
        msfiles.joinpath("header_operations.py").write_bytes(hdr.read_bytes())
        print("installed lua msfiles")
    print("Launch: py -3 start_litdum_campaign.py")
    print("  or launcher HARITAYA CIK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
