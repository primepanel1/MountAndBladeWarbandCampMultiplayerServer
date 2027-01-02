-- ---- Tiered correction of the other player's party (coop main.lua:1162, 2585) ----
-- The module walks the party to the last reported spot with a speed that grows
-- with the gap. On top of that, every frame:
--   gap <= CORR_LEAVE            leave it, the local walk is smooth
--   CORR_LEAVE < gap <= CORR_TELE  soft pull toward the target while it walks
--   gap > CORR_TELE              teleport
--   party not walking at all     slide it (short time constant), teleport past
--                                CORR_STALL_TELE. Covers a stopped clock and a
--                                party the AI cannot move.
-- Distances are fixed point, 1000 = one map unit.

-- for the files after this one:
local SPD, corr_tick

do
local CORR_LEAVE = 1000
local CORR_TELE = 2500
local CORR_STALL_TELE = 3000
local CORR_MIN = 30
local CORR_TAU_SOFT_MS = 400
local CORR_TAU_SLIDE_MS = 100
local CORR_STALL_WINDOW_MS = 250
local CORR_AI_EPS = 4
local CORR_LOG = "link_corr.log"
-- 12.12.2026 (user: the other player stutters): walked to its predicted spot
-- (last report + speed x time since), target kept SPD.OTHER_LEAD_MS ahead so it
-- never arrives and stops, and its speed multiplier steered like the NPC
-- copies (the module's gap-proportional speed is off: $g_rp_lua_speed).
SPD = {
  SLOT = 1001, WIN_MS = 1500, CLOSE_MS = 2500, MIN = 20, MAX = 800,  -- copies (NPC and player)
  OTHER_LAT_MS = 150, OTHER_LEAD_MS = 1200, OTHER_COAST_MS = 1500,
  OTHER_STOP_MS = 1200,  -- no moved report for this long: it stopped
  OTHER_BASE = 42,       -- LITDUM_PLAYER_SPEED_MULT
}

local function other_pred(o, t)
  local vx, vy = o.ovx or 0, o.ovy or 0
  if not o.rt or t - o.rt > SPD.OTHER_STOP_MS then
    vx, vy = 0, 0
  end
  local dt = math.min(SPD.OTHER_COAST_MS, math.max(0, t - (o.rt or t)) + SPD.OTHER_LAT_MS)
  return o.tx + vx * dt, o.ty + vy * dt, vx, vy
end

-- 31.12.2026 (user: the others stutter, freeze and jump). Two causes:
--   * party_set_position also resets where the party walks to, so every pull or
--     slide stopped the horse, and a party being slid never walked again;
--   * the spot was predicted, so a player who stopped was run past and pulled back.
-- Now the copy follows the trail the player really left, a moment later, and is
-- written the way WSE2's own multiplayer campaign does it (N.party_walk). The
-- mean over WIN_MS turns ten reports a second into an even walk.
-- Without the native layer the older way below is used.
oth.TRAIL = {
  LAG_MS = 150, WIN_MS = 400, N = 8,
  HOLD_MS = 300,   -- the same spot for this long: standing there
  GAP_MS = 250,    -- reports further apart than this need catching up
  CATCH_MS = 600, STEP_MS = 40,
  KEEP_MS = 2000,
  JUMP = 5000,     -- further than this between two reports: not a walk
  AHEAD = 1.5,     -- map units the walk goal is ahead
}

function oth.trail_add(o, x, y, t)
  local tr = o.trail
  local last = tr and tr[#tr]
  local came = o.trail_t
  o.trail_t = t
  if not last or t < came or math.abs(x - last.x) + math.abs(y - last.y) > oth.TRAIL.JUMP then
    o.trail = { { x = x, y = y, t = t } }
    return
  end
  if x == last.x and y == last.y then
    -- A report can come twice; only a longer rest is a stop.
    if t - last.t >= oth.TRAIL.HOLD_MS then
      if last.rest then
        last.t = t
      else
        tr[#tr + 1] = { x = x, y = y, t = t, rest = true }
      end
    end
  else
    local gap, at = t - last.t, t
    if gap > oth.TRAIL.GAP_MS then
      -- After a rest or a silence: set off from where the copy is now shown and
      -- catch up on the way, instead of leaping to where he got meanwhile.
      last = { x = last.x, y = last.y, t = t - oth.TRAIL.LAG_MS }
      tr[#tr + 1] = last
      local far = math.sqrt((x - last.x) ^ 2 + (y - last.y) ^ 2)
      at = last.t + math.min(gap, oth.TRAIL.CATCH_MS, math.max(100, far)) -- about 1 unit a second
    end
    tr[#tr + 1] = { x = x, y = y, t = math.max(at, last.t + oth.TRAIL.STEP_MS) }
  end
  while #tr > 2 and tr[2].t < t - oth.TRAIL.KEEP_MS do
    table.remove(tr, 1)
  end
end

function oth.trail_at(tr, t)
  for i = #tr, 1, -1 do
    local a = tr[i]
    if a.t <= t then
      local b = tr[i + 1]
      if not b then
        return a.x, a.y
      end
      local k = (t - a.t) / (b.t - a.t)
      return a.x + (b.x - a.x) * k, a.y + (b.y - a.y) * k
    end
  end
  return tr[1].x, tr[1].y
end

-- Where the copy belongs at time t.
function oth.trail_pos(o, t)
  local sx, sy = 0, 0
  for i = 0, oth.TRAIL.N - 1 do
    local x, y = oth.trail_at(o.trail, t - oth.TRAIL.LAG_MS - oth.TRAIL.WIN_MS * i / (oth.TRAIL.N - 1))
    sx, sy = sx + x, sy + y
  end
  return sx / oth.TRAIL.N, sy / oth.TRAIL.N
end

-- One frame of a copy on its trail. False: not possible here, use the old way.
function oth.glide(o, other, t)
  local N = _G.__wor_native
  if not o.trail or oth.freeze or not (N and N.party_walk) then
    return false
  end
  local x, y = oth.trail_pos(o, t)
  local g = o.gl
  if not g or t < g.t or t - g.t > 500 then
    g = { t = t, x = x, y = y, vx = 0, vy = 0, log_t = t, n = 0, moved = 0, stops = 0, back = 0, top = 0, dist = 0 }
    o.gl = g
  end
  local dt = t - g.t
  if dt > 0 then
    local vx, vy = (x - g.x) / dt, (y - g.y) / dt
    local was, now = g.vx * g.vx + g.vy * g.vy, vx * vx + vy * vy
    g.n = g.n + 1
    if now > 0.0025 then -- 0.05 units a second
      g.moved = g.moved + 1
      g.dist = g.dist + math.sqrt(now) * dt
      g.top = math.max(g.top, math.sqrt(now))
      if was > 0.0025 and vx * g.vx + vy * g.vy < 0 then
        g.back = g.back + 1
      end
    elseif was > 0.0025 then
      g.stops = g.stops + 1
    end
    g.vx, g.vy, g.x, g.y, g.t = vx, vy, x, y, t
  end
  local v = math.sqrt(g.vx * g.vx + g.vy * g.vy)
  local ok, done
  if v > 0.05 then
    ok, done = pcall(N.party_walk, other, x / 1000, y / 1000,
      x / 1000 + g.vx / v * oth.TRAIL.AHEAD, y / 1000 + g.vy / v * oth.TRAIL.AHEAD)
  else
    ok, done = pcall(N.party_walk, other, x / 1000, y / 1000)
  end
  if not ok then
    status("native walk off: " .. tostring(done))
    N.party_walk = nil
  end
  if not ok or not done then
    return false
  end
  if t - g.log_t >= 2000 then
    if g.moved > 0 then
      local okf, f = pcall(io.open, CORR_LOG, "a")
      if okf and f then
        f:write(string.format("%s WALK player=%d frames=%d moving=%d speed=%.2f top=%.2f stops=%d back=%d\n",
          os.date("%H:%M:%S"), o.slot, g.n, g.moved, g.dist / (t - g.log_t), g.top, g.stops, g.back))
        f:close()
      end
    end
    g.log_t, g.n, g.moved, g.stops, g.back, g.top, g.dist = t, 0, 0, 0, 0, 0, 0
  end
  return true
end

local function corr_reset(corr)
  corr.last_t, corr.ex, corr.ey = nil, nil, nil
  corr.ai_acc, corr.win_min_err, corr.stalled = 0, 1e9, false
end

local function corr_log(o, t)
  local corr = o.corr
  if t - corr.log_t < 2000 then
    return
  end
  corr.log_t = t
  if corr.n > 0 and (corr.soft + corr.slide + corr.tele > 0 or oth.freeze) then
    local ok, f = pcall(io.open, CORR_LOG, "a")
    if ok and f then
      f:write(string.format("%s player=%d frames=%d gap_avg=%.2f gap_max=%.2f leave=%d soft=%d slide=%d teleport=%d speed_fixes=%d speed_dev=%.2f%s\n",
        os.date("%H:%M:%S"), o.slot, corr.n, corr.err_sum / corr.n / 1000, corr.err_max / 1000,
        corr.leave, corr.soft, corr.slide, corr.tele, corr.spd_n,
        corr.spd_n > 0 and corr.spd_sum / corr.spd_n or 0, oth.freeze and " FREEZE-TEST" or ""))
      f:close()
    end
  end
  corr.n, corr.err_sum, corr.err_max = 0, 0, 0
  corr.leave, corr.soft, corr.slide, corr.tele = 0, 0, 0, 0
  corr.spd_n, corr.spd_sum = 0, 0
end

-- One other player's party, every frame.
local function corr_one(o, t)
  local corr = o.corr
  local other = oth.get(o, "g_rp_other_party")
  -- A party shown as fighting (battle marker up) stays where it is.
  if not o.tx or not other or other <= 0 or oth.get(o, "g_rp_other_hidden") == 1
      or oth.get(o, "g_rp_battle_marker") > 0
      or not cf("party_is_active", other) then
    corr_reset(corr)
    o.gl = nil
    return
  end
  if oth.glide(o, other, t) then
    corr_reset(corr)
    return
  end
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.party_get_position, 2, other)
  local px, py = lhs("position_get_x", 2), lhs("position_get_y", 2)
  if not px or not py then
    return
  end
  local tx, ty, ovx, ovy = other_pred(o, t)
  tx, ty = math.floor(tx + 0.5), math.floor(ty + 0.5)
  if gv("g_rp_lua_speed", 0) ~= 1 then
    sv("g_rp_lua_speed", 1)
  end
  -- the module's catch-up snaps and steers to these: the predicted spot
  oth.set(o, "g_rp_other_x", tx)
  oth.set(o, "g_rp_other_y", ty)
  if oth.freeze then
    pcall(game.party_set_ai_behavior, other, 0) -- ai_bhvr_hold
  end
  local dt = corr.last_t and (t - corr.last_t) or 0
  corr.last_t = t
  if dt < 0 or dt > 500 then
    corr_reset(corr)
    corr.last_t = t
    dt = 0
  end
  local walked = 0
  if corr.ex then
    local mx, my = px - corr.ex, py - corr.ey
    walked = math.sqrt(mx * mx + my * my)
    corr.ai_acc = corr.ai_acc + walked
  end
  local dx, dy = tx - px, ty - py
  -- speed match over ~1 s, as for the NPC copies
  local ospd = math.sqrt(ovx * ovx + ovy * ovy)
  corr.sw_d, corr.sw_o, corr.sw_t = corr.sw_d + walked, corr.sw_o + ospd * dt, corr.sw_t + dt
  if corr.sw_t >= 1000 then
    local m = lhs("party_get_slot", other, SPD.SLOT) or 0
    if m < SPD.MIN then
      m = SPD.OTHER_BASE
    end
    if corr.sw_o > 200 and ospd > 0 then
      local along = (dx * ovx + dy * ovy) / ospd
      local close = math.max(-0.5 * ospd, math.min(0.5 * ospd, along / SPD.CLOSE_MS))
      local want = corr.sw_o / corr.sw_t + close
      local have = corr.sw_d / corr.sw_t
      local ratio = have > 0.02 and want / have or 1.5
      ratio = math.max(0.6, math.min(1.6, ratio))
      m = math.max(SPD.MIN, math.min(SPD.MAX, math.floor(m * ratio + 0.5)))
      corr.spd_n, corr.spd_sum = corr.spd_n + 1, corr.spd_sum + math.abs(ratio - 1)
    end
    pcall(game.party_set_slot, other, SPD.SLOT, m)
    corr.sw_d, corr.sw_o, corr.sw_t = 0, 0, 0
  end
  local err = math.sqrt(dx * dx + dy * dy)
  if err < corr.win_min_err then
    corr.win_min_err = err
  end
  if t - corr.win_t >= CORR_STALL_WINDOW_MS then
    -- Stalled: a real gap for the whole window and the party did not walk.
    -- It stays stalled until the party walks by itself again, so the slide
    -- is continuous instead of stop-and-go.
    if corr.ai_acc >= CORR_AI_EPS then
      corr.stalled = false
    elseif corr.win_min_err > CORR_MIN then
      corr.stalled = true
    end
    corr.win_t, corr.ai_acc, corr.win_min_err = t, 0, 1e9
  end
  local nx, ny = px, py
  if corr.stalled and err > CORR_MIN then
    if err > CORR_STALL_TELE then
      nx, ny = tx, ty
      corr.tele = corr.tele + 1
    else
      local a = 1 - math.exp(-dt / CORR_TAU_SLIDE_MS)
      nx, ny = px + dx * a, py + dy * a
      corr.slide = corr.slide + 1
    end
  elseif err > CORR_TELE then
    -- Done here, not left to the module trigger: measured 11.12.2026, that
    -- trigger let a 6-unit gap stand for about 3 seconds.
    nx, ny = tx, ty
    corr.tele = corr.tele + 1
  elseif err > CORR_LEAVE then
    local a = 1 - math.exp(-dt / CORR_TAU_SOFT_MS)
    nx, ny = px + dx * a, py + dy * a
    corr.soft = corr.soft + 1
  else
    corr.leave = corr.leave + 1
  end
  if nx ~= px or ny ~= py then
    nx, ny = math.floor(nx + 0.5), math.floor(ny + 0.5)
    pcall(game.position_set_x, 2, nx)
    pcall(game.position_set_y, 2, ny)
    pcall(game.party_set_position, other, 2)
  end
  corr.ex, corr.ey = nx, ny
  -- keep the walk target ahead of the predicted spot, so it never arrives
  if not oth.freeze and (lhs("get_party_ai_behavior", other) or -1) == 6 then
    pcall(game.position_set_x, 2, math.floor(tx + ovx * SPD.OTHER_LEAD_MS + 0.5))
    pcall(game.position_set_y, 2, math.floor(ty + ovy * SPD.OTHER_LEAD_MS + 0.5))
    pcall(game.party_set_ai_target_position, other, 2)
  end
  corr.n = corr.n + 1
  corr.err_sum = corr.err_sum + err
  if err > corr.err_max then
    corr.err_max = err
  end
  corr_log(o, t)
  -- Still far off after the steps above (a stalled party): the module snaps it.
  if oth.get(o, "g_rp_other_seen") == 1 and math.max(math.abs(tx - nx), math.abs(ty - ny)) > CORR_TELE * 0.7 then
    oth.use(o)
    run_script("remote_player_catchup_other")
  end
end

function corr_tick(t)
  -- Test switch: link_test.txt containing "freeze" stops the local walk so
  -- the slide path can be exercised without pausing the game.
  if t - oth.freeze_t >= 1000 or t < oth.freeze_t then
    oth.freeze_t = t
    local ok, f = pcall(io.open, "link_test.txt", "r")
    oth.freeze, oth.test_speedup = false, false
    if ok and f then
      local txt = f:read("*a") or ""
      f:close()
      oth.freeze = txt:find("freeze", 1, true) ~= nil
      -- "speedup": behave as if Ctrl+Space were held (keys cannot be sent
      -- to a background window in tests).
      oth.test_speedup = txt:find("speedup", 1, true) ~= nil
    end
  end
  for _, o in pairs(oth.by) do
    corr_one(o, t)
  end
  -- Leave the nearest player in the globals (looked up four times a second).
  if t - oth.near_t >= 250 or t < oth.near_t then
    oth.near_t = t
    pcall(game.set_fixed_point_multiplier, 1000)
    pcall(game.party_get_position, 2, 0)
    local x, y = lhs("position_get_x", 2) or 0, lhs("position_get_y", 2) or 0
    local best
    oth.near = nil
    for _, o in pairs(oth.by) do
      local p = oth.get(o, "g_rp_other_party")
      if p > 0 and cf("party_is_active", p) and lhs("party_get_slot", p, oth.SLOT_PLAYER) ~= o.slot + 1 then
        oth.reset() -- another game was started: these are not our parties
        return
      end
      if o.tx and oth.get(o, "g_rp_other_party") > 0 and oth.get(o, "g_rp_other_hidden") ~= 1 then
        local d = (o.tx - x) ^ 2 + (o.ty - y) ^ 2
        if not best or d < best then
          best, oth.near = d, o
        end
      end
    end
  end
  if oth.near then
    oth.use(oth.near)
  end
end
end
