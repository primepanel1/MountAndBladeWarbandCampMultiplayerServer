"""The chat and the trade window (game/map/social.lua) with a made-up engine."""
import re
from pathlib import Path

import pytest
from lupa.luajit21 import LuaRuntime

DEV = Path(__file__).resolve().parents[1]
LUA = (DEV / "game" / "map" / "social.lua").read_text(encoding="utf-8")

ENGINE = r"""
E = { t = 1000, shown = {}, n = 0, box = -1, sent = {}, on = {}, keys = {}, said = {}, details = nil, prsnt = {}, scroll = 99 }
local function overlay(kind)
  return function(_, a, b)
    E.n = E.n + 1
    E.shown[E.n] = { id = E.n, kind = kind, a = a, text = kind ~= "pic" and kind ~= "slot" and a or "", box = E.box, there = 1 }
    return E.n
  end
end
local function set(name) return function(id, v) E.shown[id][name] = v end end
game = { sreg = {},
  addPrsnt = function(p) E.prsnt[#E.prsnt + 1] = p; return #E.prsnt end,
  start_presentation = function(i) E.open = E.prsnt[i]; E.shown, E.n = {}, 0; E.open.triggers[-60]() end,
  presentation_set_duration = function(d) if d == 0 then E.open = nil end end,
  store_trigger_param_1 = function() return E.p1 end, store_trigger_param_2 = function() return E.p2 end,
  create_text_overlay = overlay("text"), create_button_overlay = overlay("words"), create_game_button_overlay = overlay("button"),
  create_simple_text_box_overlay = overlay("input"), create_number_box_overlay = overlay("number"), create_slider_overlay = overlay("bar"),
  create_image_button_overlay = overlay("slot"), create_mesh_overlay_with_item_id = overlay("pic"),
  set_container_overlay = function(id) E.box = id end,
  overlay_set_position = set("at"), overlay_set_size = set("size"), overlay_set_text = set("text"), overlay_set_color = set("color"),
  overlay_set_display = set("there"), overlay_set_val = set("value"), overlay_set_area_size = set("area"),
  overlay_get_scroll_pos = function() return E.scroll end, overlay_set_scroll_pos = function(_, v) E.scroll = v end,
  overlay_obtain_focus = function() end,
  show_item_details_with_modifier = function(item, mod) E.details = item .. ":" .. mod end, close_item_details = function() E.details = nil end,
  display_message = function(text) E.said[#E.said + 1] = text end,
  str_store_troop_name_by_count = function(_, t) game.sreg[1] = "troop_" .. t end,
}
KEY_ESCAPE, PRSNTF_MANUAL_END_ONLY, TF_CENTER_JUSTIFY, TF_LEFT_ALIGN = 1, 2, 16, 4
TI_PRSNT_LOAD, TI_PRSNT_RUN, TI_PRSNT_STATE = -60, -61, -62
function cf(what, key) return E.keys[key] and true or false end
function guard(f) return f end
function gv(_, d) return d end
function sv() end
function lhs(what) return ({ store_troop_gold = 900, party_get_free_companions_capacity = E.room or 40, troop_get_inventory_capacity = 30 })[what] end
function link_on(kind, fn) E.on[kind] = fn end
function link_send_event(kind, data) E.sent[#E.sent + 1] = kind .. " " .. data end
function lord_stack_list() return { { 50, 12, 2 }, { 55, 3, 3 } } end
function now_ms() return E.t end
npc = { ready = true }
oth = { by = { [1] = { name = "Boris" }, [2] = { name = "Clara" } } }
function oth.name(s) return oth.by[s] and oth.by[s].name or "Another player" end
function ov_text(text, x, y, flags, size, color) local id = game.create_text_overlay(0, text); E.shown[id].at = ppos(x, y); E.shown[id].color = color; return id end
function panel_is_open() return false end
function ppos(x, y) return { x = x, y = y } end
pstate = { done = true, inv_str = function() return "3:9:0:0/11:500:0:0/12:501:4:0/13:500:0:18" end, read = function() return "STATE" end }
function run_script() end
function status() end
function E.tick(ms) E.t = E.t + (ms or 20); if E.open then E.open.triggers[-61]() else wor_social.map_tick() end end
function E.event(trigger, a, b) E.p1, E.p2 = a, b or 0; E.open.triggers[trigger]() end
"""


class Game:
    def __init__(self):
        self.rt = LuaRuntime(unpack_returned_tuples=True)
        self.rt.execute(ENGINE)
        self.rt.execute(LUA)
        self.E = self.rt.globals().E

    def all(self, kind=None):
        """The overlays on the screen, in the order they were made."""
        return [o for _, o in sorted(self.E.shown.items()) if o.there == 1 and kind in (None, o.kind)]

    def texts(self):
        return [o.text for o in self.all() if o.text]

    def find(self, text):
        return next(o for o in self.all() if o.text == text)

    def click(self, o):
        self.E.event(-62, o.id)
        self.E.tick()

    def press(self, key):
        self.E["keys"][key] = True
        self.E.tick()
        self.E["keys"][key] = False

    def chat(self):
        self.press(0x1C)
        self.E.tick()

    def type(self, text):
        self.rt.globals().game.sreg[0] = text
        self.E.event(-62, self.all("input")[0].id)

    def sent(self):
        return list(self.E.sent.values())


@pytest.fixture
def game():
    return Game()


@pytest.fixture
def trade(game):
    game.E.on.TRD("open|7|1|Boris")
    game.E.tick()
    game.E.tick()
    return game


def test_the_numbers_are_those_of_the_module():
    ids = DEV / "game" / "litdum_src" / "ID_meshes.py"
    if not ids.is_file():
        pytest.skip("no module source here")
    known = dict(re.findall(r"^mesh_(\w+) = (\d+)", ids.read_text(), re.M))
    names = {"MESH_LOAD_WINDOW": "load_window", "MESH_NOTE_WINDOW": "note_window", "MESH_INV_SLOT": "inv_slot",
             "MESH_PARTY_WINDOW": "party_window_b", "MESH_MEMBER": "party_member_button",
             "MESH_MEMBER_PRESSED": "party_member_button_pressed"}
    found = {}
    for left, right in re.findall(r"^local (MESH_[\w, ]+) = ([\d, ]+)$", LUA, re.M):
        found.update(zip(left.split(", "), right.split(", ")))
    assert found == {lua: known[mesh] for lua, mesh in names.items()}


# ---- chat ----
def test_enter_opens_the_chat_and_sends(game):
    game.chat()
    assert "Everybody" in game.texts() and game.texts().index("Boris") < game.texts().index("Clara")
    game.type("Hello")
    game.press(0x1C)
    game.E.tick(100)
    assert game.sent() == ["CHAT *|Hello"]
    game.click(game.find("Clara"))
    game.type("only you")
    game.click(game.find("Send"))
    assert game.sent()[-1] == "CHAT 2|only you"


def test_a_private_word_stays_private_when_its_reader_leaves(game):
    game.chat()
    game.click(game.find("Clara"))
    game.rt.execute("oth.by[2] = nil")
    game.E.tick(2000)
    assert "Clara" in game.texts() and game.find("Clara").color == game.rt.eval("0x8A1408")
    game.type("secret")
    game.click(game.find("Send"))
    assert game.sent() == ["CHAT 2|secret"]


def test_somebody_new_can_be_chosen_at_once(game):
    game.chat()
    game.rt.execute('oth.by[5] = { name = "Dora" }')
    game.E.tick(2000)
    game.click(game.find("Dora"))
    game.type("hi")
    game.click(game.find("Send"))
    assert game.sent() == ["CHAT 5|hi"]


def test_long_lines_are_broken_and_nothing_is_lost(game):
    game.chat()
    for text in ("word " * 90, "ş" * 400, "W" * 300):
        game.E.on.CHAT("all|1|Boris|" + text.strip())
        game.E.tick()
        rows = [o.text for o in game.all("text") if o.box > 0]
        assert max(len(r) for r in rows) <= 112
        assert text.replace(" ", "") in "".join(rows).replace(" ", "")
        game.rt.execute("wor_social.log = {}")


def test_what_the_window_shows_is_not_said_on_the_map_too(game):
    game.E.on.CHAT("all|1|Boris|one")
    game.chat()
    game.E.on.CHAT("all|1|Boris|two")
    assert list(game.E.said.values()) == ["Boris: one"]
    game.E.tick()
    assert [t.split(" ", 1)[1] for t in game.texts() if "Boris:" in t] == ["Boris: one", "Boris: two"]


# ---- trade ----
def test_what_is_worn_and_who_is_wounded_cannot_be_given(trade):
    assert [o.a for o in trade.all("pic")] == [500, 501, 500]
    assert "10 troop 50" in trade.texts() and not [t for t in trade.texts() if "troop 55" in t]
    assert "900 denars" in trade.texts() and "0 denars" in trade.texts()


def test_a_click_gives_and_takes_back(trade):
    made = trade.E.n
    first = trade.all("slot")[0]
    trade.click(first)
    assert trade.rt.globals().wor_social.trade.mine["items"][1][1] == 11
    middle = trade.all("pic")[0].box if trade.all("pic")[0].box != first.box else trade.all("pic")[-1].box
    trade.click(next(o for o in trade.all("slot") if o.box == middle))         # now it lies in the middle
    assert len(trade.rt.globals().wor_social.trade.mine["items"]) == 0
    more = trade.E.n
    for _ in range(5):                                                         # the same pictures serve again
        trade.click(trade.all("slot")[0])
        trade.click(next(o for o in trade.all("slot") if o.box == middle))
    assert made < more == trade.E.n


def test_soldiers_one_by_one_or_ten(trade):
    plate = next(o for o in trade.all("slot") if o.a == 646)
    trade.click(plate)
    assert "9 troop 50" in trade.texts() and "1 troop 50" in trade.texts()
    trade.E["keys"][0x2A] = True
    trade.click(plate)
    assert "10 troop 50" in trade.texts() and "9 troop 50" not in trade.texts()


def test_gold_by_number_and_by_bar(trade):
    number, bar = trade.all("number")[0], trade.all("bar")[0]
    trade.E.event(-62, number.id, 250)
    trade.E.tick()
    assert bar.value == 250 and "650 denars" in trade.texts()
    trade.E.event(-62, bar.id, 5000)
    trade.E.tick()
    assert number.value == 900 and "0 denars" in trade.texts()
    trade.E.tick(300)
    assert trade.sent()[-1] == "TRD offer|7|900|-|-"


def test_his_offer_and_the_agreement(trade):
    trade.E.on.TRD("view|7|3|0|1|0|-|-|1200|17:777:0:0|80:3")
    trade.E.tick()
    assert {"1200 denars", "3 troop 80", "Boris agreed. Do you?"} <= set(trade.texts())
    his = next(o for o in trade.all("slot") if o.box == next(p for p in trade.all("pic") if p.a == 777).box)
    trade.click(his)                                                          # his things are not mine to move
    assert not trade.sent()
    trade.click(trade.find("Agree"))
    assert trade.sent() == ["TRD ok|7|3|30|STATE"]
    trade.E.on.TRD("view|7|4|1|0|0|-|-|1200|17:777:0:0|80:3")
    trade.E.tick()
    assert "Take back" in trade.texts() and "You agreed. Waiting for Boris." in trade.texts()


def test_the_item_under_the_pointer(trade):
    slot = trade.all("slot")[1]
    trade.E.event(-63, slot.id, 0)
    assert trade.E.details == "501:4"
    trade.click(slot)                                                         # it moves: the words must not stay
    assert trade.E.details is None
    trade.E.event(-63, slot.id, 0)
    trade.E.event(-63, slot.id, 1)
    assert trade.E.details is None


def test_escape_ends_the_trade(trade):
    trade.press(1)
    assert trade.sent() == ["TRD end|7"] and trade.E.open is None
