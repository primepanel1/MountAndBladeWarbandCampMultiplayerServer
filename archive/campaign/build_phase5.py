"""Compile Phase 5 module A or B. Usage: py -3 build_phase5.py a|b

Does NOT write into RemotePlayerPhase4A/B or RemotePlayerPrototype.
"""
from __future__ import print_function

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MS = ROOT / "Module_system 1.171"
WARBAND = ROOT.parents[1]
SLOT_ARG = sys.argv[1].lower() if len(sys.argv) > 1 else "a"
SLOT = 0 if SLOT_ARG == "a" else 1
FOLDER = "RemotePlayerPhase5A" if SLOT == 0 else "RemotePlayerPhase5B"
NAME = "Remote Player A5" if SLOT == 0 else "Remote Player B5"
OUT = WARBAND / "Modules" / FOLDER

MS.joinpath("module_rp_slot.py").write_text("rp_local_slot = %d\n" % SLOT, encoding="ascii")
MS.joinpath("module_info.py").write_text(
    '\nexport_dir = "../../Modules/%s/"\n' % FOLDER, encoding="ascii"
)

ini = OUT / "module.ini"
if not ini.is_file():
    sys.stderr.write("Missing %s\n" % ini)
    sys.exit(1)

text = ini.read_text(encoding="ascii", errors="ignore")
lines = []
for line in text.splitlines():
    if line.startswith("module_name = "):
        lines.append("module_name = %s" % NAME)
    else:
        lines.append(line)
ini.write_text("\n".join(lines) + "\n", encoding="ascii")

steps = [
    "process_init.py",
    "process_global_variables.py",
    "process_strings.py",
    "process_scripts.py",
    "process_game_menus.py",
    "process_simple_triggers.py",
    "process_global_variables_unused.py",
]
print("Compiling Phase 5 %s -> %s" % (NAME, OUT))
print("Phase 4 modules are not in this export path.")
for step in steps:
    print("==== %s ====" % step)
    rc = subprocess.call(["py", "-2", step], cwd=str(MS))
    if rc != 0:
        sys.exit(rc)

for pyc in MS.glob("*.pyc"):
    pyc.unlink()
print("Compile finished:", NAME)
