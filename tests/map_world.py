"""A tiny stand-in for the campaign map, to run the mod's client Lua without the
game: parties that walk to a target, and the module scripts the Lua calls."""
import math
import sys
from pathlib import Path

from lupa.luajit21 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "game"))
import map_lua  # noqa: E402

ENGINE = r"""
W = { t = 0, parties = {}, next = 300, pos = {}, said = {}, spawns = 0 }
local P, POS = W.parties, W.pos
P[0] = { x = 0, y = 0, slots = {}, name = "?", active = true, bhvr = 0 }
function getTime() return W.t end
local G = {}
game = { gvar = G, op = {}, script = {}, reg = {}, sreg = {} }
local L = game.op
L.position_get_x = function(p) return POS[p].x end
L.position_get_y = function(p) return POS[p].y end
L.party_get_num_companions = function(p) return P[p].n or 20 end
L.party_get_slot = function(p, s) return P[p].slots[s] or 0 end
L.get_party_ai_behavior = function(p) return P[p].bhvr end
L.store_current_hours = function() return 10 end
function game.set_fixed_point_multiplier() end
function game.party_is_active(p) return P[p] and P[p].active and 1 or 0 end
function game.party_get_position(r, p) POS[r] = { x = P[p].x, y = P[p].y } end
function game.position_set_x(r, v) POS[r].x = v end
function game.position_set_y(r, v) POS[r].y = v end
function game.party_set_position(p, r)
  P[p].x, P[p].y = POS[r].x, POS[r].y
  -- As in WSE2: this also resets where the party walks to; its AI sends it on
  -- a moment later.
  if W.engine_stop then P[p].asleep = W.t + 150 end
end
function game.party_set_ai_target_position(p, r) P[p].tx, P[p].ty = POS[r].x, POS[r].y end
-- WSE2's own way to place a party (wor_native.lua party_walk), in map units.
function W.native()
  __wor_native = { party_walk = function(id, x, y, gx, gy)
    P[id].x, P[id].y, P[id].gx, P[id].gy = x * 1000, y * 1000, gx, gy
    P[id].native = (P[id].native or 0) + 1
    return W.off_map ~= true
  end }
end
function game.party_set_ai_behavior(p, b) P[p].bhvr = b end
function game.party_set_slot(p, s, v) P[p].slots[s] = v end
function game.party_set_name(p, name) P[p].name = name end
function game.display_message(text) W.said[#W.said + 1] = text end
function game.partiesIt() local k; return function() k = next(P, k); return k end end

-- What module_remote_player.py does, for the scripts the Lua runs.
local S = {}
local function active() local p = P[G.g_rp_other_party]; return p and p.active and p end
local function steer(p)
  G.g_rp_walk_tx, G.g_rp_walk_ty, G.g_rp_walk_set = G.g_rp_other_x, G.g_rp_other_y, 1
  p.tx, p.ty, p.bhvr = G.g_rp_other_x, G.g_rp_other_y, 6
end
function S.remote_player_find_other()
  local keep = -1
  for id, p in pairs(P) do
    if id > 0 and p.slots[1010] == G.g_rp_other_no then keep = id end
  end
  G.g_rp_other_party, G.g_rp_other_spawned = keep, keep > 0 and 1 or 0
end
function S.remote_player_dress_other() active().dressed = true end
function S.remote_player_apply_other_state()
  if G.g_rp_other_hidden ~= 1 and not active() then
    P[W.next] = { x = P[0].x, y = P[0].y, slots = { [1010] = G.g_rp_other_no or 0 }, active = true, bhvr = 0, name = "?" }
    G.g_rp_other_party, G.g_rp_other_spawned = W.next, 1
    W.next, W.spawns = W.next + 1, W.spawns + 1
  end
  local p = active()
  if p and G.g_rp_battle_marker <= 0 then
    if G.g_rp_other_seen == 0 or math.sqrt((p.x - G.g_rp_other_x) ^ 2 + (p.y - G.g_rp_other_y) ^ 2) > 12000 then
      p.x, p.y = G.g_rp_other_x, G.g_rp_other_y
    end
    steer(p)
    p.n = G.g_rp_other_n
    G.g_rp_other_seen = 1
  end
end
function S.remote_player_apply_other_presence()
  local p = P[G.g_rp_other_party]
  if G.g_rp_other_state == 2 and G.g_rp_other_hidden ~= 1 then
    G.g_rp_other_hidden = 1
    if p then p.active = false end
  elseif G.g_rp_other_state ~= 2 and G.g_rp_other_hidden == 1 then
    G.g_rp_other_hidden, G.g_rp_other_seen = 0, 0
    if p then p.active = true end
  end
  if G.g_rp_other_state == 4 and G.g_rp_other_hidden ~= 1 then
    if active() and G.g_rp_battle_marker <= 0 then G.g_rp_battle_marker = 9000 + G.g_rp_other_party end
  elseif G.g_rp_battle_marker > 0 then
    G.g_rp_battle_marker, G.g_rp_other_seen = -1, 0
  end
end
function S.remote_player_catchup_other()
  local p = active()
  if p and G.g_rp_other_seen == 1 and G.g_rp_battle_marker <= 0
      and math.sqrt((p.x - G.g_rp_other_x) ^ 2 + (p.y - G.g_rp_other_y) ^ 2) > 2500 then
    p.x, p.y = G.g_rp_other_x, G.g_rp_other_y
    steer(p)
  end
end
W.scripts = S
for name in pairs(S) do game.script[name] = name end
function game.call_script(name, ...) S[name](...) end
for k, v in pairs({ g_rp_other_party = -1, g_rp_battle_marker = -1, g_rp_other_seen = 0, g_rp_other_hidden = 0,
                    g_rp_other_spawned = 0, g_rp_other_state = 0, g_rp_other_x = 0, g_rp_other_y = 0,
                    g_rp_other_n = 0, g_rp_local_slot = 0 }) do G[k] = v end

-- One frame: parties walk towards their target, then the Lua runs.
function W.frame(dt)
  W.t = W.t + dt
  for id, p in pairs(P) do
    if id > 0 and p.active and p.bhvr == 6 and p.tx and (p.asleep or 0) <= W.t and not p.native then
      local dx, dy = p.tx - p.x, p.ty - p.y
      local d = math.sqrt(dx * dx + dy * dy)
      local m = p.slots[1001] or 0
      local step = 0.02 * (m >= 20 and m or 42) / 42 * dt
      if d > 0 then
        local k = math.min(1, step / d)
        p.x, p.y = p.x + dx * k, p.y + dy * k
      end
    end
  end
  game.OnWorldTrigger(0)
end
"""


class World:
    def __init__(self, folder, monkeypatch, lua=None):
        monkeypatch.chdir(folder)
        self.dir, self.seq, self.lines = folder, 0, []
        self.rt = LuaRuntime(unpack_returned_tuples=True)
        self.rt.execute(ENGINE)
        self.rt.execute(lua or map_lua.text())
        self.W = self.rt.globals().W
        self.G = self.rt.globals().game.gvar

    def link(self, *lines):
        """What the net link hands over: the newest line of everything."""
        self.seq += 1
        text = "\n".join([str(self.seq), "L|1", "CLK|10", *lines, "END"]) + "\n"
        (self.dir / "link_in.txt").write_text(text, encoding="utf-8")

    def frame(self, dt=16):
        self.W.frame(dt)

    def out(self):
        return (self.dir / "link_out.txt").read_text(encoding="utf-8").splitlines()

    def said(self):
        return list(self.W.said.values())

    def party(self, slot):
        """Player `slot`'s party here, or None."""
        found = [p for i, p in self.W.parties.items() if i > 0 and p.slots[1010] == slot + 1]
        assert len(found) <= 1
        return found[0] if found else None


def path(slot, t):
    """Where player `slot` is at t ms: walks, turns, stops for two seconds."""
    moving = (t // 8000) * 6000 + min(t % 8000, 6000)
    a = slot * 0.8 + moving / 5000
    return (int(40000 * slot + 20000 + 4000 * math.cos(a)), int(30000 + 4000 * math.sin(a)))
