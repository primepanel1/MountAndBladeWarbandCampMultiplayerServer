"""What a battle costs is off the record before the player's game knows of it."""
import json

import audit
import controller
import pytest
import toll
import trade
from conftest import HOST
from fake_player import wait_for
from test_battle import both_on_map, finish, meet, status
from test_deeds import play  # noqa: F401
from test_rp_quiet import quiet  # noqa: F401
from test_trade import Game

from protocol import DUEL_ACCEPT, DUEL_CHALLENGE

TAIL = "|-|?|%s|-|-|0"
A = "1|2|500|11:20:3/12:5:0|0:7:0:0/10:100:0:0/11:101:2:0/12:102:0:50/13:103:0:0" + TAIL % "21:4"
B = "3|4|900|12:4:1/13:9:0|10:200:1:0" + TAIL % "-"


def men(state):
    return trade.army_of(state.split("|")[3])


def told(game, kind="TOLL"):
    return game.p.heard(kind)


# ---- the sum itself ----
def test_the_dead_go_and_the_hurt_stay_hurt():
    after = toll.paid(A, toll.Toll({11: 30, 12: 2, 99: 5}, {12: 9}), 7)
    assert men(after) == {11: [3, 3], 12: [3, 3]}          # the three hurt before were not there
    assert trade.trade_no(after) == 7 and not audit.problem(after)
    assert after.split("|")[4:10] == A.split("|")[4:10]


def test_who_is_taken_prisoner_has_nobody_left():
    t = toll.Toll({11: 2})
    t.all_men = True
    f = toll.paid(A, t, 7).split("|")
    assert f[3] == f[7] == "-" and f[2] == "500"


def test_a_short_record_of_before_is_no_problem():
    t = toll.Toll({11: 1})
    t.gold = -50
    assert toll.paid("1|2|30|11:5:0", t, 7) == "1|2|0|11:4:0|-|-|?|-|-|-|7"


# ---- a battle against a world party ----
def duel(server):
    a, b = Game(server, 0, A), Game(server, 1, B)
    both_on_map(server)
    server.duel(0, DUEL_CHALLENGE)
    server.duel(1, DUEL_ACCEPT)
    assert server.relaunches == 1
    return a, b


def ready(server):
    host = server.join(HOST)
    host.wait_owner(HOST)
    game = Game(server, 0, A)
    meet(server, host)
    return host, game


def attacked(server, monkeypatch, tmp_path, result):
    _host, game = ready(server)
    assert controller.start_pve_battle(0, "L", "300", "21:9") == ""
    finish(monkeypatch, tmp_path, result)
    return game


def test_who_closes_his_game_has_lost_them_all_the_same(server, monkeypatch, tmp_path):
    a = attacked(server, monkeypatch, tmp_path, "winner=A\narmy=0,0,11,17,10,7,2\narmy=-1,1,21,9,0,9,0\n")
    a.p.close()                                            # without a word
    wait_for(lambda: not server.hub.link_up(0), what="him to be gone")
    again = Game(server, 0)
    assert men(again.state) == {11: [13, 5], 12: [5, 0]}
    assert server.hub.store.load_players()[0] == again.state == server.hub.player_state[0]
    assert not told(again, "BEATEN")


def test_a_report_from_before_does_not_bring_them_back(server, monkeypatch, tmp_path):
    a = attacked(server, monkeypatch, tmp_path, "winner=A\narmy=0,0,11,17,10,7,2\narmy=-1,1,21,9,0,9,0\n")
    after = server.hub.player_state[0]
    number, before, rest = wait_for(lambda: told(a), what="the losses")[0].split("|", 2)
    assert rest == "11:7|11:2|0|0|-|-" and before == "0" and number == after.split("|")[10]
    a.save()                                               # as if he had heard nothing
    assert server.hub.player_state[0] == after
    assert not a.events("done")                            # he was told a moment ago
    server.hub._put_back_at[0] = 0.0
    a.save()
    a.wait("done")
    a.take_over()
    a.save()
    assert a.state == after == server.hub.player_state[0]


def test_the_beaten_are_remembered_until_their_game_says_so(server, monkeypatch, tmp_path):
    a = attacked(server, monkeypatch, tmp_path, "winner=B\narmy=0,0,11,17,10,7,2\narmy=-1,1,21,9,9,0,0\n")
    assert wait_for(lambda: told(a, "BEATEN"), what="the news") == ["L|300"]
    f = server.hub.player_state[0].split("|")
    assert f[3] == f[7] == "-"                             # who still lives is their prisoner too
    a.p.close()
    wait_for(lambda: not server.hub.link_up(0), what="him to be gone")
    again = Game(server, 0)
    assert wait_for(lambda: told(again, "BEATEN"), what="the news again") == ["L|300"]
    assert json.loads(server.hub.store.load_world()[toll.KEY]) == {"0": "L|300"}
    again.p.state = 5
    wait_for(lambda: server.hub.store.load_world()[toll.KEY] == "{}", what="the prisoner")


def test_an_undecided_battle_takes_the_dead_only(server, monkeypatch, tmp_path):
    a = attacked(server, monkeypatch, tmp_path, "winner=draw\narmy=0,0,11,17,10,7,2\narmy=-1,1,21,9,9,0,0\n")
    assert men(server.hub.player_state[0])[11] == [13, 5] and not told(a, "BEATEN")


def test_troops_he_sent(server):
    host, a = ready(server)
    a.p.event("PVE", "2|L|300")
    req = host.wait_event("PVQ").split("|")[0]
    host.event("PVR", "%s|0|E|11:6/12:5|11:3|2|3|0||21:2|21:3|" % req)
    a.p.wait_event("PVR")
    assert men(server.hub.player_state[0]) == {11: [14, 6]}
    assert [k for _id, k in dict.fromkeys(e[:2] for e in a.p.events) if k in ("TOLL", "PVR")] == ["TOLL", "PVR"]


# ---- a battle between players ----
def test_the_winner_takes_a_part(server, monkeypatch, tmp_path):
    a, b = duel(server)
    before = trade.totals([A, B])
    finish(monkeypatch, tmp_path, "winner=B\narmy=0,0,11,17,7,10,4\narmy=0,0,12,5,5,0,0\narmy=1,1,13,9,8,1,2\n")
    sa, sb = server.hub.player_state[0], server.hub.player_state[1]
    gold, items, _men = trade.totals([sa, sb])
    assert (gold, items) == before[:2]                     # nothing comes out of nothing
    assert sa.split("|")[2] == "400" and sb.split("|")[2] == "1000"
    assert "0:7:0:0" in sa and len(toll.bag_of(sa)) == 1 and len(toll.bag_of(sb)) == 4
    assert men(sa) == {11: [10, 7], 12: [5, 0]} and men(sb) == {12: [4, 1], 13: [8, 2]}
    assert sa.split("|")[7] == "21:4"                      # his men and his prisoners stay with him
    assert trade.trade_no(sa) == trade.trade_no(sb) > 0
    assert wait_for(lambda: told(a, "PVP"), what="the news") == ["0||||100|3|Boris"]
    assert wait_for(lambda: told(b, "PVP"), what="the news") == ["1|11:17/12:5|12:3/13:9||100|3|Anna"]
    assert wait_for(lambda: told(a, "BEATEN"), what="the news") == ["P|1"] and not told(b, "BEATEN")


def test_who_is_beaten_on_the_walls_pays_like_in_any_battle(server):
    """A siege: player 0 attacks a garrison, player 1 helps it."""
    a, b = Game(server, 0, A), Game(server, 1, B)
    fight = {"battle_id": 5, "npc": {"kind": "C", "id": "45"}, "sides": [[0], [1]],
             "armies": {"0": [[11, 17]], "1": [[13, 9]]}}
    lost = {"armies": {0: {11: (17, 2, 1)}, 1: {13: (9, 8, 1)}}}
    controller.TOLLS.battle(fight, {**lost, "winner": "A"})
    sa, sb = server.hub.player_state[0], server.hub.player_state[1]
    assert (sa.split("|")[2], sb.split("|")[2]) == ("680", "720")
    assert men(sb) == {12: [4, 1], 13: [1, 1]}
    assert wait_for(lambda: told(b, "BEATEN"), what="the news") == ["P|0"] and not told(a, "BEATEN")


def test_who_is_beaten_below_them_is_the_garrisons_prisoner(server):
    a, b = Game(server, 0, A), Game(server, 1, B)
    fight = {"battle_id": 5, "npc": {"kind": "C", "id": "45"}, "sides": [[0], [1]],
             "armies": {"0": [[11, 17]], "1": [[13, 9]]}}
    controller.TOLLS.battle(fight, {"armies": {0: {11: (17, 15, 2)}, 1: {13: (9, 1, 1)}}, "winner": "B"})
    assert men(server.hub.player_state[0]) == {} and men(server.hub.player_state[1]) == {12: [4, 1], 13: [8, 1]}
    assert server.hub.player_state[0].split("|")[2] == "500" and not told(b, "PVP")


def test_full_bags_take_no_more(server, monkeypatch, tmp_path):
    full = "/".join("%d:200:0:0" % s for s in range(10, 39))
    a, b = Game(server, 0, A), Game(server, 1, B.replace("10:200:1:0", full))
    both_on_map(server)
    server.duel(0, DUEL_CHALLENGE)
    server.duel(1, DUEL_ACCEPT)
    finish(monkeypatch, tmp_path, "winner=B\narmy=0,0,11,17,7,10,4\narmy=1,1,13,9,8,1,2\n")
    assert len(toll.bag_of(server.hub.player_state[1])) == 30


@pytest.mark.parametrize("result", ["winner=draw\narmy=0,0,11,17,7,10,4\narmy=1,1,13,9,8,1,2\n",
                                    "winner=B\narmy=1,1,13,9,8,1,2\n"])      # nobody came to fight
def test_no_spoils_without_a_winner_and_a_loser(server, monkeypatch, tmp_path, result):
    a, b = duel(server)
    finish(monkeypatch, tmp_path, result)
    assert [server.hub.player_state[s].split("|")[2] for s in (0, 1)] == ["500", "900"]
    assert not told(a, "BEATEN") and not told(a, "PVP") and not server.hub.store.load_world().get(toll.KEY)


def test_a_tournament_costs_nobody(server, monkeypatch, tmp_path):
    duel(server)
    fight = controller.WORLD.fight_of(0)
    fight["tournament"] = {"center": 22}
    (controller.battle_cache_dir(fight["server"]) / "battle_result.txt").write_text("winner=B\narmy=0,0,11,17,0,17,0\n")
    controller.settle_battle(fight)
    assert server.hub.player_state[0] == A and status(server)["participants"] == [0, 1]


# ---- what the game does with it ----
HURT = """
hurt, menus = {}, {}
function game.party_wound_members(_, t, n) hurt[t] = (hurt[t] or 0) + n end
function game.jump_to_menu(n) menus[#menus + 1] = n end
function game.party_clear() end
"""
STATE = "0|0|800|-|10:100:0:0/11:101:2:0/14:102:0:50|-|?|-|-|-|5|2600|w29|-"


def ran(p, n=40):
    for _ in range(n):
        p.frame(50)


def soldier(p):
    p.rt.execute(HURT)
    p.g.army[11], p.g.army[12] = 20, 4


def test_the_game_takes_it_off_as_well(play):  # noqa: F811
    p = play(STATE)
    soldier(p)
    p.say("TOLL", "9|5|11:3|11:5|0|-160|10:101:2:0/14:102:0:50|-")
    ran(p)
    assert (p.g.army[11], p.g.hurt[11], p.g.purse[0]) == (17, 5, 640)
    f = p.sent("PSAVE")[-1].split("|")                     # at once
    assert f[4] == "10:100:0:0" and f[10] == "9"           # found where it lies now
    p.say("TOLL", "9|5|11:3|11:5|0|-160|-|-")              # heard twice
    ran(p)
    assert p.g.army[11] == 17


def test_the_winners_game_puts_it_into_the_bags(play):  # noqa: F811
    p = play(STATE)
    soldier(p)
    p.say("TOLL", "9|5|-|-|0|70|-|200:1:0/201:0:12")
    f = p.saved().split("|")
    assert f[2] == "870" and f[4] == "10:100:0:0/11:101:2:0/12:200:1:0/13:201:0:12/14:102:0:50"


def test_what_does_not_fit_this_state_is_left_alone(play):  # noqa: F811
    p = play(STATE)
    soldier(p)
    p.say("TOLL", "12|9|11:3|11:5|0|0|-|-")
    ran(p)
    assert p.g.army[11] == 20 and p.saved().split("|")[10] == "5"


@pytest.mark.parametrize("who,menu", [("L|300", 47), ("Q|77", 47), ("P|1", 153)])
def test_the_beaten_become_prisoners(play, who, menu):  # noqa: F811
    p = play(STATE)
    soldier(p)
    p.say("BEATEN", who)
    ran(p)
    assert list(p.g.menus.values()) == [menu] and p.G.g_player_surrenders == 0
    p.G.g_player_is_captive = 1
    p.say("BEATEN", who)
    ran(p)
    assert len(p.g.menus) == 1
