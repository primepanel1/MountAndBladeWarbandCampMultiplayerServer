-- auto-generated from spawn_profiles.json
local PROFILES = {
  ["keep"] = {
    player_entry = 0,
    player_offsets_cm = { 0, 90, 180, 270 },
    troop_mp = 967,
    ground_snap = false,
  },
  ["town_center"] = {
    player_entry = 0,
    player_offsets_cm = { 0, 90, 180, 270 },
    troop_mp = 967,
    ground_snap = true,
  },
  ["tavern"] = {
    player_entry = 0,
    player_offsets_cm = { 0, 90, 180, 270 },
    troop_mp = 967,
    ground_snap = true,
  },
  ["village"] = {
    player_entry = 0,
    player_offsets_cm = { 0, 90, 180, 270 },
    troop_mp = 967,
    ground_snap = true,
  },
  ["default"] = {
    player_entry = 0,
    player_offsets_cm = { 0, 90, 180, 270 },
    troop_mp = 967,
    ground_snap = true,
  },
}

function spawn_profile_get(name)
  return PROFILES[name] or PROFILES["default"]
end

return PROFILES
