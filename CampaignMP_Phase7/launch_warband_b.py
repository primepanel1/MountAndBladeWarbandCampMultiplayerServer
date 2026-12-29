"""Start a second Warband exe for Phase 5 B.

Uses mb_warband_p5b.exe so Phase 4's mb_warband_p4b.exe is left alone.
"""
import shutil
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
src = root / "mb_warband.exe"
dst = root / "mb_warband_p5b.exe"
if not dst.is_file():
    shutil.copy2(src, dst)
    print("Copied", dst)
subprocess.Popen([str(dst)], cwd=str(root))
print("Started second Warband. Pick module: Remote Player B5")
