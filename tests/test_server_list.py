"""The engine's server list is never seen: its parts are hidden, our picture is behind it."""
import ctypes
import struct
from pathlib import Path

import pytest
from lupa.luajit21 import LuaRuntime
from test_options import EXES, NATIVE, ROOT, reader

LIST, VTABLE, PARTS = 26, 0x9EACA0, 3
HIDE, ADD = (0x68C430, "83896c01000001c3"), (0x621300, "558bec568bf18d4508508d8e70020000")


@pytest.fixture
def game():
    """wor_native.lua over a piece of memory laid out like the engine's."""
    alloc = ctypes.windll.kernel32.VirtualAlloc
    alloc.restype, alloc.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_ulong, ctypes.c_ulong]
    size = 0x900000
    base = next(filter(None, (alloc(at, size, 0x3000, 4) for at in range(0x10000000, 0x70000000, 0x1000000))))

    def put(at, *numbers):
        ctypes.memmove(at, struct.pack("<%dI" % len(numbers), *numbers), 4 * len(numbers))

    rt = LuaRuntime(unpack_returned_tuples=True)
    native = rt.execute(NATIVE)
    native.base = base
    image = lambda va: base + va - 0x400000
    for va, code in (HIDE, ADD):
        ctypes.memmove(image(va), bytes.fromhex(code), len(code) // 2)
    heap = base + 0x800000
    screen, window, children, stack = heap, heap + 0x100, heap + 0x400, heap + 0x500
    parts = [heap + 0x1000 * (i + 1) for i in range(PARTS)]
    put(screen, image(VTABLE))
    put(screen + 0x58, window)
    put(window + 0x270, children, children + 4 * PARTS)
    put(children, *parts)
    put(image(0xAC35B8) + 4 * LIST, screen)
    put(image(0xAC3650), stack, stack + 4)
    put(stack, LIST)
    native.put, native.at = put, {"image": image, "stack": stack, "window": window, "screen": screen}
    native.flags = lambda: [ctypes.c_uint8.from_address(p + 0x16C).value for p in parts]
    native.set_flag = lambda i, v: ctypes.c_uint8.__setattr__(ctypes.c_uint8.from_address(parts[i] + 0x16C), "value", v)
    yield native
    ctypes.windll.kernel32.VirtualFree(ctypes.c_void_p(base), 0, 0x8000)


def test_every_part_of_the_list_is_hidden(game):
    assert game.hide_server_list() == LIST
    game.set_flag(0, 2)                          # other marks stay as they are
    assert game.veil_list() == PARTS and game.flags() == [3, 1, 1]
    assert game.veil_list() == PARTS and game.flags() == [3, 1, 1]


def test_other_screens_are_left_alone(game):
    game.hide_server_list()
    game.put(game.at["stack"], 10)               # the battle has begun: the list's parts are gone
    assert game.veil_list() == 0 and game.flags() == [0, 0, 0]
    game.put(game.at["stack"], LIST)
    game.put(game.at["screen"] + 0x58, 0)        # not built yet
    assert game.veil_list() == 0


def test_another_engine_version_is_not_touched(game):
    game.put(game.at["image"](HIDE[0]), 0)
    found, why = game.hide_server_list()
    assert found is None and "another engine" in why
    assert game.veil_list() == 0 and game.flags() == [0, 0, 0]


@pytest.mark.skipif(not EXES, reason="the game is not here")
@pytest.mark.parametrize("exe", EXES, ids=lambda p: p.parts[-3])
def test_the_engine_is_the_one_we_know(exe):
    at = reader(exe)
    for va, code in (HIDE, ADD):
        assert at(va, len(code) // 2).hex() == code


def test_battle_and_town_hide_it_and_bring_the_picture():
    for path in ("game/lua_battle.lua", "server/towns/lua_location.lua"):
        assert "N.hide_server_list()" in (ROOT / path).read_text(encoding="utf-8")
    art = Path(ROOT / "game/install_boot_art.py").read_text(encoding="utf-8")
    assert art.count('"mp_ui_bg.dds"') == 2
