-- LitdumSrc launcher: skip wizard. Stats from character.txt
-- Do not connect / change_screen / sleep / os.getenv here.

local menu_signaled = false
local menu_frames = 0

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

function poc_arm_connect()
end

local CHAR_FILE = "character.txt"

pcall(function()
  dofile("starter_kit.lua")
end)

-- Phase 10 location presence (registry lookup -> location_presence.txt).
-- Without these the module's simple triggers call a nil location_tick and the
-- keep/town menus call a nil request_location_scene_*.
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
    try_op(function()
      game.party_set_name(0, name)
    end)
  end
  if type(apply_starter_kit) == "function" then
    apply_starter_kit(data)
  end
end
