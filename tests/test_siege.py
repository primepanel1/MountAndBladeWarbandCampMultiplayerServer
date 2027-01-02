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
    return got[-1].split("|")[2:4] if got else None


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


def test_soldiers_made_better_in_the_same_window(server, monkeypatch):
    monkeypatch.setattr(controller.SIEGES, "upgrades", {20: (21, 30), 21: (22,), 22: (21,)})
    has = controller.SIEGES._has
    for ok, moved in ((True, {22: 40}), (True, {30: 30, 22: 10}), (False, {30: 31}), (False, {22: 41}), (False, {23: 1}),
                      (True, {20: -5, 22: 45}), (False, {20: -5, 22: 46})):
        assert has({20: 30, 21: 10}, moved) == ok, moved
    assert has({}, {20: -3}) and not has({}, {20: 1})
    host, (a,) = start(server, 0)
    begin(server, a)
    take(server, host)
    a.event("GARR", "45|22:4")
    assert host.wait_event("GARR") == "45|22:4"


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


# ---- what the owner orders ----
RECORD = "1000|2000|%d|20:30:0/21:10:2|-|-|?|-|-|-|%d"


def his(server, slot=0):
    """(gold, number of the last swap) on his record"""
    f = server.hub.player_state[slot].split("|")
    return int(f[2]), int((f + ["0"] * 11)[10] or 0)


def owner_of(server, center=CASTLE, gold=9000, **more):
    """Player 0 owns a castle and its village."""
    host, players = start(server, 0, **more)
    with controller.SIEGES._lock:
        controller.SIEGES.owners.update({CASTLE: [0, SWADIA, CASTLE], VILLAGE: [0, SWADIA, CASTLE]})
        controller.SIEGES._ours.update((CASTLE, VILLAGE))
    host.table("NC", host.epoch, rows(LANDS, "11:20:0", 0))
    wait_for(lambda: controller.SIEGES._rows()[CASTLE][4] == "11:20:0", what="the table")
    server.hub.player_state[0] = RECORD % (gold, 0)
    return host, players[0]


def test_recruits_come_after_three_days(start_server):
    server = start_server()
    host, a = owner_of(server)
    a.event("RECR", "45|18|20|" + RECORD % (9000, 0))
    says(a, "20 men in 3 days")
    gold, number = his(server)
    assert gold == 9000 - 410 and number
    assert a.wait_event("TRD").startswith("done|%d|" % number)
    server = start_server()                          # the order is not forgotten
    host = server.join(HOST)
    host.table("NC", host.wait_owner(HOST), rows(LANDS, "11:20:0", 0))
    assert his(server) == (gold, number)
    server.hub.world_hours = 171
    time.sleep(0.3)
    assert not of(host, "GARR")
    a = server.join(0)
    wait_for(lambda: server.hub.link_up(0), what="him")
    server.hub.world_hours = 172
    assert host.wait_event("GARR") == "45|84:20"
    assert a.wait_event("SGE") == "recruits|45|20"
    assert not controller.SIEGES.hired


def test_two_recruiters_for_a_castle(server):
    host, a = owner_of(server)
    for n in (5, 10):
        a.event("RECR", "45|15|%d|" % n + server.hub.player_state[0])
        wait_for(lambda: len(controller.SIEGES.hired.get(CASTLE, [])) == n // 5, what="the order")
        wait_for(lambda: his(server)[0] == {5: 8890, 10: 8680}[n], what="the price")
    gold = his(server)[0]
    a.event("RECR", "45|15|5|" + server.hub.player_state[0])
    says(a, "on their way")
    assert his(server)[0] == gold == 9000 - 110 - 210


@pytest.mark.parametrize("bad, why", [("45|14|20", "cannot be ordered"), ("45|15|21", "cannot be ordered"),
                                      ("93|15|20", "cannot be ordered"), ("46|15|20", "not yours")])
def test_recruits_who_cannot_be_ordered(server, bad, why):
    host, a = owner_of(server)
    a.event("RECR", bad + "|" + server.hub.player_state[0])
    says(a, why)
    assert his(server) == (9000, 0) and not controller.SIEGES.hired


def test_who_cannot_pay_gets_nothing(server):
    host, a = owner_of(server, gold=100)
    a.event("RECR", "45|15|20|" + server.hub.player_state[0])
    says(a, "do not have that much gold")
    a.event("BUILD", "45|135|7000|" + server.hub.player_state[0])
    wait_for(lambda: len([m for m in of(a, "MSG") if "that much gold" in m]) == 2, what="the second no")
    assert his(server) == (100, 0)
    assert not controller.SIEGES.hired and not controller.SIEGES.built


def test_the_recruits_go_home_when_the_castle_is_lost(server):
    host, a = owner_of(server)
    a.event("RECR", "45|15|20|" + server.hub.player_state[0])
    wait_for(lambda: controller.SIEGES.hired, what="the order")
    host.table("NC", host.epoch, rows(16, "30:40:0", 400))
    wait_for(lambda: not controller.SIEGES.hired, what="the loss")


def test_a_building_is_everybodys(start_server):
    server = start_server()
    host, a = owner_of(server)
    a.event("BUILD", "93|131|4800|" + server.hub.player_state[0])      # an engineer with skill 4
    ready = 100 + 24 * 51
    built = "93::131:%d" % ready
    for p in (a, host):
        wait_for(lambda: of(p, "SGT")[-1].split("|")[4] == built, what="the news")
    assert his(server)[0] == 9000 - 4800
    a.event("BUILD", "93|132|5000|" + server.hub.player_state[0])
    says(a, "being built here already")
    server = start_server()
    host = server.join(HOST)
    a = server.join(0)
    host.wait_owner(HOST)
    a.event("HELLO", "lua")
    wait_for(lambda: of(a, "SGT") and of(a, "SGT")[-1].split("|")[4] == built, what="the news again")
    server.hub.world_hours = ready
    assert host.wait_event("BUILT") == "93|131"
    assert a.wait_event("SGE") == "built|93|131"
    wait_for(lambda: of(a, "SGT")[-1].split("|")[4] == "93:131:0:0", what="the mill")
    a.event("BUILD", "93|131|4800|" + server.hub.player_state[0])
    says(a, "cannot be built here")


@pytest.mark.parametrize("bad, why", [("45|130|8000", "cannot be built"), ("93|135|7000", "cannot be built"),
                                      ("45|135|100", "cannot be the price"), ("46|135|7000", "not yours"),
                                      ("45|999|7000", "cannot be built")])
def test_what_cannot_be_built(server, bad, why):
    host, a = owner_of(server)
    wait_for(lambda: of(a, "SGT"), what="the news")
    time.sleep(0.3)
    before = len(of(a, "SGT"))
    a.event("BUILD", bad + "|" + server.hub.player_state[0])
    says(a, why)
    assert his(server) == (9000, 0) and not controller.SIEGES.built
    wait_for(lambda: len(of(a, "SGT")) > before, what="his game to hear that nothing is built")


def test_the_constable_trains_the_worlds_garrison(server):
    host, a = owner_of(server)
    controller.SIEGES.upgrades = {11: (12,)}
    for bad in ("45|11|13|5", "45|11|12|10", "45|11|12|0", "45|12|13|1", "46|11|12|5"):
        a.event("TRAIN", bad)
    a.event("TRAIN", "45|11|12|5")
    assert host.wait_event("GARR") == "45|11:-5/12:5"
    again = a.event("TRAIN", "45|11|12|5")           # not twice a day
    a.wait_line("ACK", lambda s: s == "ACK|" + again)
    server.hub.world_hours = 124
    a.event("TRAIN", "45|11|12|4")
    wait_for(lambda: len(of(host, "GARR")) == 2, what="the next day")
    assert of(host, "GARR")[1] == "45|11:-4/12:4"


def test_troops_and_what_they_become(tmp_path):
    (tmp_path / "troops.txt").write_text(
        "troopsfile version 2\n2\ntrp_player Player Player 0 0 0 0 1 0 0\n  1 0\ntrp_recruit R Rs 0 0 0 0 1 3 2\n  1 0\n")
    assert siege.load_upgrades(tmp_path / "troops.txt") == {0: (), 1: (3, 2)}
    assert siege.load_upgrades(tmp_path / "nothing") == {}
