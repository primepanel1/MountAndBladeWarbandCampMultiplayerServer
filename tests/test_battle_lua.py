"""The battle server's own Lua, run against a tiny stand-in for the engine."""
import pytest
from conftest import LIT, load_module
from lupa.luajit21 import LuaRuntime

ENGINE = r"""
local W = { players = {}, agents = {}, score = { [0] = 0, [1] = 0 }, kicked = {}, next_agent = 1 }
local function agent(a) return W.agents[a] end
local function put(p, troop, team, group)
  local id = W.next_agent
  while W.agents[id] do id = id + 1 end
  W.next_agent = id + 1
  W.agents[id] = { player = p, troop = troop, team = team, group = group, st = "alive" }
  return id
end
W.put = put
local yes = function(v) return v and 1 or 0 end
game = { reg = {}, sreg = {}, gvar = {}, op = {} }
-- operations that return a value
local L = game.op
L.get_max_players = function() return 8 end
L.player_get_team_no = function(p) return W.players[p].team end
L.player_get_troop_id = function(p) return W.players[p].troop end
L.player_get_agent_id = function(p) return W.players[p].agent end
L.team_get_score = function(t) return W.score[t] end
L.agent_get_team = function(a) return agent(a).team end
L.agent_get_troop_id = function(a) return agent(a).troop end
L.agent_get_group = function(a) return agent(a).group end
L.agent_get_item_slot = function() return -1 end
L.agent_get_horse = function() return -1 end
-- operations that do or test something
function game.multiplayer_is_dedicated_server() return true end
function game.store_cur_mission_template_no() return 42 end
function game.store_current_scene() return 5 end
function game.modify_visitors_at_site() end
function game.player_is_active(p) return yes(W.players[p]) end
function game.str_store_player_username(r, p) game.sreg[r] = W.players[p].name end
function game.player_set_team_no(p, t) W.players[p].team = t end
function game.player_set_troop_id(p, t) W.players[p].troop = t end
W.worn, W.gold = {}, {}
function game.player_set_slot(p, s, item) W.worn[p .. "." .. (s - 2)] = item end
function game.player_set_gold(p, n) W.gold[p] = n end
function game.kick_player(p) W.kicked[#W.kicked + 1] = p; W.players[p] = nil end
function game.add_visitors_to_current_scene(entry, troop, n, team, group)
  for _ = 1, n do agent(put(nil, troop, team, group)).entry = entry end
end
function game.agent_set_group(a, g) agent(a).group = g end
function game.agent_is_active(a) return yes(agent(a)) end
function game.agent_is_human(a) return 1 end
function game.agent_is_non_player(a) return yes(not agent(a).player) end
function game.agent_is_alive(a) return yes(agent(a).st == "alive") end
function game.agent_is_wounded(a) return yes(agent(a).st == "wounded") end
function game.agentsIt()
  local ids, i = {}, 0
  for id in pairs(W.agents) do ids[#ids + 1] = id end
  return function() i = i + 1; return ids[i] end
end
return W
"""


class Field:
    def __init__(self, folder, monkeypatch, sides, npc=(), armies=None, scene=None, **more):
        monkeypatch.chdir(folder)
        jb = load_module("lit_join_battle", LIT / "join_battle.py")
        monkeypatch.setattr(jb, "LIT", folder)
        monkeypatch.setattr(jb, "BATTLE_CACHE", folder)
        fight = jb.battle.new("accepted", 1, *sides, {"kind": "Q", "id": "1", "stacks": list(npc)} if npc or scene else None)
        if scene:
            fight["scene"] = scene
        fight.update(more)
        fight["armies"] = armies
        jb.write_battle_file(fight, 3, "random_multi_plain_medium")
        self.jb, self.folder = jb, folder
        self.lua = LuaRuntime()
        self.w = self.lua.execute(ENGINE)
        self.lua.execute((LIT / "lua_battle.lua").read_text(encoding="utf-8"))

    def join(self, pid, name, team=-1):
        self.w.players[pid] = self.lua.table(name=name, team=team, troop=-1, agent=-1)

    def spawn_player(self, pid):
        p = self.w.players[pid]
        p.agent = self.w.put(pid, p.troop, p.team, -1)

    def tick(self, n=1):
        for _ in range(n):
            self.lua.globals().poc_dedicated_tick()

    def bots(self, **want):
        return [a for a in self.w.agents.values() if not a.player and all(a[k] == v for k, v in want.items())]

    def hit(self, st, n, **want):
        for a in self.bots(st="alive", **want)[:n]:
            a.st = st

    @property
    def result(self):
        p = self.folder / "battle_result.txt"
        return self.jb.battle.parse_result(p.read_text()) if p.is_file() else None

    def log(self):
        return (self.folder / "poc_status.txt").read_text()


@pytest.fixture
def pair(tmp_path, monkeypatch):
    """Two friends against 6 bandits; both brought troop 11, B also troop 12."""
    f = Field(tmp_path, monkeypatch, ([0, 1], []), [(21, 6)],
              {"0": [[11, 4]], "1": [[11, 2], [12, 3]]})
    f.join(1, "PlayerB", team=1)          # his client asks for the wrong side
    f.join(2, "PlayerA")
    f.tick(1)
    f.spawn_player(1)
    f.spawn_player(2)
    f.tick(4)
    return f


def test_the_server_sets_the_side_and_each_commands_his_own(pair):
    assert pair.w.players[1].team == pair.w.players[2].team == 0
    assert pair.lua.eval("game.gvar.g_multiplayer_auto_team_balance_limit") == 1000
    assert len(pair.bots(team=0, group=2, troop=11)) == 4          # player id 2 = PlayerA
    assert len(pair.bots(team=0, group=1, troop=11)) == 2
    assert len(pair.bots(team=0, group=1, troop=12)) == 3
    assert len(pair.bots(team=1, group=-1, troop=21)) == 6


def test_losses_go_to_the_owner(pair):
    pair.hit("killed", 3, group=2)                 # A's
    pair.hit("wounded", 1, group=1, troop=11)      # B's
    pair.hit("killed", 5, team=1)
    pair.tick(12)
    assert pair.result is None
    pair.hit("wounded", 1, team=1)
    pair.tick(1)
    assert pair.result == {"winner": "A", "armies": {
        0: {11: [1, 3, 0]}, 1: {11: [2, 0, 1], 12: [3, 0, 0]}, -1: {21: [1, 5, 1]}}}
    assert sorted(pair.w.kicked.values()) == [1, 2]


def spots(field):
    """Where every soldier stands; a position is just a name here."""
    field.lua.execute("""
        local at, reg = {}, {}
        function game.agent_get_position(r, a) reg[r] = at[a] or ("own place of " .. a) end
        function game.agent_set_position(a, r) at[a] = reg[r] end
        moved = function() local n = 0; for _ in pairs(at) do n = n + 1 end; return n end""")
    return field.lua.globals().moved


def test_the_last_enemies_out_of_reach_are_brought_to_the_fight(pair):
    moved = spots(pair)
    pair.tick(100)
    assert moved() == 0                            # six are too many for that
    pair.hit("killed", 4, team=1)
    pair.tick(55)
    assert moved() == 0
    pair.tick(10)
    assert moved() == 2 and pair.result is None
    pair.hit("killed", 2, team=1)
    pair.tick(1)
    assert pair.result["winner"] == "A"


def test_enemies_nobody_ever_saw_do_not_hold_the_field(tmp_path, monkeypatch):
    """Two of the six never show up, or fall and are cleared away before they are counted."""
    f = Field(tmp_path, monkeypatch, ([0], []), [(21, 6)], {"0": [[11, 4]]})
    f.lua.execute("""
        local add, skip = game.add_visitors_to_current_scene, 2
        function game.add_visitors_to_current_scene(entry, troop, n, team, group)
            if team == 1 and skip > 0 then skip = skip - 1 else add(entry, troop, n, team, group) end
        end""")
    f.join(2, "PlayerA")
    f.tick(1)
    f.spawn_player(2)
    f.tick(4)
    assert len(f.bots(team=1)) == 4
    f.tick(12)
    f.hit("killed", 1, group=2)
    f.hit("killed", 4, team=1)
    f.tick(1)
    assert f.result == {"winner": "A", "armies": {0: {11: [3, 1, 0]}, -1: {21: [2, 4, 2]}}}


def test_a_players_last_soldiers_are_left_where_they_are(pair):
    moved = spots(pair)
    pair.hit("killed", 8, team=0)
    pair.tick(100)
    assert moved() == 0


def test_a_dead_players_soldiers_follow_his_friend(pair):
    pair.w.agents[pair.w.players[2].agent].st = "killed"
    pair.tick(20)
    assert pair.result is None
    assert len(pair.bots(group=1)) == 9 and not pair.bots(group=2)
    pair.hit("killed", 1, troop=11)
    pair.hit("killed", 6, team=1)
    pair.tick(1)
    res = pair.result
    assert res["winner"] == "A"
    assert res["armies"][0][11][1] + res["armies"][1][11][1] == 1


def test_a_friend_who_drops_out_does_not_end_it(pair):
    pair.w.players[1] = None
    pair.tick(80)
    assert pair.result is None and len(pair.bots(group=2)) == 9
    pair.join(5, "PlayerB")                       # back under a new player id
    pair.tick(2)
    assert len(pair.bots(group=5)) == 5
    assert pair.w.players[5].team == 0


def test_the_side_loses_when_both_leave(pair):
    pair.hit("killed", 2, group=2)
    pair.w.players[1] = pair.w.players[2] = None
    pair.tick(40)
    assert pair.result is None
    pair.tick(20)
    assert pair.result["winner"] == "B" and pair.result["armies"][0][11][1] == 2


def test_a_lone_player_fights_on_without_soldiers(pair):
    pair.hit("killed", 9, team=0)
    pair.tick(15)
    assert pair.result is None
    pair.w.agents[pair.w.players[1].agent].st = "killed"
    pair.w.agents[pair.w.players[2].agent].st = "killed"
    pair.tick(1)
    assert pair.result["winner"] == "B"


def test_a_stranger_is_kicked(pair):
    pair.join(3, "Someone")
    pair.tick(1)
    assert list(pair.w.kicked.values()) == [3]


def test_a_friend_who_never_loads(tmp_path, monkeypatch):
    f = Field(tmp_path, monkeypatch, ([0, 1], []), [(21, 2)], {"0": [[11, 2]], "1": [[12, 2]]})
    f.join(1, "PlayerA")
    f.tick(50)
    assert not f.bots()
    f.tick(20)
    assert len(f.bots(group=1)) == 4 and len(f.bots(team=1)) == 2     # his army comes anyway


def test_duel(tmp_path, monkeypatch):
    f = Field(tmp_path, monkeypatch, ([1], [0]), armies={"0": [[11, 2]], "1": [[12, 2]]})
    f.w.score[1] = 3                               # left over from the last battle
    f.join(1, "PlayerA")
    f.tick(70)
    assert not f.bots()                            # both must be here
    f.join(2, "PlayerB")
    f.tick(1)
    f.spawn_player(1)
    f.spawn_player(2)
    f.tick(15)
    assert (f.w.players[1].team, f.w.players[2].team) == (1, 0)
    assert len(f.bots(team=1, group=1, troop=11)) == 2 and f.result is None
    f.w.score[0] = 1
    f.hit("killed", 2, team=1)
    f.tick(1)
    assert f.result["winner"] == "A" and f.result["armies"][0][11] == [0, 2, 0]


def test_a_guessed_name_gets_no_place(tmp_path, monkeypatch):
    names = {"0": "PlayerAx0123456789ab", "1": "PlayerBx0123456789ab"}
    f = Field(tmp_path, monkeypatch, ([0], [1]), armies={"0": [[11, 2]], "1": [[12, 2]]}, names=names)
    f.join(1, "PlayerA")                           # player 1, or somebody else, tries to be player 0
    f.tick(3)
    assert "player 1 is PlayerA slot=nil" in f.log() and f.w.players[1] is None       # sent away
    f.join(2, names["0"])
    f.join(3, names["1"])
    f.tick(1)
    assert (f.w.players[2].team, f.w.players[3].team) == (0, 1)


def test_an_ally_comes_into_a_running_battle(tmp_path, monkeypatch):
    f = Field(tmp_path, monkeypatch, ([0], []), [(21, 6)], {"0": [[11, 4]]})
    f.join(1, "PlayerA")
    f.tick(1)
    f.spawn_player(1)
    f.tick(16)
    f.hit("killed", 2, troop=11)
    f.tick(1)
    fallen = [i for i, a in f.w.agents.items() if a.st == "killed"][0]
    f.w.agents[fallen] = None                          # its body is cleared away
    f.tick(1)
    f.join(2, "PlayerB")                               # his game is faster than his papers
    fight = {"battle_id": 1}
    f.jb.battle.save_helper(tmp_path, fight, 1, [(11, 3), (12, 2)])
    (tmp_path / "helper_1_1.txt").rename(tmp_path / "helpers.txt")
    f.w.next_agent = fallen                            # and its number is used again
    f.tick(1)
    assert f.w.players[2].team == 0 and not list(f.w.kicked.values())
    f.spawn_player(2)
    f.tick(3)
    assert len(f.bots(team=0, group=2, st="alive")) == 5 and not (tmp_path / "helpers.txt").exists()
    f.hit("killed", 1, group=2, troop=12)
    f.hit("killed", 6, team=1)
    f.tick(14)
    assert f.result["winner"] == "A"
    assert f.result["armies"][1] == {11: [3, 0, 0], 12: [1, 1, 0]}
    assert f.result["armies"][-1] == {21: [0, 6, 0]}


def test_a_helper_who_never_arrives_is_not_in_the_result(tmp_path, monkeypatch):
    f = Field(tmp_path, monkeypatch, ([0], []), [(21, 6)], {"0": [[11, 4]]})
    f.join(1, "PlayerA")
    f.tick(1)
    f.spawn_player(1)
    f.tick(16)
    f.jb.battle.save_helper(tmp_path, {"battle_id": 1}, 1, [(11, 3)])
    (tmp_path / "helper_1_1.txt").rename(tmp_path / "helpers.txt")
    f.tick(2)
    f.hit("killed", 6, team=1)
    f.tick(14)
    assert sorted(f.result["armies"]) == [-1, 0]


@pytest.fixture
def siege(tmp_path, monkeypatch):
    """One player with 100 soldiers against a garrison of 60."""
    f = Field(tmp_path, monkeypatch, ([0], []), [(21, 60)], {"0": [[11, 100]]}, scene="castle_2_exterior")
    f.join(1, "PlayerA")
    f.tick(1)
    f.spawn_player(1)
    f.tick(60)
    return f


def test_a_siege_is_fought_at_the_walls(siege):
    assert "siege=1" in (siege.folder / "campaign_state.txt").read_text()
    assert {a.entry for a in siege.bots(team=0)} == {4}
    assert {a.entry for a in siege.bots(team=1)} <= {11, 15, 10, 40, 41, 42, 43}


def test_the_rest_comes_as_others_fall(siege):
    assert (len(siege.bots(team=0)), len(siege.bots(team=1))) == (70, 50)
    siege.hit("killed", 20, team=1)
    siege.tick(10)
    assert len(siege.bots(team=1, st="alive")) == 40         # ten more, and that was all
    assert len(siege.bots(team=1)) == 60
    siege.hit("killed", 70, team=0)                          # the first wave is down
    siege.tick(12)
    assert siege.result is None
    assert len(siege.bots(team=0, st="alive")) == 30


def test_the_waves_count_in_the_result(siege):
    siege.hit("killed", 50, team=1)
    siege.tick(20)
    siege.hit("wounded", 10, team=1)
    siege.tick(12)
    assert siege.result["winner"] == "A"
    assert siege.result["armies"] == {0: {11: [100, 0, 0]}, -1: {21: [10, 50, 10]}}


def test_a_defending_player_alone_in_the_castle(tmp_path, monkeypatch):
    f = Field(tmp_path, monkeypatch, ([0], [1]), [], {"0": [[11, 9]], "1": [[12, 7]]}, scene="castle_2_exterior")
    f.join(1, "PlayerA")
    f.join(2, "PlayerB")
    f.tick(1)
    f.spawn_player(1)
    f.spawn_player(2)
    f.tick(6)
    assert (len(f.bots(team=0)), len(f.bots(team=1))) == (9, 7)


# ---- the siege tower ----
GROUND = r"""
local W = ...
local pos, props, entries = {}, {}, {}
W.pos, W.props = pos, props
for e = 0, 60 do entries[e] = { 5000, 5000, 0 } end
for e = 50, 55 do entries[e] = { 0, (e - 55) * 600, 0 } end       -- 30 m to the wall
local function copy(p) return { p[1], p[2], p[3], up = p.up } end
local function prop(kind, n, x, y) props[kind * 10 + n] = { start = { x, y, 0 }, at = { x, y, 0 } } end
prop(700, 0, 0, 0) prop(703, 0, 0, 100) prop(706, 0, 50, 0) prop(706, 1, -50, 0)
local L = game.op
L.scene_prop_get_instance = function(kind, n)         -- the engine says first whether there is one
  if props[kind * 10 + n] then return true, kind * 10 + n end
  return false, -1
end
L.get_distance_between_positions = function(a, b)
  a, b = pos[a], pos[b]
  return math.sqrt((a[1] - b[1]) ^ 2 + (a[2] - b[2]) ^ 2)
end
function game.entry_point_get_position(r, e) pos[r] = copy(entries[e]) end
function game.prop_instance_get_starting_position(r, p) pos[r] = copy(props[p].start) end
function game.prop_instance_get_position(r, p) pos[r] = copy(props[p].at) end
function game.position_rotate_x(r, d) pos[r].up = d end
function game.init_position(r) pos[r] = { 0, 0, 0 } end
function game.position_move_x(r, n) pos[r][1] = pos[r][1] + n end
function game.position_move_y(r, n) pos[r][2] = pos[r][2] + n end
function game.position_transform_position_to_local(d, a, b)
  pos[d] = { pos[b][1] - pos[a][1], pos[b][2] - pos[a][2], 0, up = pos[b].up }
end
function game.position_transform_position_to_parent(d, a, b)
  pos[d] = { pos[b][1] + pos[a][1], pos[b][2] + pos[a][2], 0, up = pos[b].up }
end
function game.prop_instance_animate_to_position(p, r, t)
  local o = props[p]
  o.goal, o.from, o.left, o.time = copy(pos[r]), copy(o.at), t, t
end
function game.prop_instance_stop_animating(p) props[p].goal = nil end
function game.agent_get_position(r, a) pos[r] = copy(W.agents[a].at or { 9000, 9000, 0 }) end
function game.agent_set_position(a, r) W.agents[a].at = copy(pos[r]) end
function game.agent_set_scripted_destination(a, r) W.agents[a].at = copy(pos[r]); W.agents[a].sent = true end
function game.agent_clear_scripted_mode(a) W.agents[a].sent = false end
function game.troop_is_guarantee_ranged(t) return t == 11 and 1 or 0 end
function W.second()
  for _, o in pairs(props) do
    if o.goal then
      o.left = math.max(0, o.left - 100)
      local k = 1 - o.left / o.time
      for i = 1, 2 do o.at[i] = o.from[i] + (o.goal[i] - o.from[i]) * k end
      if o.left == 0 then o.at.up, o.goal = o.goal.up, nil end
    end
  end
end
"""


class Tower(Field):
    def __init__(self, folder, monkeypatch, army, **more):
        super().__init__(folder, monkeypatch, ([0], []), [(21, 60)], {"0": army}, scene="castle_2_exterior", **more)
        self.lua.execute(GROUND, self.w)
        self.join(1, "PlayerA")
        self.tick()
        self.spawn_player(1)
        self.seconds(3)

    def seconds(self, n):
        for _ in range(n):
            self.w.second()
            self.tick()

    @property
    def y(self):
        return self.w.props[7000].at[2]


def test_soldiers_push_the_tower_to_the_wall(tmp_path, monkeypatch):
    f = Tower(tmp_path, monkeypatch, [[11, 10], [12, 20]], tower=700)
    assert "belfry=700" in (tmp_path / "campaign_state.txt").read_text()
    f.seconds(5)
    assert f.w.props[7030].at.up == 90 and -3000 <= f.y < -2700          # far out, with its bridge up
    crew = [a for a in f.bots(team=0) if a.sent]
    assert [a.troop for a in crew] == [12] * 6                            # archers have better things to do
    f.seconds(30)
    assert -2700 < f.y < -600
    f.seconds(90)
    assert f.y == 0 and f.w.props[7030].at[2] == 100
    assert not f.w.props[7030].at.up and not [a for a in f.bots(team=0) if a.sent]
    assert "Climb it" in f.log()


def test_nobody_pushes_nothing_moves(tmp_path, monkeypatch):
    f = Tower(tmp_path, monkeypatch, [[12, 6]], tower=700)
    f.seconds(20)
    f.hit("killed", 6, team=0)
    f.seconds(2)
    at = f.y
    f.seconds(20)
    assert -3000 < f.y == at < 0
    f.w.agents[f.w.players[1].agent].at = f.lua.table(0, at, 0)           # the player pushes alone
    f.seconds(10)
    assert f.y > at


def test_a_siege_without_a_tower(tmp_path, monkeypatch):
    f = Tower(tmp_path, monkeypatch, [[12, 6]])
    f.seconds(20)
    assert f.y == 0 and "belfry" not in (tmp_path / "campaign_state.txt").read_text()


OWN = {"0": [625, 742, -1, -1, 458, 228, 191, -1, 131], "1": [-1] * 9}


def dressed(f, pid):
    return [f.w.worn["%d.%d" % (pid, i)] for i in range(9)]


def test_everybody_fights_with_his_own_things(tmp_path, monkeypatch):
    """2.1.2027: until then all had the same suit of plates, whatever they owned."""
    f = Field(tmp_path, monkeypatch, ([0, 1], []), [(21, 6)], {"0": [[11, 4]], "1": [[11, 4]]}, gear=OWN)
    f.join(1, "PlayerA")
    f.join(2, "PlayerB")
    f.tick()
    assert (dressed(f, 1), dressed(f, 2)) == (OWN["0"], OWN["1"])
    assert f.w.gold[1] == 1000000                      # the mission sells him what he brings
    f.spawn_player(1)
    f.tick()
    assert (f.w.gold[1], f.w.gold[2]) == (0, 1000000)  # and then shows no money that is not his


def test_his_horse_stays_outside_the_walls(tmp_path, monkeypatch):
    f = Field(tmp_path, monkeypatch, ([0], []), [(21, 6)], {"0": [[11, 4]]}, scene="town_1_walls", gear=OWN)
    f.join(1, "PlayerA")
    f.tick()
    assert dressed(f, 1) == OWN["0"][:8] + [-1]


def test_a_tournament_gives_its_own_arms(tmp_path, monkeypatch):
    f = Field(tmp_path, monkeypatch, ([0], []), armies={}, gear=OWN, tournament={"town": 1, "rounds": [[[0, 11, 7], [1, 11, 8]]]})
    f.join(1, "PlayerA")
    f.tick()
    assert dressed(f, 1)[0] == f.jb.SWORD and dressed(f, 1)[5] not in OWN["0"]
    f.spawn_player(1)
    f.tick()
    assert f.w.gold[1] == 1000000                      # he buys them anew each round


def test_a_helper_brings_his_own_things(tmp_path, monkeypatch):
    f = Field(tmp_path, monkeypatch, ([0], []), [(21, 6)], {"0": [[11, 4]]}, gear=OWN)
    f.join(1, "PlayerA")
    f.tick()
    f.jb.battle.save_helper(tmp_path, {"battle_id": 1}, 1, [(11, 3)], OWN["0"])
    (tmp_path / "helper_1_1.txt").rename(tmp_path / "helpers.txt")
    f.tick()
    f.join(2, "PlayerB")
    f.tick()
    assert dressed(f, 2) == OWN["0"]


# ---- a tournament ----
@pytest.fixture
def games(tmp_path, monkeypatch):
    f = Field(tmp_path, monkeypatch, ([0, 1], []), armies={}, tournament={
        "town": 1, "rounds": [[[0, 11, 6], [1, 11, 8]], [[0, 12, 3], [1, 12, 5]], [[0, 13, 1], [1, 13, 3]]]})
    f.join(1, "PlayerA")
    f.join(2, "PlayerB")
    f.tick()
    f.spawn_player(1)
    f.spawn_player(2)
    f.tick(14)
    return f


def new_round(f):
    """What the engine does some seconds after the last one of a team fell."""
    f.lua.globals().game.gvar.g_round_ended = 1
    f.tick(4)
    for i in list(f.w.agents):
        f.w.agents[i] = None
    f.lua.globals().game.gvar.g_round_ended = 0
    for p in (1, 2):
        f.spawn_player(p)
    f.tick(14)


def test_three_rounds_to_the_prize(games):
    f = games
    assert (len(f.bots(team=0, troop=11)), len(f.bots(team=1, troop=11))) == (6, 8)
    assert {a.entry for a in f.bots(team=1)} == set(range(8, 16))
    for troop, own, others in ((12, 3, 5), (13, 1, 3)):
        f.hit("wounded", 9, team=1)
        f.tick(2)
        assert f.result is None
        new_round(f)
        assert (len(f.bots(team=0, troop=troop)), len(f.bots(team=1, troop=troop))) == (own, others)
    f.hit("wounded", 9, team=1)
    f.tick(2)
    assert (f.result["winner"], f.result["rounds"]) == ("A", 3)


def test_out_in_the_second_round(games):
    f = games
    f.hit("wounded", 9, team=1)
    f.tick(2)
    new_round(f)
    f.hit("wounded", 9, team=0)
    for p in (1, 2):
        f.w.agents[f.w.players[p].agent].st = "wounded"
    f.tick(2)
    assert (f.result["winner"], f.result["rounds"]) == ("B", 1)


def test_the_next_round_never_begins(games):
    games.hit("wounded", 9, team=1)
    games.tick(70)
    assert (games.result["winner"], games.result["rounds"]) == ("draw", 1)


def test_what_is_left_behind_when_the_last_player_goes(pair):
    """An empty server stands still: it has said before how the battle would end."""
    now = pair.folder / "battle_now.txt"
    pair.tick(5)
    first = now.read_text()
    pair.hit("killed", 3, group=2)
    pair.hit("killed", 1, team=1)
    pair.tick(10)
    assert now.read_text() != first and "tick=" in first            # it moves while somebody is there
    assert pair.jb.battle.parse_result(now.read_text()) == {"winner": "B", "armies": {
        0: {11: [1, 3, 0]}, 1: {11: [2, 0, 0], 12: [3, 0, 0]}, -1: {21: [5, 1, 0]}}}


def test_nothing_is_said_before_the_soldiers_are_there(tmp_path, monkeypatch):
    f = Field(tmp_path, monkeypatch, ([0], [1]), armies={"0": [[11, 4]], "1": [[11, 4]]})
    f.join(1, "PlayerA")
    f.tick(20)
    assert not (tmp_path / "battle_now.txt").exists()
