"""What the server keeps of a player, in words: for the launcher.

The text is the game's own report (pstate.read in map/player.lua; its fields are
described in audit.py). The names come from the module's files, in the game's
language where the module has it.
"""
from __future__ import annotations

from bisect import bisect_right
from functools import lru_cache
from pathlib import Path

PROFS = ("one_handed", "two_handed", "polearms", "archery", "crossbows", "throwing")
ATTRS = ("str", "agi", "int", "cha")
WORN = 9                      # inventory slots below this one are on the body: weapons, armour, horse
# Experience at which each level begins, as in the game's program.
LEVELS = (
    0, 600, 1360, 2296, 3426, 4768, 6345, 8179, 10297, 13010, 16161, 19806, 24007, 28832, 34362, 40682, 47892, 56103,
    65441, 77233, 90809, 106425, 124371, 144981, 168636, 195769, 226879, 262533, 303381, 350164, 412091, 484440, 568947,
    667638, 782877, 917424, 1074494, 1257843, 1471851, 1721626, 2070551, 2489361, 2992033, 3595340, 4319408, 5188389,
    6231267, 7482821, 8984785, 11236531, 14051314, 17569892, 21968215, 27466219, 34338823, 42929679, 53668349, 67091786,
    83871183, 160204600, 320304600, 644046000, 2050460000)


@lru_cache(maxsize=16)
def names(module: Path, file: str, prefix: str, language: str) -> tuple:
    """((id, name), ...) in the order of the module's file."""
    words = {}
    try:
        for line in (module / "languages" / language / (file.rstrip("s1") + "s.csv")).read_text(
                encoding="utf-8-sig", errors="replace").splitlines():
            key, _, text = line.partition("|")
            if text:
                words[key] = text
    except OSError:
        pass
    try:
        lines = (module / (file + ".txt")).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ()
    rows = [line.split()[:2] for line in lines if line.lstrip().startswith(prefix)]
    return tuple((r[0], words.get(r[0]) or r[-1].replace("_", " ")) for r in rows)


def _rows(text: str) -> list:
    return [[int(n) for n in row.split(":")] for row in text.split("/") if row not in ("", "-", "?")]


def read(state: str, module: Path, language: str = "en") -> dict | None:
    """None for a player without a character, or a text that is not one."""
    fields = state.split("|")
    try:
        gold, soldiers, items = int(fields[2]), _rows(fields[3]), _rows(fields[4])
        companions, prisoners = _rows(fields[5]), _rows(fields[7])
        hero = fields[8].split("~")[0].split(":")
        attrs, skills, profs = ([int(n) for n in part.split(",")] for part in hero[5:8])
        xp = int(hero[1])
    except (IndexError, ValueError):
        return None
    troops = names(module, "troops", "trp_", language)
    things = names(module, "item_kinds1", "itm_", language)
    skill_ids = [key[4:] for key, _name in names(module, "skills", "skl_", language)]

    def named(table: tuple, n: int) -> str:
        return table[n][1] if 0 <= n < len(table) else "#%d" % n

    army = [{"name": named(troops, r[0]), "n": r[1], "wounded": r[2] if len(r) > 2 else 0} for r in soldiers if r[0]]
    there = {r[0] for r in soldiers}
    army += [{"name": named(troops, r[0]), "n": 1, "wounded": 0} for r in companions if r[0] not in there]
    bag: dict = {}
    for slot, item, *_rest in sorted(items):
        key = (slot < WORN, named(things, item))
        bag[key] = bag.get(key, 0) + 1
    return {"level": bisect_right(LEVELS, xp), "gold": gold, "prisoners": sum(r[1] for r in prisoners), "army": army,
            "items": [{"name": name, "n": n, "worn": worn} for (worn, name), n in bag.items()],
            "attrs": dict(zip(ATTRS, attrs)), "skills": dict(zip(skill_ids, skills)), "profs": dict(zip(PROFS, profs))}
