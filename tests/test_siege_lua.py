"""Sieges on the campaign map: what a player's game and the world host do."""
import re

import pytest
from conftest import DEV
from test_towns_lua import ENGINE, Client

SRC = DEV / "game" / "litdum_src"
CASTLE, VILLAGE, LANDS = 45, 93, 37
LORD, LORD_PARTY = 300, 500
OWNER, SIEGE, READY = 1016, 1017, 1018

MORE = r"""
rel, called = {}, {}
local P = W.parties
local function army_of(p) if not P[p].army then P[p].army = {} end return P[p].army end
L = game.op
L.store_faction_of_party = function(p) return P[p] and P[p].fac or 0 end
L.party_get_slot = function(p, s) return P[p] and P[p].slots[s] or 0 end
L.party_get_num_companion_stacks = function(p) return #army_of(p) end
L.party_stack_get_troop_id = function(p, i) local s = army_of(p)[i + 1]; return s and s[1] or -1 end
L.party_stack_get_size = function(p, i) return army_of(p)[i + 1][2] end
L.party_stack_get_num_wounded = function(p, i) return army_of(p)[i + 1][3] end
L.party_get_num_companions = function(p) local n = 0; for _, s in ipairs(army_of(p)) do n = n + s[2] end return n end
L.party_get_attached_to = function(p) return P[p].at or -1 end
L.party_get_num_prisoner_stacks = function() return 0 end
L.store_relation = function(a, b) return rel[a * 100 + b] or 0 end
L.store_distance_to_party_from_party = function(a, b) return P[a].far or 0 end
L.store_character_level = function() return 10 end
function game.troop_is_hero(t) return t >= 230 and t < 700 and 1 or 0 end
function game.set_relation(a, b, v) rel[a * 100 + b], rel[b * 100 + a] = v, v end
function game.party_set_faction(p, f) P[p].fac = f end
function game.party_detach(p) P[p].at = nil end
function game.remove_party(p) P[p].active = false end
function game.str_store_party_name(r, p) game.sreg[r] = "Center" .. p end
local function change(p, t, n)
  local a = army_of(p)
  for i, s in ipairs(a) do
    if s[1] == t then
      s[2] = s[2] + n
      s[3] = math.min(s[3], s[2])
      if s[2] <= 0 then table.remove(a, i) end
      return
    end
  end
  if n > 0 then a[#a + 1] = { t, n, 0 } end
end
function game.party_add_members(p, t, n) change(p, t, n) end
function game.party_remove_members(p, t, n) change(p, t, -n) end
function game.party_wound_members(p, t, n) for _, s in ipairs(army_of(p)) do if s[1] == t then s[3] = s[3] + n end end end
local S = W.scripts
function S.give_center_to_faction(c, f) P[c].fac = f; P[c].slots[7] = -1 end
function S.lift_siege(c) P[c].slots[54] = -1; P[c].slots[35] = 0 end
function S.village_set_state(c, v) P[c].slots[35] = v end
function S.set_player_relation_with_faction(f, v) rel[f * 100 + 13] = v end
function S.remote_player_land_flag(c, n) P[c].flag = n end
for name in pairs(S) do game.script[name] = name end
function game.call_script(name, ...) called[#called + 1] = name; return S[name](...) end
for c = 22, 201 do
  P[c] = { x = 0, y = 0, slots = { [54] = -1, [7] = 400 }, name = "", active = true, bhvr = 0, fac = 15, army = {} }
end
P[93].slots[120] = 45
P[45].army = { { 11, 20, 0 }, { 12, 5, 1 } }
P[0].army = { { 20, 30, 0 }, { 21, 10, 2 } }
P[500] = { x = 0, y = 0, slots = {}, name = "", active = true, bhvr = 0, fac = 15, army = { { 300, 1, 0 }, { 11, 8, 0 } }, at = 45 }
troops[300][10] = 500
"""


class Map(Client):
    ENGINE = ENGINE + MORE
    seq_no = 0

    def __init__(self, folder, monkeypatch, host=False):
        super().__init__(folder, monkeypatch)
        self.host = host
        if host:
            self.keep = ["ME|0|Me", "OWN|2|0|0"]
            self.link(*self.keep)
            self.later()
        self.sg = self.g.wor_siege

    def say(self, kind, data):           # the server knows the army he has here
        super().say(kind, "0|0|1000|20:30:0/21:10:2" if kind == "PRESTORE" else data)

    def news(self, sieges="", owners="", built=""):
        self.seq_no += 1
        self.say("SGT", "%d|8|%s|%s|%s" % (self.seq_no, sieges, owners, built))
        self.later()

    def later(self, ms=1500):
        for _ in range(ms // 50):
            self.frame(50)

    def at(self, s, c=CASTLE):
        return self.W.parties[c].slots[s] or 0

    def army(self, p=CASTLE):
        return {s[1]: s[2] for s in (self.W.parties[p].army or {}).values()}


@pytest.fixture
def m(tmp_path, monkeypatch):
    return Map(tmp_path, monkeypatch)


@pytest.fixture
def host(tmp_path, monkeypatch):
    h = Map(tmp_path, monkeypatch, host=True)
    return h


@pytest.mark.skipif(not (SRC / "ID_factions.py").is_file(), reason="needs the module system (tools/setup_dev.py)")
def test_numbers_match_the_module():
    ids = (SRC / "ID_factions.py").read_text()
    assert "fac_rp_lands = %d" % LANDS in ids
    assert "fac_player_faction = 13" in ids
    menus = (SRC / "ID_menus.py").read_text()
    assert "menu_captivity_start_castle_defeat = 157" in menus
    slots = (SRC / "header_rp_slots.py").read_text()
    for name, no in (("owner", OWNER), ("siege", SIEGE), ("ready", READY), ("whose", 1019)):
        assert re.search(r"slot_center_rp_%s = %d\b" % (name, no), slots)


def test_the_menu_wish_goes_to_the_server(m):
    m.G.g_rp_siege_act, m.G.g_rp_siege_center = 1, CASTLE
    m.later(200)
    assert m.sent("SIEGE") == ["start|45"]
    assert m.G.g_rp_siege_act == 0


def test_my_siege_and_its_menu_text(m):
    m.news("45:18:0:0:0:")
    assert (m.at(SIEGE), m.at(READY)) == (3, 18)
    assert m.g.rel[1513] == -40                      # his kingdom is angry
    text = m.g.wor_siege_text(CASTLE)
    assert "laying siege to Center45" in text and "ready in 8 hours" in text and "about 25" in text
    m.news()
    assert m.at(SIEGE) == 0


@pytest.mark.parametrize("local,world,hours", [(24, 10, 8), (10, 20, 0)])
def test_the_ladders_are_ready_by_the_servers_clock(m, local, world, hours):
    """Every evening each game skips the night at a moment of its own."""
    m.news("45:18:0:0:0:")
    m.g.game.op.store_current_hours = m.rt.eval("function() return %d end" % local)
    m.link("CLK|%d" % world)
    m.later(200)
    text = m.g.wor_siege_text(CASTLE)
    assert ("ready in %d hours" % hours if hours else "ladders are ready") in text
    assert (m.at(READY) <= local) == (hours == 0)        # what opens the assault in the menu


def test_the_siege_of_somebody_else(m):
    m.news()
    m.news("45:18:0:0:1:")
    assert m.at(SIEGE) == 1
    assert "is laying siege to Center45" in m.said()[-1]
    m.news("45:18:0:0:1:0")
    assert m.at(SIEGE) == 4
    assert "among the defenders" in m.g.wor_siege_text(CASTLE)


def test_whose_castle_it_is(m):
    for c in (CASTLE, VILLAGE):
        m.W.parties[c].fac = LANDS
    m.news(owners="45:0:15/93:0:15")
    assert (m.at(OWNER), m.at(7), m.at(7, VILLAGE)) == (1, 0, 0)
    assert m.W.parties[CASTLE].flag == 0
    assert m.g.rel[3715] == -40 and not m.g.rel[3716]
    m.news(owners="45:1:15/93:1:15")
    assert (m.at(OWNER), m.at(7)) == (3, -1)
    m.news()
    assert m.at(OWNER) == 0 and m.g.rel[3715] == 0


def table(m, garrison, fac=LANDS, lord=0):
    m.keep = [ME for ME in m.keep if not ME.startswith("NC")] + ["NC|1|0|45,%d,%d,50,0,%s" % (fac, lord, garrison)]
    m.link(*m.keep)
    m.later(500)


def test_the_world_table_does_not_give_it_to_everybody(m):
    m.news(owners="45:1:15")
    table(m, "11:4:0")
    assert (m.W.parties[CASTLE].fac, m.at(7)) == (LANDS, -1)
    m.news(owners="45:0:15")
    assert m.at(7) == 0


def test_the_garrison_i_leave_behind(m):
    m.news(owners="45:0:15")
    table(m, "11:20:0/12:5:1")
    m.g.wor_garrison(CASTLE)
    m.rt.execute("""game.party_remove_members(0, 20, 12); game.party_add_members(45, 20, 12)
                    game.party_add_members(0, 11, 20); game.party_remove_members(45, 11, 20)""")
    m.later(200)
    assert m.sent("GARR") == ["45|11:-20/20:12"]
    kinds = [ln.split("|")[2] for ln in m.out() if ln.startswith("EV|")]
    assert kinds.index("PSAVE") < kinds.index("GARR")
    m.later(6000)                                    # the old table does not undo it
    assert m.army() == {12: 5, 20: 12}
    table(m, "12:5:1/20:9:0")                        # the world has its own opinion now
    assert m.army() == {12: 5, 20: 9}


def test_nobody_else_changes_a_garrison(m):
    m.news(owners="45:1:15")
    m.g.wor_garrison(CASTLE)
    m.rt.execute("game.party_add_members(45, 20, 12)")
    m.later(200)
    assert m.sent("GARR") == []


def test_the_assault_is_asked_for_by_the_center(m):
    m.G.g_rp_pve_party, m.G.g_rp_pve_mode = CASTLE, 1
    m.later(200)
    assert m.sent("PVE") == ["1|C|45"]


def test_the_world_knows_it_is_under_siege(host):
    host.news("45:18:0:0:1:")
    assert (host.at(54), host.at(64), host.at(35)) == (0, 10, 5)
    host.g.game.call_script("lift_siege", CASTLE)       # the kingdoms' own rules
    host.later()
    assert (host.at(54), host.at(35)) == (0, 5)
    host.news()
    assert (host.at(54), host.at(35)) == (-1, 0)


def test_a_lord_was_there_first(host):
    host.W.parties[CASTLE].slots[54] = LORD_PARTY
    host.news("45:18:0:0:1:")
    assert host.sent("SGX")[0].startswith("45|A lord's army")
    assert host.at(54) == LORD_PARTY


def test_a_siege_from_before_the_restart_is_lifted(host):
    host.W.parties[CASTLE].slots[35] = 5
    host.W.parties[46].slots[35], host.W.parties[46].slots[54] = 5, LORD_PARTY
    host.later()
    assert (host.at(35), host.at(35, 46)) == (0, 5)


def test_somebody_else_took_it(host):
    host.news("45:18:0:0:1:")
    host.W.parties[CASTLE].fac = 16
    host.later()
    assert host.sent("SGX") == ["45|Center45 has fallen to somebody else."]


def test_relief_close_by_is_reported(host):
    host.news("45:18:0:0:1:")
    assert host.sent("SGR") == []                      # the lord inside is part of the garrison
    host.W.parties[LORD_PARTY].at = None
    host.later()
    host.W.parties[LORD_PARTY].far = 30
    host.later()
    assert host.sent("SGR") == ["45|8", "45|0"]


def test_the_garrison_and_its_lord_go_to_the_battle(host):
    host.say("PVQ", "r1|1|1|C|45|20:30")
    assert host.sent("PVS") == ["r1|1|C|45|11:28/12:4"]


def test_a_lost_assault_costs_the_garrison(host):
    host.say("PVA", "C|45|11:22|0|6|12:2|1")
    assert host.army() == {12: 5}                      # 20 of the castle's, 2 of the lord's
    assert host.army(LORD_PARTY) == {LORD: 1, 11: 6}
    assert host.sent("TOOK") == []


def test_the_castle_is_handed_over(host):
    host.news("45:18:0:0:1:")
    host.say("PVA", "C|45|11:28/12:4|1|0||1")
    assert host.sent("TOOK") == ["45|1|15|93"]
    assert host.W.parties[CASTLE].fac == host.W.parties[VILLAGE].fac == LANDS
    assert (host.at(7), host.at(7, VILLAGE), host.at(54), host.army()) == (0, 0, -1, {})
    assert not host.W.parties[LORD_PARTY].active


def test_sending_enough_troops_takes_it(host):
    host.say("PVQ", "r1|1|2|C|45|20:900")
    f = host.sent("PVR")[0].split("|")
    assert (f[2], f[7]) == ("P", "1") and f[11][0] in "CE"
    assert host.sent("TOOK") == ["45|1|15|93"]


def test_sending_too_few_does_not(host):
    host.say("PVQ", "r1|1|2|C|45|20:3")
    assert host.sent("PVR")[0].split("|")[2] == "E"
    assert host.sent("TOOK") == []


def test_the_owner_changes_the_garrison(host):
    host.say("GARR", "45|11:-15/20:12")
    assert host.army() == {11: 5, 12: 5, 20: 12}


# ---- what belongs to a place ----
def test_buildings_are_the_same_in_every_game(m, host):
    for game in (m, host):
        game.news(built="45:134.135:0:0/93::131:148")
        assert [game.at(s) for s in range(130, 136)] == [0, 0, 0, 0, 1, 1]
        assert (game.at(131, VILLAGE), game.at(124, VILLAGE)) == (0, 131)
        assert game.at(125, VILLAGE) == game.g.game.op.store_current_hours() + 148 - 10       # the server's hour is 10
        game.news(built="45:134.135:0:0")                      # the server knows of no such work
        assert game.at(124, VILLAGE) == 0


def test_the_mill_helps_the_village_once(host):
    host.rt.execute("""prospered = {}
    W.scripts.change_center_prosperity = function(c, n) prospered[#prospered + 1] = c .. ":" .. n end
    game.script.change_center_prosperity = "change_center_prosperity" """)
    host.say("BUILT", "93|131")
    host.say("BUILT", "45|135")
    assert list(host.g.prospered.values()) == ["93:5"]


@pytest.mark.parametrize("call, kind, order", [
    ("wor_recruit(45, 18, 20)", "RECR", "45|18|20|"), ("wor_build(93, 131, 4800)", "BUILD", "93|131|4800|")])
def test_an_order_goes_out_with_his_state(m, call, kind, order):
    m.rt.execute("_G." + call)
    m.later(200)
    sent = m.sent(kind)
    assert len(sent) == 1 and sent[0].startswith(order)
    assert sent[0][len(order):].split("|")[3] == "20:30:0/21:10:2"


def test_the_garrison_is_told_when_its_window_closes(m):
    """Not when he is back on the map: somebody may storm the walls while he stands in the menu."""
    m.news(owners="45:0:15")
    table(m, "11:28:0")
    m.rt.execute("_G.wor_garrison(45); wor_siege.screen('game_menu')")
    assert m.g.wor_siege.open                           # the window has not opened yet
    m.rt.execute("wor_siege.screen('party'); game.party_remove_members(0, 20, 12); game.party_add_members(45, 20, 12)")
    m.rt.execute("wor_siege.screen('game_menu')")
    assert not m.g.wor_siege.open
    m.frame(200)
    assert m.sent("GARR") == ["45|20:12"]


def test_soldiers_he_left_a_moment_ago_are_told_before_an_order(m):
    """2.1.2027: the army without them came first, and the server had none left to put in the garrison."""
    m.news(owners="45:0:15")
    table(m, "11:28:0")
    m.rt.execute("_G.wor_garrison(45); game.party_remove_members(0, 20, 12); game.party_add_members(45, 20, 12)")
    m.rt.execute("_G.wor_build(45, 133, 2500)")
    m.later(200)
    kinds = [ln.split("|")[2] for ln in m.out() if ln.startswith("EV|")]
    assert m.sent("GARR") == ["45|20:12"] and kinds.index("GARR") < kinds.index("BUILD")
    assert m.sent("BUILD")[0].split("|")[6] == "20:18:0/21:10:2"


def test_training_is_reported(m):
    m.rt.execute("_G.wor_train(45, 11, 12, 5)")
    m.later(200)
    assert m.sent("TRAIN") == ["45|11|12|5"]


@pytest.mark.skipif(not (SRC / "ID_troops.py").is_file(), reason="the module's source is not here")
def test_the_module_orders_what_the_server_sells():
    import siege as rules
    troops = (SRC / "ID_troops.py").read_text()
    for kingdom, name in zip(range(15, 21), ("swadian_recruit", "vaegir_recruit", "khergit_tribesman", "nord_recruit",
                                             "rhodok_tribesman", "sarranid_recruit")):
        assert "trp_%s = %d\n" % (name, rules.RECRUITS[kingdom]) in troops
    text = (SRC / "module_scripts.py").read_text(encoding="utf-8", errors="replace")
    body = text[text.index('("get_improvement_details"'):][:2500]
    prices = re.findall(r'\(eq, ":var0", (13\d)\),.*?\(assign, reg0, (\d+)\)', body, re.S)
    assert {int(a): int(b) for a, b in prices} == rules.BUILDINGS
