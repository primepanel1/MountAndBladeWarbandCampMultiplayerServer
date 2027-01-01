-- LitdumSrcA/B campaign lua: skip wizard + arm after Accept.
-- Do not call connect, start_presentation, change_screen_quit, or sleep.
-- Battle is LitdumBattle (not Native Phase 8). Seed uses Litdum troop IDs.

local menu_signaled = false
local menu_frames = 0
local FLAG_FILE = "poc_status.txt"
local ARMED_FILE = "poc_armed.txt"
local STACK_FILE = "party_stacks.txt"
local TERRAIN_FILE = "terrain.txt"
local SEED_FILE = "test_seed.txt"
local SEEDED_FILE = "test_seeded.txt"
local APPLY_FILE = "apply_casualties.txt"
local CHAR_FILE = "character.txt"
local armed = false
local dump_n = 0
local link_err_logged = false

local function want_launcher()
  local f = io.open("quit_to_launcher.txt", "r")
  if not f then
    return false
  end
  f:close()
  return true
end

function poc_quit_to_launcher()
  pcall(function()
    local f = io.open("quit_to_launcher.txt", "w")
    if f then
      f:write("1\n")
      f:close()
    end
  end)
  pcall(function()
    if os and os.exit then
      os.exit(0)
    end
  end)
end

function poc_connect()
  if want_launcher() then
    pcall(function()
      if os and os.exit then
        os.exit(0)
      end
    end)
    return
  end
  pcall(function()
    if type(location_update_presence) == "function" then
      location_update_presence()
    end
  end)
  if menu_signaled then
    return
  end
  menu_frames = menu_frames + 1
  if menu_frames < 20 then
    return
  end
  menu_signaled = true
  pcall(function()
    local f = io.open("menu_ready.txt", "w")
    if f then
      f:write("1\n")
      f:close()
    end
  end)
end

function poc_map_ready()
end

-- Start each game session with a small status log.
local STATUS_MAX_BYTES = 262144
pcall(function()
  local f = io.open(FLAG_FILE, "r")
  if not f then
    return
  end
  local size = f:seek("end") or 0
  f:close()
  if size > STATUS_MAX_BYTES then
    local w = io.open(FLAG_FILE, "w")
    if w then
      w:write("log reset (was " .. tostring(size) .. " bytes)\n")
      w:close()
    end
  end
end)

local function status(msg)
  local ok, f = pcall(io.open, FLAG_FILE, "a")
  if ok and f then
    local ts = "?"
    pcall(function()
      ts = os.date("%H:%M:%S")
    end)
    f:write(ts .. " " .. tostring(msg) .. "\n")
    f:close()
  end
end

local function lhs(name, ...)
  local op = game.op and game.op[name]
  if op then
    local ok, result = pcall(op, ...)
    if ok then
      return result
    end
    return nil
  end
  local fn = game[name]
  if not fn then
    return nil
  end
  local ok, result = pcall(fn, 0, ...)
  if ok then
    return result
  end
  return nil
end

local function cf(name, arg)
  local fn = game[name]
  if not fn then
    return false
  end
  local ok, did = pcall(fn, arg)
  return ok and did and did ~= 0
end

local function write_armed(on)
  local ok, f = pcall(io.open, ARMED_FILE, "w")
  if ok and f then
    f:write(on and "1\n" or "0\n")
    f:close()
  end
end

local function read_armed()
  local ok, f = pcall(io.open, ARMED_FILE, "r")
  if not ok or not f then
    return false
  end
  local line = f:read("*l") or ""
  f:close()
  return line:match("1") ~= nil
end

local function is_dedicated()
  local ok, v = pcall(function()
    return game.multiplayer_is_dedicated_server()
  end)
  return ok and v
end

local function seed_side()
  local ok, f = pcall(io.open, SEED_FILE, "r")
  if not ok or not f then
    return nil
  end
  local line = (f:read("*l") or ""):gsub("%s+", "")
  f:close()
  if line == "" or line == "0" then
    return nil
  end
  return line
end

local function already_seeded()
  local ok, f = pcall(io.open, SEEDED_FILE, "r")
  if not ok or not f then
    return false
  end
  f:close()
  return true
end

local function regular_count()
  local n = lhs("party_get_num_companion_stacks", 0) or 0
  local total = 0
  local i = 0
  while i < n do
    local tid = lhs("party_stack_get_troop_id", 0, i) or 0
    local sz = lhs("party_stack_get_size", 0, i) or 0
    if tid > 0 and sz > 0 and not cf("troop_is_hero", tid) then
      total = total + sz
    end
    i = i + 1
  end
  return total
end

local function maybe_seed()
  if already_seeded() then
    return
  end
  local side = seed_side()
  if not side then
    return
  end
  local members = lhs("party_get_num_companions", 0)
  if not members or members < 1 then
    return
  end
  if regular_count() >= 5 then
    local ok, f = pcall(io.open, SEEDED_FILE, "w")
    if ok and f then
      f:write("skip\n")
      f:close()
    end
    return
  end
  -- Litdum IDs: knight/sergeant/footman vs vaegir knight/guard/footman
  local jobs
  if side == "b" or side == "1" then
    jobs = { { 69, 10 }, { 67, 20 }, { 61, 30 } }
  else
    jobs = { { 55, 10 }, { 50, 20 }, { 48, 30 } }
  end
  for i = 1, #jobs do
    pcall(function()
      return game.party_add_members(0, jobs[i][1], jobs[i][2])
    end)
  end
  local ok, f = pcall(io.open, SEEDED_FILE, "w")
  if ok and f then
    f:write("1\n")
    f:close()
  end
  status("test army seeded side=" .. side)
end

local function dump_terrain()
  local t = lhs("party_get_current_terrain", 0)
  local ok, f = pcall(io.open, TERRAIN_FILE, "w")
  if ok and f then
    if t == nil then
      f:write("terrain=\n")
    else
      f:write("terrain=" .. tostring(math.floor(t)) .. "\n")
    end
    f:close()
  end
  -- terrain.txt already holds the value; logging it here wrote poc_status.txt
  -- several times a second (880 KB in 4 minutes in the 11.12.2026 test).
  return t
end

local function dump_stacks()
  maybe_seed()
  local terrain = dump_terrain()
  local n = lhs("party_get_num_companion_stacks", 0) or 0
  local lines = {}
  if terrain ~= nil then
    lines[#lines + 1] = "terrain=" .. tostring(math.floor(terrain))
  end
  local i = 0
  while i < n do
    local tid = lhs("party_stack_get_troop_id", 0, i) or 0
    -- Healthy soldiers only (12.12.2026): wounded ones sit the battle out,
    -- as in Native; they were spawned too.
    local sz = (lhs("party_stack_get_size", 0, i) or 0) - (lhs("party_stack_get_num_wounded", 0, i) or 0)
    if tid > 0 and sz > 0 and not cf("troop_is_hero", tid) then
      lines[#lines + 1] = "stack=" .. tostring(tid) .. "," .. tostring(sz)
    end
    i = i + 1
  end
  local ok, f = pcall(io.open, STACK_FILE, "w")
  if ok and f then
    f:write(table.concat(lines, "\n") .. "\n")
    f:close()
  end
end

-- The battle bridge writes one file per battle. It is emptied before the
-- soldiers are taken off, so no battle counts twice.
local function apply_casualties()
  local ok, f = pcall(io.open, APPLY_FILE, "r")
  if not ok or not f then
    return
  end
  local removes = {}
  for line in f:lines() do
    line = line:gsub("%s+", "")
    local tid, n = line:match("^remove=(%d+),(%d+)$")
    if tid then
      removes[#removes + 1] = { tonumber(tid), tonumber(n) }
    end
  end
  f:close()
  if #removes == 0 then
    return
  end
  local okw, fw = pcall(io.open, APPLY_FILE, "w")
  if not okw or not fw then
    return -- the bridge still has it open: next time
  end
  fw:close()
  for i = 1, #removes do
    local tid, n = removes[i][1], removes[i][2]
    if tid > 0 and n > 0 then
      pcall(function()
        return game.party_remove_members(0, tid, n)
      end)
      status("removed troop=" .. tid .. " n=" .. n)
    end
  end
  pcall(os.remove, APPLY_FILE)
end

function poc_arm_connect()
  if is_dedicated() then
    return
  end
  armed = true
  write_armed(true)
  dump_stacks()
  status("ARMED (controller starts LitdumBattle)")
end
if type(_G) == "table" then
  _G.poc_arm_connect = poc_arm_connect
  _G.poc_connect = poc_connect
end

-- Phase 10 location presence (registry lookup -> location_presence.txt)
pcall(function()
  dofile("starter_kit.lua")
end)
pcall(function()
  dofile("location_presence.lua")
end)
pcall(function()
  dofile("location_request.lua")
end)
if type(location_tick) ~= "function" then
  function location_tick()
    if type(location_update_presence) == "function" then
      location_update_presence()
    end
  end
end
if type(_G) == "table" then
  _G.location_tick = location_tick
end

-- ==== Persistent link (coop technique #2) ====
-- This Lua has no sockets, so it talks to start_net_link.py through two files:
-- link_out.txt (written here) and link_in.txt (written by the sidecar). Each
-- file holds the whole current picture and ends with END, so a half-written
-- read is skipped. The sidecar keeps one TCP connection to the controller.
local LINK_OUT = "link_out.txt"
local LINK_IN = "link_in.txt"
local LINK_OUT_MS = 100
local LINK_IN_MS = 50
local LINK_APPLIED_MAX = 200
local link = {
  out_seq = 0, in_seq = "", last_out = -1000, last_in = -1000, up = false,
  pending = {}, pending_order = {}, next_id = 1, epoch = os.time(),
  applied = {}, applied_order = {}, ea = {}, handlers = {},
  last_clock = -100000, hello = false,
  me = nil,              -- this client's player number, from the server (ME line)
}

local function now_ms()
  local ok, t = pcall(getTime)
  if ok and type(t) == "number" then
    return t
  end
  return os.clock() * 1000
end

local function gv(name, default)
  local ok, v = pcall(function()
    return game.gvar[name]
  end)
  if ok and v ~= nil then
    return v
  end
  return default
end

local sv_failed = {}
local function sv(name, value)
  local ok, err = pcall(function()
    game.gvar[name] = value
  end)
  if not ok and not sv_failed[name] then
    sv_failed[name] = true -- once per name; a silent failure cost an hour on 11.12.2026
    status("gvar write failed: " .. tostring(name) .. " " .. tostring(err))
  end
end

local function run_script(name)
  local no = game.script and game.script[name]
  if not no then
    return false
  end
  return pcall(game.call_script, no)
end

-- Queue an event for the server. It is rewritten into link_out.txt until the
-- server's ACK for its id comes back, so a dropped connection does not lose it.
function link_send_event(kind, data)
  local id = "c" .. tostring(link.me or gv("g_rp_local_slot", 0)) .. "-" .. tostring(link.epoch) .. "-" .. tostring(link.next_id)
  link.next_id = link.next_id + 1
  link.pending[id] = tostring(kind) .. "|" .. tostring(data or "")
  link.pending_order[#link.pending_order + 1] = id
  return id
end

-- Register what to do when the server sends an event of this kind.
function link_on(kind, fn)
  link.handlers[kind] = fn
end

function link_is_up()
  return link.up
end

local function link_write(t)
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.party_get_position, 1, 0)
  local x = lhs("position_get_x", 1) or 0
  local y = lhs("position_get_y", 1) or 0
  local n = lhs("party_get_num_companions", 0) or 0
  local hours = lhs("store_current_hours") or 0
  local view = 0
  local other = gv("g_rp_other_party", -1)
  if other and other > 0 and cf("party_is_active", other) then
    view = 1
    if gv("g_rp_other_hidden", 0) == 1 then
      view = 2
    end
  end
  link.out_seq = link.out_seq + 1
  local lines = {
    tostring(link.out_seq),
    string.format("ST|%d|%d|%d|%d|0|%d", x, y, n, hours, view),
  }
  local keep = {}
  for i = 1, #link.pending_order do
    local id = link.pending_order[i]
    local body = link.pending[id]
    if body then
      keep[#keep + 1] = id
      lines[#lines + 1] = "EV|" .. id .. "|" .. body
    end
  end
  link.pending_order = keep
  for id in pairs(link.ea) do
    lines[#lines + 1] = "EA|" .. id
  end
  if link.npc_out and link.npc_out ~= "" then
    lines[#lines + 1] = link.npc_out
  end
  if link.nc_out and link.nc_out ~= "" then
    lines[#lines + 1] = link.nc_out
  end
  if link.nl_out and link.nl_out ~= "" then
    lines[#lines + 1] = link.nl_out
  end
  if link.nf_out and link.nf_out ~= "" then
    lines[#lines + 1] = link.nf_out
  end
  if link.nt_out and link.nt_out ~= "" then
    lines[#lines + 1] = link.nt_out
  end
  if link.nq_fresh and link.nq_out then
    -- Big table: written once per rebuild, the sidecar keeps the newest.
    link.nq_fresh = false
    lines[#lines + 1] = link.nq_out
  end
  lines[#lines + 1] = "END"
  local ok, f = pcall(io.open, LINK_OUT, "w")
  if ok and f then
    f:write(table.concat(lines, "\n") .. "\n")
    f:close()
  end
end

-- ---- The other players ----
-- The module's scripts for "the other player" work on the $g_rp_other_*
-- globals. Every player has its own copy of them here; oth.use loads it before
-- a script runs. Between frames the globals hold the nearest player, for the
-- camp menu and the info line. His party carries his number + 1 in a slot.
local oth = {
  by = {},          -- player number -> state
  cur = nil,        -- whose values are in the globals now
  freeze = false, test_speedup = false, freeze_t = -100000, near_t = -1000,
  SLOT_PLAYER = 1010,
  VARS = {
    g_rp_other_party = -1, g_rp_battle_marker = -1, g_rp_other_spawned = 0, g_rp_other_seen = 0,
    g_rp_other_x = 0, g_rp_other_y = 0, g_rp_other_n = 0,
    g_rp_walk_set = 0, g_rp_walk_tx = 0, g_rp_walk_ty = 0,
    g_rp_other_state = 0, g_rp_other_state_shown = -1, g_rp_other_hidden = 0,
  },
}

function oth.use(o)
  if oth.cur == o then
    return
  end
  if oth.cur then
    for k, d in pairs(oth.VARS) do
      oth.cur.v[k] = gv(k, d)
    end
  end
  oth.cur = o
  sv("g_rp_other_no", o.slot + 1)
  for k in pairs(oth.VARS) do
    sv(k, o.v[k])
  end
end

function oth.get(o, k)
  if oth.cur == o then
    return gv(k, oth.VARS[k])
  end
  return o.v[k]
end

function oth.set(o, k, value)
  o.v[k] = value
  if oth.cur == o then
    sv(k, value)
  end
end

-- A loaded or new game: its parties are looked up again by their number.
function oth.reset()
  oth.by, oth.cur = {}, nil
end

function oth.new_corr()
  return {
    last_t = nil, ex = nil, ey = nil, ai_acc = 0, win_t = 0, win_min_err = 1e9, stalled = false,
    log_t = 0, n = 0, err_sum = 0, err_max = 0, leave = 0, soft = 0, slide = 0, tele = 0,
    sw_d = 0, sw_o = 0, sw_t = 0, spd_n = 0, spd_sum = 0,
  }
end

function oth.party_of(slot)
  local o = oth.by[slot]
  return o and oth.get(o, "g_rp_other_party") or -1
end

-- Whose party is this? nil when it is no player's.
function oth.slot_of(party)
  for slot, o in pairs(oth.by) do
    if oth.get(o, "g_rp_other_party") == party then
      return slot
    end
  end
  return nil
end

function oth.name(slot)
  local o = oth.by[slot]
  return o and o.name or "Another player"
end

function oth.say(o, text)
  pcall(game.display_message, "[WoR] " .. o.name .. " " .. text, 0xFF66FFCC)
end

function oth.add(slot, pres)
  local o = { slot = slot, name = "Player " .. (slot + 1), v = {}, corr = oth.new_corr(), said = pres }
  for k, d in pairs(oth.VARS) do
    o.v[k] = d
  end
  oth.by[slot] = o
  oth.use(o)
  run_script("remote_player_find_other") -- his party of a loaded game
  if gv("g_rp_other_party", -1) <= 0 and pres == 2 then
    sv("g_rp_other_hidden", 1) -- nothing on the map to hide
  end
  return o
end

-- What he does, once in the log (not "away": every menu would print it).
function oth.tell(o, pres)
  if pres == o.said or pres == 1 then
    return
  end
  local was = o.said
  o.said = pres
  if pres == 2 then
    oth.say(o, "is not responding; party hidden.")
  elseif pres == 3 then
    oth.say(o, "entered a town/castle/village.")
  elseif pres == 4 then
    oth.say(o, "is in a battle.")
  elseif was == 2 then
    oth.say(o, "is back.")
  else
    oth.say(o, "is back on the map.")
  end
end

function oth.apply(line, t)
  local slot, name, x, y, n, hours, pres = line:match("^O|(%d+)|([^|]*)|([-%d]+)|([-%d]+)|([-%d]+)|([-%d]+)|([-%d]+)")
  if not slot then
    return
  end
  slot, x, y, n, hours, pres = tonumber(slot), tonumber(x), tonumber(y), tonumber(n), tonumber(hours), tonumber(pres)
  if slot == link.me then
    return
  end
  local o = oth.by[slot] or oth.add(slot, pres)
  if name ~= "" and name ~= o.name then
    o.name, o.named = name, nil
  end
  o.pres = pres
  if x ~= 0 or y ~= 0 then
    o.tx, o.ty = x, y
    oth.trail_add(o, x, y, t)
    -- 12.12.2026: its speed, from the reports that moved, so the copy is
    -- walked to where the player is by now rather than where he was.
    if o.rx and (x ~= o.rx or y ~= o.ry) then
      local dt = t - (o.rt or t)
      if dt > 50 and dt < 3000 then
        local nvx, nvy = (x - o.rx) / dt, (y - o.ry) / dt
        if math.abs(nvx) > 10 or math.abs(nvy) > 10 then
          nvx, nvy = 0, 0 -- a jump, not a walk
        end
        o.ovx = (o.ovx or nvx) * 0.5 + nvx * 0.5
        o.ovy = (o.ovy or nvy) * 0.5 + nvy * 0.5
      end
      o.rt = t
    elseif not o.rx then
      o.rt = t
    end
    o.rx, o.ry = x, y
  end
  oth.use(o)
  -- Presence first: an offline player must not be respawned by the apply below.
  oth.set(o, "g_rp_other_state", pres)
  run_script("remote_player_apply_other_presence")
  if x ~= 0 or y ~= 0 then
    oth.set(o, "g_rp_other_x", x)
    oth.set(o, "g_rp_other_y", y)
    oth.set(o, "g_rp_other_n", n)
    if not oth.freeze then
      run_script("remote_player_apply_other_state")
      run_script("remote_player_apply_other_presence")
    end
  end
  local party = gv("g_rp_other_party", -1)
  if party > 0 and o.named ~= party and cf("party_is_active", party) then
    o.named = party
    pcall(game.party_set_name, party, o.name)
    run_script("remote_player_dress_other")
  end
  if _G.wor_social then
    _G.wor_social.mark(o)
  end
  oth.tell(o, pres)
  -- The server's world clock (CLK) replaces the old player-to-player sync.
  if hours > 0 and not link.world_hours and t - link.last_clock >= 1000 then
    link.last_clock = t
    sv("g_rp_world_hours", hours)
    run_script("remote_player_sync_clock")
  end
end

-- One line per other player, for tests: number|party|shown|x|y|gap|name.
_G.wor_others = function()
  local out = { "me " .. tostring(link.me) }
  pcall(game.set_fixed_point_multiplier, 1000)
  for slot, o in pairs(oth.by) do
    local p = oth.get(o, "g_rp_other_party")
    local x, y = 0, 0
    local shown = p > 0 and cf("party_is_active", p) and oth.get(o, "g_rp_other_hidden") ~= 1
    if shown then
      pcall(game.party_get_position, 7, p)
      x, y = lhs("position_get_x", 7) or 0, lhs("position_get_y", 7) or 0
    end
    local gap = math.sqrt((x - (o.tx or 0)) ^ 2 + (y - (o.ty or 0)) ^ 2)
    out[#out + 1] = string.format("O|%d|%d|%d|%d|%d|%d|%s", slot, p, shown and 1 or 0, x, y, gap, o.name)
  end
  return table.concat(out, "\n")
end

-- For tests: only a click moves the player's own party in the engine, so it
-- is moved here, a step every frame at a riding pace (0.6 map units a second).
function _G.wor_walk(x, y)
  oth.walk = { x = x, y = y }
  return "walking"
end

function oth.walk_tick(t)
  local w = oth.walk
  local dt = math.min(200, t - (w.t or t))
  w.t = t
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.party_get_position, 7, 0)
  w.px = w.px or lhs("position_get_x", 7)
  w.py = w.py or lhs("position_get_y", 7)
  local dx, dy = w.x - w.px, w.y - w.py
  local d = math.sqrt(dx * dx + dy * dy)
  local k = d > 0 and math.min(1, 0.6 * dt / d) or 1
  w.px, w.py = w.px + dx * k, w.py + dy * k
  pcall(game.position_set_x, 7, math.floor(w.px + 0.5))
  pcall(game.position_set_y, 7, math.floor(w.py + 0.5))
  pcall(game.party_set_position, 0, 7)
  if k >= 1 then
    oth.walk = nil
  end
end

-- "ME|number|name": who this client is. One module serves every player.
function oth.me(ln)
  local slot, name = ln:match("^ME|(%d+)|([^|]*)")
  slot = tonumber(slot or "")
  if not slot then
    return
  end
  if link.me ~= slot or gv("g_rp_local_slot", -1) ~= slot then
    link.me = slot
    sv("g_rp_local_slot", slot)
    oth.by[slot] = nil
    status("player number " .. slot)
  end
  if name ~= "" and link.my_name ~= name and cf("party_is_active", 0) then
    link.my_name = name
    pcall(game.party_set_name, 0, name)
  end
end

local function link_read(t, in_menu)
  local ok, f = pcall(io.open, LINK_IN, "r")
  if not ok or not f then
    return
  end
  local text = f:read("*a") or ""
  f:close()
  local lines = {}
  for ln in text:gmatch("[^\r\n]+") do
    lines[#lines + 1] = ln
  end
  if #lines < 2 or lines[#lines] ~= "END" or lines[1] == link.in_seq then
    return
  end
  link.in_seq = lines[1]
  local ea = {}
  for i = 2, #lines - 1 do
    local ln = lines[i]
    local tag = ln:sub(1, 2)
    if tag == "L|" then
      link.up = ln == "L|1"
    elseif tag == "CL" then
      local h = tonumber(ln:match("^CLK|(%d+)") or "")
      if h then
        link.world_hours = h
      end
    elseif tag == "O|" then
      -- In a menu the map is not running: leave the line unread so the
      -- newest state is applied on the first map tick after the menu closes.
      local slot = tonumber(ln:match("^O|(%d+)") or "")
      local o = slot and oth.by[slot]
      if slot and link.me and not in_menu and not (o and o.line == ln) then
        oth.apply(ln, t)
        if oth.by[slot] then
          oth.by[slot].line = ln
        end
      end
    elseif tag == "ME" then
      if not in_menu then
        oth.me(ln)
      end
    elseif tag == "OW" then
      local ep, ow = ln:match("^OWN|(-?%d+)|(-?%d+)")
      if ep then
        link.own_epoch, link.own_slot = tonumber(ep), tonumber(ow)
        -- [-%d]+, not -?%d+: after a plain "|" the "-" would be a repeat mark.
        link.own_held = tonumber(ln:match("^OWN|[-%d]+|[-%d]+|(%d+)") or "0")
      end
    elseif tag == "NQ" then
      if ln ~= link.nq_in then
        link.nq_in = ln
        link.nq_in_new = true
        link.nq_in_t = t
      end
    elseif tag == "NC" then
      if ln ~= link.nc_in then
        link.nc_in = ln
        link.nc_in_new = true
      end
    elseif tag == "NL" then
      if ln ~= link.nl_in then
        link.nl_in = ln
        link.nl_in_new = true
      end
    elseif tag == "NF" then
      if ln ~= link.nf_in then
        link.nf_in = ln
        link.nf_in_new = true
      end
    elseif tag == "NT" then
      if ln ~= link.nt_in then
        link.nt_in = ln
        link.nt_in_new = true
      end
    elseif tag == "NP" then
      if ln ~= link.npc_in then
        link.npc_in = ln
        link.npc_in_new = true
        link.npc_in_t = t
      end
    elseif tag == "EV" then
      local id, kind, data = ln:match("^EV|([^|]*)|([^|]*)|(.*)$")
      if id then
        ea[id] = true
        if not link.applied[id] then
          link.applied[id] = true
          link.applied_order[#link.applied_order + 1] = id
          if #link.applied_order > LINK_APPLIED_MAX then
            link.applied[table.remove(link.applied_order, 1)] = nil
          end
          local fn = link.handlers[kind]
          local did, err = true, nil
          if fn then
            did, err = pcall(fn, data, id)
          end
          status("event " .. id .. " " .. kind .. (fn and "" or " (no handler)") .. (did and "" or (" ERROR " .. tostring(err))))
        end
      end
    elseif tag == "AC" then
      local id = ln:match("^ACK|(.*)$")
      if id and link.pending[id] then
        link.pending[id] = nil
      end
    end
  end
  link.ea = ea
end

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
local SPD = {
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

local function corr_tick(t)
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

-- ---- NPC replication, server-owned (coop technique #4) ----
-- The server names one client the owner (OWN|epoch|slot). The owner lets the
-- game simulate the lord parties and reports them (NP|epoch|tid,x,y,town;...).
-- Every other client turns its own lords into followers of that table. Lords
-- are keyed by leader troop id, which is the same number on every client.
-- A new owner first applies the table the server kept from the old one.
local NPC_PER_TICK = 12
-- 12.12.2026 (user: NPCs stutter and teleport, coop was smooth): at 1 and 3
-- units ~40% of updates pulled a party and a few teleported it, chasing a
-- noisy owner speed (one party: 0.3..1.2 u/s between rows). The speed is now
-- smoothed and small gaps are left to the walk.
local NPC_SOFT = 2500
local NPC_TELE = 6000
local NPC_LATENCY_MS = 120 -- file hand-overs and scan time no hop can report
local NPC_LEAD_MS = 1500   -- walk target this far ahead, so it does not stop between rows
-- Speed match (12.12.2026). The copy's pace comes from Litdum's speed
-- multiplier (party slot 1001, read by game_get_party_speed_multiplier). On a
-- follower Litdum's own calibration no longer touches the copies (module gate);
-- here each copy's multiplier is steered so it walks as fast as the owner's
-- party plus whatever closes its along-track gap in SPD.CLOSE_MS. The game
-- keeps walking it (the walk animation stays), nothing is slid.
-- (constants in SPD, defined with the other player's correction above)
local NPC_LOG = "link_npc.log"
local NPC_DEBUG = false -- true: log the parties that lag on a follower
local npc = {
  ready = false, tried = -100000, lords = {}, slot_party = 10, town_lo = 0, town_hi = 0,
  epoch = -1, mine = false, scan = 0, cur = {}, queue = {}, qi = 0, follow = {},
  log_t = 0, applied = 0, missing = 0, err_sum = 0, err_max = 0, tele = 0, soft = 0, exported = 0, measured = 0,
}

local function npc_init(t)
  if t - npc.tried < 2000 and t >= npc.tried then
    return false
  end
  npc.tried = t
  if not run_script("remote_player_npc_consts") then
    return false
  end
  local r = game.reg
  local b, e, s_occ, hero = r[0], r[1], r[2], r[3]
  npc.slot_party, npc.town_lo, npc.town_hi = r[4], r[5], r[6]
  if not b or not e or e <= b or e - b > 2000 then
    return false
  end
  npc.lords = {}
  for tid = b, e - 1 do
    if lhs("troop_get_slot", tid, s_occ) == hero then
      npc.lords[#npc.lords + 1] = tid
    end
  end
  if #npc.lords == 0 then
    return false
  end
  run_script("remote_player_npc_rep_enable")
  npc.ready = true
  status("npc replication ready: " .. #npc.lords .. " lords, " .. tostring(game.reg[0]) .. " parties shown")
  return true
end

local function npc_party(tid)
  local p = lhs("troop_get_slot", tid, npc.slot_party)
  if p and p > 0 and cf("party_is_active", p) then
    return p
  end
  return nil
end

-- Troop stacks of a lord party, heroes left out (the lord himself and his
-- companions are the same troop on every client and must never be moved).
-- Order kept as in the party; "-" for none. Format: troop:count:wounded/...
local LORD_STACKS_MAX = 40
local function lord_stack_list(p)
  local n = lhs("party_get_num_companion_stacks", p) or 0
  local list = {}
  for i = 0, math.min(n, LORD_STACKS_MAX) - 1 do
    local tid = lhs("party_stack_get_troop_id", p, i)
    local sz = lhs("party_stack_get_size", p, i)
    if tid and sz and sz > 0 and not cf("troop_is_hero", tid) then
      list[#list + 1] = { tid, sz, lhs("party_stack_get_num_wounded", p, i) or 0 }
    end
  end
  return list
end

local function lord_stacks_str(p)
  local parts = {}
  for _, s in ipairs(lord_stack_list(p)) do
    parts[#parts + 1] = s[1] .. ":" .. s[2] .. ":" .. s[3]
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

-- Follower: make the lord's army equal to the owner's, as a difference
-- (add / remove / wound / heal per troop) so the party itself, its leader
-- and its AI stay untouched. Returns the number of changes.
local function lord_apply_stacks(p, stacks)
  local want, order = {}, {}
  if stacks ~= "-" then
    for tid, n, w in stacks:gmatch("(%d+):(%d+):(%d+)") do
      tid = tonumber(tid)
      want[tid] = { tonumber(n), tonumber(w) }
      order[#order + 1] = tid
    end
  end
  local have = {}
  for _, s in ipairs(lord_stack_list(p)) do
    have[s[1]] = { s[2], s[3] }
    if not want[s[1]] then
      order[#order + 1] = s[1]
    end
  end
  local changes = 0
  for _, tid in ipairs(order) do
    local w, h = want[tid] or { 0, 0 }, have[tid] or { 0, 0 }
    if w[1] > h[1] then
      pcall(game.party_add_members, p, tid, w[1] - h[1])
      changes = changes + 1
    elseif w[1] < h[1] then
      pcall(game.party_remove_members, p, tid, h[1] - w[1])
      changes = changes + 1
    end
    if w[1] > 0 then
      -- added members come in healthy; removals take healthy ones first
      local now_w = 0
      for _, s in ipairs(lord_stack_list(p)) do
        if s[1] == tid then
          now_w = now_w + s[3]
        end
      end
      if w[2] > now_w then
        pcall(game.party_wound_members, p, tid, w[2] - now_w)
        changes = changes + 1
      elseif w[2] < now_w and game.party_heal_members then
        pcall(game.party_heal_members, p, tid, now_w - w[2])
        changes = changes + 1
      end
    end
  end
  return changes
end
local function stacks_key(s)
  local parts = {}
  for part in s:gmatch("[^/]+") do
    if part ~= "-" then
      parts[#parts + 1] = part
    end
  end
  table.sort(parts)
  return table.concat(parts, "/")
end
_G.wor_lord_stacks_str = lord_stacks_str
_G.wor_npc_party = function(tid)
  return lhs("troop_get_slot", tid, npc.slot_party)
end
_G.wor_stackdiff = function()
  local _, _, body = (link.npc_in or ""):match("^NP|(-?%d+)|(-?%d+)|(.*)$")
  if not body then
    return "no table"
  end
  local out, n, rows = {}, 0, 0
  for row in body:gmatch("[^;]+") do
    local tid, stacks = row:match("^(-?%d+),[-%d]+,[-%d]+,[-%d]+,?([%d:/%-]*)$")
    tid = tonumber(tid)
    if tid and stacks ~= "" then
      rows = rows + 1
      local p = lhs("troop_get_slot", tid, npc.slot_party)
      if p and p > 0 then
        local here = lord_stacks_str(p)
        if stacks_key(here) ~= stacks_key(stacks) then
          n = n + 1
          if #out < 3 then
            out[#out + 1] = tid .. " want " .. stacks .. " have " .. here
          end
        end
      end
    end
  end
  return rows .. " rows, " .. n .. " differ; " .. table.concat(out, " | ")
end
_G.wor_npc_stack_fixes = function()
  return (npc.stack_fixes or 0) .. " spawned=" .. (npc.spawned or 0) .. " reaped=" .. (npc.reaped or 0)
end

-- Owner: read a few lords per frame; publish the table after each full pass.
local function npc_export()
  for _ = 1, NPC_PER_TICK do
    npc.scan = npc.scan + 1
    if npc.scan > #npc.lords then
      npc.scan = 0
      local parts = {}
      for i = 1, #npc.lords do
        local row = npc.cur[npc.lords[i]]
        if row then
          parts[#parts + 1] = row
        end
      end
      link.npc_out = "NP|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
      npc.exported = #parts
      return
    end
    local tid = npc.lords[npc.scan]
    local p = npc_party(tid)
    if p then
      pcall(game.party_get_position, 4, p)
      local x, y = lhs("position_get_x", 4), lhs("position_get_y", 4)
      local town = lhs("party_get_attached_to", p) or -1
      if town < npc.town_lo or town >= npc.town_hi then
        town = -1
      end
      if x and y then
        npc.cur[tid] = string.format("%d,%d,%d,%d,%s", tid, x, y, town, lord_stacks_str(p))
        npc.lord_of = npc.lord_of or {}
        npc.lord_of[p] = tid
      end
    else
      npc.cur[tid] = nil
    end
  end
end

-- Put a follower party where the owner has it: in its town, or on the map
-- with the walk / soft pull / teleport tiers. st collects the numbers.
local function npc_place(p, x, y, town, st, own_vx, own_vy, obj)
  local att = lhs("party_get_attached_to", p) or -1
  if town > 0 then
    -- In a town/castle: sit inside it like on the owner's map.
    if att ~= town then
      if att > 0 then
        pcall(game.party_detach, p)
      end
      pcall(game.party_attach_to_party, p, town, 0)
    end
    return
  end
  if att > 0 then
    pcall(game.party_detach, p)
  end
  pcall(game.party_get_position, 4, p)
  local px, py = lhs("position_get_x", 4), lhs("position_get_y", 4)
  if not px or not py then
    return
  end
  -- The row is already old when it gets here (owner scan + relay + slicing),
  -- so the party's speed is measured between rows and the position carried
  -- forward: compare against where the owner has it by now, and walk toward
  -- where it will be shortly (coop v110, CO.prever).
  local now = npc.now or 0
  st.prev = st.prev or {}
  local pv = st.prev[p]
  local vx, vy = 0, 0
  if pv and now > pv.t and now - pv.t < 3000 then
    vx, vy = (x - pv.x) / (now - pv.t), (y - pv.y) / (now - pv.t) -- fixed units per ms
    if math.abs(vx) > 10 or math.abs(vy) > 10 then
      vx, vy = 0, 0 -- a jump on the owner, not a walk
    end
  else
    pv = {}
    st.prev[p] = pv
  end
  pv.x, pv.y, pv.t = x, y, now
  if own_vx then
    vx, vy = own_vx, own_vy -- measured by the owner: no relay jitter in it
  end
  -- Smooth it: the owner's look-to-look speed jumps (frame steps). A sharp
  -- turn or a stop starts over.
  if pv.svx and (vx * pv.svx + vy * pv.svy) > 0 and (vx ~= 0 or vy ~= 0) then
    vx, vy = pv.svx * 0.7 + vx * 0.3, pv.svy * 0.7 + vy * 0.3
  end
  pv.svx, pv.svy = vx, vy
  -- Age of this row: what the hops reported, the wait in this client's
  -- queue, and the two file hand-overs (NPC_LATENCY_MS).
  local age = math.min(2000, (st.age0 or 0) + math.max(0, now - (st.line_t or now)) + NPC_LATENCY_MS)
  local ax, ay = math.floor(x + vx * (age + NPC_LEAD_MS) + 0.5), math.floor(y + vy * (age + NPC_LEAD_MS) + 0.5)
  x, y = math.floor(x + vx * age + 0.5), math.floor(y + vy * age + 0.5)
  local dx, dy = x - px, y - py
  local err = math.sqrt(dx * dx + dy * dy)
  st.err_sum = st.err_sum + err
  st.measured = st.measured + 1
  -- diagnosis (12.12.2026): along-track gap of moving parties (+ = behind)
  local sp = math.sqrt(vx * vx + vy * vy)
  if sp > 0 then
    st.al_sum = (st.al_sum or 0) + (dx * vx + dy * vy) / sp
    st.al_n = (st.al_n or 0) + 1
    st.sp_sum = (st.sp_sum or 0) + sp
    st.age_sum = (st.age_sum or 0) + (st.age0 or 0) + math.max(0, now - (st.line_t or now))
    st.age_q = (st.age_q or 0) + math.max(0, now - (st.line_t or now))
  elseif err > NPC_SOFT then
    st.still_far = (st.still_far or 0) + 1
  end
  if err > st.err_max then
    st.err_max = err
  end
  if NPC_DEBUG and err > NPC_SOFT and st.dbg and (st.dbg_n or 0) < 6 then
    st.dbg_n = (st.dbg_n or 0) + 1
    local ok, f = pcall(io.open, NPC_LOG, "a")
    if ok and f then
      f:write(string.format("   lag p=%d %s gap=%.2f v=%.0f,%.0f/s age=%dms\n", p, st.dbg, err / 1000, vx * 1000, vy * 1000, age))
      f:close()
    end
  end
  -- Speed match: what the copy walked by itself since the last row against
  -- what the owner's party did, over SPD.WIN_MS.
  local spd = math.sqrt(vx * vx + vy * vy)
  if pv.lx and now > pv.lt and now - pv.lt < 3000 then
    local ddt = now - pv.lt
    local mdx, mdy = px - pv.lx, py - pv.ly
    pv.wd = (pv.wd or 0) + math.sqrt(mdx * mdx + mdy * mdy)
    pv.wo = (pv.wo or 0) + spd * ddt
    pv.wt = (pv.wt or 0) + ddt
  else
    pv.wd, pv.wo, pv.wt = 0, 0, 0
  end
  if pv.wt >= SPD.WIN_MS then
    if pv.wo > 300 and spd > 0 then
      local along = (dx * vx + dy * vy) / spd
      local close = math.max(-0.5 * spd, math.min(0.5 * spd, along / SPD.CLOSE_MS))
      local want = pv.wo / pv.wt + close
      local have = pv.wd / pv.wt
      local ratio = have > 0.02 and want / have or 1.5
      ratio = math.max(0.6, math.min(1.6, ratio))
      local m = lhs("party_get_slot", p, SPD.SLOT) or 0
      if m < SPD.MIN then
        m = 100
      end
      m = math.max(SPD.MIN, math.min(SPD.MAX, math.floor(m * ratio + 0.5)))
      pcall(game.party_set_slot, p, SPD.SLOT, m)
      st.spd_n = (st.spd_n or 0) + 1
      st.spd_sum = (st.spd_sum or 0) + math.abs(ratio - 1)
    end
    pv.wd, pv.wo, pv.wt = 0, 0, 0
  end
  -- Same tiers as the other player's party: walk, soft pull, teleport.
  local lx, ly = px, py
  if err > NPC_TELE then
    pcall(game.position_set_x, 4, x)
    pcall(game.position_set_y, 4, y)
    pcall(game.party_set_position, p, 4)
    st.tele = st.tele + 1
    lx, ly = x, y
  elseif err > NPC_SOFT then
    lx, ly = math.floor(px + dx * 0.35 + 0.5), math.floor(py + dy * 0.35 + 0.5)
    pcall(game.position_set_x, 4, lx)
    pcall(game.position_set_y, 4, ly)
    pcall(game.party_set_position, p, 4)
    st.soft = st.soft + 1
  end
  pv.lx, pv.ly, pv.lt = lx, ly, now
  -- Follower: no decisions of its own, it walks to where the owner has it.
  pcall(game.position_set_x, 4, ax)
  pcall(game.position_set_y, 4, ay)
  pcall(game.party_set_ai_initiative, p, 0)
  pcall(game.party_set_ai_behavior, p, 6) -- ai_bhvr_travel_to_point
  pcall(game.party_set_ai_target_position, p, 4)
  -- travel_to_point leaves the AI object field as junk (a coordinate). The
  -- module still reads it as a party for some types (Diplomacy trigger 59,
  -- type 14 escorted caravans: "Invalid Party ID: 1138575832"). Give it the
  -- owner's real object when known, else the party itself; the point order
  -- ignores the field, so movement does not change.
  if not obj or obj < 0 then
    obj = p
  end
  if st.obj_set == nil then
    st.obj_set = {}
  end
  if st.obj_set[p] ~= obj then
    st.obj_set[p] = obj
    pcall(game.party_set_ai_object, p, obj)
  end
end


-- A lord the owner has on the map but this client has not (he respawned or
-- was released there): make his party with the game's own script, at the
-- nearest town; npc_place moves it and the stacks pass fills the army.
local LORD_SPAWN_MS = 500
local LORD_REAP_TABLES = 3 -- tables in a row without the lord before his party goes
local S_TROOP_PARTY, S_TROOP_PRISONER_OF = 10, 8

local function nearest_town(x, y)
  local best, bd = nil, nil
  for c = npc.town_lo, npc.town_hi - 1 do
    if cf("party_is_active", c) then
      pcall(game.party_get_position, 5, c)
      local cx, cy = lhs("position_get_x", 5), lhs("position_get_y", 5)
      if cx and cy then
        local d = (cx - x) * (cx - x) + (cy - y) * (cy - y)
        if not bd or d < bd then
          best, bd = c, d
        end
      end
    end
  end
  return best
end

local function lord_spawn(tid, x, y, town)
  local t = npc.now or now_ms()
  if t - (npc.spawn_at or -1e9) < LORD_SPAWN_MS then
    return nil
  end
  local no = game.script and game.script["create_kingdom_hero_party"]
  if not no then
    return nil
  end
  -- held prisoner here: let him go first, as the game does on release
  local jail = lhs("troop_get_slot", tid, S_TROOP_PRISONER_OF) or -1
  if jail == 0 then
    -- the player's own prisoner: not ours to take (battle results decide)
    return nil
  end
  npc.spawn_at = t
  if jail >= 0 then
    if cf("party_is_active", jail) then
      pcall(game.party_remove_prisoners, jail, tid, 1)
    end
    local rel = game.script["remove_troop_from_prison"]
    if rel then
      pcall(game.call_script, rel, tid)
    else
      pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, -1)
    end
  end
  local center = (town >= npc.town_lo and town < npc.town_hi) and town or nearest_town(x, y)
  if not center then
    return nil
  end
  local ok = pcall(game.call_script, no, tid, center)
  local p = npc_party(tid)
  npc.spawned = (npc.spawned or 0) + 1
  status("npc lord " .. tid .. " spawned at " .. center .. " party=" .. tostring(p) .. " ok=" .. tostring(ok)
    .. (jail >= 0 and (" (was prisoner of " .. jail .. ")") or ""))
  return p
end

-- A lord this client still has on the map but the owner has not (defeated,
-- taken prisoner there): remove his party. Only after several tables, and
-- never the party the player is meeting right now.
local function lord_reap(in_table)
  npc.absent = npc.absent or {}
  local n = 0
  for i = 1, #npc.lords do
    local tid = npc.lords[i]
    if in_table[tid] then
      npc.absent[tid] = nil
    else
      local p = npc_party(tid)
      if p then
        npc.absent[tid] = (npc.absent[tid] or 0) + 1
        if npc.absent[tid] >= LORD_REAP_TABLES and n < 2 and p ~= gv("g_encountered_party", -1) then
          n = n + 1
          local ok = pcall(game.remove_party, p)
          pcall(game.troop_set_slot, tid, S_TROOP_PARTY, -1)
          npc.follow[tid] = nil
          npc.absent[tid] = nil
          npc.reaped = (npc.reaped or 0) + 1
          status("npc lord " .. tid .. " party " .. p .. " removed (owner has none) ok=" .. tostring(ok))
        end
      else
        npc.absent[tid] = nil
      end
    end
  end
end

-- ---- Centers table (section 2 step 7) ----
-- The owner (world host) reports every center: owner faction, lord,
-- prosperity, village state and garrison (non-hero stacks), as
-- NC|epoch|age|c,fac,lord,pros,vstate,stacks;...  Followers no longer run
-- the triggers that change these (module_rp_quiet) and apply the owner's
-- values with the game's own scripts, so a captured castle changes hands on
-- every screen and is saved with the world (world_state.json).
local nc = { scan = 0, cur = {}, queue = {}, qi = 0, PER_TICK = 8, applied = 0, changes = 0, logged = 0,
  S_LORD = 7, S_PROSPERITY = 50, S_VILLAGE_STATE = 35, REPLAY_MS = 5000 }

function nc.row(c)
  return string.format("%d,%d,%d,%d,%d,%s", c,
    lhs("store_faction_of_party", c) or -1,
    lhs("party_get_slot", c, nc.S_LORD) or -1,
    lhs("party_get_slot", c, nc.S_PROSPERITY) or 0,
    lhs("party_get_slot", c, nc.S_VILLAGE_STATE) or 0,
    lord_stacks_str(c))
end

function nc.export()
  for _ = 1, nc.PER_TICK do
    local c = npc.town_lo + nc.scan
    if c >= npc.town_hi then
      nc.scan = 0
      local parts = {}
      for k = npc.town_lo, npc.town_hi - 1 do
        if nc.cur[k] then
          parts[#parts + 1] = nc.cur[k]
        end
      end
      link.nc_out = "NC|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
      return
    end
    nc.scan = nc.scan + 1
    if cf("party_is_active", c) then
      nc.cur[c] = nc.row(c)
    end
  end
end

function nc.call(name, ...)
  local no = game.script and game.script[name]
  return no and pcall(game.call_script, no, ...)
end

function nc.apply_one(c, fac, lord, pros, vst, stacks)
  if not cf("party_is_active", c) then
    return
  end
  nc.applied = nc.applied + 1
  local what = {}
  if fac >= 37 and fac <= 41 then      -- players' lands: only the owner's game calls it his
    lord = _G.wor_siege.lord(c)
  end
  if fac >= 0 and (lhs("store_faction_of_party", c) or -1) ~= fac then
    if not nc.call("give_center_to_faction", c, fac) then
      pcall(game.party_set_faction, c, fac)
    end
    what[#what + 1] = "faction " .. fac
  end
  if (lhs("party_get_slot", c, nc.S_LORD) or -1) ~= lord then
    -- troop 0 is the player: "no lord" (0 / -1) is written as is, never
    -- given through the script, or the center would go to this player.
    if not (lord > 0 and nc.call("give_center_to_lord", c, lord, 0)) then
      pcall(game.party_set_slot, c, nc.S_LORD, lord)
    end
    what[#what + 1] = "lord " .. lord
  end
  if (lhs("party_get_slot", c, nc.S_PROSPERITY) or 0) ~= pros then
    pcall(game.party_set_slot, c, nc.S_PROSPERITY, pros)
    nc.changes = nc.changes + 1
  end
  if (lhs("party_get_slot", c, nc.S_VILLAGE_STATE) or 0) ~= vst then
    if not nc.call("village_set_state", c, vst) then
      pcall(game.party_set_slot, c, nc.S_VILLAGE_STATE, vst)
    end
    what[#what + 1] = "village state " .. vst
  end
  if stacks ~= "" and _G.wor_siege.takes(c, stacks) and stacks_key(stacks) ~= stacks_key(lord_stacks_str(c)) then
    nc.changes = nc.changes + lord_apply_stacks(c, stacks)
  end
  if #what > 0 then
    nc.changes = nc.changes + #what
    nc.logged = nc.logged + 1
    if nc.logged <= 40 then
      status("center " .. c .. ": " .. table.concat(what, ", "))
    end
  end
end

function nc.apply()
  if link.nc_in_new and nc.qi >= #nc.queue then
    link.nc_in_new = false
    local body = (link.nc_in or ""):match("^NC|%-?%d+|%-?%d+|(.*)$")
    nc.queue, nc.qi = {}, 0
    if body then
      for row in body:gmatch("[^;]+") do
        local c, fac, lord, pros, vst, stacks = row:match("^(%d+),(-?%d+),(-?%d+),(-?%d+),(-?%d+),([%d:/%-]*)$")
        if c then
          nc.queue[#nc.queue + 1] = { tonumber(c), tonumber(fac), tonumber(lord), tonumber(pros), tonumber(vst), stacks }
        end
      end
    end
    nc.pass_at = now_ms()
  elseif not npc.mine and nc.qi >= #nc.queue and #nc.queue > 0 and now_ms() - (nc.pass_at or 0) >= nc.REPLAY_MS then
    -- followers only: on the owner the queue is the start seed, and replaying
    -- it rolled the world back every 5 s (12.12.2026)
    -- The table changes rarely; this client's own game may still move a
    -- value (a script run by an owner change, a weekly trigger), so the last
    -- table is applied again now and then.
    nc.qi, nc.pass_at = 0, now_ms()
  end
  for _ = 1, nc.PER_TICK do
    if nc.qi >= #nc.queue then
      return
    end
    nc.qi = nc.qi + 1
    local r = nc.queue[nc.qi]
    nc.apply_one(r[1], r[2], r[3], r[4], r[5], r[6])
  end
end
_G.wor_nc = nc

-- ---- Lord states (NL|epoch|age|tid,faction,prisoner_of;...) ----
-- Every lord, with or without a party: his faction and the party holding
-- him (-1 free). Followers change faction with the game's own script and
-- keep center prisons as the owner has them; a lord held by a moving party
-- on the owner is only let out of any center prison here (stand-ins have
-- other party ids). The player's own prisoners are left alone.
-- Lords taken prisoner by a player (12.12.2026). The world owner holds them
-- in its own main party (by[tid] = player slot) and lists them in NL as
-- prisoner_of -100 - slot; the holding player's game keeps them as its own
-- prisoners (mine[tid]) and reports when it lets one go (PLX). Native's
-- escape chance from the player (cf_check_hero_can_escape_from_player) is 70.
local lordcap = { by = {}, mine = {}, releasing = {}, ESCAPE_PCT = 70, check_at = 0 }

_G.wor_lordcap = lordcap

local nl = { queue = {}, qi = 0, PER_TICK = 16, applied = 0, changes = 0, logged = 0, REPLAY_MS = 5000 }

function nl.export()
  local parts = {}
  for i = 1, #npc.lords do
    local tid = npc.lords[i]
    local fac = lhs("store_troop_faction", tid) or -1
    -- 0 is no lord's faction: a failed read (12.12.2026: a wrong op name gave
    -- 0 for every lord and the followers moved all 126 lords to faction 0)
    local jail = lhs("troop_get_slot", tid, S_TROOP_PRISONER_OF) or -1
    if lordcap.by[tid] then
      if jail == 0 then
        jail = -100 - lordcap.by[tid]
      else
        lordcap.by[tid] = nil -- let go here (escaped): free for the player too
      end
    end
    parts[#parts + 1] = string.format("%d,%d,%d", tid, fac > 0 and fac or -1, jail)
  end
  link.nl_out = "NL|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
end

function nl.is_center(p)
  return p and p >= npc.town_lo and p < npc.town_hi
end

function nl.apply_one(tid, fac, jail)
  nl.applied = nl.applied + 1
  local what = {}
  if fac > 0 and (lhs("store_troop_faction", tid) or -1) ~= fac then
    if not nc.call("change_troop_faction", tid, fac) then
      pcall(game.troop_set_faction, tid, fac)
    end
    what[#what + 1] = "faction " .. fac
  end
  local here = lhs("troop_get_slot", tid, S_TROOP_PRISONER_OF) or -1
  local done = false
  if jail <= -100 then
    local s = -100 - jail
    local function take()
      if here > 0 and cf("party_is_active", here) then
        pcall(game.party_remove_prisoners, here, tid, 1)
      end
      -- A hero is in one party only: his beaten party may still be here
      -- (its removal comes with the next lord pass).
      local lp = npc_party(tid)
      if lp and cf("party_is_active", lp) then
        pcall(game.remove_party, lp)
        pcall(game.troop_set_slot, tid, S_TROOP_PARTY, -1)
      end
      pcall(game.party_add_prisoners, 0, tid, 1)
      if (lhs("party_count_prisoners_of_type", 0, tid) or 0) == 0 and not npc.mine
        and (lhs("party_get_free_prisoners_capacity", 0) or 0) <= 0 then
        -- No room: one common prisoner is let go for the lord.
        for i = (lhs("party_get_num_prisoner_stacks", 0) or 0) - 1, 0, -1 do
          local pt = lhs("party_prisoner_stack_get_troop_id", 0, i) or -1
          if pt >= 0 and not cf("troop_is_hero", pt) then
            pcall(game.party_remove_prisoners, 0, pt, 1)
            pcall(game.party_add_prisoners, 0, tid, 1)
            pcall(game.display_message, "[WoR] No room for more prisoners: one was let go to keep the lord.", 0xFFFFAAAA)
            break
          end
        end
      end
      local ok = (lhs("party_count_prisoners_of_type", 0, tid) or 0) > 0
      -- not placed (no room yet, e.g. before this player's save is back):
      -- stay unmarked so the next pass tries again
      pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, ok and 0 or -1)
      return ok
    end
    if npc.mine then
      -- the owner's seed (restart): hold him again for that player
      if here ~= 0 then
        take()
        what[#what + 1] = "held for player " .. s
      end
      lordcap.by[tid] = s
      done = true
    elseif s == gv("g_rp_local_slot", -1) then
      local rel = lordcap.releasing[tid]
      if here ~= 0 and not (rel and now_ms() - rel < 30000) then
        if take() then
          lordcap.mine[tid] = true
          what[#what + 1] = "our prisoner"
          pcall(game.display_message, "[WoR] A defeated lord is now your prisoner (troop " .. tid .. ").", 0xFF66FFCC)
        else
          what[#what + 1] = "our prisoner, not placed yet"
        end
      elseif here == 0 and (lhs("party_count_prisoners_of_type", 0, tid) or 0) > 0 then
        lordcap.mine[tid] = true
      end
      done = true
    else
      jail = -1 -- the other player's prisoner: no prison here
    end
  elseif lordcap.mine[tid] and here == 0 and not npc.mine then
    -- the world no longer has him as ours: he escaped
    lordcap.mine[tid] = nil
    pcall(game.party_remove_prisoners, 0, tid, 1)
    pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, -1)
    here = -1
    what[#what + 1] = "escaped from us"
    pcall(game.display_message, "[WoR] Your prisoner (troop " .. tid .. ") escaped.", 0xFFFFAAAA)
  end
  local want = nl.is_center(jail) and jail or -1
  if not done and here ~= want and here ~= 0 then
    if want >= 0 and npc_party(tid) then
      -- still leading a party here: the lord pass removes it first
    elseif nl.is_center(here) or want >= 0 or here > 0 then
      if here > 0 and cf("party_is_active", here) then
        pcall(game.party_remove_prisoners, here, tid, 1)
      end
      if want >= 0 then
        pcall(game.party_add_prisoners, want, tid, 1)
        pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, want)
        what[#what + 1] = "prisoner in " .. want
      else
        if not nc.call("remove_troop_from_prison", tid) then
          pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, -1)
        end
        what[#what + 1] = "released from " .. here
      end
    end
  end
  if #what > 0 then
    nl.changes = nl.changes + #what
    nl.logged = nl.logged + 1
    if nl.logged <= 40 then
      status("lord " .. tid .. ": " .. table.concat(what, ", "))
    end
  end
end

function nl.apply()
  if link.nl_in_new and nl.qi >= #nl.queue then
    link.nl_in_new = false
    local body = (link.nl_in or ""):match("^NL|%-?%d+|%-?%d+|(.*)$")
    nl.queue, nl.qi = {}, 0
    for tid, fac, jail in (body or ""):gmatch("(%d+),(-?%d+),(-?%d+)") do
      nl.queue[#nl.queue + 1] = { tonumber(tid), tonumber(fac), tonumber(jail) }
    end
    nl.pass_at = now_ms()
  elseif not npc.mine and nl.qi >= #nl.queue and #nl.queue > 0 and now_ms() - (nl.pass_at or 0) >= nl.REPLAY_MS then
    nl.qi, nl.pass_at = 0, now_ms()
  end
  for _ = 1, nl.PER_TICK do
    if nl.qi >= #nl.queue then
      return
    end
    nl.qi = nl.qi + 1
    local r = nl.queue[nl.qi]
    nl.apply_one(r[1], r[2], r[3])
  end
end
_G.wor_nl = nl

-- Kingdom relations (12.12.2026): war, peace and the diplomacy treaties are
-- decided by the world owner only (module_rp_quiet gates those scripts);
-- followers take the result. Pair rows a*100+b,relation, then for each slot
-- base (120 treaty days, 130, 140) a's slot for b and b's slot for a; the
-- module numbers them base + other - 14 (fac_player_supporters_faction).
-- Faction rows f,slot 98.
local nf = { FAC_LO = 14, FAC_HI = 20, BASES = { 120, 130, 140 }, S_WAR_AT = 98,
  queue = {}, qi = 0, applied = 0, changes = 0, logged = 0, REPLAY_MS = 5000 }

function nf.fslot(f, s)
  return lhs("faction_get_slot", f, s) or 0
end

function nf.pslot(base, other)
  return base + other - nf.FAC_LO
end

function nf.export()
  local parts = {}
  for a = nf.FAC_LO, nf.FAC_HI do
    parts[#parts + 1] = string.format("%d,%d", a, nf.fslot(a, nf.S_WAR_AT))
    for b = a + 1, nf.FAC_HI do
      local row = { a * 100 + b, lhs("store_relation", a, b) or 0 }
      for _, base in ipairs(nf.BASES) do
        row[#row + 1] = nf.fslot(a, nf.pslot(base, b))
        row[#row + 1] = nf.fslot(b, nf.pslot(base, a))
      end
      parts[#parts + 1] = table.concat(row, ",")
    end
  end
  link.nf_out = "NF|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
end

function nf.set(f, s, v, what)
  if nf.fslot(f, s) ~= v then
    pcall(game.faction_set_slot, f, s, v)
    what[#what + 1] = string.format("faction %d slot %d = %d", f, s, v)
  end
end

function nf.apply_one(row)
  nf.applied = nf.applied + 1
  local v = {}
  for n in row:gmatch("-?%d+") do
    v[#v + 1] = tonumber(n)
  end
  local what = {}
  if #v == 2 and v[1] >= nf.FAC_LO and v[1] <= nf.FAC_HI then
    nf.set(v[1], nf.S_WAR_AT, v[2], what)
  elseif #v == 2 + 2 * #nf.BASES then
    local a, b = math.floor(v[1] / 100), v[1] % 100
    if a < nf.FAC_LO or b > nf.FAC_HI or a >= b then
      return
    end
    if (lhs("store_relation", a, b) or 0) ~= v[2] then
      pcall(game.set_relation, a, b, v[2])
      what[#what + 1] = string.format("%d-%d relation %d", a, b, v[2])
    end
    for k, base in ipairs(nf.BASES) do
      nf.set(a, nf.pslot(base, b), v[1 + 2 * k], what)
      nf.set(b, nf.pslot(base, a), v[2 + 2 * k], what)
    end
  end
  if #what > 0 then
    nf.changes = nf.changes + #what
    nf.logged = nf.logged + 1
    if nf.logged <= 40 then
      status("diplomacy: " .. table.concat(what, ", "))
    end
  end
end

-- The table is small (7 factions, 21 pairs): one pass per tick.
function nf.apply()
  if link.nf_in_new then
    link.nf_in_new = false
    local body = (link.nf_in or ""):match("^NF|%-?%d+|%-?%d+|(.*)$")
    nf.queue, nf.qi = {}, 0
    for row in (body or ""):gmatch("[^;]+") do
      nf.queue[#nf.queue + 1] = row
    end
    nf.pass_at = now_ms()
  elseif not npc.mine and #nf.queue > 0 and now_ms() - (nf.pass_at or 0) >= nf.REPLAY_MS then
    nf.qi, nf.pass_at = 0, now_ms()
  end
  while nf.qi < #nf.queue do
    nf.qi = nf.qi + 1
    nf.apply_one(nf.queue[nf.qi])
  end
end
_G.wor_nf = nf

local function npc_apply_one(tid, x, y, town, stacks)
  local p = npc_party(tid) or lord_spawn(tid, x, y, town)
  if not p then
    npc.missing = npc.missing + 1
    return
  end
  npc.applied = npc.applied + 1
  npc_place(p, x, y, town, npc)
  npc.follow[tid] = true
  -- Compared with the local army every pass (order-free): the follower's own
  -- game may change it too (a local fight, recruiting) while the owner's
  -- row stays the same.
  if stacks and stacks ~= "" and stacks_key(stacks) ~= stacks_key(lord_stacks_str(p)) then
    do
      local n = lord_apply_stacks(p, stacks)
      if n > 0 then
        npc.stack_fixes = (npc.stack_fixes or 0) + n
      end
    end
  end
end

local function npc_apply()
  if link.npc_in_new and npc.qi >= #npc.queue then
    link.npc_in_new = false
    local _, age, body = (link.npc_in or ""):match("^NP|(-?%d+)|(-?%d+)|(.*)$")
    npc.queue, npc.qi = {}, 0
    npc.age0, npc.line_t = tonumber(age) or 0, link.npc_in_t or 0
    if body then
      local in_table = {}
      -- row: tid,x,y,town[,stacks]  (stacks since 12.12.2026, may be absent)
      for row in body:gmatch("[^;]+") do
        local tid, x, y, town, stacks = row:match("^(-?%d+),(-?%d+),(-?%d+),(-?%d+),?([%d:/%-]*)$")
        if tid then
          npc.queue[#npc.queue + 1] = { tonumber(tid), tonumber(x), tonumber(y), tonumber(town), stacks }
          in_table[tonumber(tid)] = true
        end
      end
      -- a half-empty table is a broken one, not a massacre
      if #npc.queue * 2 >= #npc.lords then
        lord_reap(in_table)
      end
    end
  end
  for _ = 1, NPC_PER_TICK do
    if npc.qi >= #npc.queue then
      return
    end
    npc.qi = npc.qi + 1
    local row = npc.queue[npc.qi]
    npc_apply_one(row[1], row[2], row[3], row[4], row[5])
  end
end

-- Hand the lords back to the game's own AI when this client becomes owner.
local function npc_release()
  for tid in pairs(npc.follow) do
    local p = npc_party(tid)
    if p then
      pcall(game.party_set_ai_initiative, p, 100)
    end
  end
  npc.follow = {}
  sv("g_recalculate_ais", 1)
end

-- ---- The other map parties: caravans, bandits, villagers, ... (NQ table) ----
-- These have no leader that is the same on every client, so the owner gives
-- each one a network id (nid = server epoch * 10000 + counter; the epoch comes
-- from the server, so two owners can never hand out the same id). A follower
-- keeps a stand-in party per nid, spawned from the same template, and hides
-- the parties its own game spawned. The owner's AI order travels with each
-- row and is put back when a follower becomes the owner.
-- Row: nid,tpl,fac,type,x,y,town,bhvr,objkind,objid,tx,ty,vx,vy,s4,s5,s123,s126,stacks
--   vx,vy: speed measured by the owner, fixed units per second
--   s4,s5,s123,s126: the party slots the module's own scripts steer these
--   parties by (AI state, AI object, home center, 126; see
--   create_village_farmer_party). -1 where the value is not a fixed party.
-- A village remembers its farmer party in slot 122 and makes a new one when
-- that party is gone, so a follower points the village at the stand-in.
local NQ_SLOT_VILLAGE_FARMER = 122
local NQ_TYPE_FARMER = 15
local NQ_TYPE_LAIR = 18
local NQ_GAP_MS = 500 -- a pause of the map tick this long was a menu, dialog or battle
--   objkind 0 none, 1 fixed party (town...), 2 lord (troop id), 3 nid,
--           4 the owner's player, 5 the other player
local NQ_PER_TICK = 20
local NQ_STACKS_EVERY = 16
local NQ_DISCOVER_EVERY = 20 -- passes between full scans for new parties
local nq = {
  ready = false, spe = 245, tpl_skip = {}, s_rep = 401, s_type = 0, t_lord = 13, t_rp = 19,
  ids = nil, i = 0, pass = 0, first_pass = false, hide_new = false, discover = true, vel = {},
  slots = {}, have_table = false, castle_lo = 0,
  nid_of = {}, pid_of = {}, counter = 0, cur = {}, seen = {}, stacks = {}, info = {},
  queue = {}, qi = 0, table_nids = nil,
  exported = 0, adopted = 0, hidden = 0, applied = 0, spawned = 0, removed = 0, missing = 0,
  err_sum = 0, err_max = 0, tele = 0, soft = 0, measured = 0,
  alive = {}, gen = 0,
}

-- Parties that exist in this frame (rebuilt every tick in npc_tick). An
-- operation on a party that was removed since a list was made is a script
-- error on screen, and there is no operation that tests an id quietly.
local function nq_alive(p)
  -- The id list is built once and scanned over several ticks; a party removed
  -- in between gave "Invalid Party ID" (12.12.2026), so ask the engine too.
  return p ~= nil and nq.alive[p] == nq.gen and cf("party_is_active", p)
end

-- For the scan. A party the game just made is disabled until it is adopted
-- (script remote_player_hide_map_npcs) and a disabled party reads inactive, so
-- nq_alive turned every new caravan, farmer and bandit away and a new world
-- stayed empty (29.12.2026). The engine's list leaves out removed parties only.
local function nq_exists(p)
  if nq_alive(p) then
    return true
  end
  if p == nil or nq.alive[p] ~= nq.gen then
    return false
  end
  for q in game.partiesIt() do
    if q == p then
      return true
    end
  end
  return false
end

local function nq_init()
  -- remote_player_npc_consts ran in npc_init; the registers are read once.
  if not run_script("remote_player_npc_consts") then
    return false
  end
  local r = game.reg
  nq.spe = r[7] or 245
  nq.tpl_skip = { [r[8] or -1] = true, [r[9] or -1] = true }
  nq.s_rep, nq.s_type, nq.t_lord, nq.t_rp = r[10] or 401, r[11] or 0, r[12] or 13, r[13] or 19
  nq.castle_lo = r[14] or 0
  -- Bandit lairs stay each client's own: the module keeps them hidden until
  -- found and remembers them in a slot of the bandit template, so a stand-in
  -- left that slot pointing at a removed party (script errors, 11.12.2026).
  for tpl = r[15] or 0, (r[16] or 0) - 1 do
    local lair = lhs("party_template_get_slot", tpl, 3) or 0
    if lair > 0 then
      nq.tpl_skip[lair] = true
    end
  end
  nq.ready = true
  return true
end

local function nq_script_party(name, p)
  sv("g_rp_nq_party", p)
  return run_script(name)
end

local function nq_stacks(p)
  local n = lhs("party_get_num_companion_stacks", p) or 0
  local parts = {}
  for i = 0, math.min(n, 12) - 1 do
    local tid = lhs("party_stack_get_troop_id", p, i)
    local sz = lhs("party_stack_get_size", p, i)
    if tid and sz and sz > 0 then
      parts[#parts + 1] = tid .. ":" .. sz
    end
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

-- Orders that have an object party (travel to / patrol / attack / avoid /
-- negotiate / in town / escort). For the others the engine reports whatever
-- is in that field, which is not a party id.
local NQ_OBJ_BHVR = { [1] = true, [3] = true, [4] = true, [5] = true, [7] = true, [8] = true, [10] = true }

local function nq_obj_out(p, bhvr)
  if not NQ_OBJ_BHVR[bhvr] then
    return 0, 0
  end
  local o = lhs("get_party_ai_object", p)
  if not o or o < 0 then
    return 0, 0
  end
  if o == 0 then
    return 4, link.me or 0
  end
  local who = oth.slot_of(o)
  if who then
    return 5, who
  end
  if o <= nq.spe then
    return 1, o
  end
  if nq.nid_of[o] then
    return 3, nq.nid_of[o]
  end
  -- Only ids known to exist: an operation on any other number is a script error.
  if npc.lord_of and npc.lord_of[o] then
    return 2, npc.lord_of[o]
  end
  return 0, 0
end

local function nq_obj_in(kind, id)
  if kind == 1 then
    return id
  elseif kind == 2 then
    return npc_party(id)
  elseif kind == 3 then
    local p = nq.pid_of[id]
    return nq_alive(p) and p or nil
  elseif kind == 4 then
    return oth.party_of(id) -- the owner's own player
  elseif kind == 5 then
    return id == link.me and 0 or oth.party_of(id)
  end
  return nil
end

-- One party of the local scan. Owner: publish it. Follower: hide strangers.
local function nq_scan_one(p, owner)
  if not nq_exists(p) then
    return -- removed since the id list was made
  end
  if p <= nq.spe then
    return
  end
  local ty = lhs("party_get_slot", p, nq.s_type) or 0
  if ty == nq.t_lord or ty == nq.t_rp or ty == NQ_TYPE_LAIR then
    return
  end
  local tpl = lhs("party_get_template_id", p) or -1
  -- Template 0 is "none": parties made by hand, nothing a follower could spawn.
  if tpl <= 0 or nq.tpl_skip[tpl] then
    return
  end
  local st = lhs("party_get_slot", p, nq.s_rep) or 0
  if st ~= 1 then
    -- A party of this client's own game, not part of the shared world.
    local adopt
    if not owner then
      adopt = false
    elseif nq.first_pass and st ~= 3 then
      -- Taking over: with a world to continue, own parties go; the first
      -- owner of an empty world publishes its own.
      adopt = not nq.hide_new
    else
      adopt = true -- spawned by the game while this client owns the world
    end
    if adopt then
      nq_script_party("remote_player_npc_show_party", p)
      nq.adopted = nq.adopted + 1
    elseif st == 3 then
      return -- this player's own (quest) party: stays as it is
    elseif not owner and nq.swept and nq.gap_pass and nq.pass - nq.gap_pass <= 1 then
      -- New right after a menu or dialog: made for this player there (quest
      -- target, spy, runaway serfs...). Map triggers do not run in menus.
      nq_script_party("remote_player_npc_keep_party", p)
      nq.kept = (nq.kept or 0) + 1
      status("npc: party " .. p .. " (template " .. tpl .. ") appeared in a menu or dialog, kept as this player's own")
      return
    else
      -- Removed only once there is a world to replace it.
      if owner or nq.have_table then
        nq_script_party("remote_player_npc_drop_party", p)
        nq.alive[p] = nil
        nq.hidden = nq.hidden + 1
      end
      return
    end
  end
  if not owner or not cf("party_is_active", p) then
    return
  end
  local nid = nq.nid_of[p]
  if not nid then
    nq.counter = nq.counter + 1
    nid = npc.epoch * 10000 + nq.counter
    nq.nid_of[p], nq.pid_of[nid] = nid, p
  end
  pcall(game.party_get_position, 4, p)
  local x, y = lhs("position_get_x", 4), lhs("position_get_y", 4)
  if not x or not y then
    return
  end
  local town = lhs("party_get_attached_to", p) or -1
  if town < npc.town_lo or town >= npc.town_hi then
    town = -1
  end
  local bhvr = lhs("get_party_ai_behavior", p) or 0
  local ok, oid = nq_obj_out(p, bhvr)
  local tx, ty2 = x, y
  if pcall(game.party_get_ai_target_position, 5, p) then
    tx, ty2 = lhs("position_get_x", 5) or x, lhs("position_get_y", 5) or y
  end
  if not nq.stacks[nid] or nq.pass % NQ_STACKS_EVERY == 0 then
    nq.stacks[nid] = nq_stacks(p)
    local function fixed(slot)
      local v = lhs("party_get_slot", p, slot) or -1
      return (v > 0 and v <= nq.spe) and v or -1
    end
    nq.slots[nid] = string.format("%d,%d,%d,%d", lhs("party_get_slot", p, 4) or 0, fixed(5), fixed(123), fixed(126))
  end
  -- Speed between two looks at this party, for the followers' prediction.
  local now = npc.now or 0
  local v = nq.vel[nid]
  local vx, vy = 0, 0
  if v and now > v.t then
    vx, vy = (x - v.x) * 1000 / (now - v.t), (y - v.y) * 1000 / (now - v.t)
    if math.abs(vx) > 10000 or math.abs(vy) > 10000 then
      vx, vy = 0, 0 -- a jump, not a walk
    end
  else
    v = {}
    nq.vel[nid] = v
  end
  v.x, v.y, v.t = x, y, now
  nq.cur[nid] = string.format("%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%s,%s", nid, tpl,
    lhs("store_faction_of_party", p) or 0, ty, x, y, town, bhvr, ok, oid, tx, ty2, vx, vy, nq.slots[nid], nq.stacks[nid])
  nq.seen[nid] = nq.pass
end

local function nq_scan(owner)
  if not nq.ids then
    nq.ids, nq.i = {}, 0
    nq.discover = not owner or nq.first_pass or nq.pass % NQ_DISCOVER_EVERY == 0
    if nq.discover then
      for p in game.partiesIt() do
        if type(p) == "number" then
          nq.ids[#nq.ids + 1] = p
        end
      end
    else
      -- Between full scans only the published parties are read, so a row is
      -- about a tenth of a second old when the table is built.
      for p in pairs(nq.nid_of) do
        nq.ids[#nq.ids + 1] = p
      end
    end
  end
  for _ = 1, NQ_PER_TICK do
    nq.i = nq.i + 1
    if nq.i > #nq.ids then
      nq.ids = nil
      if owner then
        local parts = {}
        for nid, row in pairs(nq.cur) do
          if nq.seen[nid] == nq.pass then
            parts[#parts + 1] = row
          else
            -- Gone here (destroyed, merged): it leaves the table.
            local p = nq.pid_of[nid]
            nq.cur[nid], nq.seen[nid], nq.stacks[nid], nq.pid_of[nid], nq.vel[nid] = nil, nil, nil, nil, nil
            nq.slots[nid] = nil
            if p then
              nq.nid_of[p] = nil
            end
          end
        end
        link.nq_out = "NQ|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
        link.nq_fresh = true
        nq.exported = #parts
        nq.hide_new, nq.first_pass = false, false -- takeover rules: first pass only
      end
      -- The first full follower pass with a table clears this game's own
      -- world; only after it can a new party be told from an old one.
      if not owner and nq.have_table and nq.discover then
        nq.swept = true
      end
      nq.pass = nq.pass + 1
      return
    end
    nq_scan_one(nq.ids[nq.i], owner)
  end
end

local function nq_apply_stacks(p, nid, stacks)
  local info = nq.info[nid]
  if info.stacks == stacks or stacks == "-" then
    return
  end
  info.stacks = stacks
  pcall(game.party_clear, p)
  for tid, n in stacks:gmatch("(%d+):(%d+)") do
    pcall(game.party_add_members, p, tonumber(tid), tonumber(n))
  end
end

local function nq_apply_one(row)
  local nid, tpl, fac, ty, x, y, town = row[1], row[2], row[3], row[4], row[5], row[6], row[7]
  local p = nq.pid_of[nid]
  if p and not nq_alive(p) then
    nq.nid_of[p], nq.pid_of[nid], p = nil, nil, nil
  end
  if not p then
    sv("g_rp_nq_tpl", tpl)
    sv("g_rp_nq_x", x)
    sv("g_rp_nq_y", y)
    sv("g_rp_nq_fac", fac)
    sv("g_rp_nq_type", ty)
    pcall(function()
      game.reg[0] = -1
    end)
    run_script("remote_player_npc_proxy_spawn")
    p = game.reg[0]
    -- The template check guards against a stale register after a failed call.
    if not p or p <= nq.spe or lhs("party_get_template_id", p) ~= tpl then
      nq.missing = nq.missing + 1
      return
    end
    nq.pid_of[nid], nq.nid_of[p] = p, nid
    nq.info[nid] = {}
    if nq.obj_set then
      nq.obj_set[p] = nil -- engine reuses party ids: a new stand-in needs its object set
    end
    nq.alive[p] = nq.gen
    nq.spawned = nq.spawned + 1
  end
  nq.applied = nq.applied + 1
  local info = nq.info[nid] or {}
  nq.info[nid] = info
  info.bhvr, info.ok, info.oid, info.tx, info.ty = row[8], row[9], row[10], row[11], row[12]
  nq_apply_stacks(p, nid, row[19])
  local sig = row[15] .. "," .. row[16] .. "," .. row[17] .. "," .. row[18]
  if info.slots ~= sig then
    info.slots = sig
    pcall(game.party_set_slot, p, 4, row[15])
    for i, slot in ipairs({ 5, 123, 126 }) do
      if row[15 + i] > 0 then
        pcall(game.party_set_slot, p, slot, row[15 + i])
      end
    end
  end
  if ty == NQ_TYPE_FARMER and row[17] > 0 and info.home ~= row[17] then
    info.home = row[17]
    pcall(game.party_set_slot, row[17], NQ_SLOT_VILLAGE_FARMER, p)
  end
  nq.dbg = NPC_DEBUG and string.format("nid=%d tpl=%d type=%d bhvr=%d obj=%d/%d", nid, tpl, ty, row[8], row[9], row[10])
  local obj = NQ_OBJ_BHVR[info.bhvr or 0] and nq_obj_in(info.ok or 0, info.oid or 0) or nil
  npc_place(p, x, y, town, nq, row[13] / 1000, row[14] / 1000, obj)
end

local function nq_apply()
  if link.nq_in_new and nq.qi >= #nq.queue then
    link.nq_in_new = false
    local _, age, body = (link.nq_in or ""):match("^NQ|(-?%d+)|(-?%d+)|(.*)$")
    nq.queue, nq.qi, nq.table_nids = {}, 0, {}
    nq.age0, nq.line_t = tonumber(age) or 0, link.nq_in_t or 0
    if body then
      for rowtext in body:gmatch("[^;]+") do
        local row, n = {}, 0
        for field in rowtext:gmatch("[^,]+") do
          n = n + 1
          row[n] = n < 19 and tonumber(field) or field
        end
        local whole = n == 19
        for i = 1, 18 do
          whole = whole and row[i] ~= nil
        end
        if whole then -- a row of another shape (older client) is skipped
          nq.queue[#nq.queue + 1] = row
          nq.table_nids[row[1]] = true
        end
      end
    end
  end
  for _ = 1, NQ_PER_TICK do
    if nq.qi >= #nq.queue then
      break
    end
    nq.qi = nq.qi + 1
    nq_apply_one(nq.queue[nq.qi])
  end
  -- Whole table applied: stand-ins the owner no longer has are removed.
  if nq.table_nids and nq.qi >= #nq.queue and #nq.queue > 0 then
    for nid, p in pairs(nq.pid_of) do
      if not nq.table_nids[nid] then
        if nq_alive(p) then
          nq_script_party("remote_player_npc_proxy_remove", p)
        end
        nq.alive[p] = nil
        nq.pid_of[nid], nq.nid_of[p], nq.info[nid] = nil, nil, nil
        nq.removed = nq.removed + 1
      end
    end
    nq.table_nids = nil
    nq.have_table = true -- from here on this client's own spawns are dropped
  end
end

-- This client became the owner: its stand-ins become the real parties and
-- get back the AI order the old owner last reported for them.
local function nq_release()
  local n = 0
  for nid, p in pairs(nq.pid_of) do
    local info = nq.info[nid]
    if info and info.bhvr and nq_alive(p) then
      -- An object only for the orders that use one (travel to / patrol /
      -- attack / avoid / negotiate / in town / escort); elsewhere the engine
      -- reports 0, which is also the player's party id.
      local o = NQ_OBJ_BHVR[info.bhvr] and nq_obj_in(info.ok or 0, info.oid or 0) or nil
      pcall(game.party_set_ai_initiative, p, 100)
      pcall(game.party_set_ai_behavior, p, info.bhvr)
      if o and o >= 0 then
        pcall(game.party_set_ai_object, p, o)
      end
      pcall(game.party_get_position, 5, p)
      pcall(game.position_set_x, 5, info.tx)
      pcall(game.position_set_y, 5, info.ty)
      pcall(game.party_set_ai_target_position, p, 5)
      n = n + 1
    end
    nq.stacks[nid] = info and info.stacks or nil
  end
  -- Ids handed out from now on carry the new epoch, so they cannot clash.
  nq.counter, nq.cur, nq.seen, nq.ids, nq.vel = 0, {}, {}, nil, {}
  -- Check for the log: villages whose farmer party is alive here. A low
  -- number next to many farmer stand-ins means the village trigger will
  -- spawn duplicates.
  local farms = 0
  for v = nq.castle_lo, npc.town_hi - 1 do
    local fp = lhs("party_get_slot", v, NQ_SLOT_VILLAGE_FARMER) or 0
    if fp > 0 and nq_alive(fp) and cf("party_is_active", fp) then
      farms = farms + 1
    end
  end
  nq.farms = farms
  return n
end

local function npc_tick(t)
  if not link.up or not link.own_epoch or link.own_epoch <= 0 then
    return
  end
  if not npc.ready and not npc_init(t) then
    return
  end
  if not nq.ready and not nq_init() then
    return
  end
  if nq.last_t and t - nq.last_t > NQ_GAP_MS then
    nq.gap_pass = nq.pass
  end
  nq.last_t = t
  nq.gen = nq.gen + 1
  for p in game.partiesIt() do
    nq.alive[p] = nq.gen
  end
  pcall(game.set_fixed_point_multiplier, 1000)
  npc.now = t
  local me = link.me
  if not me then
    return -- the server has not said yet who this is
  end
  if link.own_epoch ~= npc.epoch then
    npc.epoch = link.own_epoch
    npc.mine = link.own_slot == me
    npc.scan, npc.cur = 0, {}
    nc.scan, nc.cur = 0, {}
    link.npc_out, link.nc_out, link.nl_out, link.nf_out, link.nt_out = nil, nil, nil, nil, nil
    link.nq_out, link.nq_fresh = nil, false
    nq.ids = nil
    status("npc owner epoch " .. npc.epoch .. ": " .. (npc.mine and "I simulate the lords" or ("following slot " .. tostring(link.own_slot))))
    -- The module's world triggers (bandit/farmer/caravan spawns, party AI,
    -- sieges, raids) run only on the owner; see module_rp_quiet.
    sv("g_rp_world_sim", npc.mine and 1 or 0)
    if npc.mine then
      -- A seed table from the previous owner may arrive in the next moments;
      -- it is applied before the lords are handed back to the game's AI.
      npc.release_at = t + 800
    end
  end
  if npc.mine then
    npc_apply() -- only ever the seed from the previous owner
    nq_apply()
    nc.apply()
    nl.apply()
    nf.apply()
    _G.wor_nt.apply()
    if npc.release_at and t >= npc.release_at and npc.qi >= #npc.queue and nq.qi >= #nq.queue
        and nc.qi >= #nc.queue and not link.nc_in_new and nl.qi >= #nl.queue and not link.nl_in_new
        and not link.nf_in_new and not link.nt_in_new
        and not link.nq_in_new then
      npc.release_at = nil
      npc_release()
      -- With a world already running (server table or stand-ins here), the
      -- parties this client's own game spawned stay hidden; a first owner
      -- adopts them instead.
      nq.hide_new = (link.own_held or 0) > 0 or next(nq.pid_of) ~= nil
      nq.first_pass = true
      status("npc takeover: " .. nq_release() .. " stand-ins got their AI order back, own parties "
        .. (nq.hide_new and "removed" or "published") .. ", villages with a live farmer party: " .. tostring(nq.farms))
    end
    if not npc.release_at then
      npc_export()
      nq_scan(true)
      nc.export()
      if t - (nl.export_at or 0) >= 1000 then
        nl.export_at = t
        nl.export()
        nf.export()
        _G.wor_nt.export()
      end
    end
  else
    npc_apply()
    nq_apply()
    nc.apply()
    nl.apply()
    nf.apply()
    _G.wor_nt.apply()
    nq_scan(false)
  end
  if t - npc.log_t >= 2000 or t < npc.log_t then
    npc.log_t = t
    local ok, f = pcall(io.open, NPC_LOG, "a")
    if ok and f then
      if npc.mine then
        f:write(string.format("%s OWNER epoch=%d exported=%d\n", os.date("%H:%M:%S"), npc.epoch, npc.exported))
      else
        f:write(string.format("%s FOLLOW epoch=%d applied=%d missing=%d gap_avg=%.2f gap_max=%.2f soft=%d teleport=%d\n",
          os.date("%H:%M:%S"), npc.epoch, npc.applied, npc.missing,
          npc.measured > 0 and npc.err_sum / npc.measured / 1000 or 0, npc.err_max / 1000, npc.soft, npc.tele))
      end
      if npc.mine then
        f:write(string.format("%s OWNER others exported=%d adopted=%d dropped=%d\n", os.date("%H:%M:%S"),
          nq.exported, nq.adopted, nq.hidden))
      else
        f:write(string.format("%s FOLLOW others applied=%d spawned=%d removed=%d missing=%d dropped=%d gap_avg=%.2f gap_max=%.2f soft=%d teleport=%d moving=%d along=%.2f speed=%.2f/s still_far=%d raw_age=%d queue=%d speed_fixes=%d speed_dev=%.2f\n",
          os.date("%H:%M:%S"), nq.applied, nq.spawned, nq.removed, nq.missing, nq.hidden,
          nq.measured > 0 and nq.err_sum / nq.measured / 1000 or 0, nq.err_max / 1000, nq.soft, nq.tele,
          nq.al_n or 0, (nq.al_n or 0) > 0 and nq.al_sum / nq.al_n / 1000 or 0,
          (nq.al_n or 0) > 0 and nq.sp_sum / nq.al_n or 0, nq.still_far or 0,
          (nq.al_n or 0) > 0 and nq.age_sum / nq.al_n or 0, (nq.al_n or 0) > 0 and nq.age_q / nq.al_n or 0,
          nq.spd_n or 0, (nq.spd_n or 0) > 0 and nq.spd_sum / nq.spd_n or 0))
        nq.al_sum, nq.al_n, nq.sp_sum, nq.still_far, nq.age_sum, nq.age_q = 0, 0, 0, 0, 0, 0
        nq.spd_n, nq.spd_sum = 0, 0
      end
      f:close()
    end
    npc.applied, npc.missing, npc.err_sum, npc.err_max, npc.tele, npc.soft, npc.measured = 0, 0, 0, 0, 0, 0, 0
    nq.adopted, nq.hidden, nq.applied, nq.spawned, nq.removed, nq.missing = 0, 0, 0, 0, 0, 0
    nq.err_sum, nq.err_max, nq.tele, nq.soft, nq.measured = 0, 0, 0, 0, 0
    nq.dbg_n = 0
  end
end

-- ---- Speed-up block (coop main.lua:3237) ----
-- Ctrl+Space runs the campaign clock fast on one client only, which pulls the
-- two worlds apart. While the keys are held the module opens a menu (a menu
-- stops the world) and the server is told.
local KEY_SPACE, KEY_LCTRL, KEY_RCTRL = 0x39, 0x1d, 0x9d
local speed = { told = -100000, checked = false }

local function speed_tick(t)
  local okS, sp = pcall(game.key_is_down, KEY_SPACE)
  local ok1, c1 = pcall(game.key_is_down, KEY_LCTRL)
  local ok2, c2 = pcall(game.key_is_down, KEY_RCTRL)
  if not speed.checked then
    speed.checked = true
    status("speed-up watch: keys readable=" .. tostring(okS and ok1 and ok2) .. " space=" .. tostring(sp) .. " ctrl=" .. tostring(c1))
  end
  local held = okS and sp == true and ((ok1 and c1 == true) or (ok2 and c2 == true))
  if oth.test_speedup then
    held = true
  end
  if not held then
    return
  end
  if t - speed.told >= 3000 or t < speed.told then
    speed.told = t
    status("speed-up blocked")
    link_send_event("SPEEDUP", "blocked")
    link_write(t) -- the menu below stops this tick, so hand the event over now
  end
  run_script("remote_player_block_speedup")
end

local function link_tick()
  local t = now_ms()
  if not link.me and gv("g_rp_local_slot", -1) == 100 then
    link.me = 100 -- the world host: its number is in its module, not in the login
  end
  if t < link.last_in or t < link.last_out then
    link.last_in, link.last_out, link.last_clock = -1000, -1000, -100000  -- timer restarted
  end
  if t - link.last_in >= LINK_IN_MS then
    link.last_in = t
    link_read(t)
  end
  if link.up and not link.hello then
    link.hello = true
    link_send_event("HELLO", "lua")
  end
  if t - link.last_out >= LINK_OUT_MS then
    link.last_out = t
    link_write(t)
  end
  if oth.walk then
    oth.walk_tick(t)
  end
  corr_tick(t)
  npc_tick(t)
  _G.wor_quest.tick()            -- first: a companion who is away is not brought back
  _G.wor_nt.tick()
  speed_tick(t)
end

-- Off the world map (town/village/camp/invite menus, message boxes) the
-- engine runs no OnWorldTrigger, so without this the link stood still: server
-- events (BOX, DUEL ...) waited until the player left the menu and lua_age
-- grew without bound. Called from the native frame hook. Only the link I/O
-- runs here; map work (other party, NPCs, correction, speed) waits for the map.
local world_started = false
local function link_io_tick()
  if not world_started then
    return -- startup screens: no player party yet ("Invalid Party ID: 0")
  end
  local t = now_ms()
  if t < link.last_in or t < link.last_out then
    link.last_in, link.last_out, link.last_clock = -1000, -1000, -100000
  end
  if t - link.last_in >= LINK_IN_MS then
    link.last_in = t
    link_read(t, true)
  end
  if t - link.last_out >= LINK_OUT_MS then
    link.last_out = t
    link_write(t)
  end
  _G.wor_nt.tick()
end

-- Diagnostic: report the other player's party and the battle marker to the
-- server log (fixed read-only report, nothing is executed from the data).
link_on("DBG", function()
  local function info(p)
    if not p or p <= 0 then
      return "none"
    end
    pcall(game.set_fixed_point_multiplier, 1000)
    pcall(game.party_get_position, 3, p)
    local fac = lhs("store_faction_of_party", p)
    return string.format("id=%d active=%s pos=%s,%s fac=%s bhvr=%s obj=%s opp=%s n=%s",
      p, tostring(cf("party_is_active", p)), tostring(lhs("position_get_x", 3)), tostring(lhs("position_get_y", 3)),
      tostring(fac), tostring(lhs("get_party_ai_behavior", p)), tostring(lhs("get_party_ai_object", p)),
      tostring(lhs("party_get_battle_opponent", p)), tostring(lhs("party_get_num_companions", p)))
  end
  local g, m = gv("g_rp_other_party", -1), gv("g_rp_battle_marker", -1)
  local rel = "?"
  if g > 0 and m > 0 then
    rel = tostring(lhs("store_relation", lhs("store_faction_of_party", g), lhs("store_faction_of_party", m)))
  end
  link_send_event("DBG", "ghost " .. info(g) .. " ; marker " .. info(m) .. " ; rel=" .. rel
    .. " state=" .. tostring(gv("g_rp_other_state", -1)) .. " hidden=" .. tostring(gv("g_rp_other_hidden", -1)))
end)

-- Server text for the message log (test / admin announcements).
link_on("MSG", function(data)
  game.display_message(tostring(data))
  if _G.wor_panel_note then
    _G.wor_panel_note(data)
  end
end)

function game.OnGameLoad()
  -- Runs during "Loading setting data": no party exists yet, so party ops
  -- here raised "Invalid Party ID: 0". The first OnWorldTrigger dumps.
  status("OnGameLoad armed=" .. tostring(armed))
  oth.reset()
  link.my_name = nil
end

-- World host (number 100, module LitdumSrcW, runs on the server machine): no
-- player. It always simulates the world (the link server makes it the NPC
-- owner) and its clock is the world clock. Its own party waits attached to a
-- town (attached parties cannot be attacked) and rests, so map time runs on
-- its own; any menu or dialog the game opens is closed back to the map.
local HOST_SLOT = 100
local host = { checked = false, on = false, attached = false, last_hours = -1,
  hours_at = 0, rest_at = -1e9, rest_n = 0, log_at = 0 }
local HOST_REST_HOURS = 24 * 30
local HOST_REST_SPEED = 1
local HOST_STALL_MS = 15000
-- 12.12.2026: Litdum pulls every party onto the player's pace by measuring how
-- far the player's own party went in 0.25 h ($g_litdum_speed_dist). The host's
-- party never moves, so there no party was pulled and all walked at native
-- speed (~2.4x the player; the user saw them fast). A guessed distance (750)
-- was in the wrong unit and drove them to the cap. Now: no feedback on the
-- host, every party gets the player's own multiplier (42% of native).
local HOST_PARTY_MULT = 42
local HOST_MULT_EVERY_MS = 5000

local function is_host()
  if not host.checked then
    local slot = gv("g_rp_local_slot", -1)
    if slot == nil or slot < 0 then
      return false
    end
    host.checked = true
    host.on = slot == HOST_SLOT
    status("world host mode=" .. tostring(host.on) .. " slot=" .. tostring(slot))
  end
  return host.on
end
_G.wor_is_host = function()
  return host.checked and host.on
end

local function host_tick()
  local t = now_ms()
  if not host.attached then
    local town = gv("g_starting_town", -1)
    if town and town > 0 then
      local ok = pcall(game.party_attach_to_party, 0, town)
      host.attached = ok
      status("world host: party attached to town " .. tostring(town) .. " ok=" .. tostring(ok))
    end
  end
  if gv("g_litdum_speed_dist", 0) ~= 0 then
    sv("g_litdum_speed_dist", 0) -- Litdum's feedback loop stays off here
  end
  if t - (host.mult_at or -1e9) >= HOST_MULT_EVERY_MS then
    host.mult_at = t
    for p in game.partiesIt() do
      if p ~= 0 and (lhs("party_get_slot", p, 1001) or 0) ~= HOST_PARTY_MULT then
        pcall(game.party_set_slot, p, 1001, HOST_PARTY_MULT)
      end
    end
  end
  local hours = lhs("store_current_hours") or 0
  if hours ~= host.last_hours then
    host.last_hours, host.hours_at = hours, t
  end
  -- Clock stopped (rest ended or never started): rest again. One game hour
  -- takes a few real seconds, so only a long stall means the rest is over;
  -- re-issuing a running rest stacks its speed (12.12.2026: 15 -> 100 h/min).
  if t - host.hours_at > HOST_STALL_MS and t - host.rest_at > HOST_STALL_MS then
    host.rest_at = t
    host.rest_n = host.rest_n + 1
    local ok, err = pcall(game.rest_for_hours, HOST_REST_HOURS, HOST_REST_SPEED, 0)
    status("world host: rest #" .. host.rest_n .. " at hour " .. hours .. " ok=" .. tostring(ok) .. " " .. tostring(err or ""))
  end
  if t - host.log_at > 60000 then
    host.log_at = t
    status("world host: hour " .. hours .. " owner=" .. tostring(link.own_slot))
  end
end

-- World clock from the server (CLK|hours): forward only, as soon as we are
-- more than CLOCK_LAG_HOURS behind. Done here, not in the module script, so
-- the routine catch-up of a waiting player prints nothing; big jumps
-- (joining, host restart) say so once.
local CLOCK_LAG_HOURS = 1
local CLOCK_NOTE_HOURS = 24
local clock = { at = -1e9 }
local function clock_sync()
  local world = link.world_hours
  if not world or world <= 0 then
    return
  end
  -- Captivity (12.12.2026): Native counts the hours on this game's clock,
  -- which stands still in the menus and runs fast while resting, so the
  -- captivity ended at once (+101 h catch-up; then +25 h of rest in 5 s).
  -- Once the wilderness check is armed (menu 160) the hours left are counted
  -- on the world clock: the check is held off until the world gets there.
  if gv("g_player_is_captive", 0) == 1 and gv("auto_menu", -1) == 160 then
    local here = lhs("store_current_hours") or 0
    if not clock.cap then
      local left = math.max(1, gv("g_check_autos_at_hour", 0) - here)
      clock.cap = world + left
      clock.cap_rest = true
      status("captivity: " .. left .. " h, until world hour " .. clock.cap)
    end
    if world < clock.cap then
      if gv("g_check_autos_at_hour", 0) < here + 500 then
        sv("g_check_autos_at_hour", here + 1000)
      end
    elseif gv("g_check_autos_at_hour", 0) > here then
      sv("g_check_autos_at_hour", here)
      status("captivity: world hour " .. world .. " reached, check now")
    end
  elseif clock.cap and gv("g_player_is_captive", 0) ~= 1 then
    clock.cap = nil
  end
  local t = now_ms()
  if t - clock.at < 1000 then
    return
  end
  clock.at = t
  local here = lhs("store_current_hours") or 0
  local behind = world - here
  if is_host() and behind < CLOCK_NOTE_HOURS then
    -- 12.12.2026: the world host owns the clock. Only the start-up catch-up
    -- to the saved world hour (a day or more) is taken; its small catch-ups
    -- to a server clock a moment ahead were +15 h jumps every ~25 s, the
    -- whole map lurched and every follower with it.
    if behind >= 2 and t - (clock.host_note or 0) > 60000 then
      clock.host_note = t
      status("world host: server clock " .. world .. " is " .. behind .. " h ahead, ignored")
    end
    return
  end
  if behind > CLOCK_LAG_HOURS then
    local ok = pcall(game.set_campaign_time, world * 100000)
    if behind >= CLOCK_NOTE_HOURS then
      status("clock: +" .. behind .. "h to world hour " .. world .. " ok=" .. tostring(ok))
      pcall(game.display_message, "[WoR] World time: day " .. (math.floor(world / 24) + 1) .. ".")
    end
  end
  if clock.cap_rest then
    -- the catch-up also ends Native's captivity rest: sit out the rest
    clock.cap_rest = nil
    -- at the map's own pace (Native's rest runs the local clock fast)
    pcall(game.rest_for_hours, 1000, 1, 0)
  end
end

-- ---- Player state on the server (section 2 step 6) ----
-- The server keeps each player's position, gold and army. When this game
-- starts it answers our HELLO with PRESTORE (that state, or "none"); it is
-- applied once the starter kit is in, and only then do we start sending our
-- own state (PSAVE), so a fresh game never overwrites the saved one.
-- trade: the number of the last swap this game has taken over (trade.py). A
-- report with an older number than the server's is not kept there.
local pstate = { pending = nil, done = false, trade = 0, started_at = nil, save_at = 0, last = nil, SAVE_MS = 10000, POS = 9, S_REL = 22, S_RENOWN = 7,
  NEW_RENOWN = 2500 }      -- what a new player has (START_RENOWN in audit.py)
link_on("PRESTORE", function(data)
  if not pstate.done then
    pstate.pending = data
  end
end)

-- The server refused what this game last reported (audit.py): go back to the
-- last state it accepted. Applied on the next map tick.
link_on("PFIX", function(data)
  pstate.fix, pstate.fix_text = data, nil
end)

function pstate.exists(name)
  local ok, f = pcall(io.open, name, "r")
  if ok and f then
    f:close()
    return true
  end
  return false
end

-- Inventory of the player troop (slots 0-9 are the equipment):
-- slot:item:modifier:amount/... ("-" empty)
function pstate.inv_str()
  local parts = {}
  for i = 0, (lhs("troop_get_inventory_capacity", 0) or 0) - 1 do
    local it = lhs("troop_get_inventory_slot", 0, i) or -1
    if it >= 0 then
      parts[#parts + 1] = string.format("%d:%d:%d:%d", i, it, lhs("troop_get_inventory_slot_modifier", 0, i) or 0,
        -- food of a fresh character can read below zero after the jump to world time
        math.max(0, lhs("troop_inventory_slot_get_item_amount", 0, i) or 0))
    end
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

-- Companions (hero stacks of the main party except the player himself).
function pstate.heroes()
  local list = {}
  for i = 0, (lhs("party_get_num_companion_stacks", 0) or 0) - 1 do
    local tid = lhs("party_stack_get_troop_id", 0, i)
    if tid and tid > 0 and cf("troop_is_hero", tid) then
      list[#list + 1] = tid
    end
  end
  return list
end

-- The player's relation with each lord (troop slot 22, this client's own
-- player): tid:value/... for the non-zero ones.
function pstate.rel_str()
  local parts = {}
  for i = 1, #npc.lords do
    local v = lhs("troop_get_slot", npc.lords[i], pstate.S_REL) or 0
    if v ~= 0 then
      parts[#parts + 1] = npc.lords[i] .. ":" .. v
    end
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

-- Prisoners (12.12.2026): "tid:n/..." or "-".
function pstate.pris_str()
  local parts = {}
  for i = 0, (lhs("party_get_num_prisoner_stacks", 0) or 0) - 1 do
    local tid = lhs("party_prisoner_stack_get_troop_id", 0, i) or -1
    local n = lhs("party_prisoner_stack_get_size", 0, i) or 0
    -- captured lords come back from the world (NL), not from this save
    if tid >= 0 and n > 0 and not cf("troop_is_hero", tid) then
      parts[#parts + 1] = tid .. ":" .. n
    end
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

function pstate.apply_pris(pris)
  for i = (lhs("party_get_num_prisoner_stacks", 0) or 0) - 1, 0, -1 do
    local tid = lhs("party_prisoner_stack_get_troop_id", 0, i) or -1
    local n = lhs("party_prisoner_stack_get_size", 0, i) or 0
    if tid >= 0 and n > 0 and not cf("troop_is_hero", tid) then
      pcall(game.party_remove_prisoners, 0, tid, n)
    end
  end
  local k = 0
  for tid, n in tostring(pris):gmatch("(%d+):(%d+)") do
    pcall(game.party_add_prisoners, 0, tonumber(tid), tonumber(n))
    k = k + tonumber(n)
  end
  return "prisoners " .. k
end

-- Characters (12.12.2026): the player and companions keep their experience,
-- attributes, skills, weapon skills and unspent points across restarts:
-- "tid:xp:attr pts:skill pts:wpn pts:a,a,a,a:s,...(42):p,...(7)" joined by "~".
pstate.N_ATTR, pstate.N_SKILL, pstate.N_PROF = 4, 42, 7
function pstate.chars_str()
  local out = {}
  local list = { 0 }
  for _, tid in ipairs(pstate.heroes()) do
    list[#list + 1] = tid
  end
  for _, tid in ipairs(list) do
    local a, s, w = {}, {}, {}
    for i = 0, pstate.N_ATTR - 1 do
      a[#a + 1] = lhs("store_attribute_level", tid, i) or 0
    end
    for i = 0, pstate.N_SKILL - 1 do
      s[#s + 1] = lhs("store_skill_level", i, tid) or 0
    end
    for i = 0, pstate.N_PROF - 1 do
      w[#w + 1] = lhs("store_proficiency_level", tid, i) or 0
    end
    out[#out + 1] = string.format("%d:%d:%d:%d:%d:%s:%s:%s", tid, lhs("troop_get_xp", tid) or 0,
      lhs("troop_get_attribute_points", tid) or 0, lhs("troop_get_skill_points", tid) or 0,
      lhs("troop_get_proficiency_points", tid) or 0,
      table.concat(a, ","), table.concat(s, ","), table.concat(w, ","))
  end
  return table.concat(out, "~")
end

function pstate.apply_chars(chars)
  local n = 0
  for tid, xp, ap, sp, pp, a, s, w in tostring(chars):gmatch("(%d+):(%d+):(%d+):(%d+):(%d+):([%d,]+):([%d,]+):([%d,]+)") do
    tid, xp = tonumber(tid), tonumber(xp)
    local have = lhs("troop_get_xp", tid) or 0
    if xp > have then
      pcall(game.add_xp_to_troop, xp - have, tid)
    end
    local i = 0
    for v in a:gmatch("%d+") do
      pcall(game.troop_set_attribute, tid, i, tonumber(v))
      i = i + 1
    end
    i = 0
    for v in s:gmatch("%d+") do
      pcall(game.troop_set_skill, tid, i, tonumber(v))
      i = i + 1
    end
    i = 0
    for v in w:gmatch("%d+") do
      pcall(game.troop_set_proficiency, tid, i, tonumber(v))
      i = i + 1
    end
    pcall(game.troop_set_attribute_points, tid, tonumber(ap))
    pcall(game.troop_set_skill_points, tid, tonumber(sp))
    pcall(game.troop_set_proficiency_points, tid, tonumber(pp))
    n = n + 1
  end
  return "characters " .. n
end

-- Soldier experience per stack (toward upgrades): "tid:xp/...".
function pstate.sxp_str()
  local parts = {}
  for i = 0, (lhs("party_get_num_companion_stacks", 0) or 0) - 1 do
    local tid = lhs("party_stack_get_troop_id", 0, i) or -1
    if tid > 0 and not cf("troop_is_hero", tid) then
      parts[#parts + 1] = tid .. ":" .. (lhs("party_stack_get_experience", 0, i) or 0)
    end
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

function pstate.apply_sxp(sxp)
  local want = {}
  for tid, xp in tostring(sxp):gmatch("(%d+):(%d+)") do
    want[tonumber(tid)] = tonumber(xp)
  end
  local n = 0
  for i = 0, (lhs("party_get_num_companion_stacks", 0) or 0) - 1 do
    local tid = lhs("party_stack_get_troop_id", 0, i) or -1
    local have = lhs("party_stack_get_experience", 0, i) or 0
    if want[tid] and want[tid] > have then
      pcall(game.party_add_xp_to_stack, 0, i, want[tid] - have)
      n = n + 1
    end
  end
  return "soldier xp " .. n
end

function pstate.set_renown(n)
  pcall(game.troop_set_slot, 0, pstate.S_RENOWN, tonumber(n or "") or pstate.NEW_RENOWN)
end

function pstate.read()
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.party_get_position, pstate.POS, 0)
  local x, y = lhs("position_get_x", pstate.POS), lhs("position_get_y", pstate.POS)
  local h = pstate.heroes()
  return string.format("%d|%d|%d|%s|%s|%s|%s|%s|%s|%s|%d|%d", x or 0, y or 0, lhs("store_troop_gold", 0) or 0, lord_stacks_str(0),
    pstate.inv_str(), #h > 0 and table.concat(h, "/") or "-", npc.ready and pstate.rel_str() or "?", pstate.pris_str(),
    pstate.chars_str(), pstate.sxp_str(), pstate.trade, math.max(0, lhs("troop_get_slot", 0, pstate.S_RENOWN) or 0))
end

function pstate.apply_more(inv, heroes, rel)
  local out = {}
  if inv and inv ~= "" then
    for i = 0, (lhs("troop_get_inventory_capacity", 0) or 0) - 1 do
      pcall(game.troop_set_inventory_slot, 0, i, -1)
    end
    local n = 0
    for i, it, imod, amt in inv:gmatch("(%d+):(%d+):(%d+):(%d+)") do
      i, it, imod, amt = tonumber(i), tonumber(it), tonumber(imod), tonumber(amt)
      pcall(game.troop_set_inventory_slot, 0, i, it)
      pcall(game.troop_set_inventory_slot_modifier, 0, i, imod)
      if amt > 0 then
        pcall(game.troop_inventory_slot_set_item_amount, 0, i, amt)
      end
      n = n + 1
    end
    out[#out + 1] = "items " .. n
  end
  if heroes and heroes ~= "" then
    local want, have = {}, {}
    for tid in heroes:gmatch("%d+") do
      want[tonumber(tid)] = true
    end
    for _, tid in ipairs(pstate.heroes()) do
      have[tid] = true
      if not want[tid] then
        pcall(game.party_remove_members, 0, tid, 1)
        _G.wor_nt.leave(tid)
      end
    end
    local added = 0
    for tid in pairs(want) do
      if not have[tid] then
        pcall(game.party_add_members, 0, tid, 1)
        added = added + 1
      end
      _G.wor_nt.join(tid)
    end
    out[#out + 1] = "companions +" .. added
  end
  if rel and rel ~= "" and rel ~= "?" and npc.ready then
    local want = {}
    for tid, v in rel:gmatch("(%d+):(-?%d+)") do
      want[tonumber(tid)] = tonumber(v)
    end
    local n = 0
    for i = 1, #npc.lords do
      local tid = npc.lords[i]
      local v = want[tid] or 0
      if (lhs("troop_get_slot", tid, pstate.S_REL) or 0) ~= v then
        pcall(game.troop_set_slot, tid, pstate.S_REL, v)
        n = n + 1
      end
    end
    out[#out + 1] = "relations " .. n
  end
  return table.concat(out, ", ")
end

function pstate.apply(data)
  -- x|y|gold|stacks[|inventory|companions|relations] (the last three since 12.12.2026 evening)
  local x, y, gold, stacks, more = data:match("^(-?%d+)|(-?%d+)|(-?%d+)|([%d:/%-]*)(.*)$")
  if not x then
    return "bad data " .. data:sub(1, 60)
  end
  x, y, gold = tonumber(x), tonumber(y), tonumber(gold)
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.position_set_x, pstate.POS, x)
  pcall(game.position_set_y, pstate.POS, y)
  pcall(game.party_set_position, 0, pstate.POS)
  local have = lhs("store_troop_gold", 0) or 0
  if gold > have then
    pcall(game.troop_add_gold, 0, gold - have)
  elseif gold < have then
    pcall(game.troop_remove_gold, 0, have - gold)
  end
  local n = lord_apply_stacks(0, stacks)
  local inv, heroes, rel, tail = (more or ""):match("^|([^|]*)|([^|]*)|([^|]*)(.*)$")
  local extra = inv and pstate.apply_more(inv, heroes, rel) or "no inventory data"
  -- Restored before the prisoners: the prisoner limit depends on a skill.
  local pris, chars, sxp, trade, renown = (tail or ""):match("^|([^|]*)|?([^|]*)|?([^|]*)|?(%d*)|?(%d*)$")
  pstate.set_renown(renown)      -- a state from before 0.13 has none
  pstate.trade = tonumber(trade or "") or 0
  if chars and chars ~= "" then
    extra = extra .. ", " .. pstate.apply_chars(chars)
  end
  if sxp and sxp ~= "" then
    extra = extra .. ", " .. pstate.apply_sxp(sxp)
  end
  if pris then
    extra = extra .. ", " .. pstate.apply_pris(pris)
  end
  return string.format("pos %d,%d gold %d->%d army %d changes, %s", x, y, have, gold, n, extra)
end

function pstate.tick()
  local t = now_ms()
  pstate.started_at = pstate.started_at or t
  if not pstate.done then
    if not pstate.pending or t - pstate.started_at < 3000 then
      return
    end
    -- the starter kit (gold, army) goes in first, or it would add on top
    if pstate.exists(CHAR_FILE) and not pstate.exists("kit_applied.txt") and t - pstate.started_at < 15000 then
      return
    end
    -- relations are per lord: wait for the lord list (a few seconds at most)
    if not npc.ready and t - pstate.started_at < 20000 then
      return
    end
    if pstate.pending ~= "none" then
      status("player state restored from the server: " .. pstate.apply(pstate.pending))
      pcall(game.display_message, "[WoR] Your position, gold and army were restored from the server.")
    else
      pstate.set_renown()
      status("player state: none on the server (new player)")
    end
    pstate.done, pstate.pending, pstate.save_at = true, nil, t
    return
  end
  if pstate.fix then
    status("player state put back by the server: " .. pstate.apply(pstate.fix))
    if pstate.fix_text then
      pcall(game.display_message, pstate.fix_text, 0xFF66FFCC)
    else
      pcall(game.display_message, "[WoR] The server refused your last change and put your state back.", 0xFFFF6666)
    end
    pstate.fix, pstate.fix_text, pstate.last = nil, nil, nil
    pstate.save_at = t - pstate.SAVE_MS      -- report it at once
    return
  end
  if t - pstate.save_at >= pstate.SAVE_MS then
    pstate.save_at = t
    local s = npc.ready and pstate.read() or nil
    if s and s ~= pstate.last then
      pstate.last = s
      link_send_event("PSAVE", s)
    end
  end
end

-- PvE against world parties (12.12.2026). With a world owner every lord,
-- caravan and bandit a player meets is a stand-in, so a battle fought on the
-- player's own client only changed the stand-in and the next table put it
-- back. Now the encounter menu ("send troops") sets $g_rp_pve_mode and goes
-- back to the map; the player's Lua names the world party to the server
-- (PVE), the server adds the army it stored for the player and asks the
-- world owner (PVQ). The owner fights it out with the real party and real
-- troop levels, applies the enemy's losses there and returns the player's
-- (PVR): only killed soldiers leave the army, wounded ones stay wounded.
local pve = { KILL_PCT = 35, ROUNDS = 40, waiting = nil, seeded = false }

function pve.is_lord(tid)
  for i = 1, #npc.lords do
    if npc.lords[i] == tid then
      return true
    end
  end
  return false
end

-- Player side: the menu asked for a fight against $g_rp_pve_party.
function pve.tick()
  local mode = gv("g_rp_pve_mode", 0)
  if mode <= 0 then
    return
  end
  sv("g_rp_pve_mode", 0)
  local p = gv("g_rp_pve_party", -1)
  local kind, id
  if p > 0 and cf("party_is_active", p) then
    local lead = lhs("party_stack_get_troop_id", p, 0) or -1
    if _G.wor_siege.walled(p) then
      kind, id = "C", p
    elseif lead > 0 and pve.is_lord(lead) and npc_party(lead) == p then
      kind, id = "L", lead
    elseif nq.nid_of[p] then
      kind, id = "Q", nq.nid_of[p]
    end
  end
  if not kind then
    pcall(game.display_message, "[WoR] That party is not part of the shared world; nothing happened.", 0xFFFFAAAA)
    status("pve: party " .. tostring(p) .. " is not a world party")
    return
  end
  if pve.waiting and now_ms() - pve.waiting < (mode == 1 and 60000 or 15000) then
    pcall(game.display_message, "[WoR] Your last battle is still being decided.", 0xFFFFAAAA)
    return
  end
  pve.waiting = now_ms()
  pve.target = p
  link_send_event("PVE", mode .. "|" .. kind .. "|" .. id)
  status("pve: request mode " .. mode .. " against " .. kind .. " " .. id .. " (party " .. p .. ")")
  pcall(game.display_message, mode == 1 and "[WoR] Preparing the battle..."
    or "[WoR] Your troops attack. The world server decides the battle...", 0xFF66FFCC)
end

function pve.parse(s)
  local list = {}
  for tid, n, w in tostring(s or ""):gmatch("(%d+):(%d+):?(%d*)") do
    tid, n, w = tonumber(tid), tonumber(n), tonumber(w) or 0
    if n - w > 0 then
      list[#list + 1] = { tid = tid, n = n - w, lvl = lhs("store_character_level", tid) or 1, k = 0, w = 0 }
    end
  end
  return list
end

function pve.alive(list)
  local n, pw = 0, 0
  for _, s in ipairs(list) do
    n = n + s.n
    pw = pw + s.n * (s.lvl + 10)
  end
  return n, pw
end

-- One casualty on a random healthy soldier of the list.
function pve.hit(list, n_alive)
  local r = math.random(1, n_alive)
  for _, s in ipairs(list) do
    if r <= s.n then
      s.n = s.n - 1
      if math.random(1, 100) <= pve.KILL_PCT then
        s.k = s.k + 1
      else
        s.w = s.w + 1
      end
      return
    end
    r = r - s.n
  end
end

function pve.str(list, field)
  local parts = {}
  for _, s in ipairs(list) do
    if s[field] > 0 then
      parts[#parts + 1] = s.tid .. ":" .. s[field]
    end
  end
  return table.concat(parts, "/")
end

function pve.sum(list, field)
  local n = 0
  for _, s in ipairs(list) do
    n = n + s[field]
  end
  return n
end

-- World owner: "req|slot|mode|kind|id|player stacks".
link_on("PVQ", function(data)
  local req, slot, mode, kind, id, stacks = tostring(data):match("^([^|]*)|(%d+)|(%d+)|(%a)|(%d+)|(.*)$")
  local function reply(winner, pl, en, defeated, note)
    link_send_event("PVR", table.concat({ req or "?", slot or "-1", winner,
      pl and pve.str(pl, "k") or "", pl and pve.str(pl, "w") or "",
      en and pve.sum(en, "k") or 0, en and pve.sum(en, "w") or 0, defeated and 1 or 0, note or "",
      en and pve.str(en, "k") or "", en and pve.str(en, "w") or "", pve.capt_note or "" }, "|"))
    pve.capt_note = nil
  end
  if not npc.mine then
    reply("X", nil, nil, false, "this instance does not own the world")
    return
  end
  id = tonumber(id)
  local p = kind == "L" and npc_party(id) or (kind == "C" and id or nq.pid_of[id])
  if not p or not cf("party_is_active", p) then
    reply("X", nil, nil, false, "the party is gone")
    return
  end
  if mode == "1" then
    -- Attack: the fight runs on the battle server; it needs the real army.
    local parts = {}
    for _, s in ipairs(kind == "C" and _G.wor_siege.stacks(p) or lord_stack_list(p)) do
      if s[2] - s[3] > 0 then
        parts[#parts + 1] = s[1] .. ":" .. (s[2] - s[3])
      end
    end
    link_send_event("PVS", table.concat({ req, slot, kind, id, table.concat(parts, "/") }, "|"))
    status("pve " .. tostring(req) .. ": army of " .. kind .. " " .. id .. " (party " .. p .. ") sent for a battle-server fight")
    return
  end
  if not pve.seeded then
    pve.seeded = true
    math.randomseed(os.time())
  end
  local pl = pve.parse(stacks)
  local en = {}
  local walls = kind == "C" and 1.5 or 1          -- behind walls each counts for more
  for _, s in ipairs(kind == "C" and _G.wor_siege.stacks(p) or lord_stack_list(p)) do
    if s[2] - s[3] > 0 then
      en[#en + 1] = { tid = s[1], n = s[2] - s[3], lvl = lhs("store_character_level", s[1]) or 1, k = 0, w = 0 }
    end
  end
  local rounds = 0
  while rounds < pve.ROUNDS do
    local na, pa = pve.alive(pl)
    local ne, pe = pve.alive(en)
    pe = pe * walls
    if na == 0 or ne == 0 then
      break
    end
    rounds = rounds + 1
    -- Each side takes casualties in proportion to the other side's strength.
    local on_en = math.min(ne, math.floor(ne * 0.15 * pa / pe * (0.6 + math.random() * 0.8) + math.random()))
    local on_pl = math.min(na, math.floor(na * 0.15 * pe / pa * (0.6 + math.random() * 0.8) + math.random()))
    for _ = 1, on_en do
      pve.hit(en, pve.alive(en))
    end
    for _ = 1, on_pl do
      pve.hit(pl, pve.alive(pl))
    end
  end
  local na, pa = pve.alive(pl)
  local ne, pe = pve.alive(en)
  local winner = (ne == 0 and na > 0) and "P" or ((na == 0 and ne > 0) and "E" or (pa >= pe and "P" or "E"))
  for _, s in ipairs(en) do
    -- The winner takes the enemy's wounded as prisoners: they leave the party.
    local gone = s.k + ((winner == "P") and s.w or 0)
    if kind == "C" then
      _G.wor_siege.lose(p, s.tid, gone)
      _G.wor_siege.lose(p, s.tid, winner ~= "P" and s.w or 0, true)
    else
      if gone > 0 then
        pcall(game.party_remove_members, p, s.tid, gone)
      end
      if s.w > 0 and winner ~= "P" then
        pcall(game.party_wound_members, p, s.tid, s.w)
      end
    end
  end
  local defeated = winner == "P" and ne == 0
  if defeated and kind == "C" then
    pve.capt_note = _G.wor_siege.take(p, tonumber(slot))
  elseif defeated then
    -- Routed: the party leaves the map (a lord's own AI raises a new one).
    pcall(game.remove_party, p)
    if kind == "L" then
      pcall(game.troop_set_slot, id, S_TROOP_PARTY, -1)
      pve.capt_note = lordcap.decide(id, tonumber(slot))
    end
  end
  status(string.format("pve %s: slot %s vs %s %d (party %d) rounds %d winner %s, player killed %d wounded %d, enemy killed %d wounded %d%s",
    tostring(req), tostring(slot), kind, id, p, rounds, winner, pve.sum(pl, "k"), pve.sum(pl, "w"),
    pve.sum(en, "k"), pve.sum(en, "w"), defeated and ", party routed" or ""))
  reply(winner, pl, en, defeated, "")
end)

-- World owner: a routed lord escapes or is taken by the player.
function lordcap.decide(tid, slot)
  if not pve.seeded then
    pve.seeded = true
    math.randomseed(os.time())
  end
  if math.random(100) <= lordcap.ESCAPE_PCT then
    status("lord " .. tid .. " escaped after the defeat")
    return "E" .. tid
  end
  pcall(game.party_add_prisoners, 0, tid, 1)
  pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, 0)
  lordcap.by[tid] = slot
  status("lord " .. tid .. " taken prisoner by player slot " .. tostring(slot))
  return "C" .. tid
end

-- World owner: "slot|tid" -- that player let his prisoner go.
link_on("PLX", function(data)
  local slot, tid = tostring(data):match("^(%d+)|(%d+)$")
  slot, tid = tonumber(slot), tonumber(tid)
  if not tid or not npc.mine or lordcap.by[tid] ~= slot then
    status("lord release from slot " .. tostring(slot) .. " for " .. tostring(tid) .. " ignored")
    return
  end
  lordcap.by[tid] = nil
  pcall(game.party_remove_prisoners, 0, tid, 1)
  if not nc.call("remove_troop_from_prison", tid) then
    pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, -1)
  end
  status("lord " .. tid .. " released by player slot " .. slot)
end)

-- Player: a captured lord that left our prisoners (ransom, release, our
-- own defeat) is reported so the world lets him go.
function lordcap.check()
  local t = now_ms()
  if t - lordcap.check_at < 2000 then
    return
  end
  lordcap.check_at = t
  for tid in pairs(lordcap.mine) do
    if (lhs("troop_get_slot", tid, S_TROOP_PRISONER_OF) or -1) ~= 0
      or (lhs("party_count_prisoners_of_type", 0, tid) or 0) == 0 then
      lordcap.mine[tid] = nil
      lordcap.releasing[tid] = t
      link_send_event("PLX", tostring(tid))
      status("our prisoner lord " .. tid .. " is gone: told the world")
    end
  end
end

-- Player beaten on the battle server (12.12.2026): Native's own defeat, then
-- captivity in the wilderness with the winning party (menus total_defeat 47
-- -> captivity_start_wilderness 153; the ids follow module_game_menus).
local MNU_TOTAL_DEFEAT, MNU_CAPTIVITY_WILDERNESS, MNU_CAPTIVITY_CASTLE, P_TEMP_PARTY_2 = 47, 153, 157, 3
function pve.captured()
  local enemy = pve.target
  if not enemy or not cf("party_is_active", enemy) then
    pcall(game.party_clear, P_TEMP_PARTY_2)
    enemy = P_TEMP_PARTY_2
  end
  sv("g_enemy_party", enemy)
  sv("g_encountered_party", enemy)
  sv("g_ally_party", -1)
  sv("g_player_surrenders", 0)
  sv("g_next_menu", _G.wor_siege.walled(enemy) and MNU_CAPTIVITY_CASTLE or MNU_CAPTIVITY_WILDERNESS)
  local ok, err = pcall(game.jump_to_menu, MNU_TOTAL_DEFEAT)
  status("pve: defeated, taken prisoner by party " .. enemy .. " menu ok=" .. tostring(ok) .. " " .. tostring(err or ""))
end

-- World owner, after a battle-server fight: "kind|id|dead tid:n/...|player
-- won|enemy soldiers left" -> the real party loses its dead; beaten with no
-- one left standing, it leaves the map.
link_on("PVA", function(data)
  local kind, id, dead, won, left, wnd, pslot = tostring(data):match("^(%a)|(%d+)|([^|]*)|(%d)|(%d+)|?([^|]*)|?(%d*)")
  pve.pva_slot = pslot
  if not kind or not npc.mine then
    return
  end
  id = tonumber(id)
  if kind == "C" then
    _G.wor_siege.assault(id, dead, won, left, wnd, tonumber(pslot) or 0)
    return
  end
  local p = kind == "L" and npc_party(id) or nq.pid_of[id]
  if not p or not cf("party_is_active", p) then
    status("pve battle result for " .. kind .. " " .. id .. ": the party is gone")
    return
  end
  local n = 0
  for tid, k in tostring(dead):gmatch("(%d+):(%d+)") do
    pcall(game.party_remove_members, p, tonumber(tid), tonumber(k))
    n = n + tonumber(k)
  end
  -- Wounded: taken prisoner by a winning player, else they stay wounded.
  local w = 0
  for tid, k in tostring(wnd or ""):gmatch("(%d+):(%d+)") do
    if won == "1" then
      pcall(game.party_remove_members, p, tonumber(tid), tonumber(k))
    else
      pcall(game.party_wound_members, p, tonumber(tid), tonumber(k))
    end
    w = w + tonumber(k)
  end
  local routed = won == "1" and tonumber(left) == 0
  local capt = ""
  if routed then
    pcall(game.remove_party, p)
    if kind == "L" then
      pcall(game.troop_set_slot, id, S_TROOP_PARTY, -1)
      local s = tonumber((pve.pva_slot or "0"))
      capt = ", lord " .. lordcap.decide(id, s)
    end
  end
  status(string.format("pve battle result for %s %d (party %d): %d killed, %d wounded%s%s", kind, id, p, n, w,
    routed and ", routed" or (won == "1" and ", wounded taken prisoner" or ""), capt))
end)

-- Player, after winning against a world party (12.12.2026): Native's own
-- scripts give experience, gold and loot from the enemy casualties the world
-- server decided; the enemy's wounded become prisoners. Returns a summary.
local P_TEMP_PARTY, P_CASUALTIES, TRP_TEMP = 1, 18, 3 -- TRP_TEMP is a troop id
function pve.reward(killed, wounded)
  pcall(game.party_clear, P_CASUALTIES)
  local any = false
  for _, list in ipairs({ killed, wounded }) do
    for tid, n in tostring(list or ""):gmatch("(%d+):(%d+)") do
      pcall(game.party_add_members, P_CASUALTIES, tonumber(tid), tonumber(n))
      any = true
    end
  end
  if not any then
    return ""
  end
  local enemy = pve.target
  if not enemy or not cf("party_is_active", enemy) then
    pcall(game.party_clear, P_TEMP_PARTY)
    enemy = P_TEMP_PARTY
  end
  local old_enemy, old_contrib = gv("g_enemy_party", 0), gv("g_strength_contribution_of_player", 100)
  sv("g_enemy_party", enemy)
  sv("g_strength_contribution_of_player", 100)
  local gold0 = lhs("store_troop_gold", 0) or 0
  nc.call("party_give_xp_and_gold", P_CASUALTIES)
  local gold = (lhs("store_troop_gold", 0) or 0) - gold0
  -- Loot: Native fills the temp troop; what fits goes to the player's bags.
  pcall(game.troop_clear_inventory, TRP_TEMP)
  -- Native divides by the enemy's goods prices (party slots 250..283, items
  -- itm_spice 91 .. itm_siege_supply 125). This copy of a world party has
  -- none (the owner keeps them): use a neutral price for the calculation.
  local zeroed = {}
  for s = 250, 283 do
    if (lhs("party_get_slot", enemy, s) or 0) <= 0 then
      pcall(game.party_set_slot, enemy, s, 1000)
      zeroed[#zeroed + 1] = s
    end
  end
  nc.call("party_calculate_loot", P_CASUALTIES)
  for _, s in ipairs(zeroed) do
    pcall(game.party_set_slot, enemy, s, 0)
  end
  local items, left_behind = 0, 0
  local cap = lhs("troop_get_inventory_capacity", TRP_TEMP) or 0
  for i = 0, cap - 1 do
    local it = lhs("troop_get_inventory_slot", TRP_TEMP, i) or -1
    if it >= 0 then
      if (lhs("store_free_inventory_capacity", 0) or 0) > 0 then
        pcall(game.troop_add_item, 0, it, lhs("troop_get_inventory_slot_modifier", TRP_TEMP, i) or 0)
        items = items + 1
      else
        left_behind = left_behind + 1
      end
    end
  end
  pcall(game.troop_clear_inventory, TRP_TEMP)
  pcall(game.party_clear, P_CASUALTIES)
  sv("g_enemy_party", old_enemy)
  sv("g_strength_contribution_of_player", old_contrib)
  -- Prisoners, up to the party's prisoner limit.
  local pris = 0
  for tid, n in tostring(wounded or ""):gmatch("(%d+):(%d+)") do
    local room = lhs("party_get_free_prisoners_capacity", 0) or 0
    local k = math.min(tonumber(n), room)
    if k > 0 then
      pcall(game.party_add_prisoners, 0, tonumber(tid), k)
      pris = pris + k
    end
  end
  return string.format(" Loot: %d gold, %d items%s, %d prisoners.", gold, items,
    left_behind > 0 and (" (" .. left_behind .. " left behind, bags full)") or "", pris)
end

-- The game never forgets the last party met, and the cleanup of parties the
-- world no longer has spares that one: a beaten party would stay on this map
-- until the player met another. Called when it was routed.
function pve.forget_target()
  if pve.target and gv("g_encountered_party", -1) == pve.target then
    sv("g_encountered_party", -1)
  end
end

-- Player, after a battle-server fight against a world party: "won (1 yes, 0
-- no, 2 undecided)|his share of the dead tid:n/...|enemy left standing|his
-- share of the wounded|kind|id|all enemy dead|his share in percent".
link_on("PVM", function(data)
  local won, dead, left, wnd, kind, id, total, percent =
    tostring(data):match("^(%d)|([^|]*)|(%d+)|([^|]*)|(%a)|(%d+)|(%d+)|(%d+)")
  pve.waiting = nil
  if not won then
    status("pve battle: unreadable result " .. tostring(data))
    return
  end
  -- A player who only came to help has not named the enemy himself.
  id = tonumber(id)
  pve.target = kind == "L" and npc_party(id) or (kind == "C" and id or nq.pid_of[id])
  local text = string.format("[WoR] Battle %s. Enemy killed: %s%s.", won == "1" and "won" or (won == "0" and "lost" or "undecided"),
    total, (won == "1" and left == "0") and ", the enemy was routed" or "")
  if won == "1" then
    if percent ~= "100" then
      text = text .. " Your share: " .. percent .. "%."
    end
    local ok, more = pcall(pve.reward, dead, wnd)
    text = text .. (ok and more or (" (reward failed: " .. tostring(more) .. ")"))
  end
  if won == "1" then
    _G.wor_quest.won(pve.target)
  end
  if won == "1" and left == "0" then
    pve.forget_target()
  end
  pcall(game.display_message, text, won == "1" and 0xFF66FFCC or 0xFFFFAAAA)
  status("pve battle: " .. text)
  if won == "0" then
    pcall(pve.captured)
  end
end)

-- Joint battles: before a fight against a world party starts, the server asks
-- a player close by to join it (menu remote_player_help_invite, opened by the
-- module while $g_rp_help_open is 1; 2 = on screen).
local help = { bid = nil }
_G.wor_help_tick = function() help.tick() end

function help.close()
  local ui = gv("g_rp_help_open", 0)
  sv("g_rp_help_open", 0)
  help.bid = nil
  if ui == 2 then
    pcall(game.change_screen_return)
  end
end

function help.tick()
  local answer = gv("g_rp_help_answer", 0)   -- set by the menu: 1 join, 2 stay out
  if answer == 0 then
    return
  end
  sv("g_rp_help_answer", 0)
  if help.bid then
    link_send_event("HLPA", help.bid .. "|" .. (answer == 1 and 1 or 0))
    status("help: battle " .. help.bid .. " answer " .. answer)
    help.bid = nil
  end
end

link_on("HELP", function(data)
  local f = {}
  for v in (tostring(data) .. "|"):gmatch("([^|]*)|") do
    f[#f + 1] = v
  end
  local what = f[1]
  status("HELP " .. tostring(data))
  if what == "ask" then                       -- ask|battle|who|enemies|seconds|name
    help.bid = f[2]
    sv("g_rp_help_player", (tonumber(f[3]) or -1) + 1)
    sv("g_rp_help_enemies", tonumber(f[4]) or 0)
    sv("g_rp_help_seconds", tonumber(f[5]) or 0)
    sv("g_rp_help_answer", 0)
    sv("g_rp_help_open", 1)
  elseif what == "wait" then                  -- wait|battle|how many|seconds|names
    pcall(game.display_message, "[WoR] Close to you: " .. tostring(f[5]) .. ". Asked to join your battle, waiting up to " .. tostring(f[4]) .. " seconds.", 0xFF66FFCC)
  elseif what == "joined" then
    help.close()
    pcall(game.display_message, "[WoR] You fight this battle together. It is starting...", 0xFF66FFCC)
  elseif what == "alone" then
    pcall(game.display_message, "[WoR] Nobody joined. Your battle is starting...", 0xFFFFFFAA)
  elseif what == "closed" and help.bid == f[2] then
    help.close()
    pcall(game.display_message, "[WoR] The battle started without you.", 0xFFFFFFAA)
  end
end)

-- Player: "req|slot|winner|killed|wounded|enemy killed|enemy wounded|defeated|note".
link_on("PVR", function(data)
  local f = {}
  for v in (tostring(data) .. "|"):gmatch("([^|]*)|") do
    f[#f + 1] = v
  end
  pve.waiting = nil
  local winner = f[3]
  if winner == "X" then
    pcall(game.display_message, "[WoR] The battle could not be fought: " .. tostring(f[9]), 0xFFFFAAAA)
    status("pve result " .. tostring(f[1]) .. ": none (" .. tostring(f[9]) .. ")")
    return
  end
  local killed, wounded = 0, 0
  for tid, n in tostring(f[4]):gmatch("(%d+):(%d+)") do
    pcall(game.party_remove_members, 0, tonumber(tid), tonumber(n))
    killed = killed + tonumber(n)
  end
  for tid, n in tostring(f[5]):gmatch("(%d+):(%d+)") do
    pcall(game.party_wound_members, 0, tonumber(tid), tonumber(n))
    wounded = wounded + tonumber(n)
  end
  local text = string.format("[WoR] Battle %s. Your losses: %d killed, %d wounded. Enemy: %s killed, %s wounded%s.",
    winner == "P" and "won" or "lost", killed, wounded, tostring(f[6]), tostring(f[7]),
    f[8] == "1" and ", the enemy was routed" or "")
  if f[12] and f[12] ~= "" then
    text = text .. (f[12]:sub(1, 1) == "C" and " The enemy lord was taken prisoner." or " The enemy lord escaped.")
  end
  if winner == "P" then
    local ok, more = pcall(pve.reward, f[10], f[11])
    text = text .. (ok and more or (" (reward failed: " .. tostring(more) .. ")"))
  end
  if winner == "P" then
    _G.wor_quest.won(pve.target)
  end
  if winner == "P" and f[8] == "1" then
    pve.forget_target()
  end
  pcall(game.display_message, text, winner == "P" and 0xFF66FFCC or 0xFFFFAAAA)
  status("pve result " .. tostring(f[1]) .. ": " .. text)
end)

_G.wor_pve_near = function()
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.party_get_position, 6, 0)
  local px, py = lhs("position_get_x", 6) or 0, lhs("position_get_y", 6) or 0
  local list = {}
  local function add(p, what)
    if p and cf("party_is_active", p) then
      pcall(game.party_get_position, 7, p)
      local x, y = lhs("position_get_x", 7) or 0, lhs("position_get_y", 7) or 0
      list[#list + 1] = { d = math.sqrt((x - px) ^ 2 + (y - py) ^ 2), p = p, what = what }
    end
  end
  for i = 1, #npc.lords do
    add(npc_party(npc.lords[i]), "L" .. npc.lords[i])
  end
  for p, nid in pairs(nq.nid_of) do
    add(p, "Q" .. nid)
  end
  table.sort(list, function(u, v) return u.d < v.d end)
  local out = {}
  for i = 1, math.min(6, #list) do
    local e = list[i]
    out[#out + 1] = string.format("%s party %d dist %.1f size %d", e.what, e.p, e.d / 1000, lhs("party_get_num_companions", e.p) or 0)
  end
  return table.concat(out, "\n")
end

function game.OnWorldTrigger(date)
  if is_dedicated() then
    return
  end
  if not (host.checked and host.on) then
    pcall(function()
      if type(location_update_presence) == "function" then
        location_update_presence()
      end
    end)
  end
  local members = lhs("party_get_num_companions", 0)
  if not members or members < 1 then
    return
  end
  if not world_started then
    world_started = true
    if _G.wor_report_screen then
      pcall(_G.wor_report_screen) -- pushes before this were not reported
    end
  end
  if _G.wor_panel_key_tick then
    pcall(_G.wor_panel_key_tick)
  end
  local t0 = os.clock()
  local link_ok, link_err = pcall(link_tick)
  if not link_ok and not link_err_logged then
    link_err_logged = true
    status("link_tick ERROR " .. tostring(link_err))
  end
  pcall(clock_sync)
  if is_host() then
    local ok, err = pcall(host_tick)
    if not ok and not host.err_logged then
      host.err_logged = true
      status("world host ERROR " .. tostring(err))
    end
    _G.wor_siege.run()
    _G.wor_king.run()
    return -- no battles, casualties or stack dumps: the host has no player
  end
  local pv_ok, pv_err = pcall(pve.tick)
  pcall(_G.wor_help_tick)
  pcall(lordcap.check)
  if not pv_ok and not pve.err_logged then
    pve.err_logged = true
    status("pve ERROR " .. tostring(pv_err))
  end
  _G.wor_siege.run()
  _G.wor_king.run()
  local so_ok, so_err = pcall(_G.wor_social.map_tick)
  if not so_ok and not _G.wor_social.err_logged then
    _G.wor_social.err_logged = true
    status("social ERROR " .. tostring(so_err))
  end
  local ps_ok, ps_err = pcall(pstate.tick)
  if not ps_ok and not pstate.err_logged then
    pstate.err_logged = true
    status("player state ERROR " .. tostring(ps_err))
  end
  dump_n = dump_n + 1
  if dump_n == 1 or dump_n % 8 == 0 then
    dump_stacks()
  end
  apply_casualties()
  tick_n_native = tick_n_native + 1
  tick_ms_sum = tick_ms_sum + (os.clock() - t0) * 1000
  if tick_n_native % 4096 == 0 then
    status(string.format("tick avg %.2f ms over 4096 (jit=%s)", tick_ms_sum / 4096,
      tostring(jit and jit.status and jit.status())))
    tick_ms_sum = 0
  end
end

-- WoR native layer (FFI lua51.dll + wor_native.lua): screen API, our own
-- message box, screen-change log, native_cmd.txt for no-click tests / admin,
-- and BOX events from the server (/warband/event/<slot|all>/BOX/<text>,
-- "\n" = new line). The server keeps the stock DLL: native stays off there.
tick_n_native = 0
tick_ms_sum = 0
local WOR_TITLE = "War of Realms"
local NATIVE_CMD_FILE = "native_cmd.txt"
local NATIVE_OUT_FILE = "native_out.txt"
local N_ = nil
local native_cmd_last = nil
local native_cmd_next = 0
local box_close_at = nil

local function wor_box(text, auto_close)
  if not N_ then
    pcall(game.display_message, tostring(text))
    return false
  end
  local ok, r, err = pcall(N_.msgbox, WOR_TITLE, text)
  status("WOR BOX ok=" .. tostring(ok and r) .. " " .. tostring(err or (not ok and r) or "") .. " : " .. tostring(text))
  box_close_at = (ok and r and auto_close) and (os.time() + auto_close) or nil
  return ok and r
end
_G.wor_box = wor_box

-- WoR panel: our own window, drawn with WSE2 game.addPrsnt (overlays), not a
-- module presentation. F9 on the map toggles it; the server can open it with
-- its own content: /warband/event/<slot|all>/PANEL/<title>|<line>\n<line>...
-- Constants (header_triggers / header_presentations / ID_meshes of LitdumSrc):
local TI_PRSNT_LOAD, TI_PRSNT_RUN, TI_PRSNT_STATE = -60, -61, -62
local PRSNTF_MANUAL_END_ONLY = 2
local TF_LEFT_ALIGN, TF_CENTER_JUSTIFY = 0x4, 0x10
local MESH_WHITE_PLANE = 75 -- 0.02 x 0.02 screen units at size 1
local KEY_F9, KEY_ESCAPE = 0x43, 0x01
local PANEL_ROWS = 12
local panel = { idx = nil, ov = {}, rows = {}, last_run = -1e9, next_draw = 0,
  log = {}, title = nil, server_lines = nil, want_close = false }

local function panel_note(text)
  local ts = "?"
  pcall(function()
    ts = os.date("%H:%M")
  end)
  table.insert(panel.log, ts .. "  " .. tostring(text):gsub("\n", " "))
  while #panel.log > 6 do
    table.remove(panel.log, 1)
  end
end

_G.wor_panel_note = panel_note

local function panel_is_open()
  return now_ms() - panel.last_run < 600
end

local function ppos(x, y)
  local p = game.pos.new()
  p.o.x, p.o.y = x, y
  return p
end

local function ov_rect(x, y, w, h, color, alpha)
  local id = game.create_mesh_overlay(0, MESH_WHITE_PLANE)
  game.overlay_set_position(id, ppos(x, y))
  game.overlay_set_size(id, ppos(w * 50, h * 50))
  game.overlay_set_color(id, color)
  game.overlay_set_alpha(id, alpha)
  return id
end

local function ov_text(text, x, y, flags, size, color)
  local id = game.create_text_overlay(0, text, flags)
  game.overlay_set_position(id, ppos(x, y))
  game.overlay_set_size(id, ppos(size, size))
  game.overlay_set_color(id, color or 0xFFFFFF)
  return id
end

-- The Esc menu's own look: another picture every time, and the board its
-- buttons stand on. game/esc_menu.py makes both and writes esc_menu.txt.
do -- a block: the whole file may have only 200 locals of its own
local MESH_PICTURE = 567 -- mesh_main_menu_background: 1 x 1, whole texture
local esc_last = nil

local ESC_INK, ESC_RED = 0x201C18, 0x9E4A37
local esc_words, esc_plate, esc_x = {}, { 0, 0 }, 0

-- How much larger than the game's screen a picture must be to cover the window:
-- the screen is the 16:9 middle of it, and the rest stays black.
local function window_cover()
  local cover = 1
  pcall(function()
    local ffi = N_.ffi
    if not _G.wor_rect_known then
      ffi.cdef [[
        typedef struct { long l, t, r, b; } wor_rect;
        void* GetActiveWindow(void);
        int GetClientRect(void*, wor_rect*);
      ]]
      _G.wor_rect_known = true
    end
    local user, r = ffi.load("user32"), ffi.new("wor_rect")
    if user.GetClientRect(user.GetActiveWindow(), r) ~= 0 and r.b > 0 and r.r > 0 then
      local shape = tonumber(r.r) / tonumber(r.b) / (16 / 9)
      cover = math.min(3, math.max(shape, 1 / shape))
    end
  end)
  return cover * 1.002
end

local function ov_picture(material, x, y, w, h)
  local id = game.create_mesh_overlay(0, MESH_PICTURE)
  game.overlay_set_material(id, material)
  game.overlay_set_position(id, ppos(x, y))
  game.overlay_set_size(id, ppos(w, h))
  return id
end

_G.wor_esc_menu = function()
  local ok, err = pcall(function()
    local f = io.open("esc_menu.txt", "r")
    if not f then
      return
    end
    local many, board = f:read("*n"), {}
    for i = 1, 4 do
      board[i] = f:read("*n")
    end
    esc_plate = { f:read("*n"), f:read("*n") }
    f:read("*l")
    esc_words, esc_x = {}, board[1] + board[3] / 2
    for line in f:lines() do
      local y, text = line:match("^(%S+) (.+)$")
      esc_words[#esc_words + 1] = { y = tonumber(y), text = text }
    end
    f:close()
    if not esc_last then
      math.randomseed(os.time())    -- or every start of the game shows them in the same order
    end
    local n = math.random(many)
    if n == esc_last then
      n = n % many + 1
    end
    esc_last = n
    local s = window_cover()
    ov_picture("wor_esc_" .. n, 0.5 - s / 2, 0.375 - s * 0.375, s, s * 0.75)
    ov_picture("wor_esc_board", board[1], board[2], board[3], board[4])
    for _, word in ipairs(esc_words) do     -- over the game's own, which the board hides
      word.id = ov_text(word.text, esc_x, word.y - 0.015, TF_CENTER_JUSTIFY, 1.25, ESC_INK)
    end
    status(string.format("ESC menu picture %d of %d, cover %.3f", n, many, s))
  end)
  if not ok then
    status("ESC menu ERROR " .. tostring(err))
  end
end

-- Every frame: the word under the mouse turns red.
_G.wor_esc_frame = function()
  local ok, err = pcall(function()
    game.set_fixed_point_multiplier(1000)
    game.mouse_get_position(50)
    local x, y = lhs("position_get_x", 50) / 1000, lhs("position_get_y", 50) / 1000
    for _, word in ipairs(esc_words) do
      local on = math.abs(x - esc_x) < esc_plate[1] / 2 and math.abs(y - word.y) < esc_plate[2] / 2
      if on ~= word.on then
        word.on = on
        game.overlay_set_color(word.id, on and ESC_RED or ESC_INK)
      end
    end
  end)
  if not ok and #esc_words > 0 then
    esc_words = {}                  -- once, not every frame
    status("ESC menu mouse ERROR " .. tostring(err))
  end
end
end

local function panel_lines()
  local out = { "Server: " .. (link.up and "connected" or "no connection"), "" }
  if panel.server_lines then
    for _, l in ipairs(panel.server_lines) do
      out[#out + 1] = l
    end
  else
    out[#out + 1] = "Server messages:"
    if #panel.log == 0 then
      out[#out + 1] = "  (none yet)"
    end
    for _, l in ipairs(panel.log) do
      out[#out + 1] = "  " .. l
    end
  end
  return out
end

local function panel_draw()
  local lines = panel_lines()
  for i = 1, PANEL_ROWS do
    local text = lines[i] or ""
    if panel.rows[i] ~= text and panel.ov["row" .. i] then
      panel.rows[i] = text
      game.overlay_set_text(panel.ov["row" .. i], text)
    end
  end
end

local function panel_on_load()
  panel.ov, panel.rows = {}, {}
  panel.last_run = now_ms()
  game.presentation_set_duration(999999)
  -- window: dark body, gold title bar, thin gold frame
  ov_rect(0.18, 0.12, 0.64, 0.56, 0x000000, 0xD0)
  ov_rect(0.18, 0.62, 0.64, 0.06, 0x6B4A16, 0xF0)
  ov_rect(0.18, 0.12, 0.64, 0.004, 0xC9A04A, 0xFF)
  ov_rect(0.18, 0.676, 0.64, 0.004, 0xC9A04A, 0xFF)
  ov_rect(0.18, 0.12, 0.003, 0.56, 0xC9A04A, 0xFF)
  ov_rect(0.817, 0.12, 0.003, 0.56, 0xC9A04A, 0xFF)
  panel.ov.title = ov_text(panel.title or "War of Realms", 0.5, 0.637, TF_CENTER_JUSTIFY, 1.3, 0xF5E2B0)
  panel.shown_title = panel.title
  for i = 1, PANEL_ROWS do
    panel.ov["row" .. i] = ov_text("", 0.21, 0.585 - (i - 1) * 0.034, TF_LEFT_ALIGN, 0.9,
      i == 1 and 0xE8E8E8 or 0xC8C8C8)
  end
  panel.ov.close = game.create_game_button_overlay(0, "Close")
  game.overlay_set_position(panel.ov.close, ppos(0.5, 0.14))
  ov_text("F9 / Esc", 0.79, 0.135, 0x8, 0.7, 0x9A9A9A)
  panel_draw()
end

local function panel_on_run()
  local t = now_ms()
  panel.last_run = t
  if panel.want_close or cf("key_clicked", KEY_ESCAPE) or cf("key_clicked", KEY_F9) then
    panel.want_close = false
    game.presentation_set_duration(0)
    return
  end
  if t >= panel.next_draw then
    panel.next_draw = t + 250
    if panel.shown_title ~= panel.title then
      panel.shown_title = panel.title
      game.overlay_set_text(panel.ov.title, panel.title or "War of Realms")
    end
    panel_draw()
  end
end

local function panel_on_state()
  local obj = game.store_trigger_param_1(0)
  if obj == panel.ov.close then
    game.presentation_set_duration(0)
  end
end

local panel_err_logged = false
local function guard(f)
  return function()
    local ok, err = pcall(f)
    if not ok and not panel_err_logged then
      panel_err_logged = true
      status("PANEL ERROR " .. tostring(err))
    end
  end
end

local function panel_open()
  if panel_is_open() then
    return "already open"
  end
  if not panel.idx then
    panel.idx = game.addPrsnt({
      id = "wor_panel",
      flags = { PRSNTF_MANUAL_END_ONLY },
      triggers = {
        [TI_PRSNT_LOAD] = guard(panel_on_load),
        [TI_PRSNT_RUN] = guard(panel_on_run),
        [TI_PRSNT_STATE] = guard(panel_on_state),
      },
    })
    status("PANEL addPrsnt idx=" .. tostring(panel.idx))
  end
  game.start_presentation(panel.idx)
  panel.last_run = now_ms() -- the first key press must not reopen it
  status("PANEL open")
  return "open " .. tostring(panel.idx)
end

local function panel_close()
  if panel_is_open() then
    panel.want_close = true
    return "closing"
  end
  return "not open"
end

local panel_key_block = 0
local function panel_key_tick()
  if panel_is_open() or now_ms() < panel_key_block then
    return
  end
  if cf("key_clicked", KEY_F9) then
    panel_key_block = now_ms() + 400
    local ok, r = pcall(panel_open)
    if not ok then
      status("PANEL open ERROR " .. tostring(r))
    end
  end
end

_G.wor_panel_key_tick = panel_key_tick

link_on("PANEL", function(data)
  local d = tostring(data or "")
  local title, body = d:match("^([^|]*)|(.*)$")
  panel.title = (title and title ~= "") and title or nil
  panel.server_lines = {}
  for l in ((body or d):gsub("\\n", "\n") .. "\n"):gmatch("([^\n]*)\n") do
    panel.server_lines[#panel.server_lines + 1] = l
  end
  if #panel.server_lines == 0 then
    panel.server_lines, panel.title = nil, nil
  end
  if panel_is_open() then
    panel.next_draw = 0 -- the run trigger redraws title and rows
  else
    local ok, r = pcall(panel_open)
    status("PANEL from server ok=" .. tostring(ok) .. " " .. tostring(r))
  end
end)

-- ---- Sieges the players lead, and the land they own (server: siege.py) ----
-- "SGT" names every siege and every owned place. The world host makes its own
-- kingdoms notice (they hurry to the place, the food runs out), hands the
-- garrison to the battle server and gives a taken place to the players' lands
-- (fac_rp_lands); every game shows whose it is.
_G.wor_siege = {};
(function()
local sg = _G.wor_siege
local LANDS, KING_LO, KING_HI = 37, 15, 20
local C_LO, C_HI, V_HI = 22, 91, 201
local S_LORD, S_BY, S_HOUR, S_BOUND = 7, 54, 64, 120
local S_OWNER, S_SIEGE, S_READY, S_WHOSE = 1016, 1017, 1018, 1019     -- header_rp_slots.py
local S_ALLY, ALLIED = 1012, 3
local PLAYERS = 0            -- on the world host its own party stands for the besieging players
local UNDER_SIEGE, RELIEF_NEAR = 5, 4.0
local HATED = -40
local HOLD_MS = 15000
sg.version, sg.prepare, sg.sieges, sg.owners, sg.at, sg.host_at = 0, 8, {}, {}, 0, 0
sg.ours = {}                                 -- host: centers it marked as besieged by a player
sg.hold = {}                                 -- owner: garrisons the world has not taken over yet
sg.ACTIONS = { "start", "join", "defend", "leave" }

local function pslot(p, s)
  return lhs("party_get_slot", p, s) or 0
end

local function set(p, s, v)
  if pslot(p, s) ~= v then
    pcall(game.party_set_slot, p, s, v)
  end
end

local function me()
  return link.me or gv("g_rp_local_slot", -1)
end

function sg.walled(c)
  return c ~= nil and c >= C_LO and c <= C_HI
end

function sg.place(c)
  pcall(game.str_store_party_name, 1, c)
  local name = tostring(game.sreg[1] or "")
  return name ~= "" and name or ("place " .. c)
end

local function has(list, slot)
  for _, s in ipairs(list) do
    if s == slot then
      return true
    end
  end
  return false
end

local function numbers(text)
  local out = {}
  for n in tostring(text):gmatch("%d+") do
    out[#out + 1] = tonumber(n)
  end
  return out
end

local function who(slot)
  return slot == me() and "You" or oth.name(slot)
end

function sg.mine(c)
  return sg.owners[c] ~= nil and sg.owners[c].slot == me()
end

-- The lord a center has here: the world host keeps players' land as its own
-- (so that nobody else recruits for it), a player only what is his.
function sg.lord(c)
  return (npc.mine or sg.mine(c)) and 0 or -1
end

link_on("SGT", function(data)
  local version, prepare, sieges, owners = tostring(data or ""):match("^(%d+)|(%d+)|([^|]*)|([^|]*)$")
  version = tonumber(version or "")
  if not version or version < sg.version then
    return
  end
  local before, known = sg.sieges, sg.version > 0
  sg.version, sg.prepare, sg.sieges, sg.owners = version, tonumber(prepare), {}, {}
  for c, ready, x, y, camp, inside in sieges:gmatch("(%d+):(%d+):(%-?%d+):(%-?%d+):([%d,]*):([%d,]*)") do
    sg.sieges[tonumber(c)] = { ready = tonumber(ready), camp = numbers(camp), inside = numbers(inside) }
  end
  for c, slot, was in owners:gmatch("(%d+):(%d+):(%d+)") do
    sg.owners[tonumber(c)] = { slot = tonumber(slot), was = tonumber(was) }
  end
  sg.at, sg.host_at = -1e9, -1e9
  if npc.mine then
    return
  end
  for c, s in pairs(sg.sieges) do
    if not before[c] and known and not has(s.camp, me()) then
      pcall(game.display_message, "[WoR] " .. who(s.camp[1]) .. " is laying siege to " .. sg.place(c) .. ".", 0xFFFFCC66)
    end
  end
end)

-- "taken|center|name|1 it is mine", "lost|center", "siege|center|name", "garrison|center"
link_on("SGE", function(data)
  local what, c, name, mine = tostring(data or ""):match("^(%a+)|(%d+)|?([^|]*)|?(%d*)$")
  c = tonumber(c or "")
  if not c then
    return
  end
  local text, bad
  if what == "taken" then
    text = mine == "1" and (sg.place(c) .. " is yours! Leave soldiers in it, or somebody will take it.")
      or (name .. " has taken " .. sg.place(c) .. ".")
  elseif what == "lost" then
    text, bad = "You have lost " .. sg.place(c) .. ".", true
  elseif what == "siege" then
    text, bad = name .. " is laying siege to your " .. sg.place(c) .. "! Ride there to defend it.", true
  elseif what == "garrison" then
    text, bad = "The garrison of " .. sg.place(c) .. " could not be changed.", true
    sg.hold[c] = nil
  end
  if text then
    pcall(game.display_message, "[WoR] " .. text, bad and 0xFFFF6666 or 0xFF66FFCC)
    status("siege: " .. text)
  end
end)

-- Slots for the menus: whose place it is (1 mine, 2 an ally's, 3 another
-- player's) and its siege (1 a stranger's, 2 an ally's, 3 I besiege it, 4 I
-- defend it).
function sg.show()
  for c = C_LO, V_HI do
    local o, code, party = sg.owners[c], 0, -1
    if o then
      party = oth.party_of(o.slot)
      code = o.slot == me() and 1 or (party > 0 and pslot(party, S_ALLY) == ALLIED and 2 or 3)
      if _G.wor_king.is_ours(lhs("store_faction_of_party", c)) then
        set(c, S_LORD, sg.lord(c))
        if sg.walled(c) then
          nc.call("remote_player_land_flag", c, o.slot)
        end
      end
    end
    set(c, S_OWNER, code)
    set(c, S_WHOSE, party)
    if sg.walled(c) then
      local s, state = sg.sieges[c], 0
      if s then
        state = has(s.camp, me()) and 3 or (has(s.inside, me()) and 4 or 1)
        local lead = oth.party_of(s.camp[1])
        if state == 1 and lead > 0 and pslot(lead, S_ALLY) == ALLIED then
          state = 2
        end
        set(c, S_READY, s.ready)
      end
      if state == 3 and pslot(c, S_SIEGE) ~= 3 then
        local fac = lhs("store_faction_of_party", c) or -1
        if fac >= KING_LO and fac <= KING_HI then    -- his kingdom will not forget it
          nc.call("set_player_relation_with_faction", fac,
            math.min(HATED, lhs("store_relation", fac, 13) or 0))
        end
      end
      set(c, S_SIEGE, state)
    end
  end
  -- A kingdom wants back what was taken from it.
  local lost = {}
  for _, o in pairs(sg.owners) do
    if not _G.wor_king.of[o.slot] then       -- a kingdom's wars are its own
      lost[o.was] = true
    end
  end
  for k = KING_LO, KING_HI do
    local want = lost[k] and HATED or 0
    if (lhs("store_relation", LANDS, k) or 0) ~= want then
      pcall(game.set_relation, LANDS, k, want)
    end
  end
end

-- What the camp menu says (module: menu rp_siege_camp).
_G.wor_siege_text = function(c)
  c = tonumber(c)
  local s = sg.sieges[c]
  if not s then
    return "The siege is over."
  end
  local names, left = {}, s.ready - (lhs("store_current_hours") or 0)
  for _, p in ipairs(s.camp) do
    names[#names + 1] = who(p)
  end
  local text = has(s.inside, me()) and ("You are among the defenders of " .. sg.place(c) .. ".")
    or ("You are laying siege to " .. sg.place(c) .. ".")
  text = text .. (left > 0 and ("^The ladders will be ready in " .. left .. " hours.") or "^The ladders are ready.")
  text = text .. "^^In the camp: " .. table.concat(names, ", ") .. "."
  if #s.inside > 0 then
    names = {}
    for _, p in ipairs(s.inside) do
      names[#names + 1] = who(p)
    end
    text = text .. "^Behind the walls: " .. table.concat(names, ", ") .. "."
  end
  return text .. "^Garrison: about " .. (lhs("party_get_num_companions", c) or 0) .. " soldiers, and the lords who are there."
    .. "^^Time passes on the map. Stay close to the place."
end

-- ---- the owner's garrison ----
local function counts(c)
  local out = {}
  for _, s in ipairs(lord_stack_list(c)) do
    out[s[1]] = (out[s[1]] or 0) + s[2]
  end
  return out
end

-- Called by the module before the screen that moves soldiers opens.
_G.wor_garrison = function(c)
  c = tonumber(c)
  if sg.open then
    sg.close()
  end
  if not sg.mine(c) then
    return
  end
  local state = npc.ready and pstate.read() or nil
  if state then                              -- the server must know the army as it is now
    pstate.last = state
    link_send_event("PSAVE", state)
  end
  sg.open = { c = c, had = counts(c), stacks = lord_stacks_str(c) }
end

-- Back on the map: tell the world what changed. Companions and prisoners are
-- not kept in a garrison, they come along again.
function sg.close()
  local o = sg.open
  sg.open = nil
  local back = 0
  for i = (lhs("party_get_num_companion_stacks", o.c) or 0) - 1, 0, -1 do
    local t = lhs("party_stack_get_troop_id", o.c, i) or -1
    if t > 0 and cf("troop_is_hero", t) then
      pcall(game.party_remove_members, o.c, t, 1)
      pcall(game.party_add_members, 0, t, 1)
      back = back + 1
    end
  end
  for i = (lhs("party_get_num_prisoner_stacks", o.c) or 0) - 1, 0, -1 do
    local t = lhs("party_prisoner_stack_get_troop_id", o.c, i) or -1
    local n = lhs("party_prisoner_stack_get_size", o.c, i) or 0
    if t > 0 and n > 0 then
      pcall(game.party_remove_prisoners, o.c, t, n)
      pcall(game.party_add_prisoners, 0, t, n)
      back = back + n
    end
  end
  if back > 0 then
    pcall(game.display_message, "[WoR] Companions and prisoners cannot stay in a garrison. They ride with you.", 0xFFFFCC66)
  end
  local now, moved = counts(o.c), {}
  for t, n in pairs(now) do
    if n ~= (o.had[t] or 0) then
      moved[#moved + 1] = t .. ":" .. (n - (o.had[t] or 0))
    end
  end
  for t, n in pairs(o.had) do
    if not now[t] then
      moved[#moved + 1] = t .. ":" .. -n
    end
  end
  if #moved > 0 then
    table.sort(moved)
    sg.hold[o.c] = { stacks = o.stacks, till = now_ms() + HOLD_MS }
    link_send_event("GARR", o.c .. "|" .. table.concat(moved, "/"))
    status("garrison of " .. o.c .. ": " .. table.concat(moved, "/"))
  end
end

-- May the world's garrison of this center be shown? Not while it is still the
-- one from before the owner changed it.
function sg.takes(c, stacks)
  if sg.open and sg.open.c == c then
    return false
  end
  local h = sg.hold[c]
  if h and now_ms() < h.till and stacks_key(stacks) == stacks_key(h.stacks) then
    return false
  end
  sg.hold[c] = nil
  return true
end

-- ---- the world host ----
-- Who fights for a center: its garrison, the lords in it and those close by.
function sg.defenders(c)
  local out, fac = { c }, lhs("store_faction_of_party", c) or -1
  for _, tid in ipairs(npc.lords) do
    local p = npc_party(tid)
    if p and p > 0 and cf("party_is_active", p) and (lhs("store_faction_of_party", p) or -2) == fac then
      if (lhs("party_get_attached_to", p) or -1) == c then
        out[#out + 1] = p
      elseif (lhs("party_get_attached_to", p) or -1) < 0
        and (lhs("store_distance_to_party_from_party", p, c) or 1e9) <= RELIEF_NEAR then
        out[#out + 1] = p
        out.relief = (out.relief or 0) + sg.fit({ p })
      end
    end
  end
  return out
end

function sg.fit(parties)
  local n = 0
  for _, p in ipairs(parties) do
    for _, s in ipairs(lord_stack_list(p)) do
      n = n + s[2] - s[3]
    end
  end
  return n
end

-- {{troop, number, wounded}, ...} of all who defend it
function sg.stacks(c)
  local by, out = {}, {}
  for _, p in ipairs(sg.defenders(c)) do
    for _, s in ipairs(lord_stack_list(p)) do
      if not by[s[1]] then
        by[s[1]] = { s[1], 0, 0 }
        out[#out + 1] = by[s[1]]
      end
      by[s[1]][2], by[s[1]][3] = by[s[1]][2] + s[2], by[s[1]][3] + s[3]
    end
  end
  return out
end

-- n soldiers of a troop die (or are wounded), the garrison's first.
function sg.lose(c, tid, n, wound)
  for _, p in ipairs(sg.defenders(c)) do
    for _, s in ipairs(lord_stack_list(p)) do
      local k = s[1] == tid and math.min(n, s[2] - s[3]) or 0
      if k > 0 then
        pcall(wound and game.party_wound_members or game.party_remove_members, p, tid, k)
        n = n - k
      end
    end
  end
end

-- The walls are taken: the lords flee or are caught, the place changes hands.
function sg.take(c, slot)
  local was = lhs("store_faction_of_party", c) or 0
  local caught
  for i, p in ipairs(sg.defenders(c)) do
    if i > 1 then
      local tid = lhs("party_stack_get_troop_id", p, 0) or -1
      pcall(game.party_detach, p)
      pcall(game.remove_party, p)
      pcall(game.troop_set_slot, tid, S_TROOP_PARTY, -1)
      caught = lordcap.decide(tid, slot)
    end
  end
  lord_apply_stacks(c, "-")
  nc.call("give_center_to_faction", c, LANDS)
  if (lhs("store_faction_of_party", c) or -1) ~= LANDS then
    pcall(game.party_set_faction, c, LANDS)
  end
  local villages = {}
  for v = C_HI + 1, V_HI do
    if pslot(v, S_BOUND) == c then
      pcall(game.party_set_faction, v, LANDS)
      set(v, S_LORD, 0)
      villages[#villages + 1] = v
    end
  end
  set(c, S_LORD, 0)
  nc.call("lift_siege", c, 0)
  sg.ours[c] = nil
  link_send_event("TOOK", table.concat({ c, slot, math.max(was, 0), table.concat(villages, "/") }, "|"))
  status("center " .. c .. " taken by player " .. slot .. " from faction " .. was)
  return caught
end

-- After the battle: "dead tid:n/..", won, soldiers left, wounded
function sg.assault(c, dead, won, left, wounded, slot)
  if not sg.walled(c) then
    return
  end
  for tid, n in tostring(dead):gmatch("(%d+):(%d+)") do
    sg.lose(c, tonumber(tid), tonumber(n))
  end
  for tid, n in tostring(wounded):gmatch("(%d+):(%d+)") do
    sg.lose(c, tonumber(tid), tonumber(n), won ~= "1")
  end
  status("assault on " .. c .. ": won " .. tostring(won) .. ", left " .. tostring(left))
  if won == "1" and tonumber(left) == 0 then
    sg.take(c, slot)
  end
end

link_on("GARR", function(data)
  local c, moved = tostring(data or ""):match("^(%d+)|(.*)$")
  c = tonumber(c or "")
  if not npc.mine or not sg.walled(c) then
    return
  end
  for tid, n in moved:gmatch("(%d+):(%-?%d+)") do
    tid, n = tonumber(tid), tonumber(n)
    pcall(n > 0 and game.party_add_members or game.party_remove_members, c, tid, math.abs(n))
  end
  status("garrison of " .. c .. " changed by its owner: " .. moved)
end)

function sg.host_tick()
  for c = C_LO, C_HI do      -- a lord's siege from before the world was started again
    if not npc.release_at and pslot(c, nc.S_VILLAGE_STATE) == UNDER_SIEGE and pslot(c, S_BY) < 0 then
      nc.call("lift_siege", c, 0)
    end
  end
  for c in pairs(sg.ours) do
    if not sg.sieges[c] then
      sg.ours[c] = nil
      nc.call("lift_siege", c, 0)
    end
  end
  for c, s in pairs(sg.sieges) do
    local by, fac = pslot(c, S_BY), lhs("store_faction_of_party", c) or -1
    local mark = sg.ours[c]
    if mark and mark.fac ~= fac then
      link_send_event("SGX", c .. "|" .. sg.place(c) .. " has fallen to somebody else.")
      sg.sieges[c] = nil                     -- until the server's next list
    elseif not mark and by > 0 and cf("party_is_active", by) then
      link_send_event("SGX", c .. "|A lord's army is already besieging " .. sg.place(c) .. ".")
      sg.sieges[c] = nil
    else
      if not mark then
        mark = { fac = fac, relief = 0 }
        sg.ours[c] = mark
        nc.call("village_set_state", c, UNDER_SIEGE)
        status("center " .. c .. " is under siege by player " .. s.camp[1])
      end
      if by ~= PLAYERS then                  -- also when the kingdoms' own rules lifted it
        set(c, S_BY, PLAYERS)
        set(c, S_HOUR, s.ready - sg.prepare)
      end
      if pslot(c, nc.S_VILLAGE_STATE) ~= UNDER_SIEGE then
        nc.call("village_set_state", c, UNDER_SIEGE)
      end
      local relief = sg.defenders(c).relief or 0
      if relief ~= mark.relief then
        mark.relief = relief
        link_send_event("SGR", c .. "|" .. relief)
      end
    end
  end
end

-- Tests: "c faction lord owner siege ready soldiers defenders distance state"
function sg.command(a, b)
  if a == "name" then
    return sg.place(tonumber(b))
  elseif a == "men" then
    local c, troop, n = tostring(b):match("(%d+),(%d+),(%-?%d+)")
    c, troop, n = tonumber(c), tonumber(troop), tonumber(n)
    _G.wor_garrison(c)
    pcall(n > 0 and game.party_remove_members or game.party_add_members, 0, troop, math.abs(n))
    pcall(n > 0 and game.party_add_members or game.party_remove_members, c, troop, math.abs(n))
    return "garrison open " .. tostring(sg.open ~= nil)
  elseif tonumber(a or "") then
    sv("g_rp_siege_center", tonumber(b))
    sv("g_rp_siege_act", tonumber(a))
    return "siege wish " .. a .. " for " .. b
  end
  local out = { "hour " .. tostring(lhs("store_current_hours")) }
  for c = C_LO, C_HI do
    out[#out + 1] = string.format("C %d %d %d %d %d %d %d %d %d %d", c, lhs("store_faction_of_party", c) or -1,
      pslot(c, S_LORD), pslot(c, S_OWNER), pslot(c, S_SIEGE), pslot(c, S_READY), sg.fit({ c }), sg.fit(sg.defenders(c)),
      lhs("store_distance_to_party_from_party", c, 0) or 0, pslot(c, nc.S_VILLAGE_STATE))
  end
  return table.concat(out, "\n")
end

function sg.run()
  local ok, err = pcall(sg.map_tick)
  if not ok and not sg.err_logged then
    sg.err_logged = true
    status("siege ERROR " .. tostring(err))
  end
end

function sg.map_tick()
  local t = now_ms()
  if npc.mine then
    if t - sg.host_at >= 1000 then
      sg.host_at = t
      sg.host_tick()
      sg.show()
    end
    return
  end
  if sg.open then
    sg.close()
  end
  local act, c = gv("g_rp_siege_act", 0), gv("g_rp_siege_center", -1)
  if act > 0 then
    sv("g_rp_siege_act", 0)
    if sg.ACTIONS[act] and sg.walled(c) then
      link_send_event("SIEGE", sg.ACTIONS[act] .. "|" .. c)
    end
  end
  if t - sg.at >= 1000 then
    sg.at = t
    sg.show()
  end
end
end)()

-- ---- Kingdoms the players found (server: kingdom.py) ----
-- "KGT" names them all. Each has a faction here (fac_rp_kingdom_1 ..); the world
-- host gives the land of the members to it and sets it against its enemies,
-- the kingdoms' own rules do the rest. The menu (rp_kingdom) shows what
-- wor_king_text and wor_king_row say.
_G.wor_king = {};
(function()
local kg, sg = _G.wor_king, _G.wor_siege
local LANDS, FIRST, MOST, ROWS = 37, 38, 4, 10
local KING_LO, KING_HI, PLAYER = 15, 20, 13
local HATED, DAY, DUE_MS = -40, 24, 30000
local COLORS = { { "Red", 0xCC3333 }, { "Blue", 0x3366DD }, { "Green", 0x339944 }, { "Gold", 0xDDAA22 },
  { "Purple", 0x8844BB }, { "Orange", 0xEE7722 }, { "White", 0xEEEEEE }, { "Black", 0x555555 } }
local FRIENDS = { 34, 36, 37 }               -- other players' parties and their land
local KNIGHT_LO, KNIGHT_HI = 261, 380        -- the lords who can be won over
local LORD_RANGE = 15000
kg.lords = {}                                -- lord who changed sides -> his faction
kg.version, kg.all, kg.of, kg.invited, kg.due, kg.at, kg.due_at = 0, {}, {}, {}, 0, 0, 0
kg.page, kg.rows, kg.named = "main", {}, {}

local function me()
  return link.me or gv("g_rp_local_slot", -1)
end

local function who(slot)
  return slot == me() and "You" or oth.name(slot)
end

local function relation(a, b)
  return lhs("store_relation", a, b) or 0
end

local function relate(a, b, v)
  if relation(a, b) ~= v then
    pcall(game.set_relation, a, b, v)
  end
end

local function faction_name(f)
  pcall(game.str_store_faction_name, 1, f)
  local name = tostring(game.sreg[1] or "")
  return name ~= "" and name or ("kingdom " .. f)
end

function kg.mine()
  return kg.all[kg.of[me()] or -1]
end

-- The faction a player's land belongs to.
function kg.faction(slot)
  return kg.of[slot] and FIRST + kg.of[slot] or LANDS
end

function kg.is_ours(f)
  return f ~= nil and f >= LANDS and f < FIRST + MOST
end

local function pairs_of(text)
  local out = {}
  for a, b in tostring(text):gmatch("(%d+)%.(%d+)") do
    out[tonumber(a)] = tonumber(b)
  end
  return out
end

link_on("KGT", function(data)
  local version, _hour, all, invited, due, lords =
    tostring(data or ""):match("^(%d+)|(%d+)|([^|]*)|([%d,]*)|(%d+)|?([%d%.,]*)$")
  version = tonumber(version or "")
  if not version or version < kg.version then
    return
  end
  local before = kg.mine()
  kg.version, kg.all, kg.of, kg.invited, kg.due = version, {}, {}, {}, tonumber(due)
  kg.lords = pairs_of(lords)
  for row in all:gmatch("[^;]+") do
    local k, color, king, members, treasury, tax, wars, truces, offers, heir, name =
      row:match("^(%d+):(%d+):(%d+):([%d,]+):(%d+):(%d+):([%d%.,]*):([%d%.,]*):([%d%.,]*):(%-?%d+):(.+)$")
    if k then
      local v = { color = tonumber(color), king = tonumber(king), members = {}, treasury = tonumber(treasury),
        tax = tonumber(tax), wars = pairs_of(wars), truces = pairs_of(truces), offers = pairs_of(offers),
        heir = tonumber(heir), name = name }
      for s in members:gmatch("%d+") do
        v.members[#v.members + 1] = tonumber(s)
        kg.of[tonumber(s)] = tonumber(k)
      end
      kg.all[tonumber(k)] = v
    end
  end
  for k in invited:gmatch("%d+") do
    kg.invited[#kg.invited + 1] = tonumber(k)
  end
  -- Peace: nobody holds the war against him any more.
  local now = kg.mine()
  if before and now and not npc.mine then
    for f in pairs(before.wars) do
      if not now.wars[f] and relation(f, PLAYER) < 0 then
        nc.call("set_player_relation_with_faction", f, 0)
      end
    end
  end
  kg.at, sg.at = -1e9, -1e9
end)

-- ---- lords of the game who serve a kingdom ----
local function lord_name(t)
  pcall(game.str_store_troop_name, 1, t)
  return tostring(game.sreg[1] or ("lord " .. t))
end

link_on("KLORD", function(data)
  local what, t, name = tostring(data or ""):match("^(%a+)|(%d+)|(.+)$")
  local text = ({ yes = "%s now serves %s.", no = "%s does not want to serve %s.",
    left = "The treasury is empty: %s has left %s.", sent = "%s has been sent away from %s." })[what]
  if text then
    pcall(game.display_message, "[WoR] " .. text:format(lord_name(tonumber(t)), name), what == "yes" and 0xFF66FFCC or 0xFFFFFFAA)
  end
end)

-- The world host: he changes sides, without the land he had from his king.
local TOWN_LORD, ORIGINAL, CENTERS = 7, 14, { 22, 201 }
local function move_lord(t, f)
  for c = CENTERS[1], CENTERS[2] do
    if lhs("party_get_slot", c, TOWN_LORD) == t and lhs("store_faction_of_party", c) ~= f then
      pcall(game.party_set_slot, c, TOWN_LORD, -1)
    end
  end
  nc.call("change_troop_faction", t, f)
  status("lord " .. t .. " now belongs to faction " .. f)
end

function kg.host_lords()
  for t = KNIGHT_LO, KNIGHT_HI do
    local now, want = lhs("store_troop_faction", t) or -1, kg.lords[t]
    if not want and now >= FIRST and now < FIRST + MOST and kg.version > 0 then
      want = lhs("troop_get_slot", t, ORIGINAL)          -- nobody pays him any more
    end
    if want and want > 0 and now > 0 and now ~= want then
      move_lord(t, want)
    end
  end
end

-- ---- the map ----
function kg.show()
  for k = 0, MOST - 1 do
    local v, f = kg.all[k], FIRST + k
    for _, s in ipairs({ 8, 11 }) do         -- marshal and leader: 0 would be this game's own player
      if lhs("faction_get_slot", f, s) ~= -1 then
        pcall(game.faction_set_slot, f, s, -1)
      end
    end
    if v then
      local mark = v.name .. v.color
      if kg.named[k] ~= mark then
        kg.named[k] = mark
        pcall(game.faction_set_name, f, v.name)
        pcall(game.faction_set_color, f, (COLORS[v.color + 1] or COLORS[1])[2])
      end
    end
    for n = KING_LO, KING_HI do
      relate(f, n, v and v.wars[n] and HATED or 0)
    end
    for _, o in ipairs(FRIENDS) do
      relate(f, o, 100)
    end
    if not npc.mine then
      relate(f, PLAYER, v and kg.of[me()] == k and 100 or 0)
    end
  end
  local own = kg.mine()
  if own and not npc.mine then
    for f in pairs(own.wars) do
      if relation(f, PLAYER) > HATED then
        nc.call("set_player_relation_with_faction", f, HATED)
      end
    end
  end
end

-- The world host: every place shows the faction of its owner.
function kg.host_tick()
  for c, o in pairs(sg.owners) do
    local now, want = lhs("store_faction_of_party", c) or -1, kg.faction(o.slot)
    if kg.is_ours(now) and now ~= want then
      pcall(game.party_set_faction, c, want)
      status("center " .. c .. " now belongs to faction " .. want)
    end
  end
end

-- ---- how he stands with the kingdoms of the game ----
-- "relation,.. of kingdom 1 to 6|kingdom he serves|by oath|contract until day"
function kg.stand()
  local r = {}
  for f = KING_LO, KING_HI do
    r[#r + 1] = relation(f, PLAYER)
  end
  return string.format("%s|%d|%d|%d", table.concat(r, ","), gv("players_kingdom", 0) or 0,
    gv("player_has_homage", 0) or 0, gv("mercenary_service_next_renew_day", 0) or 0)
end

link_on("STAND", function(data)
  kg.stood = tostring(data or "")
end)

local function stand_tick(t)
  if not kg.stood or not npc.ready then
    return
  end
  if not kg.stand_done then
    kg.stand_done = true
    local rel, serves, oath, day = kg.stood:match("^([%-%d,]+)|(%d+)|(%d+)|(%-?%d+)$")
    if rel then
      serves = tonumber(serves)
      if serves >= KING_LO and serves <= KING_HI and gv("players_kingdom", 0) ~= serves then
        nc.call("player_join_faction", serves)
      end
      sv("player_has_homage", tonumber(oath))
      sv("mercenary_service_next_renew_day", tonumber(day))
      local f = KING_LO
      for v in rel:gmatch("%-?%d+") do
        if relation(f, PLAYER) ~= tonumber(v) then
          nc.call("set_player_relation_with_faction", f, tonumber(v))
        end
        f = f + 1
      end
      status("standing restored " .. kg.stood)
    end
    kg.told = kg.stand()
  elseif t - (kg.stand_at or 0) >= 5000 then
    kg.stand_at = t
    local now = kg.stand()
    if now ~= kg.told then
      kg.told = now
      link_send_event("STAND", now)
    end
  end
end

-- ---- money ----
-- The server needs his state as it is now, like in a trade.
function kg.money(what, gold)
  if not pstate.done or pstate.fix or not npc.ready then
    return false
  end
  local state = pstate.read()
  pstate.last = state
  kg.paying = now_ms()                       -- the new state is not from a trade
  link_send_event("KING", what .. "|" .. (gold and gold .. "|" or "") .. state)
  return true
end

function kg.map_tick()
  local t = now_ms()
  if t - kg.at >= 1000 then
    kg.at = t
    if npc.mine then
      kg.host_tick()
      kg.host_lords()
    end
    kg.show()
  end
  if npc.mine then
    return
  end
  stand_tick(t)
  if kg.ask then
    local ask = kg.ask
    kg.ask = nil
    _G.wor_social.prompt(ask.title, ask.fn)
  end
  if kg.due > 0 and t - kg.due_at >= DUE_MS and (lhs("store_troop_gold", 0) or 0) > 0 then
    if kg.money("due") then
      kg.due_at = t
    end
  end
end

function kg.run()
  local ok, err = pcall(kg.map_tick)
  if not ok and not kg.err_logged then
    kg.err_logged = true
    status("kingdom ERROR " .. tostring(err))
  end
end

-- ---- the menu ----
-- A page returns its text and adds rows: row(text, page or function). A
-- function sends something, and the menu closes.
local page = {}

local function row(text, to)
  kg.rows[#kg.rows + 1] = { text, to }
end

local function send(...)
  local data = table.concat({ ... }, "|")
  return function()
    link_send_event("KING", data)
  end
end

local function names(list)
  local out = {}
  for _, s in ipairs(list) do
    out[#out + 1] = who(s)
  end
  return table.concat(out, ", ")
end

local function days_left(until_hour)
  return math.max(1, math.ceil((until_hour - (lhs("store_current_hours") or 0)) / DAY))
end

function page.main()
  local v = kg.mine()
  if not v then
    local text = "You do not belong to a kingdom of the players."
    for _, k in ipairs(kg.invited) do
      local other = kg.all[k]
      if other then
        text = text .. "^^" .. who(other.king) .. " invites you to join " .. other.name .. "."
        row("Join " .. other.name .. ".", send("yes", k))
        row("Decline " .. other.name .. ".", send("no", k))
      end
    end
    for c, o in pairs(sg.owners) do
      if o.slot == me() and sg.walled(c) then
        row("Found a kingdom.", "color")
        break
      end
    end
    if #kg.rows == 0 then
      text = text .. "^^To found one you need a castle or a town of your own. Or let a king invite you."
    end
    return text
  end
  local text = v.name .. "^^King: " .. who(v.king) .. "^Members: " .. names(v.members)
    .. "^Treasury: " .. v.treasury .. " denars^Tax: " .. v.tax .. "% of the income of a member's land"
  for f in pairs(v.wars) do
    text = text .. "^At war with " .. faction_name(f) .. (v.offers[f] and ", who offers peace" or "")
  end
  if kg.due > 0 then
    text = text .. "^You still owe " .. kg.due .. " denars of tax."
  end
  if v.king == me() then
    row("War and peace.", "war")
    row("Invite somebody.", "invite")
    if #v.members > 1 then
      row("Give land to a member.", "land")
      row("The members.", "members")
    end
    row("Lords.", "lords")
    row("Set the tax.", "tax")
    row("Take gold out of the treasury.", "take")
  end
  row("Pay gold into the treasury.", "pay")
  row("Leave the kingdom.", "leave")
  return text
end

function page.lords()
  local own = kg.of[me()] + FIRST
  local n, near = 0, {}
  for t, f in pairs(kg.lords) do
    if f == own then
      n = n + 1
      row("Send " .. lord_name(t) .. " away.", send("unlord", t))
    end
  end
  pcall(game.set_fixed_point_multiplier, 1000)
  for t = KNIGHT_LO, KNIGHT_HI do
    local p, f = npc_party(t), lhs("store_troop_faction", t) or -1
    if p and f >= KING_LO and f <= KING_HI and not kg.lords[t] then
      pcall(game.party_get_position, 6, 0)
      pcall(game.party_get_position, 7, p)
      local d = lhs("get_distance_between_positions", 6, 7) or 1e9
      if d <= LORD_RANGE then
        near[#near + 1] = { d, t, f }
      end
    end
  end
  table.sort(near, function(a, b) return a[1] < b[1] end)
  for _, l in ipairs(near) do
    row("Ask " .. lord_name(l[2]) .. " of " .. faction_name(l[3]) .. ".", send("lord", l[2]))
  end
  return "Lords who serve you ride with their own men, fight your wars and help on your walls. " .. (n == 0 and "You have none."
    or "You have " .. n .. ".")
    .. "^^A lord wants 2000 denars from your treasury when he joins and 300 every week. Is it empty, he goes back."
    .. " He says yes more easily when your kingdom has much land and he has none. You can have two for each castle or town."
    .. (#near == 0 and "^^No lord of another kingdom is close by." or "")
end

function page.color()
  for i, c in ipairs(COLORS) do
    row(c[1] .. ".", function()
      kg.ask = { title = "The name of your kingdom", fn = function(name)
        link_send_event("KING", "found|" .. (i - 1) .. "|" .. name)
      end }
    end)
  end
  return "Choose the colour of your kingdom. After that you write its name."
end

function page.war()
  local v = kg.mine()
  for f = KING_LO, KING_HI do
    local name = faction_name(f)
    if v.wars[f] then
      row((v.offers[f] and "Accept the peace offer of " or "Make peace with ") .. name .. ".", send("peace", f))
    elseif not v.truces[f] then
      row("Declare war on " .. name .. ".", send("war", f))
    end
  end
  local text = "You decide about war and peace for all members."
    .. "^^A kingdom only talks about peace some weeks after the war began. It wants gold from your treasury, more for every castle you took."
  for f, till in pairs(v.truces) do
    text = text .. "^Peace with " .. faction_name(f) .. " for " .. days_left(till) .. " more days."
  end
  return text
end

function page.invite()
  local slots = {}
  for slot in pairs(oth.by) do
    if not kg.of[slot] then
      slots[#slots + 1] = slot
    end
  end
  table.sort(slots)
  for _, slot in ipairs(slots) do
    row(oth.name(slot) .. ".", send("invite", slot))
  end
  return #slots > 0 and "Whom do you want to invite?" or "There is nobody without a kingdom."
end

function page.members()
  local v = kg.mine()
  for _, s in ipairs(v.members) do
    if s ~= me() then
      if v.heir ~= s then
        row("Make " .. oth.name(s) .. " your heir.", send("heir", s))
      end
      row("Send " .. oth.name(s) .. " away.", send("kick", s))
    end
  end
  return "Your heir becomes king when you leave. Who is sent away gives back the land he has from you."
    .. (v.heir >= 0 and "^^Your heir is " .. oth.name(v.heir) .. "." or "")
end

function page.land()
  local list = {}
  for c, o in pairs(sg.owners) do
    if o.slot == me() and sg.walled(c) then
      list[#list + 1] = c
    end
  end
  table.sort(list)
  for _, c in ipairs(list) do
    row(sg.place(c) .. ".", function()
      kg.gift, kg.page = c, "gift"
      return "stay"
    end)
  end
  return #list > 0 and "Which of your places do you want to give away? Its villages and its garrison go with it."
    or "You have no castle or town to give away."
end

function page.gift()
  for _, s in ipairs(kg.mine().members) do
    if s ~= me() then
      row(oth.name(s) .. ".", send("give", kg.gift, s))
    end
  end
  return "Who shall have " .. sg.place(kg.gift) .. "?"
end

function page.tax()
  for _, tax in ipairs({ 0, 10, 20, 30, 40, 50 }) do
    if tax ~= kg.mine().tax then
      row(tax .. "%.", send("tax", tax))
    end
  end
  return "How much of their land's weekly income shall the members pay into the treasury? Now it is " .. kg.mine().tax .. "%."
end

local function amounts(what, most)
  for _, n in ipairs({ 100, 500, 1000, 5000, 10000, 50000 }) do
    if n < most then
      row(n .. " denars.", function() kg.money(what, n) end)
    end
  end
  if most > 0 then
    row("All: " .. most .. " denars.", function() kg.money(what, most) end)
  end
end

function page.pay()
  amounts("pay", lhs("store_troop_gold", 0) or 0)
  return "The treasury has " .. kg.mine().treasury .. " denars. How much do you want to pay?"
end

function page.take()
  amounts("take", kg.mine().treasury)
  return "The treasury has " .. kg.mine().treasury .. " denars. How much do you want to take?"
end

function page.leave()
  row("Yes, leave " .. kg.mine().name .. ".", send("leave"))
  return "Do you really want to leave? You keep the land you took yourself. What the king gave you goes back to him."
end

_G.wor_king_open = function()
  kg.page, kg.from = "main", 0
end

_G.wor_king_text = function()
  if kg.page ~= "main" and kg.page ~= "color" and not kg.mine() then
    kg.page = "main"
  end
  kg.rows = {}
  local text = page[kg.page]()
  row(kg.page == "main" and "Back." or "Go back.", function()
    if kg.page ~= "main" then
      kg.page, kg.from = "main", 0
      return "stay"
    end
  end)
  -- more rows than the menu has: leaf through them
  local from = kg.from or 0
  if #kg.rows > ROWS then
    local cut = {}
    for i = from + 1, math.min(from + ROWS - 1, #kg.rows) do
      cut[#cut + 1] = kg.rows[i]
    end
    local next_from = from + ROWS - 1 < #kg.rows and from + ROWS - 1 or 0
    cut[#cut + 1] = { "More ...", function()
      kg.from = next_from
      return "stay"
    end }
    kg.rows = cut
  end
  sv("g_rp_king_rows", #kg.rows)
  return text
end

_G.wor_king_row = function(i)
  local r = kg.rows[tonumber(i) + 1]
  return r and r[1] or " "
end

_G.wor_king_pick = function(i)
  local r, stay = kg.rows[tonumber(i) + 1], false
  if r and type(r[2]) == "string" then
    kg.page, kg.from, stay = r[2], 0, true
  elseif r then
    stay = r[2]() == "stay"
  end
  sv("g_rp_king_stay", stay and 1 or 0)
end

-- Tests: "" the state, "ask" the window for the name, "do|<order>" as if the menu sent it, "menu" the page now, "pick|<row>"
function kg.command(a, b)
  if a == "ask" then
    kg.ask = { title = "The name of your kingdom", fn = function(name) status("name " .. name) end }
    return "opens"
  elseif a == "do" then
    b = tostring(b):gsub(",", "|")
    local what, gold = b:match("^(%a+)|?(%d*)")
    if what == "pay" or what == "take" then
      return tostring(kg.money(what, tonumber(gold)))
    end
    link_send_event("KING", b)
    return "sent " .. b
  elseif a == "lords" then
    local out = {}
    for t, f in pairs(kg.lords) do
      local p = npc_party(t)
      out[#out + 1] = string.format("%d want=%d is=%s party=%s of=%s size=%s kind=%s", t, f, tostring(lhs("store_troop_faction", t)),
        tostring(p), tostring(p and lhs("store_faction_of_party", p)), tostring(p and lhs("party_get_num_companions", p)),
        tostring(lhs("troop_get_slot", t, 2)))
    end
    return #out > 0 and table.concat(out, "\n") or "none"
  elseif a == "pick" then
    _G.wor_king_pick(tonumber(b))
    a = "menu"
  end
  if a == "menu" then
    local out = { _G.wor_king_text() }
    for i, r in ipairs(kg.rows) do
      out[#out + 1] = (i - 1) .. " " .. r[1]
    end
    return table.concat(out, "\n")
  end
  local out = { "version " .. kg.version .. " due " .. kg.due .. " invited " .. table.concat(kg.invited, ",") .. " stand " .. kg.stand() }
  for k, v in pairs(kg.all) do
    local r = {}
    for f = KING_LO, KING_HI do
      r[#r + 1] = relation(FIRST + k, f)
    end
    out[#out + 1] = string.format("K %d %d %s %d %d %s %s", k, v.king, table.concat(v.members, ","), v.treasury, v.tax,
      table.concat(r, ","), v.name)
  end
  return table.concat(out, "\n")
end
end)()

-- ---- Taverns, companions and tournaments (NT|epoch|age|town,...;k<troop>,town) ----
-- The world owner rolls who is where. What the players did with it comes from
-- the server for each of them (event TAV, towns.py): mercenaries that are gone,
-- whose companion somebody is, tournaments this player has been in.
_G.wor_nt = {};
(function()
local nt = _G.wor_nt
local TOWN_LO, TOWN_HI = 22, 43
local COMP_LO, COMP_HI = 239, 254
local GUESTS = { 940, 942 }                  -- drunk, fight promoter: local once they have moved
local COPIED = { 446, 95, 96, 97, 98, 99, 443, 156 }     -- after town, roll; the count goes third
local S_ROLL, S_COUNT, S_LEFT, S_PLAYED = 1013, 1014, 447, 1015
local S_OCC, S_CENTER, S_PRICE = 2, 12, 141
local MINE = 5                               -- slot 2 of a troop: the player's companion
local REPLAY_MS = 5000
nt.rows, nt.home, nt.guest = {}, {}, {}      -- town rows; where the world has each companion and guest
nt.taken, nt.owner, nt.played = {}, {}, {}
nt.version, nt.applied, nt.at = 0, 0, 0

local function pslot(p, s)
  return lhs("party_get_slot", p, s) or 0
end

local function tslot(t, s)
  return lhs("troop_get_slot", t, s) or 0
end

local function set(p, s, v)
  if pslot(p, s) ~= v then
    pcall(game.party_set_slot, p, s, v)
  end
end

local function tset(t, s, v)
  if tslot(t, s) ~= v then
    pcall(game.troop_set_slot, t, s, v)
  end
end

-- town,roll,mercenary troop,number,broker,traveller,his faction,bookseller,minstrel,woman,tournament days
function nt.row(c)
  local v = { c, pslot(c, S_ROLL), pslot(c, COPIED[1]), pslot(c, S_COUNT) }
  for i = 2, #COPIED do
    v[#v + 1] = pslot(c, COPIED[i])
  end
  return table.concat(v, ",")
end

function nt.export()
  local parts = {}
  for c = TOWN_LO, TOWN_HI do
    parts[#parts + 1] = nt.row(c)
  end
  for t = COMP_LO, COMP_HI do
    local at = tslot(t, S_CENTER)
    -- hired by a player: where the world had him last
    if at <= 0 and nt.owner[t] then
      at = nt.home[t] or at
    end
    nt.home[t] = at
    parts[#parts + 1] = "k" .. t .. "," .. at
  end
  for _, t in ipairs(GUESTS) do
    parts[#parts + 1] = "k" .. t .. "," .. tslot(t, S_CENTER)
  end
  link.nt_out = "NT|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
end

-- The world's table with what the players did to it.
function nt.show()
  local me = link.me
  for c = TOWN_LO, TOWN_HI do
    local gone = nt.taken[c]
    local n = pslot(c, S_COUNT)
    if gone and gone[1] == pslot(c, S_ROLL) then
      n = math.max(0, n - gone[2])
    end
    if gv("g_rp_hire_town", 0) ~= c and not (nt.asked and nt.asked.town == c) then
      set(c, S_LEFT, n)
    end
    set(c, S_PLAYED, nt.played[c] and 1 or 0)
  end
  if _G.wor_is_host and _G.wor_is_host() then
    return
  end
  for t = COMP_LO, COMP_HI do
    local other = nt.owner[t] and nt.owner[t] ~= me
    local occ = tslot(t, S_OCC)
    if occ == MINE and other then
      nt.let_go(t)
    elseif occ == 0 then
      if other then
        tset(t, S_CENTER, -1)
      elseif nt.home[t] and not nt.owner[t] and tslot(t, 8) <= 0 and tslot(t, 150) == 0 then
        tset(t, S_CENTER, nt.home[t])
      end
    end
  end
end

-- Another player was faster: he leaves again, and the pay comes back.
function nt.let_go(t)
  if (lhs("party_count_companions_of_type", 0, t) or 0) > 0 then
    pcall(game.party_remove_members, 0, t, 1)
  end
  tset(t, S_OCC, 0)
  tset(t, S_CENTER, -1)
  local paid = gv("g_rp_comp_troop", -1) == t and gv("g_rp_comp_paid", 0) or 0
  if paid > 0 then
    pcall(game.troop_add_gold, 0, paid)
    tset(t, S_PRICE, paid)
    sv("g_rp_comp_paid", 0)
  end
  status("companion " .. t .. " belongs to player " .. tostring(nt.owner[t]) .. ", paid back " .. paid)
  pcall(game.display_message, "[WoR] That companion has already joined another player."
    .. (paid > 0 and " You got your " .. paid .. " denars back." or ""), 0xFFFF6666)
end

function nt.apply()
  local t = now_ms()
  if link.nt_in_new then
    link.nt_in_new = false
    nt.rows = {}
    for row in ((link.nt_in or ""):match("^NT|%-?%d+|%-?%d+|(.*)$") or ""):gmatch("[^;]+") do
      local who, at = row:match("^k(%d+),(-?%d+)$")
      if who then
        who, at = tonumber(who), tonumber(at)
        if who >= COMP_LO and who <= COMP_HI then
          nt.home[who] = at
          if npc.mine and tslot(who, S_OCC) == 0 then
            tset(who, S_CENTER, at)
          end
        elseif nt.guest[who] ~= at then
          nt.guest[who] = at
          for _, g in ipairs(GUESTS) do
            if g == who then
              tset(who, S_CENTER, at)
            end
          end
        end
      else
        local v = {}
        for n in row:gmatch("-?%d+") do
          v[#v + 1] = tonumber(n)
        end
        if #v == 3 + #COPIED and v[1] >= TOWN_LO and v[1] <= TOWN_HI then
          nt.rows[#nt.rows + 1] = v
        end
      end
    end
  elseif npc.mine or #nt.rows == 0 or t - nt.at < REPLAY_MS then
    return
  end
  nt.at = t
  nt.applied = nt.applied + 1
  for _, v in ipairs(nt.rows) do
    local c = v[1]
    set(c, S_ROLL, v[2])
    set(c, COPIED[1], v[3])
    set(c, S_COUNT, v[4])
    for i = 2, #COPIED do
      set(c, COPIED[i], v[3 + i])
    end
  end
  nt.show()
end

link_on("TAV", function(data)
  local version, taken, owner, played = tostring(data or ""):match("^(%d+)|([%d:/]*)|([%d:/]*)|([%d/]*)$")
  version = tonumber(version or "")
  if not version or version < nt.version then
    return
  end
  nt.version = version
  nt.taken, nt.owner, nt.played = {}, {}, {}
  for c, roll, n in taken:gmatch("(%d+):(%d+):(%d+)") do
    nt.taken[tonumber(c)] = { tonumber(roll), tonumber(n) }
  end
  for t, s in owner:gmatch("(%d+):(%d+)") do
    nt.owner[tonumber(t)] = tonumber(s)
  end
  for c in played:gmatch("%d+") do
    nt.played[tonumber(c)] = true
  end
  nt.news = true
end)

-- A tournament together with others: who enters it waits for them in the town
-- (arena.py), then all fight in the arena of a battle server.
local function town_name(c)
  pcall(game.str_store_party_name, 1, c)
  return tostring(game.sreg[1] or "")
end

local function arena_say(text, color)
  pcall(game.display_message, "[WoR] " .. text, color or 0xFF66FFCC)
  status("arena: " .. text)
end

link_on("ARENA", function(data)
  local what, town, rest = tostring(data or ""):match("^(%a+)|(%d+)|?(.*)$")
  town = tonumber(town or "")
  if not town then
    return
  end
  if what == "open" then
    local name, sec = rest:match("^(.*)|(%d+)$")
    arena_say(tostring(name) .. " enters the tournament of " .. town_name(town) .. ". Be there within " .. tostring(sec)
      .. " seconds to fight on the same side.")
  elseif what == "in" then
    local names, sec = rest:match("^(.*)|(%d+)$")
    arena_say("Fighting together here: " .. tostring(names) .. ". It begins in " .. tostring(sec)
      .. " seconds, or when all in town have come.")
  elseif what == "alone" then
    arena_say("Nobody else came. You can still join the tournament alone.", 0xFFFFFFAA)
  elseif what == "over" then
    local won, rounds = rest:match("^(%d)|(%d+)$")
    if won ~= "1" then
      arena_say("You are out of the tournament of " .. town_name(town) .. ". Rounds won: " .. tostring(rounds) .. ".", 0xFFFFAAAA)
      return
    end
    -- the prize of the game's own menu town_tournament_won
    nc.call("change_troop_renown", 0, 20)
    nc.call("change_player_relation_with_center", town, 1)
    pcall(game.add_xp_to_troop, 250, 0)
    pcall(game.troop_add_gold, 0, 200)
    arena_say("You have won the tournament of " .. town_name(town) .. "! Your prize: 200 denars, and the crowd knows your name.")
  end
end)

link_on("HIRED", function(data)
  local town, troop, n = tostring(data or ""):match("^(%d+),(%d+),(%d+)$")
  local a = nt.asked
  nt.asked = nil
  if not a or a.town ~= tonumber(town) then
    return
  end
  troop, n = tonumber(troop), tonumber(n)
  if n > 0 then
    pcall(game.troop_remove_gold, 0, math.min(a.cost, lhs("store_troop_gold", 0) or 0))
    pcall(game.party_add_members, 0, troop, n)
    pcall(game.display_message, "[WoR] " .. n .. (n == 1 and " mercenary has" or " mercenaries have") .. " joined you.", 0xFF66FFCC)
  else
    pcall(game.display_message, "[WoR] Another player hired them first. You paid nothing.", 0xFFFF6666)
  end
  status("hired " .. n .. " of troop " .. troop .. " in town " .. town .. " for " .. (n > 0 and a.cost or 0))
  nt.news = true
end)

function nt.mine()
  local list = {}
  for t = COMP_LO, COMP_HI do
    if tslot(t, S_OCC) == MINE then
      list[#list + 1] = t
    end
  end
  return list
end

-- Runs on every screen: men are hired and tournaments begin off the map.
function nt.tick()
  if (_G.wor_is_host and _G.wor_is_host()) or not link.me then
    return
  end
  local town = gv("g_rp_hire_town", 0)
  if town > 0 then
    sv("g_rp_hire_town", 0)
    if link.up then
      nt.asked = { town = town, cost = gv("g_rp_hire_cost", 0) }
      link_send_event("HIRE", town .. "," .. pslot(town, S_ROLL) .. "," .. gv("g_rp_hire_count", 0))
    else
      nt.news = true
      pcall(game.display_message, "[WoR] No connection to the server: they stay here.", 0xFFFF6666)
    end
  end
  town = gv("g_rp_arena_town", 0)
  if town > 0 then
    sv("g_rp_arena_town", 0)
    if link.up then
      link_send_event("ARENA", "enter|" .. town)
    else
      arena_say("No connection to the server.", 0xFFFF6666)
    end
  end
  town = gv("g_rp_tournament_town", 0)
  if town > 0 then
    sv("g_rp_tournament_town", 0)
    if not nt.played[town] then
      nt.played[town] = true
      link_send_event("TOUR", tostring(town))
    end
  end
  if not pstate.done or nt.version == 0 or not _G.wor_quest.done then
    return
  end
  if not nt.back then
    -- One who was away on an errand when the game was closed: he is back.
    nt.back = true
    for t, s in pairs(nt.owner) do
      if s == link.me and t >= COMP_LO and t <= COMP_HI and tslot(t, S_OCC) == 0 then
        nt.join(t)
        pcall(game.party_add_members, 0, t, 1)
        status("companion " .. t .. " is back")
      end
    end
  end
  if nt.news then
    nt.news = false
    nt.show()
  end
  local mine = table.concat(nt.mine(), "/")
  if mine ~= nt.told then
    nt.told = mine
    link_send_event("COMP", mine)
  end
end

-- He is in the player's army (restored from the server) or not any more.
function nt.join(t)
  if t >= COMP_LO and t <= COMP_HI then
    tset(t, S_OCC, MINE)
    tset(t, S_CENTER, -1)
  end
end

function nt.leave(t)
  if t >= COMP_LO and t <= COMP_HI and tslot(t, S_OCC) == MINE then
    tset(t, S_OCC, 0)
  end
end
end)()

-- ---- Quests of this player, kept by the server (QST, QRESTORE) ----
-- Every quest runs in this player's game only, its parties too (slot 401 = 3).
-- A game starts from nothing each time, so what a quest is made of is sent to
-- the server and put back: text, quest slots, the module's $qst_ values, the
-- quest's parties and companions who are away. Entries joined by ";":
--   q<no>,<state>,<giver>,<text>,<slot>=<v>,...     s<no>,<days until offered again>
--   (slot 8=n<id>: a party of the shared world, by its number there)
--   g<name>,<v>    p<no>,<template>,<x>,<y>,<army>,<behaviour>,<object>,<flags>,<who means it>
--   a<companion>,<slot>=<v>,...
_G.wor_quest = {};
(function()
local qu = _G.wor_quest
local QUESTS, SLOTS = 95, 30
local S_WAIT, S_PARTY = 25, 8
local LEND_COMPANION, TROUBLE, LOOTERS_Q, T_LOOTERS = 11, 31, 34, 10
local TRACK_DOWN, FIND_MS = 53, 60000
local TROUBLE_LAND, TROUBLE_SEA = 26, 20
local PF_DEFAULT, PF_QUEST = 0x10000, 0x40000
local SAVE_MS = 4000
local COMP_LO, COMP_HI, AWAY_LO, AWAY_HI = 239, 254, 150, 156
local PARTY_GLOBALS = { "qst_bring_back_runaway_serfs_party_1", "qst_bring_back_runaway_serfs_party_2",
  "qst_bring_back_runaway_serfs_party_3", "qst_follow_spy_spy_party", "qst_follow_spy_spy_partners_party" }
local GLOBALS = { "qst_bring_back_runaway_serfs_num_parties_fleed", "qst_bring_back_runaway_serfs_num_parties_returned",
  "qst_collect_taxes_currently_collecting", "qst_collect_taxes_halve_taxes", "qst_collect_taxes_hourly_income",
  "qst_collect_taxes_menu_counter", "qst_collect_taxes_total_hours", "qst_collect_taxes_unrest_counter",
  "qst_deliver_wine_debt", "qst_eliminate_bandits_infesting_village_num_bandits",
  "qst_eliminate_bandits_infesting_village_num_villagers", "qst_follow_spy_meeting_counter",
  "qst_follow_spy_meeting_state", "qst_follow_spy_no_active_parties", "qst_follow_spy_partner_back_in_town",
  "qst_follow_spy_run_away", "qst_follow_spy_spy_back_in_town", "qst_kill_local_merchant_center",
  "qst_train_peasants_against_bandits_currently_training", "qst_train_peasants_against_bandits_num_hours_trained",
  "escort_merchant_caravan_mode", "debt_to_merchants_guild" }
-- These count parties destroyed since the game began: kept as "how many since the quest began".
local COUNTED = { qst_troublesome_bandits_eliminated = "store_num_parties_destroyed",
  qst_troublesome_bandits_eliminated_by_player = "store_num_parties_destroyed_by_player" }
qu.text = {}
qu.wanted = {}                 -- quest -> number of a party that has not come over from the world yet

local function enc(s)
  return (tostring(s or ""):gsub("[^%w _.'!?-]", function(c) return string.format("%%%02X", c:byte()) end))
end

local function dec(s)
  return (tostring(s):gsub("%%(%x%x)", function(h) return string.char(tonumber(h, 16)) end))
end

local function qslot(q, s)
  return lhs("quest_get_slot", q, s) or 0
end

local function state_of(q)
  if not cf("check_quest_active", q) then
    return 0
  end
  return cf("check_quest_failed", q) and 3 or cf("check_quest_succeeded", q) and 2
    or cf("check_quest_concluded", q) and 4 or 1
end

-- Called by the module inside script_start_quest: the text is gone afterwards.
_G.wor_quest_started = function(q, _giver, text)
  qu.text[tonumber(q)] = tostring(text or "")
end

-- Called by the module while a quest is put back.
_G.wor_quest_text = function()
  return qu.say or ""
end

local function trouble_template()
  return qslot(TROUBLE, 28) == 1 and TROUBLE_SEA or TROUBLE_LAND
end

function qu.read()
  pcall(game.set_fixed_point_multiplier, 1000)
  local out, parties, no, active = {}, {}, {}, false
  local function mean(p, who)
    if not p or p <= 0 or not cf("party_is_active", p) or lhs("party_get_slot", p, 401) ~= 3 then
      return false
    end
    if not no[p] then
      parties[#parties + 1] = p
      no[p] = #parties
      parties["who" .. p] = {}
    end
    local w = parties["who" .. p]
    w[#w + 1] = who
    return true
  end
  for q = 0, QUESTS - 1 do
    local st = state_of(q)
    if st > 0 then
      active = true
      local e = { "q" .. q, st, qslot(q, 6), enc(qu.text[q]) }
      for s = 0, SLOTS do
        local v = qslot(q, s)
        if s == S_PARTY and mean(v, "q" .. q) then
          v = 0
        elseif s == S_PARTY and (qu.wanted[q] or nq.nid_of[v]) then
          e[#e + 1] = s .. "=n" .. (qu.wanted[q] or nq.nid_of[v])
          v = 0
        elseif s == 10 and q == LEND_COMPANION then
          v = v - (lhs("store_current_day") or 0)       -- the day he may leave
        end
        if v ~= 0 then
          e[#e + 1] = s .. "=" .. v
        end
      end
      out[#out + 1] = table.concat(e, ",")
    elseif qslot(q, S_WAIT) > 0 then
      out[#out + 1] = "s" .. q .. "," .. qslot(q, S_WAIT)
    end
  end
  if active then
    for _, name in ipairs(PARTY_GLOBALS) do
      mean(gv(name, -1), name)
    end
    if state_of(LOOTERS_Q) > 0 then
      for p in game.partiesIt() do
        if lhs("party_get_slot", p, 401) == 3 and lhs("party_get_template_id", p) == T_LOOTERS then
          mean(p, "looters")
        end
      end
    end
    for _, name in ipairs(GLOBALS) do
      if gv(name, 0) ~= 0 then
        out[#out + 1] = "g" .. name .. "," .. gv(name, 0)
      end
    end
    if state_of(TROUBLE) > 0 then
      for name, op in pairs(COUNTED) do
        out[#out + 1] = "g" .. name .. "," .. (gv(name, 0) - (lhs(op, trouble_template()) or 0))
      end
    end
    for i, p in ipairs(parties) do
      pcall(game.party_get_position, pstate.POS, p)
      local obj = lhs("get_party_ai_object", p) or -1
      out[#out + 1] = table.concat({ "p" .. i, lhs("party_get_template_id", p) or -1,
        lhs("position_get_x", pstate.POS) or 0, lhs("position_get_y", pstate.POS) or 0, lord_stacks_str(p),
        lhs("get_party_ai_behavior", p) or 0, no[obj] and ("p" .. no[obj]) or obj < npc.town_hi and obj or -1,
        lhs("store_faction_of_party", p) or 0, table.concat(parties["who" .. p], "+") }, ",")
    end
  elseif gv("debt_to_merchants_guild", 0) ~= 0 then
    out[#out + 1] = "gdebt_to_merchants_guild," .. gv("debt_to_merchants_guild", 0)
  end
  for t = COMP_LO, COMP_HI do
    if lhs("troop_get_slot", t, 2) == 5 and (lhs("troop_get_slot", t, AWAY_LO) or 0) > 0 then
      local e = { "a" .. t }
      for s = AWAY_LO, AWAY_HI do
        e[#e + 1] = s .. "=" .. (lhs("troop_get_slot", t, s) or 0)
      end
      out[#out + 1] = table.concat(e, ",")
    end
  end
  table.sort(out)
  return #out > 0 and table.concat(out, ";") or "-"
end

local function split(s)
  local f = {}
  for v in (s .. ","):gmatch("([^,]*),") do
    f[#f + 1] = v
  end
  return f
end

function qu.apply(data)
  local n, made, objects = 0, {}, {}
  pcall(game.set_fixed_point_multiplier, 1000)
  for e in tostring(data):gmatch("[^;]+") do
    local kind, f = e:sub(1, 1), split(e:sub(2))
    local q = tonumber(f[1])
    if kind == "a" and q and q >= COMP_LO and q <= COMP_HI then
      for i = 2, #f do
        local s, v = f[i]:match("^(%d+)=(-?%d+)$")
        if s then
          pcall(game.troop_set_slot, q, tonumber(s), tonumber(v))
        end
      end
      _G.wor_nt.join(q)
    elseif kind == "s" and q and q < QUESTS then
      pcall(game.quest_set_slot, q, S_WAIT, tonumber(f[2]) or 0)
    elseif kind == "q" and q and q < QUESTS and not cf("check_quest_active", q) then
      local function slots()
        for s = 0, SLOTS do                      -- what is not named was 0
          pcall(game.quest_set_slot, q, s, 0)
        end
        for i = 5, #f do
          local s, v = f[i]:match("^(%d+)=(-?%d+)$")
          s, v = tonumber(s), tonumber(v)
          local nid = f[i]:match("^" .. S_PARTY .. "=n(%d+)$")
          if nid then
            qu.wanted[q], qu.wanted_at = tonumber(nid), now_ms()
          end
          if s and s == 10 and q == LEND_COMPANION then
            v = v + (lhs("store_current_day") or 0)
          end
          if s and s <= SLOTS then
            pcall(game.quest_set_slot, q, s, v)
          end
        end
      end
      slots()
      qu.say = dec(f[4])
      sv("g_rp_quest_no", q)
      sv("g_rp_quest_giver", tonumber(f[3]) or -1)
      sv("g_rp_quest_state", tonumber(f[2]) or 1)
      run_script("remote_player_quest_restore")
      slots()                                    -- starting it set some of them again
      n = n + 1
    elseif kind == "g" then
      for _, name in ipairs(GLOBALS) do
        if name == f[1] then
          sv(name, tonumber(f[2]) or 0)
        end
      end
      if COUNTED[f[1]] then
        qu.counted = qu.counted or {}
        qu.counted[f[1]] = tonumber(f[2]) or 0
      end
    elseif kind == "p" and #f == 9 and tonumber(f[2]) and tonumber(f[2]) >= 0 then
      sv("g_rp_nq_tpl", tonumber(f[2]))
      sv("g_rp_nq_x", tonumber(f[3]) or 0)
      sv("g_rp_nq_y", tonumber(f[4]) or 0)
      sv("g_rp_nq_fac", tonumber(f[8]) or 0)
      sv("g_rp_nq_type", 0)
      run_script("remote_player_npc_proxy_spawn")
      local p = game.reg[0]
      if p and p > 0 then
        sv("g_rp_nq_party", p)
        run_script("remote_player_npc_keep_party")
        lord_apply_stacks(p, f[5])
        made[f[1]], objects[p] = p, { tonumber(f[6]) or 0, f[7], f[9] }
      end
    end
  end
  for name, v in pairs(qu.counted or {}) do      -- the quest's slots say which template
    sv(name, v + (lhs(COUNTED[name], trouble_template()) or 0))
  end
  qu.counted = nil
  for p, o in pairs(objects) do
    local target = o[2]:match("^p(%d+)$")
    target = target and made[target] or tonumber(o[2]) or -1
    pcall(game.party_set_ai_behavior, p, o[1])
    if target >= 0 then
      pcall(game.party_set_ai_object, p, target)
    end
    pcall(game.party_get_position, pstate.POS, p)
    pcall(game.party_set_ai_target_position, p, pstate.POS)
    pcall(game.party_set_flags, p, PF_DEFAULT, 0)
    for who in o[3]:gmatch("[^+]+") do
      local q = who:match("^q(%d+)$")
      if q then
        pcall(game.quest_set_slot, tonumber(q), S_PARTY, p)
      elseif who == "looters" then
        pcall(game.party_set_flags, p, PF_QUEST, 1)
        pcall(game.party_set_ai_patrol_radius, p, 2)
      else
        for _, name in ipairs(PARTY_GLOBALS) do
          if name == who then
            sv(name, p)
          end
        end
      end
    end
  end
  return n
end

link_on("QRESTORE", function(data)
  if not qu.done then
    qu.pending = tostring(data or "-")
  end
end)

-- The parties of the shared world arrive a moment after the quests do.
function qu.find()
  for q, nid in pairs(qu.wanted) do
    local p = nq.pid_of[nid]
    if p then
      pcall(game.quest_set_slot, q, S_PARTY, p)
      qu.wanted[q] = nil
    elseif now_ms() - qu.wanted_at > FIND_MS then
      qu.wanted[q] = nil
      nc.call("abort_quest", q, 0)
      pcall(game.display_message, "[WoR] The party one of your quests was about is gone. The quest is over.")
    end
  end
end

-- A battle won on the server never sees the menu that ends this quest.
function qu.won(p)
  if p and state_of(TRACK_DOWN) == 1 and not qu.wanted[TRACK_DOWN] and qslot(TRACK_DOWN, S_PARTY) == p then
    nc.call("succeed_quest", TRACK_DOWN)
  end
end

-- On the map only: a quest that is being talked about is not whole yet.
function qu.tick()
  if (_G.wor_is_host and _G.wor_is_host()) or not pstate.done or not npc.ready then
    return
  end
  if not qu.done then
    if qu.pending then
      local n = qu.apply(qu.pending)
      qu.done, qu.pending = true, nil
      status("quests put back: " .. n)
      if n > 0 then
        pcall(game.display_message, "[WoR] Your " .. n .. (n == 1 and " quest was" or " quests were") .. " restored from the server.")
      end
    end
    return
  end
  qu.find()
  local t = now_ms()
  if t - (qu.at or -SAVE_MS) >= SAVE_MS then
    qu.at = t
    local s = qu.read()
    if s ~= qu.told then
      qu.told = s
      link_send_event("QST", s)
    end
  end
  local freed = gv("g_rp_freed_lord", 0)
  if freed > 0 then
    sv("g_rp_freed_lord", 0)
    link_send_event("FREE", freed .. "," .. gv("g_rp_freed_at", 0))
  end
end
end)()

-- World owner: "tid,center" -- a player got this lord out of that prison.
link_on("FREE", function(data)
  local tid, at = tostring(data or ""):match("^(%d+),(%d+)$")
  tid, at = tonumber(tid), tonumber(at)
  if not tid or not npc.mine or lhs("troop_get_slot", tid, S_TROOP_PRISONER_OF) ~= at then
    status("freeing lord " .. tostring(tid) .. " ignored")
    return
  end
  pcall(game.party_remove_prisoners, at, tid, 1)
  if not nc.call("remove_troop_from_prison", tid) then
    pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, -1)
  end
  status("lord " .. tid .. " freed from the prison of " .. at)
end)

-- ---- Chat, trade and alliances with other players ----
-- The server decides everything here (social.py, trade.py). The menus of the
-- module (remote_player_encounter, remote_player_offer) only say what the
-- player chose; map_tick picks that up. The two windows are our own, drawn
-- like the panel above.
-- (A function of its own: Lua allows 200 local names in one.)
_G.wor_social = {};
(function()
local social = _G.wor_social
social.code = {}            -- player number -> how we stand (slot_party_rp_ally)
social.log = {}             -- the last chat lines: { text, color }
social.asks = {}            -- questions from others that wait for the menu
local SLOT_ALLY = 1012
local ALLIED, HE_ASKED = 3, 2
local KEY_ENTER, KEY_SHIFT, KEY_RSHIFT = 0x1c, 0x2a, 0x36
-- (Pure white would be -1 for the log on the map, which the engine draws black.)
local WHITE, GOLD, GREEN, PINK, GREY = 0xF4F4F4, 0xF5E2B0, 0x88FF66, 0xFFA0E0, 0x9A9A9A
local LOG_MAX, CHAT_ROWS = 60, 13

local function say(text, color)
  pcall(game.display_message, text, 0xFF000000 + (color or 0x66FFCC))
end

local function fields(data)
  local f = {}
  for v in (tostring(data) .. "|"):gmatch("([^|]*)|") do
    f[#f + 1] = v
  end
  return f
end

-- ---- windows ----
-- A window: { id, draw(w), run(w, t), click(w, overlay), closed(w) }.
-- Buttons made with w:button know what they do.
local function shown(w)
  return now_ms() - (w.last_run or -1e9) < 600
end

local function button(w, text, x, y, fn)
  ov_rect(x - 0.075, y, 0.15, 0.04, 0x6B4A16, 0xFF)
  local id = game.create_button_overlay(0, text, TF_CENTER_JUSTIFY)
  game.overlay_set_position(id, ppos(x, y + 0.008))
  game.overlay_set_size(id, ppos(1.1, 1.1))
  game.overlay_set_color(id, GOLD)
  game.overlay_set_hilight_color(id, WHITE)
  w.on[id] = fn
  return id
end

-- Text that can be clicked.
local function link_text(w, text, x, y, fn, size)
  local id = game.create_button_overlay(0, text, TF_LEFT_ALIGN)
  game.overlay_set_position(id, ppos(x, y))
  game.overlay_set_size(id, ppos(size, size))
  game.overlay_set_color(id, 0xE8E8E8)
  game.overlay_set_hilight_color(id, 0xFFD060)
  w.on[id] = fn
  return id
end

-- The screen is 1 wide and 0.75 high.
local function frame(x, y, width, height, title)
  ov_rect(x, y, width, height, 0x000000, 0xD8)
  ov_rect(x, y + height - 0.06, width, 0.06, 0x6B4A16, 0xF0)
  ov_rect(x, y, width, 0.004, 0xC9A04A, 0xFF)
  ov_rect(x, y + height - 0.004, width, 0.004, 0xC9A04A, 0xFF)
  ov_rect(x, y, 0.003, height, 0xC9A04A, 0xFF)
  ov_rect(x + width - 0.003, y, 0.003, height, 0xC9A04A, 0xFF)
  ov_text(title, x + width / 2, y + height - 0.045, TF_CENTER_JUSTIFY, 1.2, GOLD)
end

local function set_text(w, id, text)
  if id and w.texts[id] ~= text then
    w.texts[id] = text
    game.overlay_set_text(id, text)
  end
end

local function open_window(w)
  if shown(w) then
    return "already open"
  end
  if not w.idx then
    w.idx = game.addPrsnt({
      id = w.id,
      flags = { PRSNTF_MANUAL_END_ONLY },
      triggers = {
        [TI_PRSNT_LOAD] = guard(function()
          w.on, w.texts, w.shut = {}, {}, false
          w.last_run = now_ms()
          game.presentation_set_duration(999999)
          w:draw()
        end),
        [TI_PRSNT_RUN] = guard(function()
          local t = now_ms()
          w.last_run = t
          if w.shut or cf("key_clicked", KEY_ESCAPE) then
            w.last_run = -1e9
            game.presentation_set_duration(0)
            social.quiet_until = t + 400     -- the same key press must not open it again
            w:closed()
            return
          end
          w:run(t)
        end),
        [TI_PRSNT_STATE] = guard(function()
          local obj = game.store_trigger_param_1(0)
          if w.changed and w:changed(obj) then
            return
          end
          local fn = w.on and w.on[obj]
          if fn then
            fn()
          end
        end),
      },
    })
  end
  game.start_presentation(w.idx)
  w.last_run = now_ms()
  status("WINDOW " .. w.id .. " open")
  return "open"
end

-- ---- chat ----
local chat = { id = "wor_chat", to = nil, text = "" }
social.chat = chat

function chat.note(text, color)
  local log = social.log
  log[#log + 1] = { os.date("%H:%M") .. "  " .. text, color }
  if #log > LOG_MAX then
    table.remove(log, 1)
  end
  chat.dirty = true
end

function chat.send(to, text)
  text = tostring(text or ""):gsub("[%c]", " "):gsub("^%s+", ""):gsub("%s+$", "")
  if text ~= "" then
    link_send_event("CHAT", (to and tostring(to) or "*") .. "|" .. text:sub(1, 800))
  end
  return text ~= ""
end

function chat:draw()
  frame(0.16, 0.05, 0.68, 0.66, "Chat")
  self.rows = {}
  for i = 1, CHAT_ROWS do
    self.rows[i] = ov_text("", 0.18, 0.61 - (i - 1) * 0.031, TF_LEFT_ALIGN, 0.85, 0xE8E8E8)
  end
  self.to_btn = link_text(self, "", 0.18, 0.185, function()
    -- everybody, then one player after the other
    local slots, at = {}, 0
    for slot in pairs(oth.by) do
      slots[#slots + 1] = slot
    end
    table.sort(slots)
    for i, s in ipairs(slots) do
      if s == self.to then
        at = i
      end
    end
    self.to = slots[at + 1]
    self.dirty = true
  end, 0.95)
  ov_rect(0.18, 0.125, 0.50, 0.04, 0x4A3A1C, 0xFF)      -- the engine writes in white
  self.box = game.create_simple_text_box_overlay(0)
  game.overlay_set_position(self.box, ppos(0.185, 0.13))
  game.overlay_set_text(self.box, self.text)
  pcall(game.overlay_obtain_focus, self.box)
  button(self, "Send", 0.76, 0.12, function() self:submit() end)
  ov_text("Enter: send    Esc: close    Click the name to choose who reads it", 0.5, 0.075, TF_CENTER_JUSTIFY, 0.7, GREY)
  self.dirty = true
end

-- The box reports its text in string register 0.
function chat:changed(obj)
  if obj ~= self.box then
    return false
  end
  self.text = tostring(game.sreg[0] or "")
  return true
end

function chat:submit()
  if chat.send(self.to, self.text) then
    self.text = ""
    game.overlay_set_text(self.box, "")
    pcall(game.overlay_obtain_focus, self.box)
  end
end

-- The engine does not break lines by itself.
local function wrapped(text, width)
  local out, line = {}, ""
  for word in text:gmatch("%S+") do
    while #word > width do
      out[#out + 1] = (line ~= "" and line .. " " or "") .. word:sub(1, width)
      word, line = word:sub(width + 1), ""
    end
    if #line + #word + 1 > width and line ~= "" then
      out[#out + 1], line = line, "       " .. word
    else
      line = line == "" and word or line .. " " .. word
    end
  end
  out[#out + 1] = line
  return out
end

function chat:run(t)
  if cf("key_clicked", KEY_ENTER) then
    self.enter_at = t + 60      -- the box hands its text over with this key press
  end
  if self.enter_at and t >= self.enter_at then
    self.enter_at = nil
    self:submit()
  end
  if not self.dirty then
    return
  end
  self.dirty = false
  set_text(self, self.to_btn, "To: " .. (self.to and oth.name(self.to) or "everybody"))
  local lines = {}
  for _, l in ipairs(social.log) do
    for _, part in ipairs(wrapped(l[1], 88)) do
      lines[#lines + 1] = { part, l[2] }
    end
  end
  for i = 1, CHAT_ROWS do
    local l = lines[#lines - CHAT_ROWS + i] or { "", WHITE }
    if #lines < CHAT_ROWS then
      l = lines[i] or { "", WHITE }
    end
    set_text(self, self.rows[i], l[1])
    game.overlay_set_color(self.rows[i], l[2])
  end
end

function chat:closed()
end

link_on("CHAT", function(data)
  local kind, slot, name, text = tostring(data):match("^([^|]*)|(%d+)|([^|]*)|(.*)$")
  if not kind then
    return
  end
  if kind == "all" then
    chat.note(name .. ": " .. text, WHITE)
    say(name .. ": " .. text, WHITE)
  elseif kind == "pm" then
    chat.last_pm = tonumber(slot)
    chat.note(name .. " to you: " .. text, PINK)
    say(name .. " to you: " .. text, PINK)
  elseif kind == "sent" then
    chat.note("You to " .. name .. ": " .. text, PINK)
  else
    chat.note(text, 0xFFAAAA)
    say("[WoR] " .. text, 0xFFAAAA)
  end
end)

-- ---- alliances ----
link_on("ALLY", function(data)
  local code = {}
  for slot, c in tostring(data):gmatch("(%d+):(%d+):%d+") do
    code[tonumber(slot)] = tonumber(c)
  end
  for slot, c in pairs(code) do
    if c == HE_ASKED and social.code[slot] ~= HE_ASKED then
      social.asks[#social.asks + 1] = { kind = 2, slot = slot }
    end
  end
  social.code = code
  if social.open and social.open.kind == 2 and code[social.open.slot] ~= HE_ASKED then
    social.close_offer()
  end
end)

-- His party and his battle symbol carry how we stand, for the menus and the
-- colour. Called after every report of that player.
function social.mark(o)
  local party, marker = gv("g_rp_other_party", -1), gv("g_rp_battle_marker", -1)
  local code = social.code[o.slot] or 0
  local key = party .. ":" .. marker .. ":" .. code
  if party <= 0 or o.ally_mark == key or not cf("party_is_active", party) then
    return
  end
  o.ally_mark = key
  pcall(game.party_set_slot, party, SLOT_ALLY, code)
  if marker > 0 then
    pcall(game.party_set_slot, marker, SLOT_ALLY, code)
  end
  run_script("remote_player_dress_other")
  oth.set(o, "g_rp_other_state_shown", -1)      -- the text under the name again
  run_script("remote_player_apply_other_presence")
end

-- ---- questions from others (menu remote_player_offer) ----
function social.close_offer()
  local ui = gv("g_rp_offer_open", 0)
  sv("g_rp_offer_open", 0)
  social.open = nil
  if ui == 2 then
    pcall(game.change_screen_return)
  end
end

function social.offer_tick()
  local open, answer = social.open, gv("g_rp_offer_answer", 0)
  if open and answer ~= 0 then
    social.open = nil
    if open.kind == 1 then
      link_send_event("TRD", (answer == 1 and "yes|" or "no|") .. open.id)
    else
      link_send_event("ALLY", (answer == 1 and "yes|" or "no|") .. open.slot)
    end
    status("offer kind " .. open.kind .. " from " .. open.slot .. " answer " .. answer)
  end
  sv("g_rp_offer_answer", 0)
  local ask = not social.open and gv("g_rp_help_open", 0) == 0 and table.remove(social.asks, 1)
  if ask then
    if ask.kind == 2 and social.code[ask.slot] ~= HE_ASKED then
      return       -- taken back in the meantime
    end
    social.open = ask
    sv("g_rp_offer_kind", ask.kind)
    sv("g_rp_offer_player", ask.slot + 1)
    sv("g_rp_offer_open", 1)
  end
end

-- ---- trade ----
local MODS = { [0] = "", "Cracked ", "Rusty ", "Bent ", "Chipped ", "Battered ", "Poor ", "Crude ", "Old ", "Cheap ",
  "Fine ", "Well Made ", "Sharp ", "Balanced ", "Tempered ", "Deadly ", "Exquisite ", "Masterwork ", "Heavy ",
  "Strong ", "Powerful ", "Tattered ", "Ragged ", "Rough ", "Sturdy ", "Thick ", "Hardened ", "Reinforced ",
  "Superb ", "Lordly ", "Lame ", "Swaybacked ", "Stubborn ", "Timid ", "Meek ", "Spirited ", "Champion ",
  "Fresh ", "Day-old ", "Two Days-old ", "Smelling ", "Rotten ", "Large Bag of " }
local ROWS = 11
local tr = { id = "wor_trade" }
social.trade = tr

local function item_name(it, imod, amount)
  local ok = pcall(game.str_store_item_name, 1, it)
  local name = ok and tostring(game.sreg[1]) or ("item " .. it)
  return (MODS[imod] or "") .. name:gsub("_", " ") .. (amount > 0 and " (" .. amount .. ")" or "")
end

local function troop_name(tid, n)
  local ok = pcall(game.str_store_troop_name_by_count, 1, tid, n)
  return n .. " " .. (ok and tostring(game.sreg[1]) or ("troop " .. tid)):gsub("_", " ")
end

-- An offer as text and as a table: gold, items = { { slot, item, modifier,
-- amount } }, men = { { troop, n } }.
local function offer_text(o)
  local items, men = {}, {}
  table.sort(o.items, function(a, b) return a[1] < b[1] end)
  for _, i in ipairs(o.items) do
    items[#items + 1] = table.concat(i, ":")
  end
  for _, m in ipairs(o.men) do
    men[#men + 1] = m[1] .. ":" .. m[2]
  end
  return o.gold .. "|" .. (#items > 0 and table.concat(items, "/") or "-") .. "|" .. (#men > 0 and table.concat(men, "/") or "-")
end

local function offer_read(gold, items, men)
  local o = { gold = tonumber(gold) or 0, items = {}, men = {} }
  for s, i, m, a in tostring(items):gmatch("(%d+):(%d+):(%d+):(%d+)") do
    o.items[#o.items + 1] = { tonumber(s), tonumber(i), tonumber(m), tonumber(a) }
  end
  for t, n in tostring(men):gmatch("(%d+):(%d+)") do
    o.men[#o.men + 1] = { tonumber(t), tonumber(n) }
  end
  return o
end

-- What the player owns now, without what he wears and without the wounded.
function tr.own()
  local o = { gold = lhs("store_troop_gold", 0) or 0, items = {}, men = {} }
  for s, i, m, a in pstate.inv_str():gmatch("(%d+):(%d+):(%d+):(%d+)") do
    if tonumber(s) >= 10 then
      o.items[#o.items + 1] = { tonumber(s), tonumber(i), tonumber(m), tonumber(a) }
    end
  end
  for _, st in ipairs(lord_stack_list(0)) do
    if st[2] - st[3] > 0 then
      o.men[#o.men + 1] = { st[1], st[2] - st[3] }
    end
  end
  return o
end

local function find(list, key)
  for i, v in ipairs(list) do
    if v[1] == key then
      return i, v
    end
  end
end

function tr.changed_offer()
  tr.send_at = tr.send_at or now_ms() + 250
  tr.dirty = true
end

function tr.give_gold(n)
  tr.mine.gold = math.max(0, math.min(tr.stock.gold, tr.mine.gold + n))
  tr.changed_offer()
end

function tr.give_item(slot)
  local _, have = find(tr.stock.items, slot)
  local at = find(tr.mine.items, slot)
  if at then
    table.remove(tr.mine.items, at)
  elseif have then
    tr.mine.items[#tr.mine.items + 1] = have
  end
  tr.changed_offer()
end

function tr.give_men(troop, n)
  local _, have = find(tr.stock.men, troop)
  local at, row = find(tr.mine.men, troop)
  local want = math.max(0, math.min(have and have[2] or 0, (row and row[2] or 0) + n))
  if want == 0 then
    if at then
      table.remove(tr.mine.men, at)
    end
  elseif row then
    row[2] = want
  else
    tr.mine.men[#tr.mine.men + 1] = { troop, want }
  end
  tr.changed_offer()
end

local function men_in(o)
  local n = 0
  for _, m in ipairs(o.men) do
    n = n + m[2]
  end
  return n
end

-- Agree to exactly the two offers on the screen: the server refuses it when
-- one of them has changed since (rev). It carries what this player owns now.
function tr.agree()
  local v = tr.view
  if not v or tr.send_at or v.mine ~= offer_text(tr.mine) then
    return "the offer is still on its way"
  end
  if v.my_ok then
    link_send_event("TRD", "back|" .. tr.tid)
    return "taken back"
  end
  local get = offer_read(v.his:match("^([^|]*)|([^|]*)|(.*)$"))
  if v.mine == "0|-|-" and v.his == "0|-|-" then
    tr.hint = "There is nothing to exchange yet."
  elseif men_in(get) - men_in(tr.mine) > math.max(0, lhs("party_get_free_companions_capacity", 0) or 0) then
    tr.hint = "Your party has no room for that many soldiers."
  elseif not npc.ready then
    tr.hint = "The world is still loading. Try again in a moment."
  else
    tr.hint = nil
    link_send_event("TRD", table.concat({ "ok", tr.tid, v.rev, lhs("troop_get_inventory_capacity", 0) or 0, pstate.read() }, "|"))
  end
  tr.dirty = true
  return tr.hint or "agreed"
end

function tr.leave()
  if tr.tid then
    link_send_event("TRD", "end|" .. tr.tid)
  end
  tr.tid = nil
  tr.shut = true
end

-- The rows of a column: { text, click }.
function tr.rows_of(what)
  local out = {}
  if what == "own" then
    if tr.tab == "men" then
      for _, m in ipairs(tr.stock.men) do
        local _, given = find(tr.mine.men, m[1])
        local left = m[2] - (given and given[2] or 0)
        if left > 0 then
          out[#out + 1] = { troop_name(m[1], left), function() tr.give_men(m[1], tr.step()) end }
        end
      end
    else
      for _, i in ipairs(tr.stock.items) do
        if not find(tr.mine.items, i[1]) then
          out[#out + 1] = { item_name(i[2], i[3], i[4]), function() tr.give_item(i[1]) end }
        end
      end
    end
    return out
  end
  local o = tr.mine
  if what == "his" then
    o = offer_read((tr.view and tr.view.his or "0|-|-"):match("^([^|]*)|([^|]*)|(.*)$"))
  end
  out[1] = { o.gold .. " denars" }
  for _, m in ipairs(o.men) do
    out[#out + 1] = { troop_name(m[1], m[2]), what == "mine" and function() tr.give_men(m[1], -tr.step()) end or nil }
  end
  for _, i in ipairs(o.items) do
    out[#out + 1] = { item_name(i[2], i[3], i[4]), what == "mine" and function() tr.give_item(i[1]) end or nil }
  end
  return out
end

function tr.step()
  return (cf("key_is_down", KEY_SHIFT) or cf("key_is_down", KEY_RSHIFT)) and 10 or 1
end

function tr:draw()
  frame(0.04, 0.03, 0.92, 0.69, "Trade with " .. tostring(self.name))
  self.cols = {}
  local places = { { "own", 0.06 }, { "mine", 0.37 }, { "his", 0.68 } }
  for _, p in ipairs(places) do
    local col = { what = p[1], page = 0, rows = {}, act = {} }
    self.cols[p[1]] = col
    col.head = ov_text("", p[2], 0.615, TF_LEFT_ALIGN, 1, GOLD)
    for i = 1, ROWS do
      col.rows[i] = link_text(self, "", p[2], 0.575 - (i - 1) * 0.031, function()
        if col.act[i] then
          col.act[i]()
        end
      end, 0.8)
    end
    col.more = link_text(self, "", p[2], 0.575 - ROWS * 0.031, function()
      col.page = col.page + 1
      self.dirty = true
    end, 0.8)
  end
  link_text(self, "Items", 0.21, 0.617, function()
    self.tab, self.cols.own.page, self.dirty = "items", 0, true
  end, 0.85)
  link_text(self, "Soldiers", 0.275, 0.617, function()
    self.tab, self.cols.own.page, self.dirty = "men", 0, true
  end, 0.85)
  ov_text("Your gold:", 0.06, 0.185, TF_LEFT_ALIGN, 0.85, 0xE8E8E8)
  for i, n in ipairs({ -1000, -100, -10, 10, 100, 1000 }) do
    link_text(self, (n > 0 and "+" or "") .. n, 0.15 + (i - 1) * 0.055, 0.185, function() tr.give_gold(n) end, 0.85)
  end
  ov_text("Click to add or take back. Shift: 10 soldiers at once.", 0.52, 0.185, TF_LEFT_ALIGN, 0.75, GREY)
  self.state = ov_text("", 0.5, 0.135, TF_CENTER_JUSTIFY, 0.95, WHITE)
  self.agree_btn = button(self, "Agree", 0.38, 0.055, function() tr.agree() end)
  button(self, "Cancel", 0.62, 0.055, function() tr.leave() end)
  self.dirty = true
end

function tr:run(t)
  if self.send_at and t >= self.send_at and self.tid then
    self.send_at = nil
    link_send_event("TRD", "offer|" .. self.tid .. "|" .. offer_text(self.mine))
  end
  if not self.dirty then
    return
  end
  self.dirty = false
  local heads = { own = "You have " .. (self.stock.gold - self.mine.gold), mine = "You give", his = tostring(self.name) .. " gives" }
  for what, col in pairs(self.cols) do
    set_text(self, col.head, heads[what])
    local rows = tr.rows_of(what)
    local pages = math.max(1, math.ceil(#rows / ROWS))
    col.page = col.page % pages
    for i = 1, ROWS do
      local r = rows[col.page * ROWS + i]
      set_text(self, col.rows[i], r and r[1] or "")
      col.act[i] = r and r[2]
    end
    -- Nobody may overlook something on another page.
    set_text(self, col.more, pages > 1 and string.format("Page %d of %d - click for more", col.page + 1, pages) or "")
  end
  local v = self.view or {}
  local text = self.hint or (v.my_ok and "You agreed. Waiting for " .. tostring(self.name) .. "...")
    or (v.his_ok and tostring(self.name) .. " agreed. Do you?") or "Any change takes both agreements back."
  set_text(self, self.state, text)
  game.overlay_set_color(self.state, self.hint and 0xFFAAAA or (v.my_ok or v.his_ok) and GREEN or WHITE)
  set_text(self, self.agree_btn, v.my_ok and "Take back" or "Agree")
end

function tr:closed()
  if self.tid then
    link_send_event("TRD", "end|" .. self.tid)
    self.tid = nil
  end
end

link_on("TRD", function(data)
  local what, rest = tostring(data):match("^(%a+)|(.*)$")
  local f = fields(rest or "")
  if what == "ask" then                      -- id|player|seconds|name
    social.asks[#social.asks + 1] = { kind = 1, id = f[1], slot = tonumber(f[2]) }
  elseif what == "wait" then
    say("[WoR] You asked " .. f[4] .. " to trade.")
  elseif what == "open" then                 -- id|player|name
    tr.tid, tr.other, tr.name = f[1], tonumber(f[2]), f[3]
    tr.view, tr.hint, tr.send_at, tr.tab = nil, nil, nil, "items"
    tr.mine, tr.want_open = { gold = 0, items = {}, men = {} }, true
  elseif what == "view" and f[1] == tr.tid then
    -- id|rev|I agreed|he agreed|my offer (3)|his offer (3)
    if tr.view and tr.view.rev ~= f[2] then
      tr.hint = nil
    end
    tr.view = { rev = f[2], my_ok = f[3] == "1", his_ok = f[4] == "1", mine = table.concat(f, "|", 5, 7), his = table.concat(f, "|", 8, 10) }
    tr.dirty = true
  elseif what == "end" then
    for i = #social.asks, 1, -1 do
      if social.asks[i].id == f[1] then
        table.remove(social.asks, i)
      end
    end
    if social.open and social.open.id == f[1] then
      social.close_offer()
    end
    if tr.tid == f[1] then
      tr.tid, tr.want_open, tr.shut = nil, false, true
    end
    say("[WoR] " .. tostring(f[2]), 0xFFFFAA)
  elseif what == "done" then                 -- number|the whole new state
    local number, state = rest:match("^(%d+)|(.*)$")
    tr.tid, tr.want_open, tr.shut = nil, false, true
    if pstate.done and tonumber(number) > (pstate.trade or 0) then
      local paid = now_ms() - (_G.wor_king.paying or -1e9) < 15000
      pstate.fix, pstate.fix_text = state, paid and "[WoR] Your purse is up to date." or "[WoR] The trade is done."
    end
  end
end)

-- ---- one line of text (the name of a kingdom) ----
local ask = { id = "wor_ask", text = "" }

function ask:draw()
  frame(0.25, 0.28, 0.50, 0.24, self.title)
  ov_rect(0.29, 0.385, 0.42, 0.04, 0x4A3A1C, 0xFF)
  self.box = game.create_simple_text_box_overlay(0)
  game.overlay_set_position(self.box, ppos(0.295, 0.39))
  game.overlay_set_text(self.box, self.text)
  pcall(game.overlay_obtain_focus, self.box)
  button(self, "Done", 0.41, 0.31, function() self:finish() end)
  button(self, "Cancel", 0.59, 0.31, function() self.shut = true end)
end

function ask:changed(obj)
  if obj ~= self.box then
    return false
  end
  self.text = tostring(game.sreg[0] or "")
  return true
end

function ask:finish()
  local text = self.text:gsub("[%c]", " "):gsub("^%s+", ""):gsub("%s+$", "")
  self.shut = true
  if text ~= "" then
    self.fn(text)
  end
end

function ask:run()
  if cf("key_clicked", KEY_ENTER) then
    self:finish()
  end
end

function ask:closed()
end

function social.prompt(title, fn)
  ask.title, ask.fn, ask.text = title, fn, ""
  return open_window(ask)
end

-- ---- every map tick ----
function social.act(action, slot)
  if action == 1 then
    link_send_event("TRD", "ask|" .. slot)
  elseif action == 2 then
    chat.to = slot
    chat.want_open = true
  elseif action == 3 then
    link_send_event("ALLY", (social.code[slot] == HE_ASKED and "yes|" or "ask|") .. slot)
  elseif action == 4 then
    link_send_event("ALLY", "no|" .. slot)
  elseif action == 5 then
    link_send_event("ALLY", "break|" .. slot)
  elseif action == 6 then
    link_send_event("JOIN", tostring(slot))
  end
  status("social action " .. action .. " player " .. slot)
end

function social.map_tick()
  local action = gv("g_rp_social_action", 0)
  if action ~= 0 then
    sv("g_rp_social_action", 0)
    local party = gv("g_rp_social_party", -1)
    for slot, o in pairs(oth.by) do
      if oth.get(o, "g_rp_other_party") == party or oth.get(o, "g_rp_battle_marker") == party then
        social.act(action, slot)
        break
      end
    end
  end
  social.offer_tick()
  if panel_is_open() or shown(chat) or shown(tr) or shown(ask) then
    return
  end
  if tr.want_open and tr.tid and pstate.done and not pstate.fix then
    tr.want_open = false
    tr.stock = tr.own()
    open_window(tr)
  elseif chat.want_open or (cf("key_clicked", KEY_ENTER) and now_ms() > (social.quiet_until or 0)) then
    chat.want_open = false
    open_window(chat)
  end
end

-- For tests: social|<action>|<player>, offer|1 or 2, chat|<to>|<text>,
-- trade|gold / item / men / agree / leave / show|<n>[,<n>]
function social.command(cmd, a, b)
  if cmd == "social" then
    social.act(tonumber(a), tonumber(b))
    return "done"
  elseif cmd == "offer" then
    local open = social.open
    local ui = gv("g_rp_offer_open", 0)
    sv("g_rp_offer_open", 0)
    sv("g_rp_offer_answer", tonumber(a) or 2)
    if ui == 2 then
      game.change_screen_return()
    end
    return "offer menu state was " .. tostring(ui) .. " kind " .. tostring(open and open.kind)
  elseif cmd == "chat" then
    return tostring(chat.send(tonumber(a), b))
  elseif cmd == "chatlog" then
    local out = {}
    for _, l in ipairs(social.log) do
      out[#out + 1] = l[1]
    end
    return table.concat(out, "\n")
  elseif cmd == "chatwin" then
    chat.want_open = a ~= "close"
    chat.shut = a == "close"
    return "chat window, text " .. chat.text
  elseif cmd == "trade" then
    local x, y = tostring(b):match("^(-?%d+),?(-?%d*)")
    x, y = tonumber(x), tonumber(y)
    if a == "gold" then
      tr.give_gold(x)
    elseif a == "item" then
      tr.give_item(x)
    elseif a == "men" then
      tr.give_men(x, y)
    elseif a == "agree" then
      return tr.agree()
    elseif a == "leave" then
      tr.leave()
    end
    local v = tr.view or {}
    return string.format("trade %s window=%s fix=%s number=%s\nmine %s\nview rev=%s ok=%s/%s mine=%s his=%s\nstate %s", tostring(tr.tid),
      tostring(shown(tr)), tostring(pstate.fix ~= nil), tostring(pstate.trade), tr.mine and offer_text(tr.mine) or "-", tostring(v.rev), tostring(v.my_ok),
      tostring(v.his_ok), tostring(v.mine), tostring(v.his), pstate.read())
  elseif cmd == "allies" then
    local out = {}
    for slot, o in pairs(oth.by) do
      local p = oth.get(o, "g_rp_other_party")
      out[#out + 1] = string.format("%d code=%d party=%d faction=%s", slot, social.code[slot] or 0, p, tostring(p > 0 and lhs("store_faction_of_party", p)))
    end
    return table.concat(out, "\n")
  end
end
end)()

local function native_cmd_poll()
  local now = os.time()
  if now < native_cmd_next then
    return
  end
  native_cmd_next = now + 1
  local f = io.open(NATIVE_CMD_FILE, "r")
  if not f then
    return
  end
  local line = f:read("*l")
  f:close()
  if not line or line == "" or line == native_cmd_last then
    return
  end
  native_cmd_last = line
  local id, cmd, a, b = line:match("^([^|]*)|([^|]*)|?([^|]*)|?(.*)$")
  local okc, out = pcall(function()
    if cmd == "dump" then
      return N_.dump_screens()
    elseif cmd == "nqdump" then
      -- nqdump: every shared map party (nid) with its type, position and
      -- attachment, to nqdump.txt, for comparing the clients
      local f = io.open("nqdump.txt", "w")
      local n = 0
      pcall(game.set_fixed_point_multiplier, 1000)
      for nid, p in pairs(nq.pid_of) do
        if cf("party_is_active", p) then
          pcall(game.party_get_position, 7, p)
          f:write(string.format("%d,%d,%d,%d,%d,%d,%d\n", nid, p, lhs("party_get_slot", p, nq.s_type) or -1,
            lhs("position_get_x", 7) or 0, lhs("position_get_y", 7) or 0,
            lhs("party_get_attached_to", p) or -1, lhs("party_get_slot", p, 1001) or 0))
          n = n + 1
        end
      end
      f:close()
      return "nqdump " .. n .. " at " .. now_ms()
    elseif cmd == "gv" then
      -- gv|<global variable name without $>|<new value, optional>
      if tonumber(b) then
        sv(a, tonumber(b))
      end
      return "gv " .. a .. " = " .. tostring(gv(a, nil))
    elseif cmd == "msgbox" then
      local text = (b or ""):gsub("\\n", "\n")
      return tostring(N_.msgbox(a ~= "" and a or WOR_TITLE, text))
    elseif cmd == "push" or cmd == "push!" then
      -- push!|n skips the safety list (screens that need data crash when pushed bare)
      local n = tonumber(a)
      if cmd == "push" and not (N_.SAFE_PUSH and N_.SAFE_PUSH[n]) then
        return "refused: screen " .. tostring(a) .. " not in SAFE_PUSH (use push!)"
      end
      N_.push_screen(n)
      return "pushed " .. a
    elseif cmd == "set" then
      N_.set_screen(tonumber(a))
      return "set " .. a
    elseif cmd == "pop" then
      return tostring(N_.pop_screen())
    elseif cmd == "op" then
      -- op|<game function>|n,n,... : e.g. op|change_screen_view_character|
      local fn = game[a]
      if type(fn) ~= "function" then
        return "no op " .. tostring(a)
      end
      local args = {}
      for v in (b or ""):gmatch("[^,]+") do
        args[#args + 1] = tonumber(v)
      end
      local r = { pcall(fn, unpack(args)) }
      return "op " .. a .. " -> " .. tostring(r[1]) .. " " .. tostring(r[2])
    elseif cmd == "stacks" then
      -- stacks|<lord troop id>: party and army as this client has it
      local tid = tonumber(a)
      local p = tid and _G.wor_npc_party and _G.wor_npc_party(tid)
      return "lord " .. tostring(tid) .. " party " .. tostring(p) .. " "
        .. ((p and p > 0) and _G.wor_lord_stacks_str(p) or "none")
        .. " fixes=" .. tostring(_G.wor_npc_stack_fixes and _G.wor_npc_stack_fixes() or "?")
    elseif cmd == "lordstate" then
      -- lordstate|<lord tid>: faction, prisoner slot and place (map units x 1000) here
      local tid = tonumber(a)
      local at, p = "", tid and _G.wor_npc_party(tid)
      if p and p > 0 then
        pcall(game.set_fixed_point_multiplier, 1000)
        pcall(game.party_get_position, 7, p)
        at = " x=" .. tostring(lhs("position_get_x", 7)) .. " y=" .. tostring(lhs("position_get_y", 7))
      end
      return "lord " .. tostring(tid) .. " fac=" .. tostring(lhs("store_troop_faction", tid))
        .. " prisoner_of=" .. tostring(lhs("troop_get_slot", tid, 8)) .. " party=" .. tostring(_G.wor_npc_party(tid))
        .. " applied=" .. _G.wor_nl.applied .. " changes=" .. _G.wor_nl.changes .. at
    elseif cmd == "prisoners" then
      -- prisoners|<troop id>: how many of them the main party holds
      return "prisoners " .. tostring(lhs("party_count_prisoners_of_type", 0, tonumber(a)))
    elseif cmd == "pve" then
      -- pve|<party>|<mode>: what the encounter menu option sets (tests)
      sv("g_encountered_party", tonumber(a))
      sv("g_rp_pve_party", tonumber(a))
      sv("g_rp_pve_mode", tonumber(b) or 2)
      return "pve flag set for party " .. tostring(a)
    elseif cmd == "king" then
      return _G.wor_king.command(a, b)
    elseif cmd == "siege" then
      -- siege: every town and castle; siege|<1..4>|<center>: what its menu sets;
      -- siege|men|<center>,<troop>,<n>: soldiers from the army into the garrison (tests)
      return _G.wor_siege.command(a, b)
    elseif cmd == "help" then
      -- help|1 or help|2: click Join / Stay out in the open help menu (tests)
      local ui = gv("g_rp_help_open", 0)
      sv("g_rp_help_open", 0)
      sv("g_rp_help_answer", tonumber(a) or 2)
      if ui == 2 then
        game.change_screen_return()
      end
      return "help menu state was " .. tostring(ui)
    elseif cmd == "capt" then
      -- capt|<escape %>: a lord's escape chance after his defeat (tests; Native 70)
      local L = _G.wor_lordcap
      if L and tonumber(a) then
        L.ESCAPE_PCT = tonumber(a)
      end
      return "lord escape pct " .. tostring(L and L.ESCAPE_PCT)
    elseif cmd == "near" then
      -- near: the closest world parties (lords and stand-ins) to the player
      local W = _G.wor_pve_near
      return W and W() or "n/a"
    elseif cmd == "others" then
      -- others: the other players' parties as this client shows them
      return _G.wor_others()
    elseif cmd == "walk" then
      -- walk|<x>|<y>: the player's own party goes there (map units x 1000)
      return _G.wor_walk(tonumber(a), tonumber(b))
    elseif cmd == "facrel" then
      -- facrel|<faction a>|<faction b>: relation and treaty slots here
      local fa, fb = tonumber(a), tonumber(b)
      local f = _G.wor_nf
      local s = {}
      for _, base in ipairs(f.BASES) do
        s[#s + 1] = string.format("s%d=%d/%d", base, f.fslot(fa, f.pslot(base, fb)), f.fslot(fb, f.pslot(base, fa)))
      end
      return string.format("%d-%d relation=%s %s applied=%d changes=%d", fa, fb,
        tostring(lhs("store_relation", fa, fb)), table.concat(s, " "), f.applied, f.changes)
    elseif cmd == "center" then
      -- center|<party id>: this client's row for it, and the apply counters
      local n = _G.wor_nc
      return "center " .. tostring(a) .. " " .. n.row(tonumber(a)) .. " applied=" .. n.applied .. " changes=" .. n.changes
    elseif cmd == "script" then
      -- script|<module script name>|n,n,..: run a module script (tests, admin)
      local no = game.script and game.script[a]
      local args = {}
      for v in tostring(b or ""):gmatch("-?%d+") do
        args[#args + 1] = tonumber(v)
      end
      local ok, err = false, "no such script"
      if no then
        ok, err = pcall(game.call_script, no, unpack(args))
      end
      return "script " .. tostring(a) .. " ok=" .. tostring(ok) .. (ok and "" or (" " .. tostring(err))) .. " reg0=" .. tostring(game.reg[0])
    elseif cmd == "spawnlord" then
      -- spawnlord|<lord tid>|<center>: the game's own lord party script (tests)
      local no = game.script and game.script["create_kingdom_hero_party"]
      local ok = no and pcall(game.call_script, no, tonumber(a), tonumber(b))
      return "spawnlord " .. tostring(a) .. " at " .. tostring(b) .. " ok=" .. tostring(ok)
        .. " party=" .. tostring(_G.wor_npc_party and _G.wor_npc_party(tonumber(a)))
    elseif cmd == "stackdiff" then
      -- lords whose army here differs from the owner's last table
      return _G.wor_stackdiff and _G.wor_stackdiff() or "n/a"
    elseif cmd == "quests" then
      -- quests: what the server is told about this player's quests
      -- quests|<the same text>: take these on as well (tests)
      if a and a ~= "" then
        _G.wor_quest.apply(a)
      end
      return "quests " .. _G.wor_quest.read()
    elseif cmd == "town" then
      -- town|<party id>: who is in the tavern here, and whose the companions are
      -- town|<party id>|hire or tour: what the dialog and the menu do (tests)
      -- town|all: every town
      local n = _G.wor_nt
      if a == "all" then
        local rows = {}
        for c = 22, 43 do
          rows[#rows + 1] = n.row(c) .. ":" .. tostring(lhs("party_get_slot", c, 447))
        end
        return "towns " .. table.concat(rows, ";")
      end
      if b == "hire" then
        sv("g_rp_hire_count", lhs("party_get_slot", tonumber(a), 447) or 0)
        sv("g_rp_hire_cost", 10)
        sv("g_rp_hire_town", tonumber(a))
      elseif b == "tour" then
        sv("g_rp_tournament_town", tonumber(a))
      elseif b == "arena" then
        sv("g_rp_arena_town", tonumber(a))
      end
      local own = {}
      for t, s in pairs(n.owner) do
        own[#own + 1] = t .. ":" .. s
      end
      table.sort(own)
      return "town " .. n.row(tonumber(a)) .. " left=" .. tostring(lhs("party_get_slot", tonumber(a), 447))
        .. " played=" .. tostring(lhs("party_get_slot", tonumber(a), 1015)) .. " applied=" .. n.applied
        .. " mine=" .. table.concat(n.mine(), "/") .. " owners=" .. table.concat(own, "/")
    elseif cmd == "social" or cmd == "offer" or cmd == "trade" or cmd == "allies" or cmd:sub(1, 4) == "chat" then
      return _G.wor_social.command(cmd, a, b)
    elseif cmd == "panel" then
      if a == "close" then
        return panel_close()
      end
      panel.server_lines, panel.title = nil, nil
      return panel_open()
    end
    return "unknown cmd " .. tostring(cmd)
  end)
  status("NATIVE CMD " .. line .. " -> ok=" .. tostring(okc))
  local fo = io.open(NATIVE_OUT_FILE, "w")
  if fo then
    fo:write(tostring(id) .. "\n" .. (okc and "ok\n" or "error\n") .. tostring(out)
      .. "\nstack=" .. table.concat(N_.screen_stack(), ",") .. "\n")
    fo:close()
  end
end

local MAP_SCREEN = 6
local link_io_err_logged = false
local HOST_SCREEN_MS = 1500
local host_screen_idx, host_screen_since = nil, 0
local function native_on_frame(idx)
  N_.hold_options()
  native_cmd_poll()
  if idx ~= MAP_SCREEN then
    local ok, err = pcall(link_io_tick)
    if not ok and not link_io_err_logged then
      link_io_err_logged = true
      status("menu link ERROR " .. tostring(err))
    end
  end
  if box_close_at and idx == 0 and os.time() >= box_close_at then
    box_close_at = nil
    N_.pop_screen()
    return true
  end
  -- World host: nobody can answer a menu or a dialog, and the world stops
  -- while one is open. Back to the map after HOST_SCREEN_MS (loading, mission
  -- and the start screens are left alone; a message box is popped).
  if world_started and _G.wor_is_host and _G.wor_is_host() and idx ~= MAP_SCREEN then
    local name = N_.screen_name(idx)
    if name ~= "loading" and name ~= "mission" and name ~= "main_menu" and name ~= "splash" then
      local t = now_ms()
      if host_screen_idx ~= idx then
        host_screen_idx, host_screen_since = idx, t
      elseif t - host_screen_since > HOST_SCREEN_MS then
        host_screen_idx = nil
        if name == "message_box" then
          N_.pop_screen()
        else
          pcall(game.change_screen_return)
          N_.set_screen(MAP_SCREEN)
        end
        status("world host: closed screen " .. tostring(idx) .. " " .. tostring(name))
        return true
      end
    end
  end
  return false
end

-- Screen routing: every push is logged and, once the world runs, reported to
-- the server (link status "screen"), so it knows what each player has open
-- (map, game_menu, inventory, party, character, esc_menu...). Per-screen WoR
-- rules go in SCREEN_ROUTES[name](idx).
local SCREEN_ROUTES = {}
-- 15.12.2026: once the world runs, the engine main menu (Load Game, Custom
-- Battle, Multiplayer ...) is never shown: Save & Exit / Quit close the game.
-- The world is saved on the server (PSAVE), not in a local save.
SCREEN_ROUTES.main_menu = function(idx)
  if world_started and not (_G.wor_is_host and _G.wor_is_host()) then
    status("WOR main menu after the world started, exit")
    os.exit(0)
  end
end
_G.wor_report_screen = function()
  local top = N_ and N_.top_screen()
  if top then
    link_send_event("SCREEN", tostring(top) .. " " .. (N_.screen_name(top) or "?"))
  end
end
local function native_on_push(idx)
  local name = N_ and N_.screen_name(idx) or ""
  status("SCREEN push " .. tostring(idx) .. " " .. tostring(name))
  if world_started then
    pcall(link_send_event, "SCREEN", tostring(idx) .. " " .. (name ~= "" and name or "?"))
  end
  local route = SCREEN_ROUTES[name]
  if route then
    local ok, err = pcall(route, idx)
    if not ok then
      status("SCREEN route " .. name .. " ERROR " .. tostring(err))
    end
  end
end

local function install_native()
  if is_dedicated() then
    return
  end
  local okn, N = pcall(dofile, "wor_native.lua")
  if not okn or type(N) ~= "table" or not N.available then
    status("native off: " .. tostring(okn and type(N) == "table" and N.err or N))
    return
  end
  N.log = status
  _G.__wor_native = N
  N_ = N
  local fc = io.open(NATIVE_CMD_FILE, "r")
  if fc then
    native_cmd_last = fc:read("*l")
    fc:close()
  end
  local okc, cut, cerr = pcall(N.cut_options)
  status("options left to the server: " .. tostring(okc and cut or cerr or cut))
  N.hold_options()
  local hp, perr = N.hook_screen_push(native_on_push)
  local okf, nf = pcall(N.hook_frames, native_on_frame)
  status(string.format("native ui: base=0x%x push=%s err=%s frames=%s top=%s",
    N.base, tostring(hp and hp.name), tostring(perr), tostring(nf), tostring(N.top_screen())))
end

local okni, errni = pcall(install_native)
if not okni then
  status("native install failed: " .. tostring(errni))
end

-- Server-side duel state (controller note_duel): "accepted" goes to the
-- defender, "closed" (declined / battle over) to both. If the invite menu is
-- still open (accepted elsewhere, cancelled, battle already over) close it
-- WITHOUT uploading anything: the server already decided.
link_on("DUEL", function(data)
  local d = tostring(data or "")
  local ui = gv("g_rp_fight_ui", 0)
  status("DUEL " .. d .. " fight_ui=" .. tostring(ui))
  if d == "closed" and ui == 2 then
    -- the battle is over: ready for the next one
    sv("g_rp_fight_ui", 0)
    sv("g_rp_lua_armed", 0)
  end
  if ui ~= 1 then
    return
  end
  sv("g_rp_fight_ui", 0)
  if d == "closed" then
    sv("g_rp_lua_armed", 0)
  end
  local ok, err = pcall(game.change_screen_return)
  status("DUEL invite menu closed ok=" .. tostring(ok) .. " " .. tostring(err or ""))
  pcall(game.display_message, d == "accepted" and "[WoR] Battle accepted." or "[WoR] The battle invitation has ended.")
end)

link_on("BOX", function(data)
  local text = tostring(data or ""):gsub("\\n", "\n")
  panel_note(text)
  wor_box(text)
end)

if read_armed() then
  armed = true
  status("armed restored from file")
end

local SKILL_ID = {
  trade = 0,
  leadership = 1,
  prisoner_management = 2,
  persuasion = 7,
  engineer = 8,
  first_aid = 9,
  surgery = 10,
  wound_treatment = 11,
  inventory_management = 12,
  spotting = 13,
  pathfinding = 14,
  tactics = 15,
  tracking = 16,
  trainer = 17,
  looting = 22,
  horse_archery = 23,
  riding = 24,
  athletics = 25,
  shield = 26,
  weapon_master = 27,
  power_draw = 33,
  power_throw = 34,
  power_strike = 35,
  ironflesh = 36,
}

local PROF_ID = {
  one_handed = 0,
  two_handed = 1,
  polearms = 2,
  archery = 3,
  crossbows = 4,
  throwing = 5,
}

local ATTR_ID = { str = 0, agi = 1, int = 2, cha = 3 }

local function read_char()
  local ok, f = pcall(io.open, CHAR_FILE, "r")
  if not ok or not f then
    return nil
  end
  local data = {}
  for line in f:lines() do
    local key, val = line:match("^([%w_]+)=(.*)$")
    if key then
      data[key] = val
    end
  end
  f:close()
  return data
end

local function num(data, key, default)
  return tonumber(data[key]) or default
end

local function try_op(fn)
  pcall(fn)
end

function poc_apply_character()
  local data = read_char()
  if not data then
    return
  end
  local troop = 0
  local gender = num(data, "gender", 0)
  try_op(function()
    game.troop_set_type(troop, gender)
  end)
  try_op(function()
    game.troop_set_attribute(troop, ATTR_ID.str, num(data, "str", 4))
    game.troop_set_attribute(troop, ATTR_ID.agi, num(data, "agi", 4))
    game.troop_set_attribute(troop, ATTR_ID.int, num(data, "int", 4))
    game.troop_set_attribute(troop, ATTR_ID.cha, num(data, "cha", 4))
  end)
  try_op(function()
    -- Always clear creation leftovers (file may still list 4/4/10).
    game.troop_set_attribute_points(troop, 0)
    game.troop_set_skill_points(troop, 0)
    game.troop_set_proficiency_points(troop, 0)
  end)
  for key, sid in pairs(SKILL_ID) do
    local v = num(data, key, 0)
    try_op(function()
      game.troop_set_skill(troop, sid, v)
    end)
  end
  for key, pid in pairs(PROF_ID) do
    local v = num(data, key, 15)
    try_op(function()
      game.troop_set_proficiency(troop, pid, v)
    end)
  end
  local name = data.name
  if name and name ~= "" then
    try_op(function()
      game.troop_set_name(troop, name)
    end)
    link.my_name = nil -- the map label is the account's name again (ME line)
    try_op(function()
      -- p_main_party is 0; skip until the party exists (avoids Invalid Party ID: 0).
      if game.party_is_active and game.party_is_active(0) then
        game.party_set_name(0, name)
      end
    end)
  end
  if type(apply_starter_kit) == "function" then
    apply_starter_kit(data)
  end
end

status("lua ready (Litdum dual + location presence + LitdumBattle)")
