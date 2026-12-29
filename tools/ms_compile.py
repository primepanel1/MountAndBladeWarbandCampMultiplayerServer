"""Run the Module System's compiler on Python 3.

The compiler (process_*.py, header_*.py) is Python 2 code. A working copy of
the sources is converted with the standard lib2to3 and run there; the sources
stay as they are. The output is the same, byte for byte, as Python 2.7's.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import warnings
from pathlib import Path

CONVERT = ("process_*.py", "header_*.py", "module_flora_kinds.py", "module_ground_specs.py", "module_skyboxes.py")

# Started for every step: puts back what Python 3 dropped from the string module.
RUN = '''import runpy, string, sys
for name in ("replace", "lower", "upper", "split", "strip", "lstrip", "rstrip", "find", "count"):
    setattr(string, name, getattr(str, name))
string.join = lambda words, sep=" ": sep.join(words)
sys.path.insert(0, ".")
runpy.run_path(sys.argv[1], run_name="__main__")
'''


def _spaces(text: str) -> str:
    """Python 3 refuses indentation that mixes tabs and spaces."""
    out = []
    for line in text.split("\n"):
        body = line.lstrip(" \t")
        out.append(line[:len(line) - len(body)].expandtabs(8) + body)
    return "\n".join(out)


def _converter():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from lib2to3 import refactor
    logging.getLogger("RefactoringTool").setLevel(logging.WARNING)
    return refactor.RefactoringTool(refactor.get_fixers_from_package("lib2to3.fixes"))


def prepare(sources: Path, work: Path) -> None:
    """A converted copy of the sources in work."""
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    tool = _converter()
    # variables.txt fixes the numbers of the global variables. The compiler only
    # prints a line when it is missing, and some patches of the compiled files
    # know variables by number.
    shutil.copyfile(sources / "variables.txt", work / "variables.txt")
    convert = {p.name for pattern in CONVERT for p in sources.glob(pattern)}
    for src in sources.glob("*.py"):
        if src.name not in convert:
            shutil.copyfile(src, work / src.name)
            continue
        text = _spaces(src.read_text(encoding="latin-1").replace("\r\n", "\n")).replace("types.StringType", "str")
        if not text.endswith("\n"):
            text += "\n"
        (work / src.name).write_text(str(tool.refactor_string(text, src.name)), encoding="latin-1")


def compile_module(sources: Path, work: Path, steps, export_dir: Path, slot: str) -> int:
    """Compile to export_dir. slot: the text of module_rp_slot.py."""
    prepare(sources, work)
    export = str(export_dir).replace("\\", "/").rstrip("/") + "/"
    (work / "module_info.py").write_text("export_dir = %r\n" % export, encoding="utf-8")
    (work / "module_rp_slot.py").write_text(slot, encoding="ascii")
    (work / "run_step.py").write_text(RUN, encoding="ascii")
    for step in steps:
        print("==== %s ====" % step, flush=True)
        rc = subprocess.call([sys.executable, "-X", "utf8", "run_step.py", step], cwd=str(work))
        if rc:
            sys.stderr.write("FAILED %s rc=%s\n" % (step, rc))
            return rc
    for ids in work.glob("ID_*.py"):       # other tools read these next to the sources
        dst = sources / ids.name
        if not dst.is_file() or dst.read_bytes() != ids.read_bytes():
            shutil.copyfile(ids, dst)
    shutil.rmtree(work, ignore_errors=True)
    return 0
