-- LitdumSrcA/B campaign lua: skip wizard + arm after Accept.
-- Do not call connect, start_presentation, change_screen_quit, or sleep.
-- Battle is LitdumBattle (not Native Phase 8). Seed uses Litdum troop IDs.

-- for the files after this one:
local CHAR_FILE, armed, dump_n, link_err_logged, want_launcher, status, lhs, cf, read_armed, is_dedicated,
  dump_stacks, apply_casualties

do
local menu_signaled = false
local menu_frames = 0
local FLAG_FILE = "poc_status.txt"
local ARMED_FILE = "poc_armed.txt"
local STACK_FILE = "party_stacks.txt"
local TERRAIN_FILE = "terrain.txt"
local SEED_FILE = "test_seed.txt"
local SEEDED_FILE = "test_seeded.txt"
local APPLY_FILE = "apply_casualties.txt"
CHAR_FILE = "character.txt"
armed = false
dump_n = 0
link_err_logged = false

function want_launcher()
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
    local f = io.open("menu_ready.txt", "r")
    if f then                                    -- "started": the game is already past the menu
      f:close()
      return
    end
    f = io.open("menu_ready.txt", "w")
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

function status(msg)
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

function lhs(name, ...)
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

function cf(name, arg)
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

function read_armed()
  local ok, f = pcall(io.open, ARMED_FILE, "r")
  if not ok or not f then
    return false
  end
  local line = f:read("*l") or ""
  f:close()
  return line:match("1") ~= nil
end

function is_dedicated()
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

function dump_stacks()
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
function apply_casualties()
  local ok, f = pcall(io.open, APPLY_FILE, "r")
  if not ok or not f then
    return
  end
  local removes = {}
  for line in f:lines() do
    line = line:gsub("%s+", "")
    -- the dead come first, then the wounded
    local what, tid, n = line:match("^(%a+)=(%d+),(%d+)$")
    if what == "remove" or what == "wound" then
      removes[#removes + 1] = { tonumber(tid), tonumber(n), what == "wound" }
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
        return (removes[i][3] and game.party_wound_members or game.party_remove_members)(0, tid, n)
      end)
      status((removes[i][3] and "wounded" or "removed") .. " troop=" .. tid .. " n=" .. n)
    end
  end
  pcall(os.remove, APPLY_FILE)
  return true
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
end
