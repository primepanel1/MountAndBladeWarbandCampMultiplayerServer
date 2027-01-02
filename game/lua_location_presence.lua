-- Location presence for Litdum dual campaign.
-- Writes location_presence.txt for Phase10 bridge. No connect/sleep.
-- Loaded via dofile from map/start.lua.

local PRESENCE_FILE = "location_presence.txt"
local SLOT_FILE = "player_slot.txt"
local FLAG_FILE = "poc_status.txt"

local last_scene = -1
local last_key = ""

pcall(function()
  dofile("location_registry.lua")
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

local function canonical_mp(row)
  if not row then
    return nil, nil
  end
  local mp = row.mp_scene or ""
  local key = row.instance_key or ""
  local kind = row.kind or ""
  local loc = row.location_id or ""
  if kind == "keep_alt" then
    local town = loc:match("^town_(%d+)$")
    if town then
      mp = "town_" .. town .. "_castle"
      key = mp .. ":1"
    end
  elseif kind == "arena_alt" then
    local town = loc:match("^town_(%d+)$")
    if town then
      mp = "town_" .. town .. "_arena"
      key = mp .. ":1"
    end
  elseif kind == "castle_interiora" then
    local cid = loc:match("^castle_(%d+)$")
    if cid then
      mp = "castle_" .. cid .. "_interior"
      key = mp .. ":1"
    end
  end
  return mp, key
end

local function lookup_scene(scene_id)
  local row = nil
  if type(registry_lookup) == "function" then
    row = registry_lookup(scene_id)
  elseif type(REGISTRY_BY_SCENE) == "table" then
    row = REGISTRY_BY_SCENE[scene_id]
  end
  if not row then
    return nil
  end
  local mp, key = canonical_mp(row)
  if mp and mp ~= row.mp_scene then
    return {
      mp_scene = mp,
      location_id = row.location_id,
      kind = row.kind,
      spawn_profile = row.spawn_profile,
      instance_key = key,
    }
  end
  return row
end

function location_update_presence()
  local scene = lhs("store_current_scene")
  if type(scene) ~= "number" then
    return
  end
  local row = lookup_scene(scene)
  local entry = nil
  if row then
    entry = {
      scene_id = scene,
      scene_name = "scn_" .. tostring(row.mp_scene or ""),
      mp_scene = row.mp_scene,
      location_id = row.location_id,
      location_kind = row.kind,
      spawn_profile = row.spawn_profile,
      instance_key = row.instance_key,
    }
  end
  local key = entry and entry.instance_key or ""
  if scene ~= last_scene or key ~= last_key then
    if entry then
      status(
        "presence "
          .. read_player_slot()
          .. " scene="
          .. tostring(scene)
          .. " mp="
          .. tostring(entry.mp_scene)
          .. " key="
          .. tostring(key)
      )
    elseif scene ~= last_scene then
      status("presence " .. read_player_slot() .. " scene=" .. tostring(scene) .. " map_or_excluded")
    end
  end
  last_scene = scene
  last_key = key
  if entry then
    write_presence(true, entry)
  else
    write_presence(false, nil)
  end
end

function location_tick()
  location_update_presence()
end

if type(_G) == "table" then
  _G.location_update_presence = location_update_presence
  _G.location_tick = location_tick
end
