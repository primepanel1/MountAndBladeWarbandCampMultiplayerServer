"""Decompile Litdum compiled txt into module_*.py (cuellius/decomp core, CLI).

Does not write Workshop, Phase 4/5/6, PausePoC.
Usage: py -3 decompile_litdum.py
"""
from __future__ import print_function

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CLI = ROOT / "decomp_cli"
INP = ROOT / "module_compiled"
OUT = ROOT / "litdum_src"


def main():
    if not (INP / "scripts.txt").is_file():
        sys.stderr.write("Missing %s\n" % (INP / "scripts.txt"))
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    print("dotnet build DecompCli")
    rc = subprocess.call(
        ["dotnet", "build", "-c", "Release", "--nologo"],
        cwd=str(CLI),
    )
    if rc != 0:
        return rc
    exe = CLI / "bin" / "Release" / "net8.0" / "DecompCli.exe"
    print("DecompCli", INP, "->", OUT)
    return subprocess.call([str(exe), str(INP), str(OUT)])


if __name__ == "__main__":
    raise SystemExit(main())
