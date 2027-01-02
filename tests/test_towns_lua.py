"""The shared taverns on one client: tables and news in, wishes out."""
import pytest
from map_world import World

TOWN = "22,%d,31,%d,211,0,0,0,233,0,%d"
COMPANION = 240
ME, OWNER = "ME|0|Me", "OWN|1|100|0"

ENGINE = r"""
troops, gold, army = {}, 1000, {}
local L = game.op
local function slots(t) troops[t] = troops[t] or {}; return troops[t] end
L.troop_get_slot = function(t, s) return slots(t)[s] or 0 end
L.store_troop_gold = function() return gold end
L.party_count_companions_of_type = function(_, t) return army[t] or 0 end
L.party_get_num_companion_stacks = function() return 0 end
function game.troop_set_slot(t, s, v) slots(t)[s] = v end
function game.troop_add_gold(_, n) gold = gold + n end
function game.troop_remove_gold(_, n) gold = gold - n end
function game.party_add_members(_, t, n) army[t] = (army[t] or 0) + n end
function game.party_remove_members(_, t, n) army[t] = (army[t] or 0) - n end
local S = W.scripts
function S.remote_player_npc_consts()
  local r = game.reg
  r[0], r[1], r[2], r[3], r[4], r[5], r[6] = 300, 301, 2, 2, 10, 22, 203
  for i = 7, 16 do r[i] = 0 end
end
function S.remote_player_npc_rep_enable() end
troops[300] = { [2] = 2 }
for name in pairs(S) do game.script[name] = name end
for c = 22, 43 do W.parties[c] = { x = 0, y = 0, slots = {}, name = "", active = true, bhvr = 0 } end
"""


class Client(World):
    ENGINE = ENGINE

    def __init__(self, folder, monkeypatch, quests="-"):
        super().__init__(folder, monkeypatch)
        self.rt.execute(self.ENGINE)
        self.g = self.rt.globals()
        self.nt = self.g.wor_nt
        self.keep, self.version, self.events = [ME, OWNER], 0, 0
        self.say("QRESTORE", quests)
        self.say("PRESTORE", "none")
        for _ in range(420):
            self.frame(50)

    def say(self, kind, data):
        self.events += 1
        self.link(*self.keep, "EV|s%d|%s|%s" % (self.events, kind, data))
        for _ in range(12):
            self.frame()

    def news(self, taken="", owners="", played=""):
        self.version += 1
        self.say("TAV", "%d|%s|%s|%s" % (self.version, taken, owners, played))

    def table(self, roll=100, number=6, days=0, home=22):
        self.keep = [ME, OWNER, "NT|1|0|%s;k%d,%d" % (TOWN % (roll, number, days), COMPANION, home)]
        self.link(*self.keep)
        for _ in range(12):
            self.frame()
        self.nt.apply()

    def slot(self, s, town=22):
        return self.W.parties[town].slots[s] or 0

    def troop(self, s, t=COMPANION):
        return self.g.troops[t][s] or 0

    def sent(self, kind):
        return [ln.split("|", 3)[3] for ln in self.out() if ln.startswith("EV|") and ln.split("|")[2] == kind]


@pytest.fixture
def c(tmp_path, monkeypatch):
    return Client(tmp_path, monkeypatch)


def test_the_table_fills_the_town(c):
    c.table(days=9)
    assert [c.slot(s) for s in (446, 447, 95, 99, 156, 1015)] == [31, 6, 211, 233, 9, 0]
    assert c.troop(12) == 22


def test_the_owners_row_is_what_the_others_read(c):
    c.table(days=9)
    assert c.nt.row(22) == TOWN % (100, 6, 9)


def test_men_others_hired_are_gone_until_the_next_roll(c):
    c.table()
    c.news("22:100:4")
    assert c.slot(447) == 2
    c.table(roll=172, number=5)
    assert c.slot(447) == 5


def hire(c, n=6, cost=300):
    c.G.g_rp_hire_cost, c.G.g_rp_hire_count, c.G.g_rp_hire_town = cost, n, 22
    c.W.parties[22].slots[447] = 0
    for _ in range(12):
        c.frame()


def test_men_come_and_are_paid_when_the_server_says_yes(c):
    c.table()
    c.news()
    hire(c)
    assert c.sent("HIRE") == ["22,100,6"] and c.g.gold == 1000
    c.say("HIRED", "22,31,6")
    assert (c.g.gold, c.g.army[31]) == (700, 6)
    c.say("HIRED", "22,31,6")               # nobody asked
    assert (c.g.gold, c.g.army[31]) == (700, 6)


def test_nothing_is_paid_when_another_was_faster(c):
    c.table()
    c.news()
    hire(c)
    c.news("22:100:6")
    c.say("HIRED", "22,31,0")
    assert (c.g.gold, c.g.army[31], c.slot(447)) == (1000, None, 0)
    assert "first" in c.said()[-1]


def test_a_companion_of_another_is_not_in_the_tavern(c):
    c.table()
    c.news(owners="%d:1" % COMPANION)
    assert c.troop(12) == -1
    c.news()
    assert c.troop(12) == 22


def recruit(c, paid=0):
    c.g.troops[COMPANION][2], c.g.troops[COMPANION][12] = 5, -1
    c.g.army[COMPANION] = 1
    if paid:
        c.g.gold -= paid
        c.G.g_rp_comp_troop, c.G.g_rp_comp_paid = COMPANION, paid
    for _ in range(12):
        c.frame()


def test_a_new_companion_is_reported_and_so_is_his_leaving(c):
    c.table()
    c.news()
    recruit(c)
    assert c.sent("COMP")[-1] == str(COMPANION)
    c.news(owners="%d:0" % COMPANION)
    assert (c.troop(2), c.troop(12), c.g.army[COMPANION]) == (5, -1, 1)
    c.g.troops[COMPANION][2] = 0
    for _ in range(12):
        c.frame()
    assert c.sent("COMP")[-1] == ""


def test_a_companion_another_got_first_leaves_and_the_pay_comes_back(c):
    c.table()
    c.news()
    recruit(c, paid=400)
    c.news(owners="%d:1" % COMPANION)
    assert (c.troop(2), c.troop(12), c.troop(141), c.g.army[COMPANION], c.g.gold) == (0, -1, 400, 0, 1000)
    c.news(owners="%d:1" % COMPANION)
    assert c.g.gold == 1000


def test_a_companion_on_an_errand_is_back_after_a_restart(c):
    c.news(owners="%d:0/241:1" % COMPANION)
    assert c.g.army[COMPANION] == 1 and c.troop(2) == 5 and not c.g.army[241]


def test_a_tournament_is_reported_once_and_closed_for_him(c):
    c.table(days=5)
    c.news()
    for _ in range(3):
        c.G.g_rp_tournament_town = 22
        for _ in range(12):
            c.frame()
    assert c.sent("TOUR") == ["22"]
    c.news(played="22")
    assert (c.slot(1015), c.slot(156)) == (1, 5)
    c.news()
    assert c.slot(1015) == 0


def test_old_news_is_ignored(c):
    c.table()
    c.news("22:100:4")
    c.say("TAV", "0|||")
    assert c.slot(447) == 2


class Known(Client):
    """A player the server knows: what it keeps is given instead of "none"."""
    STATE = "none"

    def say(self, kind, data):
        super().say(kind, self.STATE if kind == "PRESTORE" else data)


def reported(c):
    for _ in range(300):
        c.frame(50)
    return c.sent("PSAVE")[-1].split("|")[11]


def test_renown_comes_from_the_server(tmp_path, monkeypatch):
    Known.STATE = "10|20|500|-|-|-|?|-|-|-|0|1870"
    c = Known(tmp_path, monkeypatch)
    assert c.troop(7, 0) == 1870
    c.g.game.troop_set_slot(0, 7, 1930)
    assert reported(c) == "1930"
    c.say("PFIX", Known.STATE)
    c.g.game.troop_set_slot(0, 7, 90000)
    Client.say(c, "PFIX", Known.STATE)
    for _ in range(40):
        c.frame(50)
    assert c.troop(7, 0) == 1870


@pytest.mark.parametrize("state", ["none", "10|20|500|-", "10|20|500|-|-|-|?|-|-|-|3"])
def test_without_one_he_starts_with_a_name(tmp_path, monkeypatch, state):
    Known.STATE = state
    c = Known(tmp_path, monkeypatch)
    assert c.troop(7, 0) == 2500 and reported(c) == "2500"


LIMIT = r"""
-- The engine's rule: nobody more once the army is as big as its limit.
local L = game.op
order, army[50], army[55], army[48] = { 55, 50, 48 }, 20, 10, 30
local function list()
  local l = {}
  for _, t in ipairs(order) do if (army[t] or 0) > 0 then l[#l + 1] = t end end
  return l
end
L.party_get_num_companion_stacks = function(p) return p == 0 and #list() or 0 end
L.party_stack_get_troop_id = function(_, i) return list()[i + 1] end
L.party_stack_get_size = function(_, i) return army[list()[i + 1]] end
L.party_stack_get_num_wounded = function() return 0 end
function game.party_add_members(_, t, n)
  local size = 1
  for _, k in ipairs(list()) do size = size + army[k] end
  if size < 30 + math.floor((troops[0] and troops[0][7] or 0) / 20) then
    if not army[t] then order[#order + 1] = t end
    army[t] = (army[t] or 0) + n
  end
end
"""


class Soldiers(Known):
    ENGINE = ENGINE + LIMIT


@pytest.mark.parametrize("renown", [0, 40, 2500])
def test_a_big_army_is_whole_after_a_new_start(tmp_path, monkeypatch, renown):
    """The game starts with its own 60 soldiers and a new character's limit."""
    Known.STATE = "10|20|500|50:58:0/55:80:0/46:7:0|-|-|?|-|-|-|0|%d" % renown
    c = Soldiers(tmp_path, monkeypatch)
    assert {t: n for t, n in dict(c.g.army).items() if n} == {50: 58, 55: 80, 46: 7}
    assert c.troop(7, 0) == renown


RENOWN = """
local L = game.op
L.store_character_level = function(t) return ({ [0] = 10, [46] = 4, [55] = 25 })[t] or 1 end
function W.scripts.change_troop_renown(t, n) asked = n; troops[t][7] = (troops[t][7] or 0) + math.max(1, n - math.floor(troops[t][7] / 200)) end
game.script.change_troop_renown = "change_troop_renown"
"""


def won_battle(c, lists, won=1):
    c.rt.execute("asked = nil")
    before = c.troop(7, 0)
    c.say("PVM", "%d|-|0|-|Q|77|9|100%s" % (won, lists))
    return c.g.asked, c.troop(7, 0) - before


def test_a_won_battle_gives_renown_by_the_enemys_strength(c):
    c.rt.execute(RENOWN)
    # 60 knights (16 each) = 960 against 100 recruits (1 each) and himself (3):
    # 960 * 923% * 103/104 / 5 = 1755, root 41
    assert won_battle(c, "|55:60|46:100|") == (41, 29)          # 2500 known: 12 less
    # 100 recruits against the same: 100 * 96% * 103/104 / 5 = 18, root 4
    assert won_battle(c, "|46:100|46:100|") == (4, 1)
    assert won_battle(c, "|55:300|46:100|")[0] == 50            # never more
    alone, _ = won_battle(c, "|55:10|46:100|")
    helped, _ = won_battle(c, "|55:10|46:100|46:300")
    assert alone > helped > 0                                   # with friends it is less of a feat
    assert any("Renown: +29." in t for t in c.said())


@pytest.mark.parametrize("lists,won", [("|55:60|46:100|", 0), ("|55:60|46:100|", 2), ("", 1)])
def test_no_renown_without_a_won_battle(c, lists, won):
    c.rt.execute(RENOWN)
    assert won_battle(c, lists, won) == (None, 0)


def test_the_dead_leave_and_the_wounded_stay_wounded(c):
    c.rt.execute("hurt = {}; function game.party_wound_members(_, t, n) hurt[t] = (hurt[t] or 0) + n end; army[11] = 20")
    (c.dir / "apply_casualties.txt").write_text("remove=11,3\nwound=11,5\n")
    for _ in range(200):
        c.frame(50)
    assert c.g.army[11] == 17 and c.g.hurt[11] == 5
    assert not (c.dir / "apply_casualties.txt").exists()


def test_renown_fades_with_the_worlds_weeks_only(c):
    hours = lambda h: c.rt.execute("game.op.store_current_hours = function() return %d end" % h)
    hours(5000)
    assert reported(c) == "2500"                # his own clock has just been set: no week has passed
    hours(5100)                                 # 5040 begins a week
    assert reported(c) == "2488"
    assert reported(c) == "2488"
    hours(9000)                                 # weeks he did not play
    assert reported(c) == "2488"


NATIVE = """
local nothing = function() end
return setmetatable({ available = true, base = 0, screen_name = function() return SCREEN end,
  screen_stack = function() return { 5 } end, party_walk = false,
  hook_frames = function(handler) on_menu_frame = handler end }, { __index = function() return nothing end })
"""


@pytest.mark.parametrize("screen,left", [("esc_menu", 17), ("inventory", 20)])
def test_a_battle_that_ends_behind_the_esc_menu_costs_its_soldiers(tmp_path, monkeypatch, screen, left):
    """The map stands still there, and who quits from it once kept his dead."""
    (tmp_path / "wor_native.lua").write_text(NATIVE)
    c = Client(tmp_path, monkeypatch)
    c.rt.execute("SCREEN = '%s'; army[11] = 20; hurt = {}; "
                 "function game.party_wound_members(_, t, n) hurt[t] = (hurt[t] or 0) + n end" % screen)
    reported(c)
    (c.dir / "apply_casualties.txt").write_text("remove=11,3\nwound=11,5\n")
    c.g.game.troop_set_slot(0, 7, 2600)
    for _ in range(40):
        c.W.t += 50
        c.g.on_menu_frame(5)
    assert c.g.army[11] == left
    assert (c.g.hurt[11] or 0) == (5 if left == 17 else 0)
    saved = c.sent("PSAVE")[-1].split("|")[11]
    assert saved == ("2600" if left == 17 else "2500")      # the server knows at once
