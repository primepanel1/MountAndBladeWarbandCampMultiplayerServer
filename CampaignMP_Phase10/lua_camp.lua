-- Phase 10 LocationCamp: generic scene detection via location_registry.lua
-- Writes location_presence.txt for the Python coordinator.
-- Do not call connect / start_presentation / change_screen_quit / sleep.

local FLAG_FILE = "poc_status.txt"
local PRESENCE_FILE = "location_presence.txt"
local SLOT_FILE = "player_slot.txt"
local CHAR_FILE = "character.txt"

local menu_signaled = false
local menu_frames = 0
local last_scene = -1
local last_entry = nil

pcall(function()
  dofile("location_registry.lua")
end)

local function want_launcher()
  local f = io.open("quit_to_launcher.txt", "r")
  if not f then
    return false
  end
  f:close()
  return true
end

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

local function read_player_slot()
  local ok, f = pcall(io.open, SLOT_FILE, "r")
  if not ok or not f then
    return "Player"
  end
  local line = (f:read("*l") or "Player"):gsub("%s+", "")
  f:close()
  if line == "" then
    return "Player"
  end
  return line
end

local function write_presence(active, entry)
  local ok, f = pcall(io.open, PRESENCE_FILE, "w")
  if not ok or not f then
    return
  end
  if not active or not entry then
    f:write("active=0\nplayer_slot=" .. read_player_slot() .. "\n")
    f:close()
    return
  end
  f:write("active=1\n")
  f:write("player_slot=" .. read_player_slot() .. "\n")
  f:write("scene_id=" .. tostring(entry.scene_id or 0) .. "\n")
  f:write("scene_name=" .. tostring(entry.scene_name or "") .. "\n")
  f:write("mp_scene=" .. tostring(entry.mp_scene or "") .. "\n")
  f:write("location_id=" .. tostring(entry.location_id or "") .. "\n")
  f:write("location_kind=" .. tostring(entry.location_kind or "") .. "\n")
  f:write("spawn_profile=" .. tostring(entry.spawn_profile or "default") .. "\n")
  f:write("instance_key=" .. tostring(entry.instance_key or "") .. "\n")
  f:close()
end

local function lookup_scene(scene_id)
  if type(registry_lookup) == "function" then
    return registry_lookup(scene_id)
  end
  if type(REGISTRY_BY_SCENE) == "table" then
    return REGISTRY_BY_SCENE[scene_id]
  end
  return nil
end

local function enrich_entry(scene_id, row)
  if not row then
    return nil
  end
  return {
    scene_id = scene_id,
    scene_name = "scn_" .. tostring(row.mp_scene or ""),
    mp_scene = row.mp_scene,
    location_id = row.location_id,
    location_kind = row.kind,
    spawn_profile = row.spawn_profile,
    instance_key = row.instance_key,
  }
end

local function update_presence()
  local scene = lhs("store_current_scene")
  if type(scene) ~= "number" then
    return
  end
  local row = lookup_scene(scene)
  local entry = enrich_entry(scene, row)
  if scene ~= last_scene or (entry and last_entry and entry.instance_key ~= last_entry.instance_key) then
    if entry then
      status(
        "presence "
          .. read_player_slot()
          .. " scene="
          .. tostring(scene)
          .. " mp="
          .. tostring(entry.mp_scene)
          .. " key="
          .. tostring(entry.instance_key)
      )
    else
      status("presence " .. read_player_slot() .. " scene=" .. tostring(scene) .. " not_in_registry")
    end
  end
  last_scene = scene
  last_entry = entry
  if entry then
    write_presence(true, entry)
  else
    write_presence(false, nil)
  end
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
  update_presence()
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
  update_presence()
end

function poc_arm_connect()
end

function location_tick()
  update_presence()
end

-- character apply copied from Phase 9 camp (Litdum character.txt support)
local SKILL_ID = {
  trade = 0, leadership = 1, prisoner_management = 2, persuasion = 7, engineer = 8,
  first_aid = 9, surgery = 10, wound_treatment = 11, inventory_management = 12,
  spotting = 13, pathfinding = 14, tactics = 15, tracking = 16, trainer = 17,
  looting = 22, horse_archery = 23, riding = 24, athletics = 25, shield = 26,
  weapon_master = 27, power_draw = 33, power_throw = 34, power_strike = 35, ironflesh = 36,
}
local PROF_ID = { one_handed = 0, two_handed = 1, polearms = 2, archery = 3, crossbows = 4, throwing = 5 }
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
  try_op(function() game.troop_set_type(troop, gender) end)
  try_op(function()
    game.troop_set_attribute(troop, ATTR_ID.str, num(data, "str", 4))
    game.troop_set_attribute(troop, ATTR_ID.agi, num(data, "agi", 4))
    game.troop_set_attribute(troop, ATTR_ID.int, num(data, "int", 4))
    game.troop_set_attribute(troop, ATTR_ID.cha, num(data, "cha", 4))
  end)
  for key, sid in pairs(SKILL_ID) do
    try_op(function() game.troop_set_skill(troop, sid, num(data, key, 0)) end)
  end
  for key, pid in pairs(PROF_ID) do
    try_op(function() game.troop_set_proficiency(troop, pid, num(data, key, 15)) end)
  end
  local name = data.name
  if name and name ~= "" then
    try_op(function() game.troop_set_name(troop, name) end)
    try_op(function() game.party_set_name(0, name) end)
  end
end

if type(_G) == "table" then
  _G.poc_connect = poc_connect
  _G.poc_arm_connect = poc_arm_connect
  _G.location_tick = location_tick
  _G.poc_apply_character = poc_apply_character
  _G.poc_quit_to_launcher = poc_quit_to_launcher
  _G.poc_map_ready = poc_map_ready
end

status("lua ready location camp generic slot=" .. read_player_slot())
