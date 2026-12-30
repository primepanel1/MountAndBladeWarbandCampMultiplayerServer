"""Sieges of the players, the places they take and their garrisons."""
import time

import pytest
from conftest import HOST, controller
from fake_player import wait_for

import battle
import siege

CASTLE, VILLAGE, SWADIA, LANDS = 45, 93, 15, 37
ARMY = "20:30:0/21:10:2"
GARRISON = "11:20:0/12:5:1"


def state(army=ARMY, gold=500):
    return "1000|2000|%d|%s" % (gold, army)


def rows(faction=SWADIA, garrison=GARRISON, lord=380):
    return "%d,%d,%d,50,0,%s;%d,%d,-1,50,0,-" % (CASTLE, faction, lord, garrison, VILLAGE, faction)


def start(server, *slots, hour=100):
    host = server.join(HOST)
    host.epoch = host.wait_owner(HOST)
    host.table("NC", host.epoch, rows())
    players = [server.join(s) for s in slots]
    wait_for(lambda: all(server.hub.link_up(s) for s in slots), what="the players")
    for s, p in zip(slots, players):
        p.event("HELLO", "lua")
        p.event("PSAVE", state())
        server.poll(s, 10, 10)
    wait_for(lambda: all(server.hub.player_state.get(s) for s in slots), what="the armies")
    wait_for(lambda: controller.SIEGES._rows(), what="the table")
    server.hub.world_hours = hour
    return host, players


def of(p, kind):
    return [e[2] for e in list(p.events) if e[1] == kind]


def sieges(p):
    """The newest SGT: [sieges, owners]"""
    got = of(p, "SGT")
    return got[-1].split("|")[2:] if got else None


def begin(server, a, center=CASTLE):
    a.event("SIEGE", "start|%d" % center)
    wait_for(lambda: center in controller.SIEGES.sieges, what="the siege")


def ally(server, monkeypatch, *pairs):
    monkeypatch.setattr(controller.SIEGES, "allied", lambda a, b: (min(a, b), max(a, b)) in pairs)


def says(p, text):
    wait_for(lambda: any(text in m for m in of(p, "MSG")), what=text)


def test_everybody_hears_of_a_siege(server):
    host, (a, b) = start(server, 0, 1)
    begin(server, a)
    for p in (a, b, host):
        wait_for(lambda: sieges(p) and sieges(p)[0].startswith("%d:148:" % CASTLE), what="the news")
        assert sieges(p)[0].endswith(":0:")


@pytest.mark.parametrize("bad", ["", "start", "start|21", "start|92", "start|999", "burn|45", "start|45|1", "join|x"])
def test_nonsense_begins_no_siege(server, bad):
    host, (a,) = start(server, 0)
    a.event("SIEGE", bad)
    begin(server, a, 46)
    assert list(controller.SIEGES.sieges) == [46]


def test_a_handful_of_soldiers_is_not_enough(server):
    host, (a,) = start(server, 0)
    server.hub.player_state[0] = state("20:5:0")
    a.event("SIEGE", "start|%d" % CASTLE)
    says(a, "at least 6 soldiers")
    assert not controller.SIEGES.sieges


def test_only_allies_join_and_others_may_defend(server, monkeypatch):
    host, (a, b, c) = start(server, 0, 1, 2)
    ally(server, monkeypatch, (0, 1))
    begin(server, a)
    c.event("SIEGE", "join|%d" % CASTLE)
    says(c, "Only allies")
    b.event("SIEGE", "defend|%d" % CASTLE)
    says(b, "is your ally")
    b.event("SIEGE", "join|%d" % CASTLE)
    c.event("SIEGE", "defend|%d" % CASTLE)
    s = controller.SIEGES.sieges[CASTLE]
    wait_for(lambda: (s["camp"], s["inside"]) == ([0, 1], [2]), what="both")
    a.event("SIEGE", "leave|%d" % CASTLE)           # the ally goes on alone
    wait_for(lambda: s["camp"] == [1], what="A gone")
    b.event("SIEGE", "leave|%d" % CASTLE)
    wait_for(lambda: not controller.SIEGES.sieges, what="the end")
    says(c, "The siege is over")


def test_who_rides_away_has_left(server, monkeypatch):
    monkeypatch.setattr(siege, "GONE_SEC", 0.2)
    host, (a,) = start(server, 0)
    begin(server, a)
    a.x = 2000
    time.sleep(0.6)
    assert CASTLE in controller.SIEGES.sieges
    a.x = 20000
    wait_for(lambda: not controller.SIEGES.sieges, what="the end")


def test_a_siege_survives_a_restart(start_server):
    server = start_server()
    host, (a,) = start(server, 0)
    begin(server, a)
    start_server()
    assert controller.SIEGES.sieges[CASTLE]["camp"] == [0]


def test_no_assault_before_the_ladders_are_ready(server):
    host, (a, b) = start(server, 0, 1)
    b.event("PVE", "1|C|%d" % CASTLE)
    assert "not besieging" in b.wait_event("PVR")
    begin(server, a)
    a.event("PVE", "1|C|%d" % CASTLE)
    assert "48 more hours" in a.wait_event("PVR")
    server.hub.world_hours = 148
    a.event("PVE", "1|C|%d" % CASTLE)
    assert host.wait_event("PVQ").split("|")[2:5] == ["1", "C", str(CASTLE)]


def assault(server, host, a, garrison="11:20/12:4"):
    server.hub.world_hours = 148
    a.event("PVE", "1|C|%d" % CASTLE)
    req = host.wait_event("PVQ").split("|")
    host.event("PVS", "%s|0|C|%d|%s" % (req[0], CASTLE, garrison))


def test_the_assault_is_fought_at_the_castle(server, monkeypatch):
    begun = []
    monkeypatch.setattr(controller, "begin_battle", begun.append)
    host, (a, b) = start(server, 0, 1)
    begin(server, a)
    b.event("SIEGE", "defend|%d" % CASTLE)
    wait_for(lambda: controller.SIEGES.sieges[CASTLE]["inside"], what="the defender")
    assault(server, host, a)
    wait_for(lambda: begun, what="the battle")
    f = begun[0]
    assert (f["sides"], f["scene"], f["breach"]) == ([[0], [1]], "castle_2_exterior", False)
    assert sorted(f["armies"]) == ["0", "1"]
    assert battle.teams(f) == {"0": 0, "1": 1}


def test_the_camp_is_asked_to_join(server, monkeypatch):
    host, (a, b) = start(server, 0, 1)
    ally(server, monkeypatch, (0, 1))
    begin(server, a)
    b.event("SIEGE", "join|%d" % CASTLE)
    wait_for(lambda: controller.SIEGES.sieges[CASTLE]["camp"] == [0, 1], what="the camp")
    assault(server, host, a)
    assert b.wait_event("HELP").startswith("ask|")


def test_an_empty_castle_is_taken_without_a_battle(server):
    host, (a,) = start(server, 0)
    begin(server, a)
    assault(server, host, a, garrison="")
    assert host.wait_event("PVA") == "C|%d||1|0||0" % CASTLE
    assert a.wait_event("PVM").startswith("1||0||C|%d" % CASTLE)
    assert not controller.SIEGES.sieges


def test_nobody_sends_troops_against_a_defending_player(server):
    host, (a, b) = start(server, 0, 1)
    begin(server, a)
    b.event("SIEGE", "defend|%d" % CASTLE)
    wait_for(lambda: controller.SIEGES.sieges[CASTLE]["inside"], what="the defender")
    server.hub.world_hours = 148
    a.event("PVE", "2|C|%d" % CASTLE)
    assert "lead the assault yourself" in a.wait_event("PVR")


def take(server, host, slot=0, by=0):
    controller.SIEGES.assault_over(CASTLE, 1, [slot], [])
    host.event("TOOK", "%d|%d|%d|%d" % (CASTLE, by, SWADIA, VILLAGE))
    wait_for(lambda: CASTLE in controller.SIEGES.owners, what="the owner")
    host.table("NC", host.epoch, rows(LANDS, "-", 0))
    wait_for(lambda: CASTLE in controller.SIEGES._ours, what="the world's table")


def test_a_taken_castle_belongs_to_who_began_the_siege(start_server, monkeypatch):
    server = start_server()
    host, (a, b) = start(server, 0, 1)
    ally(server, monkeypatch, (0, 1))
    begin(server, a)
    b.event("SIEGE", "join|%d" % CASTLE)
    wait_for(lambda: controller.SIEGES.sieges[CASTLE]["camp"] == [0, 1], what="the camp")
    take(server, host, by=1)                        # B gave the order
    for p in (a, b, host):
        wait_for(lambda: sieges(p) == ["", "45:0:15/93:0:15"], what="the news")
    assert a.wait_event("SGE") == "taken|45|Anna|1"
    assert b.wait_event("SGE") == "taken|45|Anna|0"
    server = start_server()                         # and after a restart
    b = server.join(1)
    b.event("HELLO", "lua")
    wait_for(lambda: sieges(b) == ["", "45:0:15/93:0:15"], what="the news again")


def test_a_kingdom_takes_it_back(server):
    host, (a,) = start(server, 0)
    begin(server, a)
    take(server, host)
    host.table("NC", host.epoch, rows(16, "30:40:0", 400))
    wait_for(lambda: not controller.SIEGES.owners, what="the loss")
    wait_for(lambda: "lost|45" in of(a, "SGE"), what="the message")


def test_the_old_table_does_not_take_it_away(server):
    host, (a,) = start(server, 0)
    begin(server, a)
    controller.SIEGES.assault_over(CASTLE, 1, [0], [])
    host.event("TOOK", "45|0|15|93")
    wait_for(lambda: CASTLE in controller.SIEGES.owners, what="the owner")
    host.table("NC", host.epoch, rows(garrison="11:1:0"))     # sent before the change
    time.sleep(0.5)
    assert controller.SIEGES.owners[CASTLE][0] == 0


def test_players_cannot_say_they_took_it(server):
    host, (a,) = start(server, 0)
    a.event("TOOK", "45|0|15|93")
    a.event("SGX", "45|x")
    a.event("SGR", "45|900")
    begin(server, a)
    time.sleep(0.3)
    assert not controller.SIEGES.owners and "relief" not in controller.SIEGES.sieges[CASTLE]


def test_the_own_castle_is_not_attacked(server, monkeypatch):
    host, (a, b, c) = start(server, 0, 1, 2)
    ally(server, monkeypatch, (0, 1))
    begin(server, a)
    take(server, host)
    a.event("SIEGE", "start|45")
    says(a, "This place is yours")
    b.event("SIEGE", "start|45")
    says(b, "belongs to your ally")
    c.event("SIEGE", "start|45")
    wait_for(lambda: any(e.startswith("siege|45|") for e in of(a, "SGE")), what="the warning")


def test_a_failed_assault_needs_new_ladders(server):
    host, (a,) = start(server, 0)
    begin(server, a)
    server.hub.world_hours = 110
    controller.SIEGES.assault_over(CASTLE, 2, [0], [])
    assert controller.SIEGES.sieges[CASTLE]["ready"] == 134
    controller.SIEGES.assault_over(CASTLE, 0, [0], [])         # beaten: he is a prisoner
    assert not controller.SIEGES.sieges


def test_a_relief_army_breaks_the_siege(server):
    host, (a,) = start(server, 0)
    begin(server, a)
    host.event("SGR", "45|30")                      # fewer than the 38 of the camp
    time.sleep(0.5)
    assert "broken" not in controller.SIEGES.sieges[CASTLE]
    host.event("SGR", "45|90")
    says(a, "An army of 90")
    server.hub.world_hours = 135
    time.sleep(0.4)
    assert CASTLE in controller.SIEGES.sieges
    server.hub.world_hours = 136
    says(a, "has broken the siege")


def test_soldiers_go_into_the_garrison_and_come_back(server):
    host, (a,) = start(server, 0)
    begin(server, a)
    take(server, host)
    a.event("GARR", "45|20:12/21:3")
    assert host.wait_event("GARR") == "45|20:12/21:3"
    a.event("PSAVE", state("20:18:0/21:7:2"))
    wait_for(lambda: "20:18" in server.hub.player_state[0], what="the smaller army")
    a.event("GARR", "45|20:-12")                    # before the world's table shows them
    wait_for(lambda: of(host, "GARR")[1:] == ["45|20:-12"], what="the way back")
    a.event("GARR", "45|20:-1")                     # there are none left
    wait_for(lambda: "garrison|45" in of(a, "SGE"), what="the refusal")


@pytest.mark.parametrize("bad", ["45|20:31", "45|99:1", "45|11:-1", "46|20:1", "45|", "45|20:x"])
def test_a_garrison_that_cannot_be(server, bad):
    host, (a,) = start(server, 0)
    begin(server, a)
    take(server, host)
    a.event("GARR", bad)
    a.event("GARR", "45|20:1")
    assert host.wait_event("GARR") == "45|20:1"
    assert len(of(host, "GARR")) == 1


def test_a_new_player_does_not_inherit(server):
    host, (a,) = start(server, 0)
    begin(server, a)
    take(server, host)
    server.hub.player_state[0] = ""
    controller.SIEGES._hello(0)
    assert not controller.SIEGES.owners


def test_scene_names():
    assert [siege.scene(c) for c in (22, 43, 44, 91)] == [
        "town_1_walls", "town_22_walls", "castle_1_exterior", "castle_48_exterior"]
    assert [siege.scene(c) for c in siege.NO_LADDERS] == [
        "town_9_walls", "castle_10_exterior", "castle_11_exterior", "castle_35_exterior", "castle_36_exterior"]


def test_a_garrison_outlives_a_crash(server):
    """Saved when it changes, not at the next regular save (30 s)."""
    host, _players = start(server, 0)
    controller.SIEGES.owners[CASTLE] = [0, SWADIA, CASTLE, -1]
    server.hub.state_saved_at = time.time() + 1000
    for garrison in ("20:12:0", "20:9:0"):
        host.table("NC", host.epoch, rows(faction=LANDS, garrison=garrison))
        wait_for(lambda: garrison in str(server.db.load_world().get("table_NC", "")), what="the saved garrison")
