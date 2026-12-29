"""Compile PausePoC into CampaignMP_PausePoC/runtime only.

Does not write Phase 4/5/6/7 working trees or backups.
Usage: py -3 build_pause_poc.py
"""
from __future__ import print_function

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MS = ROOT / "Module_system 1.171"
OUT = ROOT / "runtime" / "Modules" / "PausePoCWait"


def main():
    ini = OUT / "module.ini"
    if not ini.is_file():
        sys.stderr.write("Missing %s\n" % ini)
        return 1
    MS.joinpath("module_info.py").write_text(
        '\nexport_dir = "../runtime/Modules/PausePoCWait/"\n', encoding="ascii"
    )
    MS.joinpath("module_rp_slot.py").write_text("rp_local_slot = 0\n", encoding="ascii")
    text = ini.read_text(encoding="ascii", errors="ignore")
    lines = []
    for line in text.splitlines():
        if line.startswith("module_name = "):
            lines.append("module_name = Pause PoC Wait")
        else:
            lines.append(line)
    ini.write_text("\n".join(lines) + "\n", encoding="ascii")

    # process_init deletes quick_strings.txt. Every exporter that emits @qstr
    # must run after that, or conversation.txt keeps old IDs (RGL Invalid Quick String).
    steps = [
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
    ]
    print("Compiling PausePoC ->", OUT)
    for step in steps:
        print("==== %s ====" % step)
        rc = subprocess.call(["py", "-2", step], cwd=str(MS))
        if rc != 0:
            return rc
    for pyc in MS.glob("*.pyc"):
        pyc.unlink()
    lua_src = ROOT / "lua_main.lua"
    lua_dst = OUT / "lua" / "main.lua"
    lua_dst.parent.mkdir(parents=True, exist_ok=True)
    lua_dst.write_bytes(lua_src.read_bytes())
    print("installed lua", lua_dst)

    warband = ROOT.parent
    vanilla = warband / "CampaignMP_Phase5" / "Module_system 1.171" / "header_operations.py"
    addon = warband / "CampaignMP_WSE2_PoC" / "wse2_dist" / "WSE2 SDK" / "header_operations_addon.py"
    msfiles = lua_dst.parent / "msfiles"
    msfiles.mkdir(parents=True, exist_ok=True)
    if vanilla.is_file() and addon.is_file():
        msfiles.joinpath("header_operations.py").write_text(
            vanilla.read_text(encoding="utf-8", errors="replace")
            + "\n"
            + addon.read_text(encoding="utf-8", errors="replace"),
            encoding="utf-8",
        )
        print("installed lua msfiles")
    else:
        print("WARNING: WSE2 header_operations addon missing; troop_set_attribute may be nil")

    try:
        from character import load, write_txt
        write_txt(lua_dst.parent, load())
        print("installed", lua_dst.parent / "character.txt")
    except Exception as exc:
        print("character.txt skipped:", exc)

    try:
        from start_pause_poc import install_esc_background
        install_esc_background(OUT)
    except Exception as exc:
        print("ESC background skipped:", exc)

    print("Compile finished: Pause PoC Wait")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
