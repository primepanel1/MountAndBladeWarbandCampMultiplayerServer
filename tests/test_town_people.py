"""Who is to be seen in the towns players walk around in together."""
import json
from pathlib import Path

import pytest
from lupa.luajit21 import LuaRuntime

TOWNS = Path(__file__).resolve().parents[1] / "server/towns"
TROOPS = TOWNS / "runtime/Modules/LocationMP/troops.txt"
PLACES = json.loads((TOWNS / "location_registry.json").read_text(encoding="utf-8"))

ENGINE = r"""
W = { agents = {}, pos = {}, said = {}, next = 1, players = { [1] = { agent = 0 } } }
W.agents[0] = { troop = 967, player = 1, x = 0, y = 0 }
local function at(p) W.pos[p] = W.pos[p] or { x = 0, y = 0 }; return W.pos[p] end
game = { op = {} }
local L = game.op
function game.multiplayer_is_dedicated_server() return true end
L.get_max_players = function() return 3 end
function game.player_is_active(p) return W.players[p] and 1 or 0 end
L.player_get_team_no = function() return 0 end
L.player_get_troop_id = function() return 967 end
L.player_get_agent_id = function(p) return W.players[p].agent end
function game.agentsIt()
  local list, i = {}, 0
  for a in pairs(W.agents) do list[#list + 1] = a end
  return function() i = i + 1; return list[i] end
end
function game.agent_is_alive(a) return W.agents[a] and 1 or 0 end
game.agent_is_active, game.agent_is_human = game.agent_is_alive, game.agent_is_alive
L.agent_get_troop_id = function(a) return W.agents[a].troop end
L.agent_get_player_id = function(a) return W.agents[a].player or -1 end
function game.entry_point_get_position(p, e)
  local q = at(p)
  q.x, q.y = (e > 0 and not (W.missing or {})[e]) and e * 1000 or 0, 0
end
function game.position_move_y(p, n) at(p).y = at(p).y + n end
L.position_get_x = function(p) return at(p).x end
L.position_get_y = function(p) return at(p).y end
L.get_distance_between_positions = function(a, b) return math.abs(at(a).x - at(b).x) + math.abs(at(a).y - at(b).y) end
function game.set_spawn_position(p) W.spawn = { x = at(p).x, y = at(p).y } end
function game.spawn_agent(t) W.agents[W.next] = { troop = t, x = W.spawn.x, y = W.spawn.y }; W.next = W.next + 1 end
function game.agent_get_position(p, a) at(p).x, at(p).y = W.agents[a].x, W.agents[a].y end
function game.agent_set_position(a, p) W.agents[a].x, W.agents[a].y = at(p).x, at(p).y end
function game.agent_set_scripted_destination(a, p) W.agents[a].to = { x = at(p).x, y = at(p).y } end
function game.agent_set_no_death_knock_down_only(a, v) W.agents[a].safe = v end
function game.remove_agent(a) W.agents[a] = nil end
"""


def lua():
    rt = LuaRuntime(unpack_returned_tuples=True)
    return rt, rt.execute((TOWNS / "people.lua").read_text(encoding="utf-8"))


def people(place, kind):
    return [(w.troop, w.entry, bool(w.walks)) for w in lua()[1](place, kind).values()]


def test_every_town_castle_and_village_has_its_people():
    people = lua()[1]
    for e in PLACES:
        n = len(people(e["location_id"], e["location_kind"]))
        want = 0 if e["location_kind"].startswith("special_") or "prison" in e["location_kind"] else 1
        if e["location_kind"] not in ("walls", "alley"):
            assert bool(n) == bool(want), e


@pytest.mark.skipif(not TROOPS.is_file(), reason="the town module is not here")
def test_they_are_who_they_should_be():
    names = [ln.split()[0][4:] for ln in TROOPS.read_text(encoding="utf-8", errors="replace").split("\n") if ln.startswith("trp_")]
    who = {entry: names[troop] for troop, entry, _w in people("town_10", "town_center")}
    assert [who[e] for e in (9, 10, 11, 12)] == ["town_10_armorer", "town_10_weaponsmith", "town_10_mayor", "town_10_horse_merchant"]
    assert who[23] == "khergit_castle_guard" and who[24] == "khergit_prison_guard"
    assert {who[32], who[33]} == {"khergit_townsman", "khergit_townswoman"}
    for kind, entry, name in (("tavern", 9, "town_22_tavernkeeper"), ("store", 9, "town_22_merchant"),
                              ("arena", 52, "town_22_arena_master"), ("keep", 6, "sarranid_castle_guard")):
        assert name in [names[t] for t, e, _w in people("town_22", kind) if e == entry]
    assert names[next(t for t, e, _w in people("castle_48", "castle_exterior") if e == 30)] == "castle_48_elder"
    assert names[next(t for t, e, _w in people("village_110", "village") if e == 11)] == "village_110_elder"
    for e in PLACES:                       # a horse would not fit on the stairs of a hall
        for troop, _entry, _w in people(e["location_id"], e["location_kind"]):
            assert 0 < troop < len(names)


@pytest.fixture
def town(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("people.lua", "spawn_profiles.lua"):
        (tmp_path / name).write_bytes((TOWNS / name).read_bytes())

    def go(place, kind, missing=()):
        (tmp_path / "active_location.txt").write_text("spawn_profile=town_center\nlocation_id=%s\nlocation_kind=%s\n" % (place, kind))
        rt = LuaRuntime(unpack_returned_tuples=True)
        rt.execute(ENGINE)
        rt.globals().W.missing = rt.table_from({e: True for e in missing})
        rt.execute((TOWNS / "lua_location.lua").read_text(encoding="utf-8"))
        return rt.globals()
    return go


def test_they_come_stand_and_walk(town):
    g = town("town_6", "town_center", missing=(28, 39))
    for _ in range(20):
        g.poc_dedicated_tick()
    agents = {a: v for a, v in g.W.agents.items() if a}
    assert len(agents) == 10 + 16 - 3                    # no such entry points: 28, and 39 with two walkers
    assert all(v.safe == 1 for v in agents.values()) and g.W.agents[0]
    armorer = next(v for v in agents.values() if v.troop == 606)
    assert (armorer.x, armorer.y) == (9000, 0) == (armorer.to.x, armorer.to.y)
    walkers = [v for v in agents.values() if v.troop in (151, 152)]
    goals = [(v.to.x, v.to.y) for v in walkers]
    assert len(walkers) == 14 and not {x for x, _y in goals} & {0, 39000}
    assert all(y == (250 if x < 32000 else 0) for x, y in goals)
    for v in walkers:                                    # there: on to the next place
        v.x, v.y = v.to.x, v.to.y
    g.poc_dedicated_tick()
    assert [(v.to.x, v.to.y) for v in walkers] != goals


def test_the_engine_counts_people_from_zero(town):
    g = town("village_1", "village")
    g.W.agents[40], g.W.agents[0], g.W.next = g.W.agents[0], None, 0
    g.W.players[1].agent = 40
    for _ in range(20):
        g.poc_dedicated_tick()
    assert sorted(g.W.agents.keys()) == [*range(17), 40] and g.W.agents[0].safe == 1


def test_nobody_comes_before_the_first_player_and_strays_go(town):
    g = town("village_1", "village")
    g.W.players[1] = None
    for _ in range(5):
        g.poc_dedicated_tick()
    assert list(g.W.agents.keys()) == [0]
    g.W.players[1] = g.W.agents[0]
    g.W.players[1].agent = 0
    for _ in range(20):
        g.poc_dedicated_tick()
    assert len(list(g.W.agents.keys())) == 1 + 17
    g.game.set_spawn_position(1)
    g.game.spawn_agent(50)
    g.poc_dedicated_tick()
    assert len(list(g.W.agents.keys())) == 1 + 17
