#!/usr/bin/env python3
"""Build the launcher's window, WarOfRealms.exe (launcher_new/src-tauri, about a minute).

Needs Rust (https://rustup.rs) and the Visual Studio C++ Build Tools. It goes
into the setup file; `wor.py deploy` also copies it to the client folders.
--pictures only puts the pictures next to the page, to look at it in a browser.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

DEV = Path(__file__).resolve().parent.parent
CRATE = DEV / "launcher_new" / "src-tauri"
BUILT = CRATE / "target" / "release" / "war-of-realms.exe"
NAME = "WarOfRealms.exe"
HELPER = "launcher_new/helper.py"
sys.path.insert(0, str(DEV / "server/campaign" / "external_controller"))
from wor_version import VERSION  # noqa: E402


def pictures() -> None:
    """The window shows the same pictures as the game's loading screens: one set
    in the repository, a copy next to the page."""
    target = CRATE.parent / "ui" / "img"
    target.mkdir(exist_ok=True)
    wanted = {p.name: p for p in (DEV / "launcher" / "pictures").glob("*.jpg")}
    for old in target.iterdir():
        if old.name not in wanted:
            old.unlink()
    for name, src in wanted.items():
        shutil.copy2(src, target / name)


def build() -> Path:
    pictures()
    cargo = shutil.which("cargo") or shutil.which("cargo", path=str(Path.home() / ".cargo" / "bin"))
    if not cargo:
        sys.exit("Rust is not installed (https://rustup.rs): the launcher cannot be built")
    # Rust writes the path of every source file into the program: without the user's name.
    flags = "\x1f".join("--remap-path-prefix=%s=%s" % (p, new) for p, new in ((Path.home(), "home"), (DEV, "wor")))
    env = dict(os.environ, CARGO_ENCODED_RUSTFLAGS=flags, TAURI_CONFIG=json.dumps({"version": VERSION}))
    subprocess.run([cargo, "build", "--release", "--locked"], cwd=CRATE, env=env, check=True)
    data = BUILT.read_bytes().lower()
    home = str(Path.home()).lower()         # (the clone's own path stays in: Tauri writes it)
    for text in (home, home.replace("\\", "/")):
        if any(text.encode(code) in data for code in ("utf-8", "utf-16-le")):
            sys.exit("The launcher holds the name of this PC's user. It must not be given to anyone.")
    return BUILT


def copy_to(client: Path) -> list:
    """Put the launcher into a client folder; what changed there."""
    changed = []
    for src, name in ((DEV / HELPER, HELPER), (BUILT, NAME)):
        dst = client / name
        if src.is_file() and not (dst.is_file() and dst.read_bytes() == src.read_bytes()):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            changed.append(name)
    return changed


if __name__ == "__main__":
    print(pictures() or "pictures copied" if "--pictures" in sys.argv else build())
