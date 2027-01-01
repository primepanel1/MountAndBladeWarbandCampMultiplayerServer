#!/usr/bin/env python3
"""One command for the daily work on this project.

    py -3 wor.py setup     prepare a fresh clone (tools/setup_dev.py; its options go behind it)
    py -3 wor.py test      all unit tests, side by side (or: test tests/test_map_lua.py)
    py -3 wor.py build     compile the map module after a change in game/litdum_src
    py -3 wor.py launcher  build the launcher's window (needs Rust)
    py -3 wor.py deploy    copy the changed files to ../server and ../client_*
    py -3 wor.py play      the live test: a server and two games on this PC (takes the mouse)
    py -3 wor.py assets    every item, building, troop and animation of the mod in 3D
    py -3 wor.py package   the setup file for players, in _installer
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DEV = Path(__file__).resolve().parent
SCRIPTS = {"setup": "tools/setup_dev.py", "build": "game/build_litdum_dual.py", "deploy": "deploy_dual_to_bundles.py",
           "launcher": "tools/build_launcher.py",
           "play": "tools/smoke_test.py", "assets": "tools/asset_viewer/__main__.py", "package": "installer/build_installer.py"}
PYTEST = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
PORT_TAKEN = "WinError 10048"


def pytest(*what: str) -> tuple:
    run = subprocess.run([*PYTEST, *what], cwd=DEV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return run.returncode, run.stdout.decode("utf-8", errors="replace")


def test(args: list) -> int:
    if args:
        return subprocess.call([*PYTEST, *args], cwd=DEV)
    files = sorted((DEV / "tests").glob("test_*.py"), key=lambda p: -p.stat().st_size)
    names = ["tests/" + p.name for p in files]
    with ThreadPoolExecutor(max(2, (os.cpu_count() or 4) - 2)) as pool:
        results = dict(zip(names, pool.map(pytest, names)))
    for name, (code, out) in results.items():
        if code and PORT_TAKEN in out:        # two tests wanted the same port: once more, alone
            print("run again alone:", name)
            results[name] = pytest(name)
    total: Counter = Counter()
    for name, (code, out) in results.items():
        last = out.strip().splitlines()[-1] if out.strip() else ""
        found = re.findall(r"(\d+) (passed|failed|errors?|skipped)", last)
        for n, what in found:
            total[what] += int(n)
        if code or not found:
            print("\n=== %s\n%s" % (name, out))
            if os.environ.get("GITHUB_ACTIONS"):       # shown on the run's page, also to who cannot open its log
                for line in re.findall(r"^(?:FAILED|ERROR) .*", out, re.M)[:5] or [name + " did not finish"]:
                    print("::error::" + line.strip())
    bad = [name for name, (code, _out) in results.items() if code]
    print(", ".join("%d %s" % (n, what) for what, n in sorted(total.items())) + (" - FAILED: " + ", ".join(bad) if bad else ""))
    return 1 if bad else 0


def main() -> int:
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "test":
        return test(sys.argv[2:])
    if what not in SCRIPTS:
        print(__doc__)
        return 0 if what in ("", "help", "--help", "-h") else 2
    script = DEV / SCRIPTS[what]
    return subprocess.call([sys.executable, str(script), *sys.argv[2:]], cwd=script.parent if what == "build" else DEV)


if __name__ == "__main__":
    raise SystemExit(main())
