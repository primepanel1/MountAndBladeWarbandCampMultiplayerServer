#!/usr/bin/env python3
"""Keep litdum_src out of git and our changes to it in git.

litdum_src is made of files we do not own: the decompiled Workshop mod, the
Module System headers and the WSE2 SDK headers. The repo only stores
  * our own files in litdum_src (OWN below, tracked directly)
  * patches/litdum_src/<file>.patch: our changes against those originals

    py -3 tools/wor_patches.py export    litdum_src -> patches (before a commit)
    py -3 tools/wor_patches.py apply     originals + patches -> litdum_src
    py -3 tools/wor_patches.py check     exit 1 if patches are out of date

The originals live in _upstream/base (git-ignored), made by tools/setup_dev.py.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

DEV = Path(__file__).resolve().parent.parent
SRC = DEV / "CampaignMP_Phase_Lityum" / "litdum_src"
BASE = DEV / "_upstream" / "base"
PATCHES = DEV / "patches" / "litdum_src"

# Written from scratch for this project; tracked by git as they are.
OWN = ("header_rp_slots.py", "module_litdum_map_rules.py", "module_pause_poc.py",
       "module_remote_player.py", "module_rp_quiet.py", "module_variables.py")
# Rewritten by every build (slot number, absolute export path).
GENERATED = ("module_info.py", "module_rp_slot.py")
PRIVATE_IP = re.compile(rb"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b")


def lf(data: bytes) -> bytes:
    return data.replace(b"\r\n", b"\n")


def diff(name: str, old: bytes, new: bytes) -> bytes:
    with tempfile.TemporaryDirectory() as td:
        for side, data in (("a", old), ("b", new)):
            p = Path(td, side, name)
            p.parent.mkdir()
            p.write_bytes(data)
        # core.* pinned: the result must not depend on the user's git config
        r = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false",
                            "diff", "--no-index", "--no-color", "--no-ext-diff", "--text", "-U3",
                            "--src-prefix=", "--dst-prefix=", "a/" + name, "b/" + name],
                           cwd=td, capture_output=True)
        if r.returncode not in (0, 1):
            sys.exit(r.stderr.decode(errors="replace"))
        return r.stdout


def need_base() -> None:
    if not (BASE / "module_scripts.py").is_file():
        sys.exit("Missing %s - run: py -3 tools/setup_dev.py" % BASE)


def make_patches() -> dict[str, bytes]:
    need_base()
    out = {}
    names = {p.name for p in SRC.iterdir() if p.suffix in (".py", ".txt")}
    for name in sorted(names - set(OWN) - set(GENERATED)):
        base = BASE / name
        if not base.is_file():
            sys.exit("%s has no original. If you wrote it, add it to OWN in %s"
                     % (name, Path(__file__).name))
        new = lf((SRC / name).read_bytes())
        found = PRIVATE_IP.search(new)
        if found:
            sys.exit("%s contains a private address (%s). Use 127.0.0.1; the launcher "
                     "rewrites it from config.json." % (name, found.group().decode()))
        old = lf(base.read_bytes())
        if old != new:
            out[name + ".patch"] = diff(name, old, new)
    return out


def export() -> int:
    patches = make_patches()
    PATCHES.mkdir(parents=True, exist_ok=True)
    for p in PATCHES.glob("*.patch"):
        if p.name not in patches:
            p.unlink()
    for name, data in patches.items():
        (PATCHES / name).write_bytes(data)
    print("%d patches, %d KB" % (len(patches), sum(map(len, patches.values())) // 1024))
    return 0


def check() -> int:
    want = make_patches()
    have = {p.name: lf(p.read_bytes()) for p in PATCHES.glob("*.patch")}
    stale = sorted(n for n in want.keys() | have.keys() if want.get(n) != have.get(n))
    print("patches up to date" if not stale else
          "stale: %s\nrun: py -3 tools/wor_patches.py export" % ", ".join(stale))
    return 1 if stale else 0


HUNK = re.compile(rb"@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")


def patched(old: bytes, patch: bytes) -> bytes:
    """old with a patch made by diff() applied. ValueError if it does not fit
    exactly. (Not `git apply`: players who install the mod have no git.)"""
    src, out, at = old.splitlines(keepends=True), [], 0
    lines = patch.splitlines(keepends=True)
    i = next((k for k, ln in enumerate(lines) if ln.startswith(b"@@")), len(lines))
    while i < len(lines):
        m = HUNK.match(lines[i])
        if not m:
            raise ValueError("line %d of the patch is not a hunk" % (i + 1))
        left = int(m[2] or 1)
        start = int(m[1]) - (1 if left else 0)
        out += src[at:start]
        at, i = start, i + 1
        while i < len(lines) and not lines[i].startswith(b"@@"):
            kind, text = lines[i][:1], lines[i][1:]
            if i + 1 < len(lines) and lines[i + 1].startswith(b"\\"):      # no newline at the end of the file
                text = text[:-1]
            if kind in (b" ", b"-"):
                if at >= len(src) or src[at] != text:
                    raise ValueError("line %d is not what it was" % (at + 1))
                at += 1
            if kind in (b" ", b"+"):
                out.append(text)
            i += 1
    return b"".join(out + src[at:])


def apply(force: bool = False) -> int:
    need_base()
    SRC.mkdir(parents=True, exist_ok=True)
    if not force and (SRC / "module_scripts.py").is_file() and check():
        sys.exit("litdum_src has changes that are not in patches/. Export them first, "
                 "or use --force to throw them away.")
    files = {p.name: lf(p.read_bytes()) for p in BASE.iterdir()}
    for p in sorted(PATCHES.glob("*.patch")):
        name = p.name[:-len(".patch")]
        try:
            files[name] = patched(files[name], lf(p.read_bytes()))
        except (KeyError, ValueError) as exc:
            sys.exit("%s does not apply. The Workshop mod or a header was probably updated.\n%s" % (p.name, exc))
    for name, data in files.items():
        (SRC / name).write_bytes(data)
    print("litdum_src ready")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "export":
        raise SystemExit(export())
    if cmd == "check":
        raise SystemExit(check())
    if cmd == "apply":
        raise SystemExit(apply("--force" in sys.argv))
    sys.exit(__doc__)
