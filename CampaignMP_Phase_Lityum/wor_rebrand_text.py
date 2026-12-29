#!/usr/bin/env python3
"""Replace player-visible "Litdum" text with War of Realms (WoR).

Touches only display text, never ids (str_/qstr_/menu_/mno_/ip_ ... stay), so
compiled indices, translations and scripts keep matching:

  * compiled module text  (strings/quick_strings/menus/info_pages .txt)
  * Turkish translations  (languages/tr/*.csv)
  * module source         (litdum_src/module_*.py) so the next compile agrees

Kept on purpose:
  * str_credits_litdum - credit to the author of Diplomacy 4.litdum
  * module.ini module_name - WSE2 may key save/config folders on it

Never writes into the Workshop: junctioned module/languages folders are
skipped, and every rewritten file is unlinked first (bundle copies may be
hardlinks into the Workshop).

Usage: py -3 wor_rebrand_text.py [--dry-run]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from install_paths import installed

LIT = Path(__file__).resolve().parent
DEV = LIT.parent
ROOT = DEV.parent

# (old, new) in plain-text form, applied in order. Compiled .txt uses "_" for
# spaces; that form is derived automatically.
RULES = (
    ("Diplomacy Version 4.litdum", "Diplomacy Version 4"),
    ("Diplomacy 4.litdum'a", "War of Realms'e"),
    ("Diplomacy 4.litdum", "War of Realms"),
    ("[Litdum]", "[WoR]"),
    ("If they Accept, Litdum Battle starts.", "If they Accept, the battle starts."),
    ("Litdum Battle starting.", "The battle is starting."),
    ("Litdum campaign.", "War of Realms campaign."),
)
TR_RULES = RULES + (("Sürüm 4.litdum", "Sürüm 4"), (" 4.litdum", " 4"))
KEEP_IDS = ("str_credits_litdum", "credits_litdum")
ID_PREFIXES = ("str_", "qstr_", "menu_", "mno_", "ip_", "dlga_", "trp_", "pt_",
               "p_", "fac_", "itm_", "qst_", "prsnt_", "script_", "scn_")
TXT_FILES = ("strings.txt", "quick_strings.txt", "menus.txt", "info_pages.txt")
MODULES = ("LitdumSrc", "LitdumSrcA", "LitdumBattle")
HOMES = ("CampaignMP_Phase_Lityum", "CampaignMP_Phase7", "CampaignMP_Phase8")
BUNDLES = (DEV.name,) if installed() else ("dev", "server", "client_a", "client_b")
SOURCES = ("module_strings.py", "module_remote_player.py", "module_game_menus.py",
           "module_info_pages.py", "module_presentations.py")


def is_link(p: Path) -> bool:
    try:
        return bool(os.lstat(p).st_file_attributes & 0x400)  # reparse point
    except (OSError, AttributeError):
        return p.is_symlink()


def apply(text: str, rules) -> str:
    for old, new in rules:
        text = text.replace(old, new)
    return text


def compiled_rules():
    return tuple((o.replace(" ", "_"), n.replace(" ", "_")) for o, n in RULES)


def patch_txt(data: str) -> str:
    rules = compiled_rules()
    out = []
    for line in data.split("\n"):
        if line.startswith(KEEP_IDS):
            out.append(line)
            continue
        toks = line.split(" ")
        for i, t in enumerate(toks):
            if "itdum" in t and not t.startswith(ID_PREFIXES):
                toks[i] = apply(t, rules)
        out.append(" ".join(toks))
    return "\n".join(out)


def patch_csv(data: str) -> str:
    out = []
    for line in data.split("\n"):
        key, sep, val = line.partition("|")
        if sep and "itdum" in val and not key.lstrip("﻿").startswith(KEEP_IDS):
            line = key + sep + apply(val, TR_RULES)
        out.append(line)
    return "\n".join(out)


def patch_source(data: str) -> str:
    out = []
    for line in data.split("\n"):
        if "itdum" in line and not any(k in line for k in KEEP_IDS):
            line = apply(line, RULES)
        out.append(line)
    return "\n".join(out)


def rewrite(path: Path, fn, enc: str, dry: bool) -> bool:
    raw = path.read_bytes()
    text = raw.decode(enc, errors="surrogateescape")
    new = fn(text)
    if new == text:
        return False
    print("  ", path.relative_to(ROOT))
    if not dry:
        path.unlink()  # break a possible hardlink into the Workshop
        path.write_bytes(new.encode(enc, errors="surrogateescape"))
    return True


def main() -> int:
    dry = "--dry-run" in sys.argv
    n = 0
    for bundle in BUNDLES:
        for home in HOMES:
            for mod in MODULES:
                mdir = ROOT / bundle / home / "runtime" / "Modules" / mod
                if not mdir.is_dir() or is_link(mdir):
                    continue
                for name in TXT_FILES:
                    f = mdir / name
                    if f.is_file():
                        n += rewrite(f, patch_txt, "latin-1", dry)
                lang = mdir / "languages"
                if lang.is_dir() and not is_link(lang):
                    for csv in sorted(lang.glob("*/*.csv")):
                        n += rewrite(csv, patch_csv, "utf-8", dry)
        src = ROOT / bundle / "CampaignMP_Phase_Lityum" / "litdum_src"
        for name in SOURCES:
            f = src / name
            if f.is_file():
                n += rewrite(f, patch_source, "utf-8", dry)
    print("files %s: %d" % ("to change" if dry else "changed", n))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
