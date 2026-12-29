#!/usr/bin/env python3
"""Patch LitdumSrcA/B for seamless location entry (no native SP scene).

Replaces enter_court calls and fully replaces door-option consequences so
jump_to_scene / change_screen_mission never run (no SP flash, no tavern music).

location_mp_enter_* : party_get_slot(scene) -> lua request -> change_screen_return
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

P11 = Path(__file__).resolve().parent
LIT = P11.parent / "CampaignMP_Phase_Lityum"
P10 = P11.parent / "CampaignMP_Phase10"
BACKUP_MENUS = (
    P11.parent
    / "CampaignMP_backups"
    / "phase10_before_phase11_2026-08-26"
    / "CampaignMP_Phase_Lityum"
    / "runtime"
    / "Modules"
)

OPMASK_SCRIPT = 13 << (24 + 32)
OPMASK_QUICK_STRING = 22 << (24 + 32)

SLOT_BY_KIND = {
    "keep": 11,
    "town_center": 10,
    "tavern": 13,
    "arena": 16,
    "village": 10,
    "prison": 14,
}

LOCAL0 = 1224979098644774912
LOCAL1 = 1224979098644774913
LOCAL2 = 1224979098644774914
CURRENT_TOWN = 144115188075856213

# Primary option TEXT (before consequences). Door_* strings come AFTER consequences —
# never use those as markers or we patch the previous option.
MISSION_MARKERS = {
    "town_center": "Take_a_walk_around_the_streets.",
    # Castle inspect uses courtyard text; reuse town_center enter script + slot.
    "town_center_courtyard": "Take_a_walk_around_the_courtyard.",
    "tavern": "Visit_the_tavern.",
    "arena": "Enter_the_arena.",
    "village": "Go_to_the_village_center.",
}


def append_quick_string(qs_path: Path, key: str, value: str) -> int:
    text = qs_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    n = int(lines[0].strip())
    marker = "qstr_%s " % key
    for i, line in enumerate(lines[1:], start=0):
        if line.startswith(marker):
            return i
    lines[0] = str(n + 1)
    lines.append("qstr_%s %s" % (key, value.replace(" ", "_")))
    qs_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return n


def build_enter_script(kind: str, party_slot: int, qstr: int) -> str:
    body_ops = [
        "21 1 %d" % LOCAL0,
        "2133 2 %d %d" % (LOCAL1, party_slot),
        "521 3 %d %d %d" % (LOCAL2, LOCAL0, LOCAL1),
        "5101 1 0",
        "5108 1 %d" % LOCAL2,
        "5112 2 %d 1" % qstr,
        "2040 0",
    ]
    flat = " ".join(body_ops)
    return "location_mp_enter_%s -1\n %d %s \n" % (kind, 7, flat)


def append_scripts(scripts_path: Path, kind_qstrs: dict[str, int]) -> dict[str, int]:
    text = scripts_path.read_text(encoding="utf-8", errors="replace")
    if "location_mp_enter_keep " in text:
        print("scripts already patched", scripts_path.parent.name)
        lines = text.splitlines()
        headers = [
            ln
            for ln in lines
            if len(ln.split()) >= 2 and ln.split()[1] == "-1"
        ]
        ids = {}
        for kind in SLOT_BY_KIND:
            name = "location_mp_enter_%s" % kind
            for idx, ln in enumerate(headers):
                if ln.startswith(name + " "):
                    ids[kind] = idx
        return ids

    lines = text.splitlines(True)
    n = int(lines[1].strip())
    add = []
    ids = {}
    for kind, slot in SLOT_BY_KIND.items():
        qstr = kind_qstrs[kind]
        add.append(build_enter_script(kind, slot, qstr))
        ids[kind] = n
        n += 1
    lines[1] = "%d\n" % n
    body = "".join(lines)
    if not body.endswith("\n"):
        body += "\n"
    body += "".join(add)
    scripts_path.write_text(body, encoding="utf-8")
    print("appended location_mp_enter_* scripts ->", n, scripts_path.parent.name)
    return ids


def _skip_consequence_tokens(toks: list[str], start: int) -> int:
    """Advance past one menu consequence block starting at n_ops token."""
    n = int(toks[start])
    idx = start + 1
    for _ in range(n):
        if idx + 1 >= len(toks):
            raise ValueError("truncated consequence")
        # opcode
        idx += 1
        argc = int(toks[idx])
        idx += 1 + argc
    return idx


def replace_consequences_after_marker(text: str, marker: str, script_id: int) -> tuple[str, int]:
    """Replace every option consequence after display marker with seamless call only."""
    # One op: call_script location_mp_enter_*( $current_town )
    new_block = ["1", "1", "2", str(OPMASK_SCRIPT | script_id), str(CURRENT_TOWN)]
    already = " ".join(new_block)
    count = 0
    out: list[str] = []
    pos = 0
    while True:
        idx = text.find(marker, pos)
        if idx < 0:
            out.append(text[pos:])
            break
        out.append(text[pos:idx])
        out.append(marker)
        after = idx + len(marker)
        # Keep one space like original "Visit_the_tavern.  331 ..."
        ws = ""
        while after < len(text) and text[after] in " \t":
            ws += text[after]
            after += 1
        if not ws:
            ws = "  "
        rest = text[after:]
        toks = rest.split()
        if not toks:
            out.append(ws)
            pos = after
            continue
        if " ".join(toks[:5]) == already:
            # already seamless — leave consequence
            end = _skip_consequence_tokens(toks, 0)
            # reconstruct exact slice length by joining first `end` tokens with spaces
            # Prefer scanning original for robustness: find end offset via token lengths
            consumed = 0
            j = 0
            for _ in range(end):
                while j < len(rest) and rest[j].isspace():
                    j += 1
                while j < len(rest) and not rest[j].isspace():
                    j += 1
                consumed = j
            out.append(ws)
            out.append(rest[:consumed])
            pos = after + consumed
            print("  already seamless at", marker)
            continue
        end = _skip_consequence_tokens(toks, 0)
        consumed = 0
        j = 0
        for _ in range(end):
            while j < len(rest) and rest[j].isspace():
                j += 1
            while j < len(rest) and not rest[j].isspace():
                j += 1
            consumed = j
        out.append(ws)
        out.append(" ".join(new_block))
        # preserve trailing spaces that were between last token and next content
        trail = ""
        k = consumed
        while k < len(rest) and rest[k] in " \t":
            trail += rest[k]
            k += 1
        if trail:
            out.append(trail)
        else:
            out.append("  ")
        pos = after + consumed
        count += 1
    return "".join(out), count


def script_index(scripts_path: Path, name: str) -> int:
    """Compiled id of a script. Never hard-code it: adding a script shifts the ids."""
    lines = scripts_path.read_text(encoding="utf-8", errors="replace").splitlines()
    headers = [ln.split()[0] for ln in lines if len(ln.split()) >= 2 and ln.split()[1] == "-1"]
    return headers.index(name)


def patch_menus_enter_court(menus_path: Path, keep_script_id: int, enter_court_id: int) -> int:
    text = menus_path.read_text(encoding="utf-8", errors="replace")
    old = "1 2 %s " % (OPMASK_SCRIPT | enter_court_id)
    new_tok = str(OPMASK_SCRIPT | keep_script_id)
    new = "1 2 %s " % new_tok
    if old not in text:
        if new in text:
            print("menus enter_court already redirected", menus_path.parent.name)
            return 0
        print("WARN: enter_court call pattern missing", menus_path.parent.name)
        return 0
    count = text.count(old)
    menus_path.write_text(text.replace(old, new), encoding="utf-8")
    print("redirected enter_court x%d -> script %d" % (count, keep_script_id), menus_path.parent.name)
    return count


def patch_menus_mission_markers(menus_path: Path, script_ids: dict[str, int]) -> int:
    text = menus_path.read_text(encoding="utf-8", errors="replace")
    total = 0
    for kind, marker in MISSION_MARKERS.items():
        # courtyard reuses town_center script id
        sid = script_ids.get(kind) or script_ids.get(kind.replace("_courtyard", ""))
        if kind.endswith("_courtyard"):
            sid = script_ids.get("town_center")
        if sid is None:
            continue
        text, n = replace_consequences_after_marker(text, marker, sid)
        total += n
        print("seamless %s x%d -> script %d" % (kind, n, sid), menus_path.parent.name)
    menus_path.write_text(text, encoding="utf-8")
    return total


def restore_menus_from_backup(mod: Path) -> bool:
    name = mod.name
    src = BACKUP_MENUS / name / "menus.txt"
    if not src.is_file():
        print("WARN: no backup menus for", name)
        return False
    shutil.copy2(src, mod / "menus.txt")
    print("restored menus from backup", name)
    return True


def install_lua(mod: Path) -> None:
    src = P11 / "lua" / "lua_request_location.lua"
    dst = mod / "lua" / "location_request.lua"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    for name in ("location_registry.lua", "spawn_profiles.lua"):
        s = P10 / name
        if s.is_file():
            shutil.copy2(s, mod / "lua" / name)


def patch_mod(mod: Path, restore: bool = False) -> None:
    if restore:
        restore_menus_from_backup(mod)
    qs = mod / "quick_strings.txt"
    st = mod / "scripts.txt"
    menus = mod / "menus.txt"
    kind_qstrs = {}
    for kind in SLOT_BY_KIND:
        fname = "request_location_scene_%s" % kind
        kind_qstrs[kind] = OPMASK_QUICK_STRING | append_quick_string(qs, fname, fname)
    ids = append_scripts(st, kind_qstrs)
    patch_menus_enter_court(menus, ids["keep"], script_index(st, "enter_court"))
    patch_menus_mission_markers(menus, ids)
    install_lua(mod)


def main() -> int:
    restore = "--restore" in sys.argv
    mods = [
        LIT / "runtime" / "Modules" / "LitdumSrcA",
        LIT / "runtime" / "Modules" / "LitdumSrcB",
        LIT / "runtime" / "Modules" / "LitdumSrc",
    ]
    for mod in mods:
        if not (mod / "menus.txt").is_file():
            print("skip", mod)
            continue
        patch_mod(mod, restore=restore)
    print("seamless patch done (full consequence replace, SP mission removed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
