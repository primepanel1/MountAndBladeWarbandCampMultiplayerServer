"""Compile LitdumSrcA, the campaign every player runs. LitdumSrc single stays.

Usage: py -3 build_litdum_dual.py
Does not write Phase 4/5/6/7, PausePoC, Workshop, or backups.
"""
from __future__ import print_function

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MS = ROOT / "litdum_src"
import map_lua  # noqa: E402
from install_paths import workshop_dir  # noqa: E402

sys.path.insert(0, str(ROOT.parent / "tools"))
import ms_compile  # noqa: E402

WORKSHOP = workshop_dir()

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


def prepare_module(folder, title):
    out = ROOT / "runtime" / "Modules" / folder
    if not WORKSHOP.is_dir():
        sys.stderr.write("Missing Workshop Litdum: %s\n" % WORKSHOP)
        return None
    out.mkdir(parents=True, exist_ok=True)
    for name in COPY_FILES:
        src = WORKSHOP / name
        dst = out / name
        if src.is_file():
            shutil.copy2(str(src), str(dst))
    ini = out / "module.ini"
    if not ini.is_file():
        sys.stderr.write("Missing %s\n" % ini)
        return None
    lines = []
    for line in ini.read_text(encoding="ascii", errors="ignore").splitlines():
        if line.startswith("module_name = "):
            lines.append("module_name = %s" % title)
        else:
            lines.append(line)
    ini.write_text("\n".join(lines) + "\n", encoding="ascii")
    for name in JUNCTION_DIRS:
        src = WORKSHOP / name
        if src.is_dir():
            _junction(src, out / name)
    return out


def nameless(variables):
    """Variables of ours the compiler wrote down with their $, which nobody
    finds again (2.1.2027: the loot window never opened). g_rp_lua_speed is one
    since the beginning; the walk on the map was tuned that way, so it stays."""
    names = {n.strip() for n in variables.read_text(encoding="utf-8", errors="replace").splitlines()}
    return sorted(n for n in names if n.startswith("$g_rp_") and n != "$g_rp_lua_speed")


def compile_campaign():
    folder = "LitdumSrcA"
    out = prepare_module(folder, "Diplomacy_4.litdum A")
    if out is None:
        return 1
    print("Compiling", folder, "->", out)
    rc = ms_compile.compile_module(MS, ROOT.parent / "_build" / folder, STEPS, out,
                                   "rp_local_slot = 0\nrp_enabled = 1\n")
    if rc:
        return rc
    lost = nameless(out / "variables.txt")
    if lost:
        sys.stderr.write("Never assigned in the module, so the Lua cannot set them: %s\n" % ", ".join(lost))
        return 1
    lua_dst = out / "lua" / "main.lua"
    map_lua.write(lua_dst)
    print("installed lua", lua_dst)
    # Asks for the places the players walk around in together (menu rp_shared_places).
    req_src = ROOT.parent / "server/towns/manager" / "lua" / "lua_request_location.lua"
    if req_src.is_file():
        shutil.copy2(str(req_src), str(lua_dst.parent / "location_request.lua"))
    msfiles = lua_dst.parent / "msfiles"
    msfiles.mkdir(parents=True, exist_ok=True)
    hdr = MS / "header_operations.py"
    if hdr.is_file():
        msfiles.joinpath("header_operations.py").write_bytes(hdr.read_bytes())
    print("Compile finished:", folder)
    return 0


def main():
    rc = compile_campaign()
    if rc:
        return rc
    print("Next: py -3 deploy_dual_to_bundles.py")
    print("HARITAYA CIK still uses LitdumSrc (build_litdum_src.py)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
