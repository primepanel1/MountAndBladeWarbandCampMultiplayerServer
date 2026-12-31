-- Phase 11 seamless location request.
-- Called from location_mp_enter_* scripts with scene_id pushed via lua_push_int.
-- Writes location_request.txt for bridge/manager. No native SP scene.

local REQ_FILE = "location_request.txt"
local FLAG_FILE = "poc_status.txt"
local SLOT_FILE = "player_slot.txt"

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

local function lookup_scene(scene_id)
  if type(registry_lookup) == "function" then
    return registry_lookup(scene_id)
  end
  if type(REGISTRY_BY_SCENE) == "table" then
    return REGISTRY_BY_SCENE[scene_id]
  end
  return nil
end

local function write_request(kind, row, scene_id)
  local ok, f = pcall(io.open, REQ_FILE, "w")
  if not ok or not f then
    status("request write fail")
    return false
  end
  f:write("active=1\n")
  f:write("player_slot=" .. read_player_slot() .. "\n")
  f:write("kind=" .. tostring(kind or "") .. "\n")
  f:write("scene_id=" .. tostring(scene_id or 0) .. "\n")
  f:write("mp_scene=" .. tostring(row and row.mp_scene or "") .. "\n")
  f:write("location_id=" .. tostring(row and row.location_id or "") .. "\n")
  f:write("spawn_profile=" .. tostring(row and row.spawn_profile or "default") .. "\n")
  f:write("instance_key=" .. tostring(row and row.instance_key or "") .. "\n")
  f:write("seamless=1\n")
  f:close()
  status(
    "request "
      .. read_player_slot()
      .. " kind="
      .. tostring(kind)
      .. " scene="
      .. tostring(scene_id)
      .. " mp="
      .. tostring(row and row.mp_scene)
  )
  pcall(function()
    local msg = "Location queued: " .. tostring(kind) .. " / " .. tostring(row and row.mp_scene or "?")
    if game and game.display_message then
      game.display_message(msg)
    elseif game and game.op and game.op.display_message then
      game.op.display_message(msg)
    end
  end)
  return true
end

function request_location_scene_kind(scene_id, kind)
  scene_id = tonumber(scene_id) or 0
  kind = tostring(kind or "keep")
  if scene_id <= 0 then
    status("request_location_scene_kind bad scene")
    return
  end
  local row = lookup_scene(scene_id)
  if not row then
    status("request no registry scene=" .. tostring(scene_id))
    return
  end
  write_request(kind, row, scene_id)
end

-- One-arg entry points used by compiled scripts (lua_push_int scene).
function request_location_scene_keep(scene_id)
  request_location_scene_kind(scene_id, "keep")
end
function request_location_scene_town_center(scene_id)
  request_location_scene_kind(scene_id, "town_center")
end
function request_location_scene_tavern(scene_id)
  request_location_scene_kind(scene_id, "tavern")
end
function request_location_scene_arena(scene_id)
  request_location_scene_kind(scene_id, "arena")
end
function request_location_scene_village(scene_id)
  request_location_scene_kind(scene_id, "village")
end
function request_location_scene_prison(scene_id)
  request_location_scene_kind(scene_id, "prison")
end

-- Direct scene id (Zendar specials, etc.). Uses registry row.kind when present.
function request_location_scene_id(scene_id)
  scene_id = tonumber(scene_id) or 0
  if scene_id <= 0 then
    status("request_location_scene_id bad scene")
    return
  end
  local row = lookup_scene(scene_id)
  if not row then
    status("request no registry scene=" .. tostring(scene_id))
    return
  end
  local kind = row.kind or "town_center"
  if kind == "special_center" then
    kind = "town_center"
  elseif kind == "special_tavern" then
    kind = "tavern"
  elseif kind == "special_store" then
    kind = "store"
  elseif kind == "special_arena" then
    kind = "arena"
  end
  write_request(kind, row, scene_id)
end

if type(_G) == "table" then
  _G.request_location_scene_kind = request_location_scene_kind
  _G.request_location_scene_keep = request_location_scene_keep
  _G.request_location_scene_town_center = request_location_scene_town_center
  _G.request_location_scene_tavern = request_location_scene_tavern
  _G.request_location_scene_arena = request_location_scene_arena
  _G.request_location_scene_village = request_location_scene_village
  _G.request_location_scene_prison = request_location_scene_prison
  _G.request_location_scene_id = request_location_scene_id
end

status("lua ready request_location phase11")
