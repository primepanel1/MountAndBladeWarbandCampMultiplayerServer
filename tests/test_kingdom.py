"""Kingdoms of the players: members, land, war and peace, the treasury."""
import json

import pytest
from conftest import controller
from fake_player import wait_for
from test_siege import CASTLE, LANDS, SWADIA, VILLAGE, of, rows, says, start, state

import kingdom

OTHER = 46
DAY = kingdom.DAY


def table(server, host, text):
    host.table("NC", host.epoch, text)
    wait_for(lambda: server.hub.npc_tables["NC"]["table"] == text, what="the table")


def owns(slot, center=CASTLE, was=SWADIA, village=None):
    s = controller.SIEGES
    with s._lock:
        s.owners[center] = [slot, was, center]
        if village:
            s.owners[village] = [slot, was, center]
        s._changed()


def king(server, *slots, name="Rivendell", others=True):
    """Player 0 is king, the others are his members."""
    host, players = start(server, *slots)
    kingdoms().dice.randrange = lambda n: 1          # nobody does anything by chance
    owns(slots[0], village=VILLAGE)
    after(server, 0)
    players[0].event("KING", "found|2|" + name)
    wait_for(lambda: kingdoms().of(slots[0]) == 0, what="the kingdom")
    for s, p in list(zip(slots, players))[1:] if others else []:
        players[0].event("KING", "invite|%d" % s)
        wait_for(lambda: 0 in kingdoms().invited.get(s, ()), what="the invitation")
        p.event("KING", "yes|0")
        wait_for(lambda: s in kingdoms().all[0]["members"], what="the new member")
    return host, players


def kingdoms():
    return controller.KINGDOMS


def after(server, days):
    server.hub.world_hours += days * DAY
    with kingdoms()._lock:
        kingdoms()._time()


def news(p):
    """[kingdoms, invitations, debt] of the newest KGT."""
    got = of(p, "KGT")
    return got[-1].split("|")[2:] if got else ["", "", ""]


def test_everybody_hears_of_a_new_kingdom(server):
    host, (a, b) = king(server, 0, 1, others=False)
    for p in (a, b, host):
        wait_for(lambda: news(p)[0], what="the news")
        assert news(p)[0] == "0:2:0:0:0:10:15.100:::-1:Rivendell"
    says(b, "Anna has founded Rivendell!")


@pytest.mark.parametrize("bad,why", [
    ("2|ab", "3 to 24"), ("2|" + "x" * 25, "3 to 24"), ("2|a;b:c", "3 to 24"), ("2|  ", "3 to 24"), ("2|x_y_z", "3 to 24")])
def test_a_kingdom_needs_a_proper_name(server, bad, why):
    host, (a,) = start(server, 0)
    owns(0)
    a.event("KING", "found|" + bad)
    says(a, why)
    assert not kingdoms().all


def test_a_name_may_have_turkish_letters(server):
    king(server, 0, name="Gökçe Bey'in Yurdu")
    assert kingdoms().all[0]["name"] == "Gökçe Bey'in Yurdu"


def test_no_castle_no_kingdom(server):
    host, (a,) = start(server, 0)
    a.event("KING", "found|1|Nowhere")
    says(a, "need a castle")
    owns(0, center=VILLAGE)
    a.event("KING", "found|1|Nowhere")
    wait_for(lambda: len([m for m in of(a, "MSG") if "need a castle" in m]) == 2, what="the second no")


def test_names_are_taken_once_and_there_are_four(server):
    host, players = start(server, 0, 1, 2, 3, 4)
    for s, p in enumerate(players):
        owns(s, center=CASTLE + s)
    players[0].event("KING", "found|0|Alpha")
    wait_for(lambda: kingdoms().of(0) is not None, what="Alpha")
    players[1].event("KING", "found|0|ALPHA")
    says(players[1], "of that name")
    for s in (1, 2, 3):
        players[s].event("KING", "found|0|Land %s" % "xyz"[s - 1])
        wait_for(lambda: kingdoms().of(s) is not None, what="kingdom %d" % s)
    players[4].event("KING", "found|0|Omega")
    says(players[4], "4 kingdoms")


@pytest.mark.parametrize("bad", ["", "x", "found", "found|9|Name", "_out|1", "money|5", "war|21", "war|x", "tax|15",
                                 "give|45|1", "kick|0", "heir|7", "invite|99", "yes|0", "pay|-5|x", "pay|10|", "due|", "take|5|x"])
def test_nonsense_changes_nothing(server, bad):
    host, (a,) = king(server, 0)
    before = json.dumps(kingdoms().all)
    a.event("KING", bad)
    a.event("KING", "tax|20")
    wait_for(lambda: kingdoms().all[0]["tax"] == 20, what="the tax")
    kingdoms().all[0]["tax"] = 10
    assert json.dumps(kingdoms().all) == before


def test_members_are_allies(server):
    host, (a, b, c) = king(server, 0, 1, 2)
    allies = controller.ALLIES
    assert allies.allied(0, 1) and allies.allied(1, 2)
    wait_for(lambda: of(b, "ALLY") and of(b, "ALLY")[-1] == "0:3:0/2:3:0", what="the allies of B")
    b.event("ALLY", "break|0")
    says(b, "the same kingdom")
    assert allies.allied(0, 1)


def test_only_who_is_invited_comes_in(server):
    host, (a, b) = king(server, 0, 1, others=False)
    b.event("KING", "yes|0")
    says(b, "no longer open")
    a.event("KING", "invite|1")
    wait_for(lambda: news(b)[1] == "0", what="the invitation")
    b.event("KING", "no|0")
    says(a, "does not want")
    assert kingdoms().all[0]["members"] == [0]


def test_a_member_cannot_do_what_the_king_does(server):
    host, (a, b, c) = king(server, 0, 1, 2)
    owns(1, center=OTHER, was=16)
    for order in ("war|17", "peace|15", "kick|2", "tax|50", "give|46|2", "heir|2", "invite|3", "take|0|x"):
        b.event("KING", order)
    says(b, "Only the king opens")
    v = kingdoms().all[0]
    assert (v["members"], v["tax"], sorted(v["wars"])) == ([0, 1, 2], 10, [15])
    assert controller.SIEGES.owners[OTHER][0] == 1


def settled(condition, what):
    """Waits for it, and for the server to be through with the whole order:
    who leaves is off the list a moment before his land goes back."""
    wait_for(condition, what=what)
    with kingdoms()._lock:
        pass


def test_the_king_gives_land_and_it_comes_back(server):
    host, (a, b) = king(server, 0, 1)
    owns(1, center=OTHER, was=0)
    a.event("KING", "give|%d|1" % CASTLE)
    owners = controller.SIEGES.owners
    wait_for(lambda: owners[CASTLE][0] == 1, what="the gift")
    assert owners[VILLAGE][0] == 1                      # the villages go along
    says(b, "new fief")
    b.event("KING", "leave")
    settled(lambda: kingdoms().of(1) is None, "him to leave")
    assert (owners[CASTLE][0], owners[VILLAGE][0], owners[OTHER][0]) == (0, 0, 1)
    code, left = controller.ALLIES.stand(0, 1)
    assert code == 4 and left > 0                       # nobody attacks the same moment


def test_a_besieged_castle_is_not_given_away(server):
    host, (a, b) = king(server, 0, 1)
    controller.SIEGES.sieges[CASTLE] = {"camp": [], "inside": [], "x": 0, "y": 0, "ready": 0}
    a.event("KING", "give|%d|1" % CASTLE)
    says(a, "under siege")
    del controller.SIEGES.sieges[CASTLE]


def test_the_crown_goes_on(server):
    host, (a, b, c) = king(server, 0, 1, 2)
    a.event("KING", "heir|2")
    wait_for(lambda: kingdoms().all[0].get("heir") == 2, what="the heir")
    a.event("KING", "leave")
    wait_for(lambda: kingdoms().all[0]["king"] == 2, what="the new king")
    assert "heir" not in kingdoms().all[0]
    c.event("KING", "leave")
    wait_for(lambda: kingdoms().all[0]["king"] == 1, what="the next king")
    b.event("KING", "leave")
    settled(lambda: not kingdoms().all, "the end")
    assert controller.SIEGES.owners[CASTLE][0] == 0     # his land stays his


def test_the_king_sends_a_member_away(server):
    host, (a, b) = king(server, 0, 1)
    a.event("KING", "kick|1")
    wait_for(lambda: kingdoms().all[0]["members"] == [0], what="him to go")
    says(b, "sent away")


def test_war_first_then_a_siege(server):
    host, (a, b) = king(server, 0, 1)
    table(server, host, rows(faction=16))
    controller.SIEGES.owners.clear()
    a.event("SIEGE", "start|%d" % CASTLE)
    says(a, "at peace with the Vaegirs")
    a.event("KING", "war|16")
    wait_for(lambda: 16 in kingdoms().all[0]["wars"], what="the war")
    a.event("SIEGE", "start|%d" % CASTLE)
    wait_for(lambda: CASTLE in controller.SIEGES.sieges, what="the siege")


def test_a_place_taken_is_a_war(server):
    host, (a, b) = king(server, 0, 1)
    host.event("TOOK", "%d|1|18|" % OTHER)
    wait_for(lambda: 18 in kingdoms().all[0]["wars"], what="the war")


def test_peace_has_its_time_and_its_price(server):
    host, (a,) = king(server, 0)
    a.event("KING", "peace|15")
    says(a, "does not want to talk yet")
    after(server, 20)
    a.event("KING", "peace|15")
    says(a, "wants 3000 denars")
    kingdoms().all[0]["treasury"] = 3500
    a.event("KING", "peace|15")
    wait_for(lambda: 15 not in kingdoms().all[0]["wars"], what="peace")
    assert kingdoms().all[0]["treasury"] == 500
    assert controller.SIEGES.owners[CASTLE][1] == 0     # they no longer claim it
    a.event("KING", "war|15")
    says(a, "sworn peace")
    after(server, 41)
    a.event("KING", "war|15")
    wait_for(lambda: 15 in kingdoms().all[0]["wars"], what="war again")


def test_peace_ends_the_siege(server):
    host, (a,) = king(server, 0)
    controller.SIEGES.sieges[OTHER] = {"camp": [0], "inside": [], "x": 0, "y": 0, "ready": 0}
    table(server, host, rows(faction=LANDS) + ";46,15,380,50,0,11:5:0")
    kingdoms().all[0]["offers"][15] = 10 ** 6
    a.event("KING", "peace|15")                         # they asked for it, it is free
    says(a, "There is peace. The siege is over.")
    assert OTHER not in controller.SIEGES.sieges


def test_the_kingdoms_of_the_game_answer(server):
    host, (a,) = king(server, 0)
    kingdoms().dice.randrange = lambda n: 0
    kingdoms().dice.choice = lambda free: free[-1]
    after(server, 1)
    assert sorted(kingdoms().all[0]["wars"]) == [15, 20]
    says(a, "the Sarranids has declared war on Rivendell")
    after(server, 1)
    assert len(kingdoms().all[0]["wars"]) == 2          # not everybody at once
    after(server, 60)
    assert sorted(kingdoms().all[0]["offers"]) == [15, 20]
    after(server, 11)
    after(server, 1)
    assert kingdoms().all[0]["offers"]                  # asked again after the first offer ran out


def test_nobody_declares_war_on_an_empty_house(server):
    host, (a,) = king(server, 0)
    kingdoms().dice.randrange = lambda n: 0
    a.close()
    wait_for(lambda: not server.hub.link_up(0), what="him to go", timeout=15)
    after(server, 1)
    assert sorted(kingdoms().all[0]["wars"]) == [15]


def test_the_land_of_the_absent_is_safe_from_players(server):
    host, (a, b) = king(server, 0, 1, others=False)
    a.close()
    wait_for(lambda: not server.hub.link_up(0), what="him to go", timeout=15)
    b.event("SIEGE", "start|%d" % CASTLE)
    says(b, "is not in the game")


def test_a_kingdom_without_land_is_forgotten(server):
    host, (a,) = king(server, 0)
    controller.SIEGES.owners.clear()
    after(server, 1)
    after(server, 30)
    assert kingdoms().all
    after(server, 31)
    assert not kingdoms().all


def gold(server, slot):
    return int(server.hub.player_state[slot].split("|")[2])


def number(server, slot):
    return int(server.hub.player_state[slot].split("|")[10])


def full(server, slot, money):
    """What his game would report now."""
    f = server.hub.player_state[slot].split("|")
    f += ["-", "-", "?", "-", "-", "-", "0"][len(f) - 4:]
    f[2] = str(money)
    return "|".join(f)


def test_gold_goes_in_and_out_and_none_is_lost(server):
    host, (a, b) = king(server, 0, 1)
    b.event("KING", "pay|200|" + state(gold=500))
    wait_for(lambda: kingdoms().all[0]["treasury"] == 200, what="the payment")
    wait_for(lambda: of(b, "TRD"), what="his new state")
    assert of(b, "TRD")[-1].startswith("done|") and gold(server, 1) == 300
    b.event("KING", "pay|200|" + state(gold=500))      # his game before it took that over
    b.event("KING", "pay|900|" + full(server, 1, 300))
    says(b, "do not have that much")
    assert (kingdoms().all[0]["treasury"], gold(server, 1)) == (200, 300)
    a.event("KING", "take|201|" + state(gold=500))
    says(a, "only 200 denars")
    a.event("KING", "take|150|" + state(gold=500))
    wait_for(lambda: gold(server, 0) == 650, what="the king's money")
    assert kingdoms().all[0]["treasury"] == 50
    saved = json.loads(server.db.load_world()["kingdoms"])
    assert saved["all"]["0"]["treasury"] == 50          # in the same step as the state


def test_nothing_is_paid_when_it_cannot_be_saved(server, monkeypatch):
    host, (a,) = king(server, 0)

    def broken(*_a):
        raise OSError("disk full")
    monkeypatch.setattr(server.db, "swap", broken)
    a.event("KING", "pay|200|" + state(gold=500))
    says(a, "Nothing was paid")
    assert (kingdoms().all[0]["treasury"], gold(server, 0)) == (0, 500)


def test_members_owe_a_part_of_their_income(server):
    host, (a, b) = king(server, 0, 1)
    owns(1, center=22, was=0)                           # a town: 1000 a week
    after(server, 7)
    assert kingdoms().all[0]["due"] == {1: 100}
    wait_for(lambda: news(b)[2] == "100", what="the bill")
    b.event("KING", "due|" + state(gold=30))
    wait_for(lambda: gold(server, 1) == 0, what="what he has")
    assert kingdoms().all[0]["due"] == {1: 70} and kingdoms().all[0]["treasury"] == 30
    for _ in range(9):
        after(server, 7)
    assert kingdoms().all[0]["due"] == {1: 300}         # it does not grow for ever


def test_all_is_there_after_a_restart(server):
    host, (a, b) = king(server, 0, 1)
    a.event("KING", "war|17")
    a.event("KING", "give|%d|1" % CASTLE)
    wait_for(lambda: controller.SIEGES.owners[CASTLE][0] == 1 and 17 in kingdoms().all[0]["wars"], what="both")
    before = kingdoms().all
    controller.attach_link(server.hub)
    assert kingdoms().all is not before and kingdoms().all == before
    assert controller.SIEGES.owners[CASTLE] == [1, SWADIA, CASTLE, 0]
    assert controller.ALLIES.allied(0, 1)


def test_a_new_player_does_not_inherit_the_crown(server):
    host, (a, b) = king(server, 0, 1)
    server.hub.player_state.pop(0)
    a.event("HELLO", "lua")
    wait_for(lambda: kingdoms().all[0]["king"] == 1, what="the new king")


def test_the_host_hands_places_to_the_kingdom(server):
    """The world's table shows the kingdom's faction, he still owns it."""
    host, (a,) = king(server, 0)
    table(server, host, rows(faction=38))
    controller.SIEGES.tick()
    assert controller.SIEGES.owners[CASTLE][0] == 0
    table(server, host, rows(faction=SWADIA))
    controller.SIEGES.tick()
    assert CASTLE not in controller.SIEGES.owners


def test_his_standing_with_the_kingdoms_is_kept(server):
    host, (a,) = start(server, 0)
    wait_for(lambda: of(a, "STAND") == ["-"], what="nothing yet")
    owns(0)
    a.event("STAND", "0,-40,5,0,0,100|17|1|250")
    a.event("STAND", "0,0,0|17|1|250")                  # nonsense
    a.event("KING", "found|1|Rivendell")
    says(a, "You serve the Khergits")
    controller.attach_link(server.hub)
    a.event("HELLO", "lua")
    wait_for(lambda: of(a, "STAND")[-1] == "0,-40,5,0,0,100|17|1|250", what="his standing")


# ---- lords of the game ----
LORD, KING_OF_THEM = 300, 256


def lord(server, host, player, faction=16, jail=-1, x=12, troop=LORD, treasury=5000):
    """A lord close to player 0, who stands at 10/10."""
    player.x = player.y = 10000
    wait_for(lambda: controller.place_of(0) == (10, 10), what="his place")
    host.table("NL", host.epoch, "%d,%d,%d;299,16,-1" % (troop, faction, jail))
    host.table("NP", host.epoch, "%d,%d,10000,-1,20:30" % (troop, x * 1000))
    wait_for(lambda: server.hub.npc_tables["NP"]["table"].startswith("%d," % troop)
             and server.hub.npc_tables["NL"]["table"].startswith("%d,%d,%d;" % (troop, faction, jail)), what="the tables")
    kingdoms().all[0]["treasury"] = treasury
    kingdoms().dice.randrange = lambda n: 0          # he says yes


def test_a_lord_joins_and_is_paid(server):
    host, (a, b) = king(server, 0, 1)
    lord(server, host, a)
    b.event("KING", "lord|%d" % LORD)
    says(b, "Only a king")
    a.event("KING", "lord|%d" % LORD)
    wait_for(lambda: of(b, "KLORD") == ["yes|300|Rivendell"], what="the news")
    v = kingdoms().all[0]
    assert (v["treasury"], v["lords"]) == (3000, {LORD: 16})
    wait_for(lambda: of(host, "KGT")[-1].split("|")[5] == "300.38", what="the world host")
    kingdoms().dice.randrange = lambda n: 1
    after(server, 7)
    assert v["treasury"] >= 3000 - kingdom.LORD_PAY and v["lords"]


def test_an_unpaid_lord_goes_home(server):
    host, (a,) = king(server, 0)
    lord(server, host, a)
    a.event("KING", "lord|%d" % LORD)
    wait_for(lambda: kingdoms().all[0]["lords"], what="the lord")
    host.table("NL", host.epoch, "%d,38,-1" % LORD)
    wait_for(lambda: server.hub.npc_tables["NL"]["table"] == "%d,38,-1" % LORD, what="his new side")
    kingdoms().dice.randrange = lambda n: 1
    kingdoms().all[0]["treasury"] = kingdom.LORD_PAY - 1
    after(server, 7)
    assert not kingdoms().all[0]["lords"] and kingdoms().home == {LORD: 16}
    wait_for(lambda: "left|300|Rivendell" in of(a, "KLORD"), what="the news")
    wait_for(lambda: of(host, "KGT")[-1].split("|")[5] == "300.16", what="the world host")
    host.table("NL", host.epoch, "%d,16,-1" % LORD)
    wait_for(lambda: not kingdoms().home, what="his return")


def test_he_says_no_and_is_left_alone(server):
    host, (a,) = king(server, 0)
    lord(server, host, a)
    kingdoms().dice.randrange = lambda n: 99
    a.event("KING", "lord|%d" % LORD)
    wait_for(lambda: of(a, "KLORD") == ["no|300|Rivendell"], what="the answer")
    a.event("KING", "lord|%d" % LORD)
    says(a, "Ask him again in")
    assert kingdoms().all[0]["treasury"] == 5000


@pytest.mark.parametrize("how,why", [
    ({"x": 40}, "too far away"), ({"jail": 45}, "cannot join"), ({"faction": 38}, "cannot join"),
    ({"treasury": 1999}, "wants 2000"), ({"troop": KING_OF_THEM}, "cannot join")])
def test_not_every_lord(server, how, why):
    host, (a,) = king(server, 0)
    lord(server, host, a, **how)
    a.event("KING", "lord|%d" % how.get("troop", LORD))
    says(a, why)
    assert not kingdoms().all[0]["lords"]


def test_two_for_each_castle(server):
    host, (a,) = king(server, 0)
    lord(server, host, a)
    kingdoms().all[0]["lords"] = {301: 16, 302: 16}
    a.event("KING", "lord|%d" % LORD)
    says(a, "at most 2 lords")


def test_land_draws_lords(server):
    host, (a,) = king(server, 0)
    assert kingdoms().lord_odds(0, 300) == 50
    assert kingdoms().lord_odds(0, 380) == 20            # he has the castle in the table


def test_lords_outlive_a_restart_and_leave_with_the_kingdom(start_server):
    server = start_server()
    host, (a,) = king(server, 0)
    lord(server, host, a)
    a.event("KING", "lord|%d" % LORD)
    wait_for(lambda: kingdoms().all[0]["lords"], what="the lord")
    start_server()
    assert kingdoms().all[0]["lords"] == {LORD: 16}
    with kingdoms()._lock:
        kingdoms()._out(0)
    assert not kingdoms().all and kingdoms().home == {LORD: 16}


def test_a_kingdom_from_before_there_were_lords(start_server):
    server = start_server()
    king(server, 0)
    row = json.loads(server.db.load_world()["kingdoms"])
    del row["home"], row["all"]["0"]["lords"], row["all"]["0"]["asked"]
    server.db.save_world({"kingdoms": json.dumps(row)})
    start_server()
    assert kingdoms().all[0]["lords"] == {} == kingdoms().all[0]["asked"]


# ---- two kingdoms of players ----
HIS, HERS = kingdom.FACTION, kingdom.FACTION + 1


def two(server, *more):
    """Player 0 is king of Rivendell, player 1 queen of Gondor; `more` serve Gondor."""
    host, players = king(server, 0, 1, *more, others=False)
    owns(1, OTHER)
    players[1].event("KING", "found|3|Gondor")
    wait_for(lambda: kingdoms().of(1) == 1, what="the second kingdom")
    for s in more:
        with kingdoms()._lock:
            kingdoms().all[1]["members"].append(s)
    return host, players


def done(p, *orders):
    """Say it and wait until the server has heard it."""
    for order in orders:
        eid = p.event("KING", order)
        p.wait_line("ACK", lambda s: s == "ACK|" + eid)


def test_a_war_between_players_is_one_for_both(server):
    host, (a, b, c) = two(server, 2)
    server.hub.store.set_alliance(0, 2, "allied", 0, 0)
    server.hub.store.set_alliance(0, 1, "asked", 0, 0)
    table(server, host, rows(faction=LANDS) + ";46,37,0,50,0,11:5:0")
    a.event("SIEGE", "start|%d" % OTHER)
    says(a, "at peace with Gondor")
    done(a, "war|39", "war|38", "war|41")
    assert 39 in kingdoms().all[0]["wars"] and kingdoms().all[1]["wars"].keys() == {15, 38}
    for p in (a, b, c):
        says(p, "Rivendell has declared war on Gondor!")
    # Who was an ally is none any more, but nobody is attacked the same moment.
    allies = controller.ALLIES
    assert not allies.allied(0, 2) and "just ended" in allies.why_no_attack(0, 2)
    assert server.hub.store.alliance(0, 1) is None
    a.event("ALLY", "ask|1")
    says(a, "Your kingdoms are at war")
    a.event("SIEGE", "start|%d" % OTHER)
    wait_for(lambda: OTHER in controller.SIEGES.sieges, what="the siege")


def test_peace_needs_both_kings(server):
    host, (a, b) = two(server)
    done(a, "war|39")
    table(server, host, rows(faction=LANDS) + ";46,37,0,50,0,11:5:0")
    controller.SIEGES.sieges[OTHER] = {"camp": [0], "inside": [], "x": 0, "y": 0, "ready": 0}
    done(a, "peace|39")
    says(b, "Rivendell offers peace")
    says(a, "until they accept")
    done(a, "peace|39")
    says(a, "has not answered")
    assert 39 in kingdoms().all[0]["wars"] and 38 in kingdoms().all[1]["offers"]
    done(b, "peace|38")
    says(a, "Gondor and Rivendell have made peace")
    for k, other in ((0, HERS), (1, HIS)):
        v = kingdoms().all[k]
        assert other not in v["wars"] and other not in v["offers"] and other in v["truces"]
    assert OTHER not in controller.SIEGES.sieges
    assert "sworn peace" in controller.ALLIES.why_no_attack(0, 1) and "sworn peace" in controller.ALLIES.why_no_attack(1, 0)
    done(b, "war|38")
    says(b, "sworn peace")
    after(server, 41)
    assert controller.ALLIES.why_no_attack(0, 1) == ""
    done(b, "war|38")
    assert 39 in kingdoms().all[0]["wars"]


def test_the_rules_of_the_games_kingdoms_are_not_for_players(server):
    host, (a, b) = two(server)
    done(a, "war|39")
    kingdoms().dice.randrange = lambda n: 0          # all that can happen does
    after(server, 61)
    assert 39 not in kingdoms().all[0]["offers"] and 38 not in kingdoms().all[1]["offers"]


def test_the_next_kingdom_begins_without_old_wars(server):
    host, (a, b) = two(server)
    done(a, "war|39", "peace|39")
    done(b, "leave")
    wait_for(lambda: 1 not in kingdoms().all, what="the end of Gondor")
    assert 39 not in kingdoms().all[0]["wars"]
    done(b, "found|3|Arnor")
    assert kingdoms().of(1) == 1 and not {38} & set(kingdoms().all[1]["wars"]) and not kingdoms().all[1]["offers"]


def test_who_joins_takes_the_wars_over(server):
    host, (a, b, c) = two(server, 2)
    done(a, "war|39")
    with kingdoms()._lock:
        kingdoms().all[1]["members"].remove(2)
    server.hub.store.set_alliance(0, 2, "allied", 0, 0)
    done(b, "invite|2")
    done(c, "yes|1")
    assert not controller.ALLIES.allied(0, 2)


def test_the_kings_banner_flies_over_the_kingdom(server):
    host, (a, b) = king(server, 0, 1)
    record = state() + "|-|-|?|-|-|-|0|0|w3;t0,%s13=270,30=5;t300,13=260|-"
    flags = lambda p: of(p, "KGT")[-1].split("|")[6]
    wait_for(lambda: of(a, "KGT") and of(b, "KGT"), what="the kingdom in both games")
    assert flags(a) == ""                            # nobody has chosen one: the king's number counts
    server.hub.player_state[1] = record % "5=1,"     # his own does not count now
    server.hub.player_state[0] = record % ""
    wait_for(lambda: flags(b) == "0.18,1.18", what="the banner")
    done(b, "leave")
    server.hub.player_state[1] = state() + "|-|-|?|-|-|-|0|0|t0,13=9999|-"
    wait_for(lambda: flags(b) == "0.18", what="his own number again")
