#!/usr/bin/env python3
"""The Esc menu on the map: a board in the launcher's colours on a picture that is another one each time.

The game still makes the buttons itself and takes the clicks;
game_variables.txt says where they stand. wor_esc_menu() in map/panel.lua draws
the picture, the board and the words over them when the menu opens. It takes the pictures by the names of the
materials made here. They stand in our own copy of CommonRes, never in the
game's."""
from __future__ import annotations

import json
import os
import struct
from pathlib import Path

# Of the game's screen: 1 across, 0.75 up, from the lower left corner.
BOARD = (0.055, 0.195, 0.29, 0.52)      # x, y, width, height
PLATE = (0.225, 0.058)                  # a button
BUTTONS = {"return": 0.455, "options": 0.380, "exit": 0.305}        # the middle of each
WORDS = {"return": "Return to Game", "options": "Options", "exit": "Quit Game"}
GONE = ("save_exit", "save", "save_as")      # the server keeps the world: nothing to save here
INK, RED = "0xFF201C18", "0xFF9E4A37"
BRF = "wor_esc"
PANEL = Path(__file__).resolve().parent / "menu" / "esc_panel.png"
STAMP = "wor_esc.json"


def variables() -> dict:
    middle = BOARD[0] + BOARD[2] / 2
    out = {}
    for name, y in BUTTONS.items():
        key = "escape_%s_button_" % name
        out.update({key + "position_x": "%.4f" % (middle - PLATE[0] / 2), key + "position_y": "%.4f" % (y - PLATE[1] / 2),
                    key + "size_x": "%.4f" % PLATE[0], key + "size_y": "%.4f" % PLATE[1],
                    key + "text_size_x": "0.026", key + "text_size_y": "0.036",
                    key + "text_color": INK, key + "highlight_text_color": RED})
    for name in ["escape_%s_button_" % n for n in GONE] + ["escape_game_logo_"]:
        out.update({name + "position_x": "-5", name + "position_y": "-5", name + "size_x": "0.001", name + "size_y": "0.001"})
    return out


def set_variables(mod: Path) -> None:
    path = mod / "game_variables.txt"
    if not path.is_file():
        return
    left = variables()
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for n, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if "=" in line and key in left:
            lines[n] = "%s = %s" % (key, left.pop(key))
    lines += ["%s = %s" % item for item in left.items()]
    text = "\n".join(lines) + "\n"
    if text != path.read_text(encoding="utf-8", errors="replace"):
        path.write_text(text, encoding="utf-8")


def brf(names: list) -> bytes:
    """A resource file with one texture and one material of each name."""
    def s(text: str) -> bytes:
        return struct.pack("<I", len(text)) + text.encode("ascii")

    out = s("rfver ") + struct.pack("<I", 1) + s("texture") + struct.pack("<I", len(names))
    for name in names:
        out += s(name + ".dds") + struct.pack("<I", 0x83)
    out += s("material") + struct.pack("<I", len(names))
    for name in names:              # as the game's own ui_over: see-through where the picture is
        out += s(name) + struct.pack("<I", 0x03000101) + s("simple_shader") + s(name) + s("none") * 4 + struct.pack("<4f", 1, 0, 0, 0)
    return out + s("end")


def install(mod: Path, common: Path) -> list:
    """The pictures into the module, their materials next to the game's own. The materials' names."""
    from PIL import Image

    from start_pause_poc import PLACES, picture, write_dxt1_dds, write_dxt5_dds

    there = [p for place in PLACES.values() for p in map(picture, place) if p.is_file()]
    names = ["wor_esc_%d" % (n + 1) for n in range(len(there))] + ["wor_esc_board"]
    tex = mod / "Textures"
    stamp = json.dumps([[p.name, p.stat().st_size, int(p.stat().st_mtime)] for p in [*there, PANEL]])
    kept = tex / STAMP
    if not (kept.is_file() and kept.read_text(encoding="utf-8") == stamp and all((tex / (n + ".dds")).is_file() for n in names)):
        for name, src in zip(names, there):
            write_dxt1_dds(tex / (name + ".dds"), Image.open(src).convert("RGB").resize((2048, 1024), Image.Resampling.LANCZOS))
        write_dxt5_dds(tex / "wor_esc_board.dds", Image.open(PANEL))
        kept.write_text(stamp, encoding="utf-8")
        print("Esc menu: %d pictures" % len(there))
    data = brf(names)
    path = common / (BRF + ".brf")
    if not path.is_file() or path.read_bytes() != data:
        fresh = path.with_suffix(".new")
        fresh.write_bytes(data)
        os.replace(fresh, path)
    ini = mod / "module.ini"
    text = ini.read_text(encoding="latin-1")
    line = "load_resource = " + BRF
    if line not in text:
        ini.write_text(text.rstrip("\n") + "\n" + line + "\n", encoding="latin-1")
    lua = mod / "lua"
    if lua.is_dir():
        (lua / "esc_menu.txt").write_text("%d\n%s\n%s\n%s" % (
            len(there), " ".join("%g" % v for v in BOARD), " ".join("%g" % v for v in PLATE),
            "".join("%g %s\n" % (y, WORDS[name]) for name, y in BUTTONS.items())), encoding="ascii")
    return names
