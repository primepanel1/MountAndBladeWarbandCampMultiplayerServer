"""The engine's server list is never seen: its parts are hidden, our picture is behind it."""
import ctypes
import struct
from pathlib import Path

import pytest
from lupa.luajit21 import LuaRuntime
from test_options import EXES, NATIVE, ROOT, reader

LIST, VTABLE, PARTS = 26, 0x9EACA0, 3
HIDE, ADD = (0x68C430, "83896c01000001c3"), (0x621300, "558bec568bf18d4508508d8e70020000")
EVENT = (0x68AF50, "558bec8b91d8000000568b750885d6")
MENU, MENU_VTABLE = 4, 0x9EBF44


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
    for va, code in (HIDE, ADD, EVENT):
        ctypes.memmove(image(va), bytes.fromhex(code), len(code) // 2)
    heap = base + 0x800000
    screen, window, children, stack = heap, heap + 0x100, heap + 0x400, heap + 0x500
    parts = [heap + 0x1000 * (i + 1) for i in range(PARTS)]
    put(screen, image(VTABLE))
    put(screen + 0x58, window)
    put(window + 0x270, children, children + 4 * PARTS)
    put(children, *parts)
    put(image(0xAC35B8) + 4 * LIST, screen)
    menu = heap + 0x600
    put(menu, image(MENU_VTABLE))
    put(menu + 0x58, window)
    put(image(0xAC35B8) + 4 * MENU, menu)
    put(image(0xAC3650), stack, stack + 4)
    put(stack, LIST)
    native.put, native.at = put, {"image": image, "stack": stack, "window": window, "screen": screen}
    native.parts = rt.table(*parts)
    native.broken = rt.eval("function() error('no') end")
    native.fake_bar = rt.eval("function(part) return { mine = { [part] = true } } end")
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
    for va, code in (HIDE, ADD, EVENT):
        assert at(va, len(code) // 2).hex() == code


def test_battle_and_town_hide_it_and_bring_the_picture():
    for path in ("game/lua_battle.lua", "server/towns/lua_location.lua"):
        assert "N.hide_server_list()" in (ROOT / path).read_text(encoding="utf-8")
    art = Path(ROOT / "game/install_boot_art.py").read_text(encoding="utf-8")
    assert art.count('"mp_ui_bg.dds"') == 2


def test_the_main_menu_is_hidden_and_deaf(game):
    """It stood there for a second and a half before every battle, and could be clicked."""
    game.hide_server_list()
    game.put(game.at["stack"], MENU)
    clicks = [p + 0xD8 for p in game.parts.values()]
    for at in clicks:
        game.put(at, 0x10000)
    assert game.veil_list() == PARTS and game.flags() == [1, 1, 1]
    game.deafen()
    assert [ctypes.c_uint32.from_address(at).value for at in clicks] == [0, 0, 0]


def test_a_screen_over_the_menu_has_taken_its_parts(game):
    """Every screen destroys the parts of the one before: nothing may be written there."""
    game.hide_server_list()
    game.put(game.at["image"](0xAC3650), game.at["stack"], game.at["stack"] + 8)
    game.put(game.at["stack"], MENU, 3)
    game.deafen()
    assert game.veil_list() == 0 and game.flags() == [0, 0, 0]


def test_the_bar_is_made_once_and_stays_in_sight(game):
    game.hide_server_list()
    game.bar_on, made = True, []

    def make(window, name):
        made.append(name)
        return game.fake_bar(game.parts[2])
    game.make_bar = make
    for _ in range(3):
        assert game.veil_list() == PARTS - 1 and game.flags() == [1, 0, 1]
    assert made == ["server_list"]
    since = game.join_since
    game.bar = None                              # another screen opens: a new bar, as full as the last
    game.put(game.at["stack"], MENU)
    game.veil_list()
    assert made == ["server_list", "main_menu"] and game.join_since == since


def test_a_bar_that_fails_leaves_the_list_hidden(game):
    game.hide_server_list()
    game.bar_on, game.make_bar = True, game.broken
    assert game.veil_list() == PARTS and game.flags() == [1, 1, 1]


def test_the_bar_fills_up_and_is_never_full(game):
    shares = [game.bar_share(t) for t in (0, 1, 4, 10, 60)]
    assert shares == sorted(shares) and 0.65 < shares[0] < 0.75 and shares[-1] <= 0.97


def test_the_engines_loading_screen_looks_the_same(game):
    """It came between two of ours with its own logo, a hint and no bar."""
    assert "loading" in list(game.VEILED_SCREENS.values())
    game.hide_server_list()
    game.bar_on, made = True, []
    game.veiled_idx[MENU] = "loading"
    game.put(game.at["stack"], MENU)

    def make(window, name):
        made.append(name)
        return game.fake_bar(game.parts[2])
    game.make_bar = make
    assert game.veil_list() == PARTS - 1 and game.flags() == [1, 0, 1] and made == ["loading"]


def test_a_slow_computer_is_not_thrown_out_of_the_town_while_loading():
    lua = (ROOT / "server/towns/lua_location.lua").read_text(encoding="utf-8")
    hook = lua[lua.index("N.hook_frames(function(idx)"):]
    assert hook.index("if idx == loading then") < hook.index("patience = nil") < hook.index("location_mp_quit()")


@pytest.mark.skipif(not EXES, reason="the game is not here")
@pytest.mark.parametrize("exe", EXES, ids=lambda p: p.parts[-3])
def test_the_engine_has_what_the_bar_needs(exe, game):
    at = reader(exe)
    for name, code in game.BAR_CODE.items():
        known = bytes.fromhex(code[2])
        known = known[:code[3] or len(known)]
        assert at(code[1], len(known)) == known, name


@pytest.mark.skipif(not EXES, reason="the game is not here")
@pytest.mark.parametrize("exe", EXES, ids=lambda p: p.parts[-3])
def test_a_part_has_the_methods_the_line_of_text_needs(exe, game):
    known = {0x78: 0x68AFD0, 0x80: 0x68B030, 0x88: 0x68B140, 0x94: 0x68B1D0, 0xC0: 0x68C0B0, 0xCC: 0x68C100, 0xF8: 0x68C530}
    table = struct.unpack("<64I", reader(exe)(game.PART_VTABLE, 256))
    assert {slot: table[slot // 4] for slot in known} == known


def test_under_a_message_the_list_stays_hidden(game):
    """"Incorrect password" stood before two buttons of the list, 2.1.2027."""
    game.hide_server_list()
    game.box_idx, box = 7, 7
    game.put(game.at["image"](0xAC3650), game.at["stack"], game.at["stack"] + 8)
    game.put(game.at["stack"], LIST, box)
    assert game.veil_list() == PARTS and game.flags() == [1, 1, 1]


def test_the_main_menu_has_no_black_stripes(game):
    game.hide_server_list()
    flags = [game.at["image"](va) for va in (0xA86335, 0xA7ED95, 0xA7ED96)]
    for at in flags:
        ctypes.c_uint8.from_address(at).value = 1
    game.veil_list()
    assert [ctypes.c_uint8.from_address(at).value for at in flags] == [1, 1, 1]      # the list's own business
    game.put(game.at["stack"], MENU)
    game.veil_list()
    assert [ctypes.c_uint8.from_address(at).value for at in flags] == [0, 0, 0]


def test_each_place_says_what_is_being_joined():
    assert 'N.join_text = "Joining the battle..."' in (ROOT / "game/lua_battle.lua").read_text(encoding="utf-8")
    assert 'N.join_text = "Entering the town..."' in (ROOT / "server/towns/lua_location.lua").read_text(encoding="utf-8")


QUESTION = "prsnt_%s 2 0 3\n-60.000000  2 2124 1 1000 902 1 999999 \n-62.000000  1 902 1 0 \n-61.000000  0 \n\n"
OTHER = "prsnt_multiplayer_escape_menu 2 0 1\n-60.000000  1 902 1 999999 \n\n"


@pytest.mark.parametrize("folder,name", [("game", "patch_litdum_battle"), ("server/towns", "patch_location_mp")])
def test_nobody_is_asked_for_his_side_or_soldier(tmp_path, folder, name):
    from conftest import load_module
    patch = load_module(name + "_questions", ROOT / folder / (name + ".py"))
    path = tmp_path / "presentations.txt"
    path.write_text("presentationsfile version 1\n 5\n" + "".join(QUESTION % q for q in patch.QUESTIONS) + OTHER)
    assert patch.patch_questions(path) == 4
    text = path.read_text()
    shut = "-60.000000  1 902 1 0 \n-62.000000  0 \n-61.000000  0 \n\n"
    assert text.count(shut) == 4 and text.endswith(OTHER) and text.count("999999") == 1
    assert patch.patch_questions(path) == 0 and path.read_text() == text      # every start does it again


def test_the_esc_menu_of_a_battle_says_retreat(tmp_path):
    from conftest import load_module
    patch = load_module("patch_litdum_battle_words", ROOT / "game" / "patch_litdum_battle.py")
    path = tmp_path / "strings.txt"
    path.write_text("stringsfile version 1\n2\nstr_mute Mute_Player\nstr_quit Quit\nstr_quit_it Quit\n")
    for _ in range(2):                                          # every start does it again
        patch.patch_words(path)
        assert path.read_text().splitlines()[2:] == ["str_mute Mute_Player", "str_quit Retreat_from_the_battle", "str_quit_it Quit"]


def test_the_battle_does_not_open_them_itself():
    lua = (ROOT / "game/lua_battle.lua").read_text(encoding="utf-8")
    assert "TEAM_SELECT" not in lua and "TROOP_SELECT" not in lua


ASKS = (0x4D8924, "8b8e9c00000085c9747e8b0168000001008b405cffd084c0")


@pytest.fixture
def start_button(game):
    """"Start a New Game" of the main menu: its address in the made-up memory."""
    image, menu = game.at["image"], game.at["screen"] + 0x600
    ctypes.memmove(image(ASKS[0]), bytes.fromhex(ASKS[1]), len(ASKS[1]) // 2)
    button = game.parts[1]
    game.put(image(0x9F0000) + 0x5C, image(EVENT[0]))
    game.put(button, image(0x9F0000))
    game.put(menu + 0x9C, button)
    game.put(game.at["stack"], MENU)
    return button


def clicked(button):
    return ctypes.c_uint32.from_address(button + 0xD8).value


def test_the_game_starts_without_the_mouse(game, start_button):
    game.put(start_button + 0xD8, 2)             # the mouse is over it: that mark stays
    assert game.click_start() is True and clicked(start_button) == 0x10002
    assert game.click_start() is True and clicked(start_button) == 0x10002


def test_nothing_is_clicked_outside_the_main_menu(game, start_button):
    game.put(game.at["stack"], LIST)
    assert game.click_start()[0] is False and clicked(start_button) == 0


def test_an_engine_we_do_not_know_is_not_clicked(game, start_button):
    game.put(game.at["image"](0x9F0000) + 0x5C, 0x1234)
    assert game.click_start() == (False, "not a button")
    game.put(game.at["image"](ASKS[0]), 0)
    assert game.click_start() == (False, "another engine version") and clicked(start_button) == 0


@pytest.mark.skipif(not EXES, reason="the game is not here")
@pytest.mark.parametrize("exe", EXES, ids=lambda p: p.parts[-3])
def test_the_main_menu_asks_its_button_as_we_think(exe, game):
    asks = game.MENU_ASKS
    assert (asks[1], asks[2]) == ASKS and reader(exe)(asks[1], len(asks[2]) // 2).hex() == asks[2]
