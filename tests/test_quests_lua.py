"""A player's quests out of one game and into the next, without the game."""
import pytest
from test_towns_lua import Client

ENGINE = r"""
quests, day = {}, 10
local function quest(q) quests[q] = quests[q] or { st = 0 }; return quests[q] end
local L, P = game.op, W.parties
L.quest_get_slot = function(q, s) return quest(q)[s] or 0 end
L.store_current_day = function() return day end
L.get_party_ai_object = function(p) return P[p].obj or -1 end
L.party_get_template_id = function(p) return P[p].tpl or 0 end
L.store_faction_of_party = function(p) return P[p].fac or 0 end
destroyed = 0
L.store_num_parties_destroyed = function() return destroyed end
L.store_num_parties_destroyed_by_player = function() return destroyed end
function game.quest_set_slot(q, s, v) quest(q)[s] = v end
function game.check_quest_active(q) return quest(q).st > 0 and 1 or 0 end
function game.check_quest_succeeded(q) return quest(q).st == 2 and 1 or 0 end
function game.check_quest_failed(q) return quest(q).st == 3 and 1 or 0 end
function game.check_quest_concluded(q) return quest(q).st == 4 and 1 or 0 end
function game.party_set_ai_object(p, o) P[p].obj = o end
function game.party_set_flags(p, f, on) P[p]["f" .. f] = on end
function game.party_set_ai_patrol_radius() end
local S = W.scripts
function begin(q, giver, text, st)
  quest(q).st, quest(q)[6] = st or 1, giver
  if quest(q)[24] then quest(q)[25] = quest(q)[24] end
  wor_quest_started(q, giver, text)
end
function S.remote_player_quest_restore()
  local G = game.gvar
  begin(G.g_rp_quest_no, G.g_rp_quest_giver, wor_quest_text(), G.g_rp_quest_state)
end
function S.remote_player_npc_proxy_spawn()
  local G = game.gvar
  P[W.next] = { x = G.g_rp_nq_x, y = G.g_rp_nq_y, tpl = G.g_rp_nq_tpl, fac = G.g_rp_nq_fac, slots = { [401] = 1 },
                active = true, bhvr = 0, name = "" }
  game.reg[0] = W.next
  W.next = W.next + 1
end
function S.succeed_quest(q) quest(q).st = 2 end
function S.abort_quest(q) quest(q).st = 0 end
function game.call_script(name, ...) S[name](...) end
function S.remote_player_npc_keep_party() P[game.gvar.g_rp_nq_party].slots[401] = 3 end
for name in pairs(S) do game.script[name] = name end
function party(tpl, x, y, bhvr, obj)
  P[W.next] = { x = x, y = y, tpl = tpl, fac = 30, slots = { [401] = 3 }, active = true, bhvr = bhvr or 0,
                obj = obj, name = "" }
  W.next = W.next + 1
  return W.next - 1
end
"""


class Player(Client):
    ENGINE = Client.ENGINE + ENGINE

    def __init__(self, folder, monkeypatch, quests="-"):
        super().__init__(folder, monkeypatch, quests)
        self.news()

    def told(self):
        for _ in range(300):
            self.frame()
        return self.g.wor_quest.read()


@pytest.fixture
def play(tmp_path, monkeypatch):
    def go(quests="-"):
        folder = tmp_path / str(len(list(tmp_path.iterdir())))
        folder.mkdir()
        return Player(folder, monkeypatch, quests)
    return go


def test_no_quests(play):
    p = play()
    assert p.told() == "-" and p.sent("QST")[-1] == "-"


def test_text_slots_and_state_come_back(play):
    p = play()
    p.g.begin(3, 300, "Go to Pravend; it's 5 days, {hero}|^ünlü")
    p.g.quests[3][1], p.g.quests[3][23], p.g.quests[3][24] = 30, 5, 8
    p.g.begin(12, 301, "Collect the debt", 2)
    p.g.quests[50] = p.rt.table_from({"st": 0, 25: 4})
    p.G.debt_to_merchants_guild = 75
    data = p.told()
    assert all(c not in data for c in "|{^\n") and p.sent("QST")[-1] == data
    q = play(data)
    assert q.told() == data
    assert q.g.wor_quest.text[3] == "Go to Pravend; it's 5 days, {hero}|^ünlü"
    assert (q.g.quests[3][1], q.g.quests[3][23], q.g.quests[12].st, q.g.quests[50][25]) == (30, 5, 2, 4)
    assert q.G.debt_to_merchants_guild == 75


def test_the_quests_parties_come_back_and_are_found_again(play):
    p = play()
    p.g.begin(9, 300, "Follow the spy")
    partners = p.g.party(40, 9000, 9000, 0)
    spy = p.g.party(41, 5000, 6000, 1, partners)
    p.G.qst_follow_spy_spy_party, p.G.qst_follow_spy_spy_partners_party = spy, partners
    p.g.begin(31, 300, "Bandits")
    p.g.quests[31][8] = p.g.party(26, 100, 200, 2)
    p.G.qst_troublesome_bandits_eliminated = 7
    p.g.destroyed = 7
    data = p.told()
    q = play(data)
    P = q.W.parties
    spy, partners = q.G.qst_follow_spy_spy_party, q.G.qst_follow_spy_spy_partners_party
    assert (P[spy].x, P[spy].y, P[spy].tpl, P[spy].obj, P[spy].slots[401]) == (5000, 6000, 41, partners, 3)
    assert P[partners].tpl == 40 and P[q.g.quests[31][8]].tpl == 26
    assert q.G.qst_troublesome_bandits_eliminated == 0          # this game has destroyed none yet
    assert q.told() == data


def test_looters_of_the_quest_and_nobody_elses(play):
    p = play()
    p.g.begin(34, 300, "Looters")
    p.g.party(10, 1, 2, 2)
    p.g.party(10, 3, 4, 2)
    p.g.party(11, 5, 6, 2)
    p.W.parties[p.g.party(10, 7, 8, 2)].slots[401] = 1          # the world's
    data = p.told()
    assert data.count("looters") == 2 and data.count(";p") + data.startswith("p") == 2
    q = play(data)
    q.told()
    here = [(x.x, x.y) for i, x in q.W.parties.items() if x.tpl == 10 and x.slots[401] == 3 and x["f262144"] == 1]
    assert sorted(here) == [(1, 2), (3, 4)]


BANDITS = "NQ|1|0|%d,31,16,15,43239,67673,-1,1,1,32,60400,85000,0,0,0,0,0,0,5:12:0"


def hunted(p):
    """Player p hunts the world's party number 77; how his game calls it."""
    p.keep.append(BANDITS % 77)
    p.link(*p.keep)
    for _ in range(300):
        p.frame()
    return next((i for i, x in p.W.parties.items() if x.tpl == 31 or x.tpl == 16), None)


@pytest.mark.parametrize("leader, whose", [(345, 345), (-1, 1)])
def test_a_patrol_of_the_world_is_not_the_players(play, leader, whose):
    """2.1.2027: he paid all of them, and was told that they left him when he could not."""
    p = play("-")
    p.rt.execute("game.op.faction_get_slot = function(f, s) return f == 16 and s == 11 and %d or 0 end" % leader)
    patrol = BANDITS.replace("NQ|1|0|%d,31,16,15,", ";%d,31,16,7,") % 78
    p.keep.append(BANDITS % 77 + patrol)
    p.link(*p.keep)
    for _ in range(300):
        p.frame()
    owners = [x.slots[300] for x in p.W.parties.values() if x.tpl == 31]
    assert sorted(owners, key=str) == [whose, None]


def test_a_hunted_party_of_the_shared_world_is_found_again(play):
    p = play("q53,1,300,Hunt them,8=n77")
    assert p.g.quests[53].st == 1 and "8=n77" in p.told()
    party = hunted(p)
    assert party and p.g.quests[53][8] == party
    assert "8=n77" in p.told()
    p.g.wor_quest.won(party + 1)
    assert p.g.quests[53].st == 1
    p.g.wor_quest.won(party)
    assert p.g.quests[53].st == 2


def test_a_hunted_party_that_is_gone_ends_the_quest(play):
    p = play("q53,1,300,Hunt them,8=n77")
    for _ in range(1300):
        p.frame(50)
    assert p.g.quests[53].st == 0 and any("gone" in s for s in p.said())


def test_a_lent_companion_stays_away_and_the_day_moves_with_the_clock(play):
    p = play()
    p.g.begin(11, 300, "Lend him")
    p.g.quests[11][2], p.g.quests[11][10] = 240, 18              # eight days from now
    p.g.troops[240] = p.rt.table_from({2: 5, 12: -1, 150: 7, 151: 3})
    data = p.told()
    q = play(data)
    q.news(owners="240:0")
    assert not q.g.army[240] and q.g.troops[240][150] == 7 and q.g.troops[240][2] == 5
    assert q.g.quests[11][10] == q.g.day + 8
    assert q.sent("COMP")[-1] == "240"


def test_a_freed_lord_is_reported_once(play):
    p = play()
    p.G.g_rp_freed_at, p.G.g_rp_freed_lord = 24, 300
    for _ in range(12):
        p.frame()
    assert p.sent("FREE") == ["300,24"] and p.G.g_rp_freed_lord == 0


@pytest.mark.parametrize("junk", ["q", "q3", "q999,1,2,x", "p1,2", "zz;;;", "a240", "gunknown,5", "q3,x,y,z,99=1,8=a"])
def test_junk_breaks_nothing(play, junk):
    p = play(junk)
    assert p.g.wor_quest.done
