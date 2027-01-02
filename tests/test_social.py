"""Chat, alliances and an ally who joins a battle."""
import json

import pytest
from conftest import HOST, LIT, load_module
from fake_player import wait_for

import battle
import controller
import social
from protocol import DUEL_ACCEPT, DUEL_CHALLENGE

STACKS = "11:20:0/12:5:2"


def got(p, kind):
    return [e[2] for e in list(p.events) if e[1] == kind]


def linked(server, *slots):
    out = [server.join(s) for s in slots]
    wait_for(lambda: all(server.hub.link_up(s) for s in slots), what="the players")
    return out


# ---- chat ----
def test_chat_to_everybody_and_to_one(server):
    a, b, c = linked(server, 0, 1, 2)
    a.event("CHAT", "*|Selam, nasılsınız?")
    for p in (a, b, c):
        assert p.wait_event("CHAT") == "all|0|Anna|Selam, nasılsınız?"
    b.event("CHAT", "0|only for you")
    wait_for(lambda: "pm|1|Boris|only for you" in got(a, "CHAT"), what="the private message")
    wait_for(lambda: "sent|0|Anna|only for you" in got(b, "CHAT"), what="the copy")
    assert len(got(c, "CHAT")) == 1


def test_chat_text_is_cleaned():
    assert social.clean_text("  a^b {reg1}\x07|c\u202ed\n e ") == "a'b (reg1) /c d e"
    assert len(social.clean_text("x" * 500)) == social.CHAT_MAX
    assert social.clean_text(" \t\u200b ") == ""


def test_chat_too_fast(server):
    a, b = linked(server, 0, 1)
    for i in range(8):
        a.event("CHAT", "*|%d" % i)
    wait_for(lambda: len(got(a, "CHAT")) == 8, what="all answers")
    assert len([t for t in got(a, "CHAT") if t.startswith("err|")]) == 3
    wait_for(lambda: len(got(b, "CHAT")) == 5, what="what got through")


def test_chat_to_somebody_who_is_not_here(server):
    a, = linked(server, 0)
    a.event("CHAT", "1|hello")
    assert a.wait_event("CHAT").endswith(" is not here.")
    for bad in ("0|me", "99|x", "|x", "*"):
        a.event("CHAT", bad)
    a.event("CHAT", "*|end")
    wait_for(lambda: got(a, "CHAT")[-1] == "all|0|Anna|end", what="the last one")
    assert len(got(a, "CHAT")) == 2


def test_the_owner_does_not_read_along(server, monkeypatch, capsys):
    a, b = linked(server, 0, 1)
    a.event("CHAT", "1|my secret plan")
    b.wait_event("CHAT")
    text = capsys.readouterr().out
    assert "CHAT" in text and "secret" not in text


# ---- alliances ----
def allies(server, *slots):
    players = linked(server, *slots)
    players[0].event("ALLY", "ask|1")
    wait_for(lambda: got(players[1], "ALLY")[-1:] == ["0:2:0"], what="the offer")
    players[1].event("ALLY", "yes|0")
    for p, other in zip(players, (1, 0)):
        wait_for(lambda p=p, o=other: got(p, "ALLY")[-1:] == ["%d:3:0" % o], what="the alliance")
    return players


def test_alliance_holds_after_a_restart(start_server):
    allies(start_server(), 0, 1)
    a, = linked(start_server(), 0)
    a.event("HELLO", "lua")
    assert a.wait_event("ALLY") == "1:3:0"


def test_an_ally_is_attacked_only_a_game_day_after_the_break(server):
    a, b = allies(server, 0, 1)
    server.hub.world_hours = 100
    server.duel(0, DUEL_CHALLENGE)
    wait_for(lambda: any("Break the alliance first" in t for t in got(a, "MSG")), what="the refusal")
    a.event("ALLY", "break|1")
    wait_for(lambda: got(b, "ALLY")[-1] == "0:4:24", what="the end")
    server.hub.world_hours = 123
    server.duel(1, DUEL_CHALLENGE)                    # nor may the other one
    wait_for(lambda: any("in 1 hours" in t for t in got(b, "MSG")), what="the refusal")
    a.event("ALLY", "ask|1")                          # a new offer does not shorten it
    wait_for(lambda: any("Wait until" in t for t in got(a, "MSG")), what="the answer")
    assert not controller.WORLD.fights
    server.hub.world_hours = 124
    server.duel(0, DUEL_CHALLENGE)
    assert len(controller.WORLD.fights) == 1


def test_new_allies_do_not_fight_an_open_challenge(server):
    a, b = linked(server, 0, 1)
    for p in (a, b):
        p.event("PSAVE", "0|0|100|" + STACKS)
    wait_for(lambda: len(server.hub.player_state) == 2, what="the states")
    server.duel(0, DUEL_CHALLENGE)
    a.event("ALLY", "ask|1")
    b.wait_event("ALLY")
    b.event("ALLY", "yes|0")
    wait_for(lambda: controller.ALLIES.allied(0, 1), what="the alliance")
    server.duel(1, DUEL_ACCEPT)
    assert server.relaunches == 0 and not controller.WORLD.fights


def test_offers_are_declined_and_taken_back(server):
    a, b = linked(server, 0, 1)
    b.event("ALLY", "yes|0")                          # nobody offered anything
    b.event("ALLY", "break|0")
    b.event("CHAT", "0|now you")
    a.wait_event("CHAT")
    a.event("ALLY", "ask|1")
    wait_for(lambda: got(b, "ALLY")[-1:] == ["0:2:0"], what="the offer")
    b.event("ALLY", "no|0")
    wait_for(lambda: got(a, "ALLY")[-1:] == ["-"], what="the answer")
    a.event("ALLY", "ask|5")                          # there is no such player
    a.event("ALLY", "yes|1")
    a.event("CHAT", "*|x")
    a.wait_event("CHAT")
    assert not controller.ALLIES.allied(0, 1)


def test_an_alliance_goes_with_the_account(server):
    allies(server, 0, 1)
    server.db.remove("Boris")
    assert not controller.ALLIES.allied(0, 1)


# ---- into an ally's battle ----
def fighting(server, near=True, helpers=False):
    host = server.join(HOST)
    host.wait_owner(HOST)
    a, b = allies(server, 0, 1)
    for p, n in ((a, STACKS), (b, "13:10:0")):
        p.event("PSAVE", "0|0|100|" + n)
        p.x = p.y = 100000
    wait_for(lambda: len(server.hub.player_state) == 2, what="the states")
    if not helpers:
        b.x = 200000                                  # too far to be asked
    wait_for(lambda: all(controller.WORLD.players[controller.slot_name(s)]["x"] == p.x / 1000
                         for s, p in ((0, a), (1, b))), what="the places")
    assert controller.start_pve_battle(0, "Q", "77", "21:8") == ""
    if near and not helpers:
        b.x = 104000
        wait_for(lambda: controller.WORLD.players[controller.slot_name(1)]["x"] == 104, what="the ride")
    return host, a, b


def joined(fight) -> bool:
    """Player 1 has come in. The server does that in several steps under its
    lock; without it the test could see them half done."""
    with controller.WORLD._lock:
        return fight["sides"] == [[0, 1], []]


def cache_of():
    return controller.battle_cache_dir(controller.WORLD.fight_of(0)["server"])


def test_an_ally_joins_a_battle_that_has_begun(server, monkeypatch, tmp_path):
    host, a, b = fighting(server)
    wait_for(lambda: any("Your ally Anna is in a battle" in t for t in got(b, "MSG")), what="the news")
    b.event("JOIN", "0")
    wait_for(lambda: any("just starting" in t for t in got(b, "MSG")), what="not yet")
    cache = cache_of()
    (cache / "state.txt").write_text("running")
    b.event("JOIN", "0")
    fight = controller.WORLD.fight_of(0)
    wait_for(lambda: joined(fight), what="the helper")
    assert (cache / ("helper_%d_1.txt" % fight["battle_id"])).read_text() == \
        "human=1,0,%s\ngear=1,-1,-1,-1,-1,-1,-1,-1,-1,-1\narmy=1,0,13,10\n" % json.loads(b.ask("/warband/battle/status")[1])["name"]
    assert '"password"' in b.ask("/warband/battle/status")[1]
    lit = load_module("litdum_controller", LIT / "external_controller" / "controller.py")
    monkeypatch.setattr(controller, "BATTLE_CACHE_DIR", tmp_path / "battle_cache")
    (cache / "battle_result.txt").write_text(
        "winner=A\narmy=0,0,11,20,17,3,0\narmy=0,0,12,3,3,0,0\narmy=-1,1,21,8,0,8,0\narmy=1,0,13,10,9,1,0\n")
    lit.pve_done(fight)
    controller.end_battle(fight)
    shares = [battle.count(battle.parse_stacks(p.wait_event("PVM").split("|")[1])) for p in (a, b)]
    assert sum(shares) == 8 and min(shares) > 0


def test_a_helper_who_came_too_late_gets_no_share(server, monkeypatch, tmp_path):
    host, a, b = fighting(server)
    cache = cache_of()
    (cache / "state.txt").write_text("running")
    b.event("JOIN", "0")
    fight = controller.WORLD.fight_of(0)
    wait_for(lambda: joined(fight), what="the helper")
    lit = load_module("litdum_controller", LIT / "external_controller" / "controller.py")
    monkeypatch.setattr(controller, "BATTLE_CACHE_DIR", tmp_path / "battle_cache")
    (cache / "battle_result.txt").write_text("winner=A\narmy=0,0,11,20,17,3,0\narmy=-1,1,21,8,0,8,0\n")
    lit.pve_done(fight)
    assert a.wait_event("PVM").split("|")[1] == "21:8"
    wait_for(lambda: any("over before you arrived" in t for t in got(b, "MSG")), what="the news")
    assert not got(b, "PVM")


def test_an_ally_joins_while_others_are_asked(server):
    host, a, b = fighting(server, helpers=True)
    assert b.wait_event("HELP").startswith("ask|")
    b.event("JOIN", "0")                              # rides there instead of answering
    wait_for(lambda: server.relaunches == 1, what="the battle")
    assert controller.WORLD.fight_of(1)["sides"] == [[0, 1], []]


@pytest.mark.parametrize("case,why", [("far", "too far away"), ("stranger", "not your ally")])
def test_who_cannot_join(server, case, why):
    host, a, b = fighting(server, near=case != "far")
    (cache_of() / "state.txt").write_text("running")
    if case == "stranger":
        server.db.end_alliance(0, 1)
    b.event("JOIN", "0")
    wait_for(lambda: any(why in t for t in got(b, "MSG")), what="the refusal")
    assert controller.WORLD.fight_of(1) is None
