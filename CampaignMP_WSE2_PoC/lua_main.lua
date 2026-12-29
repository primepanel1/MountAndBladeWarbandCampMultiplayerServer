-- WSE2 PoC: auto-connect after the engine starts prsnt_game_start.
-- First call opens the MP profile UI. Second call (after OnGameLoad) joins the server.
-- Do not call start_presentation or connect from main.lua (boot AV).
-- Do not use game.sleep_ms.

local FLAG_FILE = "poc_status.txt"
local ADDR_FILE = "connect_addr.txt"

local frames = 0
local connect_count = 0
local MAX_CONNECTS = 4
local INTERVAL = 90

local function status(msg)
  local ok, f = pcall(io.open, FLAG_FILE, "a")
  if ok and f then
    f:write(os.date("%H:%M:%S") .. " " .. tostring(msg) .. "\n")
    f:close()
  end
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

local function snapshot(tag)
  local bits = {tag}
  local ok, v = pcall(function() return game.game_in_multiplayer_mode() end)
  bits[#bits + 1] = "mp_mode=" .. tostring(ok and v)
  ok, v = pcall(function() return game.multiplayer_get_my_player() end)
  bits[#bits + 1] = "my_player=" .. tostring(ok and v)
  ok, v = pcall(function() return game.multiplayer_get_cur_profile() end)
  bits[#bits + 1] = "profile=" .. tostring(ok and v)
  status(table.concat(bits, " "))
end

local function try_connect(reason)
  if is_dedicated() then
    return
  end
  connect_count = connect_count + 1
  local addr = read_addr()
  status("CONNECT #" .. connect_count .. " via " .. tostring(reason) .. " addr=" .. addr)
  snapshot("pre")
  local ok, err = pcall(function()
    return game.multiplayer_connect_to_server(addr, "")
  end)
  status("CONNECT result ok=" .. tostring(ok) .. " err=" .. tostring(err))
  snapshot("post")
end

function poc_connect()
  if is_dedicated() then
    return
  end
  frames = frames + 1
  if frames == 1 or frames % INTERVAL == 0 then
    snapshot("frame=" .. frames .. " connects=" .. connect_count)
  end
  if connect_count < MAX_CONNECTS and frames >= INTERVAL * (connect_count + 1) then
    try_connect("prsnt_game_start frame=" .. frames)
  end
end

function game.OnGameLoad()
  status("OnGameLoad")
  snapshot("OnGameLoad")
  if connect_count < MAX_CONNECTS then
    try_connect("OnGameLoad")
  end
end

status("lua ready (two-phase connect)")
