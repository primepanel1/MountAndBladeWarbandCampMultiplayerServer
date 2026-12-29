"""Compile LitdumSrcA and LitdumSrcB (HTTP remote party). LitdumSrc single stays.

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


def prepare_slot(folder, title):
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


def compile_slot(slot):
    folder = "LitdumSrcA" if slot == 0 else "LitdumSrcB"
    title = "Diplomacy_4.litdum A" if slot == 0 else "Diplomacy_4.litdum B"
    out = prepare_slot(folder, title)
    if out is None:
        return 1
    export = str(out).replace("\\", "/")
    if not export.endswith("/"):
        export += "/"
    MS.joinpath("module_rp_slot.py").write_text(
        "rp_local_slot = %d\nrp_enabled = 1\n" % slot, encoding="ascii"
    )
    MS.joinpath("module_info.py").write_text(
        "\nexport_dir = %r\n" % export, encoding="ascii"
    )
    print("Compiling", folder, "->", out)
    for step in STEPS:
        print("==== %s ====" % step)
        rc = subprocess.call(["py", "-2", step], cwd=str(MS))
        if rc != 0:
            sys.stderr.write("FAILED %s rc=%s slot=%s\n" % (step, rc, folder))
            return rc
    for pyc in MS.glob("*.pyc"):
        try:
            pyc.unlink()
        except OSError:
            pass
    lua_src = ROOT / "lua_dual.lua"
    lua_dst = out / "lua" / "main.lua"
    lua_dst.parent.mkdir(parents=True, exist_ok=True)
    if lua_src.is_file():
        lua_dst.write_bytes(lua_src.read_bytes())
        print("installed lua", lua_dst)
    # Phase 11 seamless location request (used by location_mp_enter_* / Zendar).
    req_src = ROOT.parent / "CampaignMP_Phase11" / "lua" / "lua_request_location.lua"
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
    arg = sys.argv[1].lower() if len(sys.argv) > 1 else "both"
    slots = [0, 1] if arg in ("both", "ab") else ([0] if arg == "a" else [1])
    for slot in slots:
        rc = compile_slot(slot)
        if rc:
            return rc
    MS.joinpath("module_rp_slot.py").write_text(
        "rp_local_slot = 0\nrp_enabled = 0\n", encoding="ascii"
    )
    # Re-apply town/castle/village seamless MP patch (no menu restore — keeps Zendar).
    patch = ROOT.parent / "CampaignMP_Phase11" / "patch_seamless_menus.py"
    if patch.is_file():
        print("==== patch_seamless_menus.py ====")
        rc = subprocess.call([sys.executable, str(patch)], cwd=str(patch.parent))
        if rc != 0:
            sys.stderr.write("WARN: seamless patch rc=%s\n" % rc)
    print("Dual compile finished: LitdumSrcA + LitdumSrcB")
    print("Launch: py -3 start_litdum_dual.py")
    print("HARITAYA CIK still uses LitdumSrc (build_litdum_src.py)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
