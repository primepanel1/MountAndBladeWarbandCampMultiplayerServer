"""Compile Diplomacy 4.3 Plus + Pause/Hire into CampaignMP_Phase_Lityum only.

Does not write Phase 4/5/6/7, PausePoC, Diplomacy4PoC, Workshop, or backups.
Usage: py -3 build_d43plus.py
"""
from __future__ import print_function

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MS = ROOT / "diplomacy_plus" / "Module_system 1.165"
OUT = ROOT / "runtime" / "Modules" / "Diplomacy43Plus"
WARBAND = ROOT.parent
NATIVE = WARBAND / "Modules" / "Native"
MOD_TITLE = "Diplomacy 4.3 Plus"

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
    if not NATIVE.is_dir():
        sys.stderr.write("Missing Native module: %s\n" % NATIVE)
        return 1
    if not MS.is_dir():
        sys.stderr.write("Missing %s\n" % MS)
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    for name in COPY_FILES:
        src = NATIVE / name
        dst = OUT / name
        if src.is_file() and (not dst.is_file() or name == "module.ini"):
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
        src = NATIVE / name
        if src.is_dir():
            _junction(src, OUT / name)
    export = str(OUT).replace("\\", "/")
    if not export.endswith("/"):
        export += "/"
    MS.joinpath("module_info.py").write_text(
        "\nexport_dir = %r\n" % export, encoding="ascii"
    )
    return 0


def main():
    rc = prepare_runtime()
    if rc:
        return rc
    print("Compiling Diplomacy 4.3 Plus ->", OUT)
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
    src_vars = MS / "variables.txt"
    out_vars = OUT / "variables.txt"
    if out_vars.is_file():
        shutil.copy2(str(out_vars), str(src_vars))
    print("Compile finished:", MOD_TITLE)
    print("Launch: py -3 start_lityum.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
