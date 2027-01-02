
do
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
  -- Gold, men and things come from the server (player.lua). The launcher waits
  -- for this file: the player is on the map.
  try_op(function()
    local f = io.open("kit_applied.txt", "w")
    f:write("1\n")
    f:close()
  end)
end

status("lua ready (Litdum dual + location presence + LitdumBattle)")
end
