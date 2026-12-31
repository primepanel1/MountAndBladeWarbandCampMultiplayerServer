-- Phase 7 campaign lua: arm after Accept, dump party stacks, apply battle losses.
-- Do not call connect, start_presentation, change_screen_quit, or sleep from
-- campaign scripts/triggers (AV). Dedicated battle is Phase 8 (UDP 7248).

local FLAG_FILE = "poc_status.txt"
local ARMED_FILE = "poc_armed.txt"
local STACK_FILE = "party_stacks.txt"
local TERRAIN_FILE = "terrain.txt"
local SEED_FILE = "test_seed.txt"
local SEEDED_FILE = "test_seeded.txt"
local APPLY_FILE = "apply_casualties.txt"
local armed = false
local dump_n = 0
local apply_done = false

local function status(msg)
  local ok, f = pcall(io.open, FLAG_FILE, "a")
  if ok and f then
    f:write(os.date("%H:%M:%S") .. " " .. tostring(msg) .. "\n")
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
  local jobs
  if side == "b" or side == "1" then
    jobs = { { 58, 10 }, { 56, 20 }, { 55, 30 } }
  else
    jobs = { { 44, 10 }, { 39, 20 }, { 38, 30 } }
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
  -- LHS op: game.op.party_get_current_terrain(party_id). Never pass 0 as dest.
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
  if t ~= nil then
    status("terrain=" .. tostring(math.floor(t)))
  end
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
    local sz = lhs("party_stack_get_size", 0, i) or 0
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

local function apply_casualties()
  if apply_done then
    return
  end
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
  apply_done = true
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
  status("ARMED (controller starts Phase 8 Native Battle)")
end

function poc_connect()
end

function game.OnGameLoad()
  status("OnGameLoad armed=" .. tostring(armed))
  dump_stacks()
end

function game.OnWorldTrigger(date)
  if is_dedicated() then
    return
  end
  local members = lhs("party_get_num_companions", 0)
  if not members or members < 1 then
    return
  end
  dump_n = dump_n + 1
  if dump_n == 1 or dump_n % 8 == 0 then
    dump_stacks()
  end
  apply_casualties()
end

if read_armed() then
  armed = true
  status("armed restored from file")
end

status("lua ready (Phase 7 campaign stacks + Phase 8 battle)")
