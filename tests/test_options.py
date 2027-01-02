"""The Options screen without the settings the server decides, and no cheats
or test entries in the menus."""
import re
import struct
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
NATIVE = (ROOT / "wse2_native/wor_native.lua").read_text(encoding="utf-8")
SRC = ROOT / "game/litdum_src"
EXES = [p for p in (ROOT / "server/campaign/runtime/mb_warband_wse2.exe",
                    ROOT / "server/battle/runtime/mb_warband_wse2.exe",
                    ROOT.parent / "client_a/server/campaign/runtime/mb_warband_wse2_a.exe") if p.exists()]
CUTS = [(int(a, 16), x, int(b, 16), y) for a, x, b, y in re.findall(
    r'\{ (0x[0-9a-f]+), "([0-9a-f]+)", (0x[0-9a-f]+), "([0-9a-f]+)" \}', NATIVE)]


def reader(exe):
    data = exe.read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    first = pe + 24 + struct.unpack_from("<H", data, pe + 20)[0]
    rows = [struct.unpack_from("<IIII", data, first + 40 * i + 8)
            for i in range(struct.unpack_from("<H", data, pe + 6)[0])]

    def at(va, n):
        for _, rva, size, offset in rows:
            if rva <= va - 0x400000 < rva + size:
                return data[offset + va - 0x400000 - rva:][:n]
        raise AssertionError(hex(va))
    return at


def test_every_jump_goes_forward_over_whole_rows():
    assert len(CUTS) == 5
    for start, before, end, after in CUTS:
        assert end > start + 5 and len(before) >= 10 and len(after) >= 10


@pytest.mark.skipif(not EXES, reason="the game is not here")
def test_the_bytes_are_those_of_this_game():
    for exe in EXES:
        at = reader(exe)
        for start, before, end, after in CUTS:
            assert at(start, len(before) // 2).hex() == before, hex(start)
            assert at(end, len(after) // 2).hex() == after, hex(end)


def test_cheats_and_edit_mode_are_held_off():
    values = dict(re.findall(r'\{ (0x[0-9a-f]+), "[a-z0-9_]+\*", ([0-9.]+) \}', NATIVE))
    assert values["0xa555f5"] == "0" and values["0xa5562c"] == "0" and len(values) == 8
    for name in ("game/map/screens.lua", "game/lua_battle.lua"):      # the map, and battles and towns
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "pcall(N.cut_options)" in text and "  N_.hold_options()\n  native_cmd_poll()" in text
    towns = (ROOT / "server/towns/lua_location.lua").read_text(encoding="utf-8")
    assert "pcall(N.cut_options)" in towns and "N.hold_options()" in towns


@pytest.mark.skipif(not (SRC / "module_game_menus.py").exists(), reason="the module source is not here")
def test_no_cheat_or_test_entry_is_left():
    menus = (SRC / "module_game_menus.py").read_text(encoding="utf-8")
    camp = menus[menus.index('  ("camp", mnf_scale_picture'):menus.index('  ("camp_cheat", 0,')]
    for gone in ("cheat", "prototype", "litdum_preferences", "remote_player_debug"):
        assert gone not in camp
    everything = "".join(p.read_text(encoding="utf-8") for p in SRC.glob("module_*.py"))
    assert not re.search(r'\(assign, "\$cheat_mode", [1-9]', everything)
    for gone in ("test_buff", "test_army", "remote_player_debug", "ghost lag"):
        assert gone not in everything
