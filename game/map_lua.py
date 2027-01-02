"""The map's Lua. Its source is in pieces (map/*.lua); the game loads one file,
main.lua: the pieces below, one after the other.

Lua allows 200 local names in one function, and a file is one. So each piece
keeps its own names between "do" and "end" and only the ones named at its top
reach the pieces after it.

    py -3 map_lua.py 4123        which line of which piece is line 4123 of main.lua?
"""
from __future__ import annotations

import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "map"
PIECES = ("start", "link", "others", "motion", "lords", "centers", "parties", "ticks", "player", "battles", "panel",
          "sieges", "kingdoms", "taverns", "quests", "deeds", "social", "screens", "character")
FILES = tuple(FOLDER / (name + ".lua") for name in PIECES)


def text(folder: Path = FOLDER) -> str:
    """main.lua."""
    return "".join("-- >>>> map/%s.lua\n%s\n" % (name, (folder / (name + ".lua")).read_text(encoding="utf-8"))
                   for name in PIECES)


def write(target: Path) -> bool:
    """Put main.lua there. True: it was another one before."""
    new = text().encode("utf-8")
    if target.is_file() and target.read_bytes() == new:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)       # it may be a hard link
    target.write_bytes(new)
    return True


def where(line: int) -> str:
    """An error names a line of main.lua; this names the piece's."""
    found = ""
    for n, row in enumerate(text().split("\n"), 1):
        if row.startswith("-- >>>> "):
            found, top = row[8:], n
        if n == line:
            return "%s:%d" % (found, n - top)
    return "main.lua has no such line"


if __name__ == "__main__":
    print(where(int(sys.argv[1])))
