#!/usr/bin/env python3
"""Build the setup file players and server owners download.

    py -3.11 installer/build_installer.py [--out _installer]

It holds this repository's files, a Python 3.11 with the packages we use and a
.NET 8 runtime (for the decompiler), all taken from this PC, and PostgreSQL for the
server (tools/get_postgres.py). No game file, no
WSE2, no Workshop mod: setup takes those from the player's own copies.
Needs Windows, the packages of installer/requirements.txt, the .NET 8 runtime and
Rust, which builds the launcher's window.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

DEV = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(DEV / "server/campaign" / "external_controller"), str(DEV / "tools")]
import build_launcher  # noqa: E402
import get_postgres  # noqa: E402
from wor_version import VERSION  # noqa: E402

CSC = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
PACKAGES = ("PyQt5", "PyQt5-Qt5", "PyQt5-sip", "numpy", "pillow", "bitstruct", "cryptography", "cffi", "pycparser",
            "psycopg", "psycopg-binary", "typing_extensions", "tzdata")
NOT_SOURCE = ("tests/", ".github/", "requirements-dev.txt", ".gitignore", ".gitattributes", "installer/Setup.cs",
              "installer/build_installer.py", "installer/requirements.txt", "CONTRIBUTING.md",
              "launcher_new/ui/", "launcher_new/src-tauri/", "tools/build_launcher.py")      # inside WarOfRealms.exe
LIB_SKIP = {"site-packages", "test", "tests", "idlelib", "tkinter", "turtledemo", "ensurepip", "venv", "__pycache__",
            "pydoc_data"}
DLL_SKIP = re.compile(r"_test|_ctypes_test|_tkinter|tcl86|tk86|xxlimited|\.cat$|\.ico$|\.pdb$|_msi", re.I)
# Of Qt only what a plain window with pictures needs.
QT_KEEP = re.compile(r"^PyQt5/(?!Qt5/|bindings/|uic/)(__init__\.py|Qt(Core|Gui|Widgets)?\.pyd|sip.*\.pyd)$"
                     r"|^PyQt5/Qt5/bin/(Qt5(Core|Gui|Widgets)|msvcp140.*|vcruntime140.*|concrt140|d3dcompiler_47|"
                     r"libEGL|libGLESv2)\.dll$"
                     r"|^PyQt5/Qt5/plugins/(platforms/qwindows|styles/.*|imageformats/q(ico|jpeg|gif))\.dll$")
FILE_SKIP = re.compile(r"(^|/)(__pycache__|tests?)/|\.pyi$|\.pyc$|\.lib$|(^|/)\.\./|/RECORD$|/INSTALLER$|/direct_url\.json$")


def add_source(files: dict) -> None:
    names = subprocess.run(["git", "ls-files", "-z"], cwd=DEV, capture_output=True, check=True).stdout
    for name in names.decode("utf-8").split("\0"):
        if name and not name.startswith(NOT_SOURCE):
            files[name] = DEV / name


def add_python(files: dict) -> None:
    base = Path(sys.base_prefix)
    for pattern in ("python.exe", "pythonw.exe", "python3.dll", "python3[0-9]*.dll", "vcruntime*.dll", "LICENSE.txt"):
        for p in base.glob(pattern):
            files["python/" + p.name] = p
    for p in (base / "DLLs").iterdir():
        if p.is_file() and not DLL_SKIP.search(p.name):
            files["python/DLLs/" + p.name] = p
    for folder, dirs, names in os.walk(base / "Lib"):
        dirs[:] = [d for d in dirs if d not in LIB_SKIP]
        for name in names:
            p = Path(folder, name)
            files["python/Lib/" + p.relative_to(base / "Lib").as_posix()] = p
    for package in PACKAGES:
        for f in importlib.metadata.distribution(package).files or ():
            name = f.as_posix()
            if FILE_SKIP.search(name) or (name.startswith("PyQt5/") and not QT_KEEP.match(name)):
                continue
            files["python/Lib/site-packages/" + name] = Path(f.locate())


def add_dotnet(files: dict) -> None:
    root = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "dotnet"
    newest = lambda folder: max((p for p in folder.glob("8.0.*") if p.name.replace(".", "").isdigit()),  # noqa: E731
                                key=lambda p: tuple(map(int, p.name.split("."))), default=None)
    parts = [newest(root / "shared" / "Microsoft.NETCore.App"), newest(root / "host" / "fxr")]
    if None in parts:
        sys.exit("The .NET 8 runtime is not installed")
    for part in parts:
        for p in part.rglob("*"):
            if p.is_file():
                files["dotnet/" + p.relative_to(root).as_posix()] = p
    for name in ("LICENSE.txt", "ThirdPartyNotices.txt"):
        if (root / name).is_file():
            files["dotnet/" + name] = root / name


def payload(files: dict, target: Path) -> None:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name, path in sorted(files.items()):
            data = path.read_bytes()
            if name == "python/Lib/site.py":        # packages of another Python on the PC stay out
                data, n = re.subn(rb"(?m)^ENABLE_USER_SITE = None", b"ENABLE_USER_SITE = False", data)
                if n != 1:
                    sys.exit("site.py is not what it was")
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEV / "_installer")
    args = ap.parse_args()
    if sys.version_info[:2] != (3, 11):
        sys.exit("Use Python 3.11: it goes into the setup file")
    files: dict = {}
    add_source(files)
    files[build_launcher.NAME] = build_launcher.build()
    add_python(files)
    add_dotnet(files)
    pgsql = get_postgres.ensure()
    files.update(("engine/pgsql/" + p.relative_to(pgsql).as_posix(), p) for p in pgsql.rglob("*") if p.is_file())
    out = args.out.resolve()
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    payload(files, out / "payload.zip")
    exe = out / ("WarOfRealms-Setup-%s.exe" % VERSION)
    info = out / "info.cs"
    info.write_text('[assembly: System.Reflection.AssemblyTitle("War Of Realms Setup")]\n'
                    '[assembly: System.Reflection.AssemblyProduct("War Of Realms")]\n'
                    '[assembly: System.Reflection.AssemblyVersion("%s.0")]\n' % VERSION, encoding="ascii")
    subprocess.run([str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/optimize", "/out:" + str(exe),
                    "/win32icon:" + str(DEV / "launcher" / "launcher.ico"),
                    "/resource:%s,payload.zip" % (out / "payload.zip"),
                    "/resource:%s,title.ttf" % (DEV / "installer" / "fonts" / "Cinzel-600.ttf"),
                    "/resource:%s,text.ttf" % (DEV / "installer" / "fonts" / "Manrope-500.ttf"),
                    "/r:System.Windows.Forms.dll",
                    "/r:System.Drawing.dll", "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll",
                    str(DEV / "installer" / "Setup.cs"), str(info)], check=True)
    info.unlink()
    (out / "payload.zip").unlink()
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (out / (exe.name + ".sha256")).write_text("%s  %s\n" % (digest, exe.name), encoding="ascii")
    print("%s  %d files, %.0f MB\nsha256 %s" % (exe, len(files), exe.stat().st_size / 1e6, digest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
