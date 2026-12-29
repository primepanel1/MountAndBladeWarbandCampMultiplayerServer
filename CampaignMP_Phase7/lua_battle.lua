-- Phase 7 battle client.
-- Connect twice, then drop prsnt_game_start (it blocks team/troop UI).
-- Do not wait for multiplayer_get_my_player — it stays -1 after join.
-- Do not call connect/start_presentation from lua init (boot AV).

local FLAG_FILE = "poc_status.txt"
local ADDR_FILE = "connect_addr.txt"
local JOIN_FILE = "join_now.txt"

local EVENT_CHANGE_TEAM = 19
local EVENT_CHANGE_TROOP = 20
local TROOP_SWADIA = 869
local TROOP_VAEGIR = 872
local PRSNT_TEAM_SELECT = 5
local PRSNT_TROOP_SELECT = 6
local MT_TOWN_DEFAULT = 0
local MT_DM = 37
local MT_TDM = 38
local MT_BATTLE = 42

local frames = 0
local connect_count = 0
local MAX_CONNECTS = 2
local INTERVAL = 90
local spawn_tries = 0
local dedicated_started = false

local function status(msg)
  local ok, f = pcall(io.open, FLAG_FILE, "a")
  if ok and f then
    f:write(os.date("%H:%M:%S") .. " " .. tostring(msg) .. "\n")
    f:close()
  end
end

local function read_join_now()
  local ok, f = pcall(io.open, JOIN_FILE, "r")
  if not ok or not f then
    return false
  end
  local line = f:read("*l") or ""
  f:close()
  return line:match("1") ~= nil
end

local cached_team = nil

local function team_no()
  if cached_team ~= nil then
    return cached_team
  end
  local team = 0
  local ok, f = pcall(io.open, "team.txt", "r")
  if ok and f then
    local line = f:read("*l") or "0"
    f:close()
    if tonumber(line) == 1 then
      team = 1
    end
  end
  cached_team = team
  return team
end

local function is_dedicated()
  local ok, v = pcall(function()
    return game.multiplayer_is_dedicated_server()
  end)
  return ok and v
end

local function read_addr()
  local ok, f = pcall(io.open, ADDR_FILE, "r")
  if not ok or not f then
    return "127.0.0.1:7240"
  end
  local line = f:read("*l") or ""
  f:close()
  line = line:gsub("%s+", "")
  if line == "" then
    return "127.0.0.1:7240"
  end
  return line
end

local function try_connect(reason)
  if is_dedicated() then
    return
  end
  if connect_count >= MAX_CONNECTS then
    return
  end
  connect_count = connect_count + 1
  local addr = read_addr()
  status("CONNECT #" .. connect_count .. " via " .. tostring(reason) .. " addr=" .. addr)
  local ok, err = pcall(function()
    return game.multiplayer_connect_to_server(addr, "")
  end)
  status("CONNECT result ok=" .. tostring(ok) .. " err=" .. tostring(err))
end

local function console(cmd)
  local ok, err = pcall(function()
    return game.execute_server_console_command(0, cmd)
  end)
  status("console " .. cmd .. " ok=" .. tostring(ok) .. " err=" .. tostring(err))
end

local function dedicated_ensure_match()
  if dedicated_started then
    return
  end
  dedicated_started = true
  local ok, mt = pcall(function()
    return game.store_cur_mission_template_no()
  end)
  status("dedicated mt=" .. tostring(mt) .. " ok=" .. tostring(ok))
  if mt == MT_DM or mt == MT_TDM or mt == MT_BATTLE then
    return
  end
  console("set_mission multiplayer_tdm")
  console("set_map multi_scene_1")
  console("add_map multi_scene_1")
  console("add_factions fac_kingdom_1 fac_kingdom_2")
  console("set_starting_gold 1000")
  console("start")
end

local function try_playable()
  if connect_count < 2 or spawn_tries >= 8 then
    return
  end
  spawn_tries = spawn_tries + 1
  local team = team_no()
  local troop = TROOP_SWADIA
  if team == 1 then
    troop = TROOP_VAEGIR
  end
  pcall(function()
    return game.presentation_set_duration(0)
  end)
  local ok1, err1 = pcall(function()
    return game.multiplayer_send_int_to_server(EVENT_CHANGE_TEAM, team)
  end)
  local ok2, err2 = pcall(function()
    return game.multiplayer_send_int_to_server(EVENT_CHANGE_TROOP, troop)
  end)
  local ok3, err3 = true, nil
  if spawn_tries == 2 then
    ok3, err3 = pcall(function()
      return game.start_presentation(PRSNT_TEAM_SELECT)
    end)
  elseif spawn_tries == 3 then
    ok3, err3 = pcall(function()
      return game.start_presentation(PRSNT_TROOP_SELECT)
    end)
  end
  status(
    "play try=" .. spawn_tries
      .. " team=" .. team
      .. " t_ok=" .. tostring(ok1) .. "/" .. tostring(err1)
      .. " tr_ok=" .. tostring(ok2) .. "/" .. tostring(err2)
      .. " ui_ok=" .. tostring(ok3) .. "/" .. tostring(err3)
  )
end

function poc_connect()
  if is_dedicated() then
    return
  end
  if not read_join_now() then
    return
  end
  frames = frames + 1
  if connect_count < MAX_CONNECTS and frames >= INTERVAL * (connect_count + 1) then
    try_connect("prsnt_game_start frame=" .. frames)
  end
  if connect_count >= 2 and frames % 40 == 0 then
    try_playable()
  end
end

function game.OnGameLoad()
  if is_dedicated() then
    dedicated_ensure_match()
    return
  end
  status("OnGameLoad join=" .. tostring(read_join_now()) .. " connects=" .. connect_count)
  if read_join_now() and connect_count >= 1 and connect_count < MAX_CONNECTS then
    try_connect("OnGameLoad")
  end
  if connect_count >= 2 then
    try_playable()
  end
end

status("lua ready team=" .. tostring(team_no()))
