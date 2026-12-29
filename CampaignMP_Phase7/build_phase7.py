"""Compile Phase 7 module A or B into CampaignMP_Phase7/runtime only.

Usage: py -3 build_phase7.py a|b|both

Does NOT write into RemotePlayerPhase4/5, Phase 6 PoC, Native, or backups.
"""
from __future__ import print_function

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MS = ROOT / "Module_system 1.171"
RT = ROOT / "runtime"


def compile_slot(slot_arg):
    slot = 0 if slot_arg == "a" else 1
    folder = "RemotePlayerPhase7A" if slot == 0 else "RemotePlayerPhase7B"
    name = "Remote Player Phase7A" if slot == 0 else "Remote Player Phase7B"
    out = RT / "Modules" / folder
    ini = out / "module.ini"
    if not ini.is_file():
        sys.stderr.write("Missing %s — run setup_runtime.py first\n" % ini)
        return 1

    MS.joinpath("module_rp_slot.py").write_text("rp_local_slot = %d\n" % slot, encoding="ascii")
    MS.joinpath("module_info.py").write_text(
        '\nexport_dir = "../runtime/Modules/%s/"\n' % folder, encoding="ascii"
    )

    text = ini.read_text(encoding="ascii", errors="ignore")
    lines = []
    for line in text.splitlines():
        if line.startswith("module_name = "):
            lines.append("module_name = %s" % name)
        else:
            lines.append(line)
    ini.write_text("\n".join(lines) + "\n", encoding="ascii")

    steps = [
        "process_init.py",
        "process_global_variables.py",
        "process_strings.py",
        "process_presentations.py",
        "process_scripts.py",
        "process_game_menus.py",
        "process_simple_triggers.py",
        "process_global_variables_unused.py",
    ]
    print("Compiling Phase 7 %s -> %s" % (name, out))
    for step in steps:
        print("==== %s ====" % step)
        rc = subprocess.call(["py", "-2", step], cwd=str(MS))
        if rc != 0:
            return rc
    for pyc in MS.glob("*.pyc"):
        pyc.unlink()
    print("Compile finished:", name)
    return 0


def main():
    arg = sys.argv[1].lower() if len(sys.argv) > 1 else "both"
    slots = ["a", "b"] if arg in ("both", "ab") else [arg]
    for slot in slots:
        rc = compile_slot(slot)
        if rc:
            return rc
    rc = subprocess.call([sys.executable, str(ROOT / "patch_phase7_module.py")])
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
