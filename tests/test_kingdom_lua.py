"""Kingdoms of the players on the campaign map: factions, wars, money and the menu."""
import re

import pytest
from conftest import DEV
from test_siege_lua import CASTLE, SRC, VILLAGE, Map

MINE = "0:2:0:0,1:900:10:15.100:16.5000::-1:Rivendell"          # king 0, members 0 and 1
HIS = "0:2:1:0,1:900:10:15.100:16.5000::-1:Rivendell"           # king 1

MORE = r"""
fnames, fcolors, gold = {}, {}, 750
function game.faction_set_name(f, n) fnames[f] = n end
function game.faction_set_color(f, c) fcolors[f] = c end
function game.str_store_faction_name(r, f) game.sreg[r] = fnames[f] or ("Faction" .. f) end
function game.script_join(f) end
W.scripts.player_join_faction = function(f) game.gvar.players_kingdom = f end
game.script.player_join_faction = "player_join_faction"
"""


class King(Map):
    no = 0

    def __init__(self, folder, monkeypatch, host=False):
        super().__init__(folder, monkeypatch, host)
        self.rt.execute(MORE)
        self.kg = self.g.wor_king

    def kingdoms(self, text="", invited="", due=0):
        self.no += 1
        self.say("KGT", "%d|120|%s|%s|%d" % (self.no, text, invited, due))
        self.later()

    def sent(self, kind):
        self.later(200)
        return super().sent(kind)

    def relation(self, a, b):
        return self.g.rel[a * 100 + b] or 0

    def menu(self):
        """(text, {row: its text})"""
        text = self.g.wor_king_text()
        return text, [self.g.wor_king_row(i) for i in range(self.G.g_rp_king_rows)]

    def pick(self, text):
        rows = self.menu()[1]
        at = next(i for i, r in enumerate(rows) if text in r)
        self.g.wor_king_pick(at)
        return bool(self.G.g_rp_king_stay)


@pytest.fixture
def m(tmp_path, monkeypatch):
    k = King(tmp_path, monkeypatch)
    k.g.wor_king_open()
    return k


@pytest.fixture
def host(tmp_path, monkeypatch):
    return King(tmp_path, monkeypatch, host=True)


@pytest.mark.skipif(not (SRC / "ID_factions.py").is_file(), reason="needs the module system (tools/setup_dev.py)")
def test_the_factions_are_where_lua_and_the_server_think():
    import kingdom
    ids = dict(re.findall(r"fac_(\w+) = (\d+)", (SRC / "ID_factions.py").read_text(encoding="utf-8")))
    assert [int(ids["rp_kingdom_%d" % n]) for n in (1, 2, 3, 4)] == [kingdom.FACTION + n for n in range(4)]
    assert (int(ids["rp_lands"]), int(ids["player_faction"]), int(ids["kingdom_1"])) == (37, 13, 15)
    assert (int(ids["remote_player"]), int(ids["rp_ally"])) == (34, 36)


def test_the_host_gives_the_land_to_the_kingdom_and_makes_war(host):
    host.W.parties[CASTLE].fac = host.W.parties[VILLAGE].fac = 37
    host.news(owners="%d:1:15/%d:1:15" % (CASTLE, VILLAGE))
    host.kingdoms(MINE)
    assert host.W.parties[CASTLE].fac == host.W.parties[VILLAGE].fac == 38
    assert (host.relation(38, 15), host.relation(38, 16)) == (-40, 0)
    assert host.relation(37, 15) == 0                    # his own claim is the kingdom's now
    assert host.g.fnames[38] == "Rivendell"
    host.kingdoms("")
    host.later()
    assert host.W.parties[CASTLE].fac == 37
    assert host.relation(38, 15) == 0 and host.relation(37, 15) == -40


def test_the_host_leaves_alone_what_is_not_taken_yet(host):
    host.news(owners="%d:1:15" % CASTLE)
    host.kingdoms(MINE)
    assert host.W.parties[CASTLE].fac == 15


def test_a_war_is_his_war_and_peace_his_peace(m):
    m.kingdoms(MINE)
    assert (m.relation(15, 13), m.relation(38, 13)) == (-40, 100)
    m.kingdoms(MINE.replace("15.100", ""))
    assert m.relation(15, 13) == 0


def test_a_stranger_is_not_touched(m):
    m.kingdoms("0:2:4:4,5:900:10:15.100:::-1:Rivendell")
    assert (m.relation(15, 13), m.relation(38, 13), m.relation(38, 15)) == (0, 0, -40)


def test_old_and_broken_news_is_ignored(m):
    m.kingdoms(MINE)
    m.say("KGT", "0|120|||0")
    m.say("KGT", "nonsense")
    assert m.kg.mine().name == "Rivendell"


def test_without_a_castle_there_is_nothing_to_choose(m):
    text, rows = m.menu()
    assert "need a castle" in text and rows == ["Back."]
    assert not m.pick("Back.")


def test_he_founds_a_kingdom(m):
    m.news(owners="%d:0:15" % CASTLE)
    assert m.pick("Found a kingdom.")
    text, rows = m.menu()
    assert "colour" in text and rows[0] == "Red." and rows[-1] == "Go back."
    assert not m.pick("Green.")
    m.kg.ask.fn("My Land")
    assert m.sent("KING") == ["found|2|My Land"]


def test_he_answers_an_invitation(m):
    m.kingdoms("0:2:1:1:0:10::::-1:Rivendell", invited="0")
    assert "invites you to join Rivendell" in m.menu()[0]
    assert not m.pick("Join Rivendell.")
    m.pick("Decline Rivendell.")
    assert m.sent("KING") == ["yes|0", "no|0"]


def test_the_king_has_more_to_say_than_a_member(m):
    m.kingdoms(HIS)
    assert m.menu()[1] == ["Pay gold into the treasury.", "Leave the kingdom.", "Back."]
    m.kingdoms(MINE)
    assert len(m.menu()[1]) == 10


def test_war_and_peace(m):
    m.kingdoms(MINE)
    assert m.pick("War and peace.")
    text, rows = m.menu()
    assert "Peace with Faction16" in text and not any("Faction16" in r for r in rows)
    m.pick("Make peace with Faction15.")
    m.pick("Declare war on Faction17.")
    assert m.sent("KING") == ["peace|15", "war|17"]
    m.kingdoms(MINE.replace("5000::", "5000:15.300:"))
    assert any("Accept the peace offer of Faction15" in r for r in m.menu()[1])


def test_he_gives_a_castle_away(m):
    m.news(owners="%d:0:15/%d:0:15/46:1:15" % (CASTLE, VILLAGE))
    m.kingdoms(MINE)
    assert m.pick("Give land")
    assert m.menu()[1] == ["Center45.", "Go back."]
    assert m.pick("Center45.")
    assert not m.pick(m.menu()[1][0])
    assert m.sent("KING") == ["give|45|1"]


def test_many_castles_are_leafed_through(m):
    m.news(owners="/".join("%d:0:15" % c for c in range(45, 60)))
    m.kingdoms(MINE)
    m.pick("Give land")
    seen = set()
    for _ in range(2):
        rows = m.menu()[1]
        assert len(rows) <= 10
        seen.update(rows)
        assert m.pick("More ...")
    assert {"Center%d." % c for c in range(45, 60)} <= seen and "Go back." in seen


def test_the_heir_and_the_door(m):
    m.kingdoms(MINE)
    m.pick("The members.")
    m.pick("your heir.")
    m.pick("away.")
    assert m.sent("KING") == ["heir|1", "kick|1"]


def test_nobody_leaves_by_mistake(m):
    m.kingdoms(HIS)
    assert m.pick("Leave the kingdom.") and not m.sent("KING")
    assert not m.pick("Yes, leave")
    assert m.sent("KING") == ["leave"]


def test_the_menu_forgets_a_kingdom_that_is_gone(m):
    m.kingdoms(MINE)
    m.pick("War and peace.")
    m.kingdoms("")
    assert "do not belong" in m.menu()[0]


def test_the_module_calls_what_lua_has():
    module = (SRC / "module_remote_player.py").read_text(encoding="utf-8") + (SRC / "module_rp_quiet.py").read_text(encoding="utf-8")
    lua = (DEV / "CampaignMP_Phase_Lityum" / "lua_dual.lua").read_text(encoding="utf-8")
    called = set(re.findall(r'"@(wor_king_\w+)"', module))
    assert called == set(re.findall(r"_G\.(wor_king_\w+) = function", lua))
    assert int(re.search(r"RP_KING_ROWS = (\d+)", module)[1]) == 10


# ---- lords of the game ----
KNIGHT = 300
LORDS = r"""
troops, moved = {}, {}
local L = game.op
local slot, fac = L.troop_get_slot, L.store_troop_faction
L.troop_get_slot = function(t, s)
  if troops[t] then return troops[t][s] or 0 end
  return slot and slot(t, s) or 0
end
L.store_troop_faction = function(t) return troops[t] and troops[t].fac or (fac and fac(t)) or 0 end
W.scripts.change_troop_faction = function(t, f) troops[t].fac = f; moved[#moved + 1] = t .. ">" .. f end
game.script.change_troop_faction = "change_troop_faction"
"""


def test_the_host_moves_a_lord_and_takes_him_back(host):
    host.rt.execute(LORDS)
    host.g.troops[KNIGHT] = host.rt.table_from({"fac": 16, 14: 16})
    host.W.parties[CASTLE].slots[7] = KNIGHT
    host.no += 1
    host.say("KGT", "%d|120|%s||0|%d.38" % (host.no, MINE, KNIGHT))
    host.later()
    assert list(host.g.moved.values()) == ["%d>38" % KNIGHT]
    assert host.W.parties[CASTLE].slots[7] == -1                  # his king keeps the castle
    host.later()
    assert len(host.g.moved) == 1
    host.no += 1
    host.say("KGT", "%d|120|%s||0|%d.16" % (host.no, MINE, KNIGHT))
    host.later()
    assert host.g.troops[KNIGHT].fac == 16


def test_a_lord_nobody_speaks_of_goes_back(host):
    host.rt.execute(LORDS)
    host.g.troops[KNIGHT] = host.rt.table_from({"fac": 38, 14: 17})
    host.kingdoms(MINE)
    assert host.g.troops[KNIGHT].fac == 17


def test_the_kings_page_for_lords(m):
    m.no += 1
    m.say("KGT", "%d|120|%s||0|%d.38,%d.39" % (m.no, MINE, KNIGHT, KNIGHT + 1))
    m.later()
    assert m.pick("Lords.")
    text, rows = m.menu()
    assert "You have 1." in text and len(rows) == 2               # the other one serves somebody else
    m.pick("away.")
    assert m.sent("KING") == ["unlord|%d" % KNIGHT]


@pytest.mark.skipif(not (SRC / "ID_troops.py").is_file(), reason="needs the module system (tools/setup_dev.py)")
def test_the_lords_are_where_the_server_thinks():
    import kingdom
    ids = dict(re.findall(r"trp_(\w+) = (\d+)", (SRC / "ID_troops.py").read_text(encoding="utf-8")))
    assert kingdom.KNIGHTS == range(int(ids["knight_1_1"]), int(ids["kingdom_1_pretender"]))
