-- auto-generated from spawn_profiles.json
local PROFILES = {
  ["keep"] = {
    player_entry = 0,
    player_offsets_cm = { 0, 90, 180, 270 },
    troop_mp = 967,
    troop_guard = 59,
    guard_entries = { 6, 7 },
    ground_snap = false,
    spawn_npcs = false,
  },
  ["town_center"] = {
    player_entry = 0,
    player_offsets_cm = { 0, 90, 180, 270 },
    troop_mp = 967,
    troop_guard = 59,
    guard_entries = {  },
    ground_snap = true,
    spawn_npcs = false,
  },
  ["tavern"] = {
    player_entry = 0,
    player_offsets_cm = { 0, 90, 180, 270 },
    troop_mp = 967,
    troop_guard = 59,
    guard_entries = {  },
    ground_snap = true,
    spawn_npcs = false,
  },
  ["village"] = {
    player_entry = 0,
    player_offsets_cm = { 0, 90, 180, 270 },
    troop_mp = 967,
    troop_guard = 59,
    guard_entries = {  },
    ground_snap = true,
    spawn_npcs = false,
  },
  ["default"] = {
    player_entry = 0,
    player_offsets_cm = { 0, 90, 180, 270 },
    troop_mp = 967,
    troop_guard = 59,
    guard_entries = {  },
    ground_snap = true,
    spawn_npcs = false,
  },
}

function spawn_profile_get(name)
  return PROFILES[name] or PROFILES["default"]
end

return PROFILES
