"""The Esc menu on the map: nothing to save, a board, all pictures, no missing words."""
import os
import struct
import sys

import pytest

from conftest import DEV, load_module

sys.path[:0] = [str(DEV / "game"), str(DEV / "game" / "menu")]
import esc_menu  # noqa: E402

LUA = (DEV / "game" / "map" / "panel.lua").read_text(encoding="utf-8")


def test_the_buttons_stand_on_the_board_and_saving_is_gone(tmp_path):
    (tmp_path / "game_variables.txt").write_text("other = 1\nescape_save_button_position_x = 0.18\nescape_return_button_position_x = 0.18\n")
    esc_menu.set_variables(tmp_path)
    got = dict(line.split(" = ") for line in (tmp_path / "game_variables.txt").read_text().splitlines())
    assert got["other"] == "1"
    x, y, w, h = esc_menu.BOARD
    for name in ("return", "options", "exit"):
        left, low, wide, high = (float(got["escape_%s_button_%s" % (name, k)]) for k in ("position_x", "position_y", "size_x", "size_y"))
        assert x < left and left + wide < x + w and y < low and low + high < y + h
    for name in ("save", "save_as", "save_exit"):
        assert float(got["escape_%s_button_position_x" % name]) < -1


def test_the_materials_and_the_pictures_match(tmp_path):
    image = pytest.importorskip("PIL.Image")
    pytest.importorskip("numpy")
    mod, common = tmp_path / "mod", tmp_path / "common"
    (mod / "lua").mkdir(parents=True)
    common.mkdir()
    (mod / "module.ini").write_text("module_name = x\nload_resource = last\n")
    names = esc_menu.install(mod, common)
    names = esc_menu.install(mod, common)           # again: nothing twice
    assert (mod / "module.ini").read_text().count("load_resource = wor_esc\n") == 1
    data = (common / "wor_esc.brf").read_bytes()
    many = len(list((DEV / "launcher" / "pictures").glob("*.jpg")))
    assert len(names) == many + 1 and data.endswith(b"\x03\0\0\0end")
    for name in names:
        assert (mod / "Textures" / (name + ".dds")).is_file()
        assert data.count(struct.pack("<I", len(name) + 4) + name.encode() + b".dds") == 1
        assert data.count(struct.pack("<I", len(name)) + name.encode()) == 2        # the material, and its texture
    first, board, plate, *words = (mod / "lua" / "esc_menu.txt").read_text().splitlines()
    assert [float(v) for v in plate.split()] == list(esc_menu.PLATE)
    assert [w.split(" ", 1)[1] for w in words] == ["Return to Game", "Options", "Quit Game"]
    assert int(first) == many and [float(v) for v in board.split()] == list(esc_menu.BOARD)
    assert image.open(esc_menu.PANEL).mode == "RGBA"


def test_the_picture_model_is_the_one_the_lua_names():
    ids = (DEV / "game" / "litdum_src" / "ID_meshes.py")
    if ids.is_file():
        assert "mesh_main_menu_background = 567\n" in ids.read_text()
    assert "MESH_PICTURE = 567" in LUA


def test_the_engine_finds_its_words(tmp_path, monkeypatch):
    boot = load_module("boot_art_texts", DEV / "game" / "install_boot_art.py")
    monkeypatch.setattr(boot, "WARBAND", tmp_path)
    src = tmp_path / "engine" / "wse2_dist" / "languages" / "en"
    src.mkdir(parents=True)
    (src / "wse2.csv").write_text("ui_battle_options|Battle\n")
    (tmp_path / "mod" / "languages").mkdir(parents=True)
    boot.install_engine_texts(tmp_path / "mod")
    assert (tmp_path / "mod/languages/en/wse2.csv").read_text() == "ui_battle_options|Battle\n"


def test_a_common_folder_that_is_the_games_own_is_left_alone(tmp_path, monkeypatch):
    boot = load_module("boot_art_common", DEV / "game" / "install_boot_art.py")
    monkeypatch.setattr(boot, "WARBAND", tmp_path)
    for part in ("campaign", "battle"):
        (tmp_path / "server" / part / "runtime").mkdir(parents=True)
    (tmp_path / "server/campaign/runtime/CommonRes").mkdir()
    (tmp_path / "CommonRes").mkdir()
    try:
        os.symlink(tmp_path / "CommonRes", tmp_path / "server/battle/runtime/CommonRes", target_is_directory=True)
    except OSError:                                 # Windows wants a right for it; a junction needs none
        import _winapi
        _winapi.CreateJunction(str(tmp_path / "CommonRes"), str(tmp_path / "server/battle/runtime/CommonRes"))
    assert [p.parent.parent.name for p in boot._own_common()] == ["campaign"]


@pytest.fixture
def lua(tmp_path):
    """The Esc part of map/panel.lua with a made-up game; every overlay is kept in shown."""
    rt = pytest.importorskip("lupa.luajit21").LuaRuntime()
    (tmp_path / "esc_menu.txt").write_text("14\n0.055 0.195 0.29 0.52\n0.225 0.058\n0.455 Return to Game\n0.38 Options\n0.305 Quit Game\n")
    part = LUA[LUA.index("do -- a block: the whole file"):LUA.index("local function panel_lines()")]
    rt.execute("""
        shown, said, mouse, N_ = {}, {}, {0, 0}, {}
        game = { pos = { new = function() return { o = {} } end } }
        function status(s) said[#said + 1] = s end
        function ppos(x, y) return { o = { x = x, y = y } } end
        function game.create_mesh_overlay() shown[#shown + 1] = {}; return #shown end
        function game.overlay_set_material(id, m) shown[id].material = m end
        function game.overlay_set_position(id, p) shown[id].x, shown[id].y = p.o.x, p.o.y end
        function game.overlay_set_size(id, p) shown[id].w, shown[id].h = p.o.x, p.o.y end
        function game.overlay_set_color(id, c) shown[id].colour = c end
        function game.set_fixed_point_multiplier(n) assert(n == 1000) end
        function game.mouse_get_position(register) at = { [register] = mouse } end
        function lhs(name, register) return at[register][name == "position_get_x" and 1 or 2] * 1000 end
        TF_CENTER_JUSTIFY = 16
        function ov_text(text, x, y, flags, size, colour)
          shown[#shown + 1] = { text = text, colour = colour }; return #shown end
        local open = io.open
        io = { open = function(name, how) return open(FOLDER .. "/" .. name, how) end }
    """.replace("FOLDER", '"%s"' % tmp_path.as_posix()))
    rt.execute(part)
    return rt


def test_every_opening_has_another_picture_under_the_board_and_the_words(lua):
    last = None
    for _ in range(40):
        lua.execute("shown = {}; _G.wor_esc_menu()")
        got = [dict(o) for o in lua.globals().shown.values()]
        assert got[0]["material"] != last and got[1]["material"] == "wor_esc_board"
        last = got[0]["material"]
        assert [o["text"] for o in got[2:]] == ["Return to Game", "Options", "Quit Game"]
    assert not [s for s in lua.globals().said.values() if "ERROR" in s]


@pytest.mark.parametrize("wide,high", [(1920, 1080), (1920, 1017), (1024, 793), (2560, 1080)])
def test_the_picture_covers_a_window_of_any_shape(lua, wide, high):
    lua.execute("""_G.wor_rect_known = true
        N_.ffi = { new = function() return {} end, load = function() return {
          GetActiveWindow = function() end,
          GetClientRect = function(_, r) r.r, r.b = %d, %d; return 1 end } end }
        _G.wor_esc_menu()""" % (wide, high))
    picture = lua.globals().shown[1]
    box = min(wide, high * 16 / 9)                  # the game's screen, 1 x 0.75, in the middle
    assert picture.w * box >= wide and picture.h / 0.75 * box * 9 / 16 >= high
    assert picture.w / picture.h == pytest.approx(1 / 0.75)         # in its own shape
    assert picture.x + picture.w / 2 == pytest.approx(0.5) and picture.y + picture.h / 2 == pytest.approx(0.375)


def test_every_start_of_the_game_has_its_own_order(lua):
    orders = set()
    part = LUA[LUA.index("do -- a block: the whole file"):LUA.index("local function panel_lines()")]
    for start in range(1_800_000_000, 1_800_000_020):
        lua.execute("os = { time = function() return %d end }" % start)
        lua.execute(part)                           # as a new start: nothing shown yet
        lua.execute("shown = {}; for _ = 1, 3 do _G.wor_esc_menu() end")
        orders.add(tuple(o.material for o in lua.globals().shown.values() if o.material and o.material != "wor_esc_board"))
    assert len(orders) > 15


def test_only_the_word_under_the_mouse_is_red(lua):
    lua.execute("_G.wor_esc_menu(); mouse = {0.2, 0.38}; _G.wor_esc_frame()")
    assert [o.colour for o in list(lua.globals().shown.values())[2:]] == [0x201C18, 0x9E4A37, 0x201C18]
    lua.execute("mouse = {0.7, 0.38}; _G.wor_esc_frame()")
    assert [o.colour for o in list(lua.globals().shown.values())[2:]] == [0x201C18] * 3
