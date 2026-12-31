"""A tournament that players fight together: who comes, the rounds, the prize."""
import pytest
from conftest import controller
from fake_player import wait_for
from test_towns import known, start, table

import arena
import battle

TOWN = 22


@pytest.fixture
def town(server):
    """town(slots): these players are in a town with a tournament."""
    def make(*slots, days=9):
        host, players = start(server, *slots)
        table(host, days=days)
        known(server, 100)
        for s, p in zip(slots, players):
            p.event("PSAVE", "0|0|100|20:5:0")
            p.x = p.y = 100000
        wait_for(lambda: all(controller.place_of(s) == (100, 100) for s in slots), what="their places")
        wait_for(lambda: all(server.hub.player_state.get(s) for s in slots), what="the armies")
        return players
    return make


def heard(p, kind="ARENA"):
    return [e[2] for e in list(p.events) if e[1] == kind]


def enter(p):
    p.event("ARENA", "enter|%d" % TOWN)


def waiting():
    return controller.ARENA.waiting.get(TOWN, {}).get("slots", [])


def test_two_in_the_town_fight_on_one_side(server, town):
    a, b = town(0, 1)
    enter(a)
    wait_for(lambda: heard(a) and heard(b), what="the news")
    assert heard(b)[0].startswith("open|22|Anna|") and heard(a)[0].startswith("in|22|Anna|")
    enter(b)
    wait_for(lambda: server.relaunches == 1, what="the fight")          # all are here: nobody waits a minute
    fight = controller.WORLD.fight_of(0)
    assert (fight["sides"], fight["scene"], fight["npc"]) == ([[0, 1], []], "town_1_arena", None)
    wait_for(lambda: all(server.hub.towns.has_played(s, TOWN) for s in (0, 1)), what="the note that they played")


def test_a_full_tournament_begins_at_once(server, town):
    players = town(*range(arena.MOST + 1))
    for n, p in enumerate(players[:arena.MOST], 1):
        assert server.relaunches == 0
        enter(p)
        wait_for(lambda: len(waiting()) == n or server.relaunches, what="his place")
    wait_for(lambda: server.relaunches == 1, what="the fight")         # the ninth is still near, nobody waits for him
    assert controller.WORLD.fight_of(0)["sides"] == [list(range(arena.MOST)), []]
    assert not server.hub.towns.has_played(arena.MOST, TOWN)


def test_nobody_else_comes(server, town, monkeypatch):
    monkeypatch.setattr(arena, "WAIT_SEC", 0.5)
    a, b = town(0, 1)
    enter(a)
    wait_for(lambda: "alone|22" in heard(a), what="the end of the wait")
    assert server.relaunches == 0 and not server.hub.towns.has_played(0, TOWN)


def test_far_away_or_played_or_no_tournament(server, town):
    a, b = town(0, 1)
    b.x = 200000
    wait_for(lambda: controller.place_of(1) == (200, 100), what="his ride")
    enter(a)
    wait_for(waiting, what="the first")
    enter(b)
    wait_for(lambda: any("too far away" in m for m in heard(b, "MSG")), what="the refusal")
    b.event("ARENA", "enter|23")
    wait_for(lambda: any("no tournament here" in m for m in heard(b, "MSG")), what="the refusal")
    a.event("TOUR", str(TOWN))                      # he goes in alone after all
    wait_for(lambda: not waiting(), what="the empty list")
    enter(a)
    wait_for(lambda: any("already been" in m for m in heard(a, "MSG")), what="the refusal")
    assert server.relaunches == 0


def test_he_rides_away_while_he_waits(server, town):
    a, b = town(0, 1)
    enter(a)
    wait_for(waiting, what="the first")
    a.x = 200000
    wait_for(lambda: any("no longer wait" in m for m in heard(a, "MSG")), what="the news")
    assert not waiting()
    a.event("ARENA", "enter|%d" % TOWN)
    wait_for(waiting, what="his place")
    a.event("ARENA", "leave")
    wait_for(lambda: not waiting(), what="the empty list")


@pytest.mark.parametrize("text,over", [("winner=A\nrounds=3\n", "over|22|1|3"), ("winner=B\nrounds=1\n", "over|22|0|1")])
def test_everybody_hears_the_end(server, town, text, over):
    a, b = town(0, 1)
    enter(a)
    enter(b)
    wait_for(lambda: server.relaunches == 1, what="the fight")
    controller.ARENA.over(TOWN, [0, 1], battle.parse_result(text))
    for p in (a, b):
        wait_for(lambda: over in heard(p), what="the end")


def test_a_fight_that_broke_down_does_not_count(server, town):
    a, b = town(0, 1)
    enter(a)
    enter(b)
    wait_for(lambda: server.relaunches == 1, what="the fight")
    controller.ARENA.over(TOWN, [0, 1], None)
    wait_for(lambda: any("broken off" in m for m in heard(a, "MSG")), what="the news")
    assert not server.hub.towns.has_played(0, TOWN)


@pytest.mark.parametrize("data", ["", "enter", "enter|", "enter|9999", "enter|-1", "leave|1", "enter|22|x"])
def test_nonsense(server, town, data):
    (a,) = town(0)
    a.event("ARENA", data)
    enter(a)
    wait_for(waiting, what="his place")
    assert waiting() == [0]


@pytest.mark.parametrize("players", range(2, 9))
def test_the_teams_are_equal(players):
    for rows in arena.rounds(players):
        own, others = (sum(n for team, _t, n in rows if team == side) for side in (0, 1))
        assert own + players == others >= 3
