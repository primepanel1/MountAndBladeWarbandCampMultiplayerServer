#!/usr/bin/env python3
"""Bring a copy made before 0.11 to the new folder names.

    py -3 tools/new_folders.py FOLDER [FOLDER ...] [--dry-run]

FOLDER is a clone, a server or client folder, or an installation. Give all
that link to each other in one call. The installer does this by itself.

Accounts, the world, keys, logins and the prepared game folders move along.
Nothing is deleted: where the new version already has a file, the old one goes
to _old_folders. Broken off, it can simply be run again.
"""
from __future__ import annotations

import argparse
import filecmp
import os
import subprocess
import sys
from pathlib import Path

# old -> new, the inner ones first
FOLDERS = (
    ("CampaignMP_WSE2_PoC/wse2_dist", "engine/wse2_dist"),
    ("CampaignMP_WSE2_PoC/_download", "engine/_download"),
    ("CampaignMP_WSE2_PoC", "archive/wse2_poc"),
    ("CampaignMP_Phase_Lityum", "game"),
    ("CampaignMP_PausePoC", "game/menu"),
    ("CampaignMP_Phase7", "server/campaign"),
    ("CampaignMP_Phase8", "server/battle"),
    ("CampaignMP_Phase10", "server/towns"),
    ("CampaignMP_Phase11", "server/towns/manager"),
    ("CampaignMP_Phase5", "archive/phase5"),
    ("LAUNCHER_PRIME", "launcher"),
)
KEEP = "_old_folders"


def is_link(path: Path) -> bool:
    try:
        return bool(os.lstat(path).st_file_attributes & 0x400)      # a junction
    except (OSError, AttributeError):
        return False


def target(link: Path) -> Path:
    text = os.readlink(link)
    return Path(text[4:] if text.startswith("\\\\?\\") else text)


def make_link(link: Path, to: Path) -> None:
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(to)], check=True, stdout=subprocess.DEVNULL)


def old_names(root: Path) -> list[str]:
    """The old folders still in root."""
    return [old for old, _new in FOLDERS if "/" not in old and (root / old).is_dir()]


def merge(src: Path, dst: Path, aside: Path) -> None:
    """Move src to dst. A link moves as a link; what it points to stays."""
    if not os.path.lexists(dst):
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.rename(src, dst)
        return
    if src.is_dir() and dst.is_dir() and not is_link(src) and not is_link(dst):
        for item in list(src.iterdir()):
            merge(item, dst / item.name, aside / item.name)
        src.rmdir()
    elif is_link(src) and is_link(dst):
        os.rmdir(src)                                  # the link only
    elif src.is_file() and dst.is_file() and filecmp.cmp(src, dst, shallow=False):
        src.unlink()
    else:
        while os.path.lexists(aside):
            aside = aside.with_name(aside.name + ".old")
        aside.parent.mkdir(parents=True, exist_ok=True)
        os.rename(src, aside)


def links_below(folder: Path) -> list[Path]:
    out: list[Path] = []
    if folder.is_dir() and not is_link(folder):
        for item in folder.iterdir():
            if is_link(item):
                out.append(item)
            elif item.is_dir():
                out += links_below(item)
    return out


def new_place(path: Path, roots: list[Path]) -> Path | None:
    """Where something in an old folder of one of the roots is now."""
    full = os.path.normcase(str(path))
    for root in roots:
        for old, new in FOLDERS:
            head = os.path.normcase(str(root / old))
            if full == head or full.startswith(head + os.sep):
                return Path(str(root / new) + str(path)[len(head):])
    return None


def move(roots: list[Path], dry: bool = False) -> int:
    """How many old folders and links were changed."""
    roots = [r.resolve() for r in roots]
    count = 0
    for root in roots:
        for old, new in FOLDERS:
            if (root / old).is_dir():
                print("  %s: %s -> %s" % (root.name, old, new))
                count += 1
                if not dry:
                    merge(root / old, root / new, root / KEEP / old)
    for root in roots:
        for top in sorted({n.split("/")[0] for pair in FOLDERS for n in pair}):
            for link in links_below(root / top):
                to = new_place(target(link), roots)
                if to is None:
                    continue
                print("  link %s -> %s" % (link.relative_to(root), to))
                count += 1
                if not dry:
                    os.rmdir(link)
                    make_link(link, to)
    return count


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    for folder in args.folders:
        if not folder.is_dir():
            sys.exit("No such folder: %s" % folder)
    try:
        n = move(args.folders, args.dry_run)
    except PermissionError as exc:
        sys.exit("Something here is still in use. Close the server and the games, then run this again.\n%s" % exc)
    print("%d %s" % (n, "to change" if args.dry_run else "changed"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
