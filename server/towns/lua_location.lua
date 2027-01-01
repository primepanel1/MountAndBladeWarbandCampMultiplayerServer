-- Phase 10 LocationMP: generic spawn via active_location.txt + spawn_profiles.lua
-- Do not call connect / start_presentation / sleep_ms from lua init.

local FLAG_FILE = "poc_status.txt"
local ADDR_FILE = "connect_addr.txt"
local JOIN_FILE = "join_now.txt"
local ACTIVE_FILE = "active_location.txt"

local EVENT_CHANGE_TEAM = 19
local EVENT_CHANGE_TROOP = 20
local PRSNT_GAME_START = 72
local MAX_CONNECTS = 2
local INTERVAL = 5
local PLAYER_TEAM = 0
local AISB_HOLD = 0
local MAX_PLAY_TRIES = 20
local PLAY_CLOSE_MENUS_UNTIL = 4
local menus_cleared = false

pcall(function()
  dofile("spawn_profiles.lua")
end)

local PROFILE = {
  player_entry = 0,
  player_offsets_cm = {0, 90},
  troop_mp = 967,
  troop_guard = 59,
  guard_entries = {6, 7},
  ground_snap = false,
  spawn_npcs = true,
  spawn_profile = "keep",
  mp_scene = "town_6_castle",
  instance_key = "town_6_castle:1",
}

local tick_n = 0
local frames = 0
local connect_count = 0
local spawn_tries = 0
local cached_team = nil
local spawned = {}
local seated = {}
local spawn_wait = {}
local dumped_entries = false
local guard_agents = {}
local guards_spawned = false
local leave_done = false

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

local function read_join_now()
  local ok, f = pcall(io.open, JOIN_FILE, "r")
  if not ok or not f then
    return true
  end
  local line = f:read("*l") or "1"
  f:close()
  return line:match("0") == nil
end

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

-- The town server's password, from the server over the link.
local function read_pass()
  local ok, f = pcall(io.open, "connect_pass.txt", "r")
  if not ok or not f then
    return ""
  end
  local line = f:read("*l") or ""
  f:close()
  return (line:gsub("%s+", ""))
end

local function read_addr()
  local ok, f = pcall(io.open, ADDR_FILE, "r")
  if not ok or not f then
    return "127.0.0.1:7250"
  end
  local line = f:read("*l") or ""
  f:close()
  line = line:gsub("%s+", "")
  if line == "" then
    return "127.0.0.1:7250"
  end
  return line
end

local function slot_name()
  if team_no() == 1 then
    return "PlayerB"
  end
  return "PlayerA"
end

local function write_leave_flag()
  local name = "leave_" .. slot_name() .. ".txt"
  pcall(function()
    local f = io.open(name, "w")
    if f then
      f:write("1\n")
      f:close()
    end
  end)
  status("leave flag " .. name)
end

-- ESC Quit only (do NOT auto-quit on scene==0 — that killed clients during join load).
function location_mp_quit()
  if is_dedicated() or leave_done then
    return
  end
  leave_done = true
  write_leave_flag()
  status("location_mp_quit")
  pcall(function()
    return game.change_screen_quit()
  end)
  pcall(function()
    if os and os.exit then
      os.exit(0)
    end
  end)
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
    return game.multiplayer_connect_to_server(addr, read_pass())
  end)
  status("CONNECT result ok=" .. tostring(ok) .. " err=" .. tostring(err))
end

local function close_menus()
  -- Never wipe presentations after the short join window — that kills ESC menu (black screen).
  if menus_cleared or leave_done then
    return
  end
  pcall(function()
    return game.presentation_set_duration(0)
  end)
end

local function mark_menus_done()
  menus_cleared = true
end

local function read_kv_file(path)
  local data = {}
  local ok, f = pcall(io.open, path, "r")
  if not ok or not f then
    return data
  end
  for line in f:lines() do
    local k, v = line:match("^([%w_]+)=(.*)$")
    if k then
      data[k] = v
    end
  end
  f:close()
  return data
end

local function load_active_profile()
  local active = read_kv_file(ACTIVE_FILE)
  local name = active.spawn_profile or "default"
  local base = nil
  if type(spawn_profile_get) == "function" then
    base = spawn_profile_get(name)
  end
  if type(base) ~= "table" then
    base = {}
  end
  PROFILE.spawn_profile = name
  PROFILE.mp_scene = active.mp_scene or PROFILE.mp_scene
  PROFILE.instance_key = active.instance_key or PROFILE.instance_key
  PROFILE.player_entry = base.player_entry or 0
  PROFILE.player_offsets_cm = base.player_offsets_cm or {0, 90}
  PROFILE.troop_mp = base.troop_mp or 967
  PROFILE.troop_guard = base.troop_guard or 59
  PROFILE.guard_entries = base.guard_entries or {}
  PROFILE.ground_snap = base.ground_snap and true or false
  PROFILE.spawn_npcs = base.spawn_npcs and true or false
end

local function troop_mp()
  return PROFILE.troop_mp or 967
end

local function troop_guard()
  return PROFILE.troop_guard or 59
end

local function try_playable()
  -- Need at least one connect attempt finished; cap tries so ESC menu can stay open.
  if connect_count < 1 or spawn_tries >= MAX_PLAY_TRIES then
    return
  end
  -- Wait until local player id is valid — early team/troop events hit server with -1.
  local my = lhs("multiplayer_get_my_player")
  if type(my) ~= "number" or my < 0 then
    return
  end
  if not cf("player_is_active", my) then
    return
  end
  spawn_tries = spawn_tries + 1
  if spawn_tries <= PLAY_CLOSE_MENUS_UNTIL then
    close_menus()
  else
    mark_menus_done()
  end
  pcall(function()
    return game.multiplayer_send_int_to_server(EVENT_CHANGE_TEAM, PLAYER_TEAM)
  end)
  pcall(function()
    return game.multiplayer_send_int_to_server(EVENT_CHANGE_TROOP, troop_mp())
  end)
  if spawn_tries <= 8 or spawn_tries % 10 == 0 then
    status("play try=" .. spawn_tries .. " team=" .. PLAYER_TEAM .. " troop=" .. troop_mp() .. " profile=" .. tostring(PROFILE.spawn_profile))
  end
end

local function active_humans()
  local list = {}
  local maxp = lhs("get_max_players") or 16
  if type(maxp) ~= "number" then
    maxp = 16
  end
  for i = 1, maxp - 1 do
    if cf("player_is_active", i) then
      list[#list + 1] = {
        id = i,
        team = lhs("player_get_team_no", i) or -1,
        troop = lhs("player_get_troop_id", i) or -1,
        agent = lhs("player_get_agent_id", i) or -1,
      }
    end
  end
  return list
end

local function fill_entry_pos(pos_no, entry, offset_cm)
  pcall(function()
    return game.entry_point_get_position(pos_no, entry)
  end)
  if PROFILE.ground_snap then
    pcall(function()
      return game.position_set_z_to_ground_level(pos_no)
    end)
  end
  if offset_cm and offset_cm ~= 0 then
    pcall(function()
      return game.position_move_x(pos_no, offset_cm)
    end)
    if PROFILE.ground_snap then
      pcall(function()
        return game.position_set_z_to_ground_level(pos_no)
      end)
    end
  end
end

local function pos_xyz(pos_no)
  return tostring(lhs("position_get_x", pos_no))
    .. ","
    .. tostring(lhs("position_get_y", pos_no))
    .. ","
    .. tostring(lhs("position_get_z", pos_no))
end

local function dump_entries()
  if dumped_entries then
    return
  end
  dumped_entries = true
  local ids = { 0, 1, 2, 5, 6, 7, 8, 16, 32 }
  for i = 1, #ids do
    local e = ids[i]
    fill_entry_pos(1, e, 0)
    status("entry " .. tostring(e) .. " xyz=" .. pos_xyz(1))
  end
end

local function for_agents(fn)
  local it_ok = false
  pcall(function()
    for agent in game.agentsIt() do
      it_ok = true
      fn(agent)
    end
  end)
  if not it_ok then
    local i = 0
    while i <= 500 do
      if cf("agent_is_active", i) then
        fn(i)
      end
      i = i + 1
    end
  end
end

local function kill_agent(agent)
  pcall(function()
    return game.agent_set_visibility(agent, 0)
  end)
  pcall(function()
    game.entry_point_get_position(3, PROFILE.player_entry or 0)
    game.position_move_z(3, -5000)
    return game.agent_set_position(agent, 3)
  end)
  pcall(function()
    return game.remove_agent(agent)
  end)
end

local function is_npc_guard(agent)
  if not agent or agent <= 0 then
    return false
  end
  if not cf("agent_is_human", agent) then
    return false
  end
  local trp = lhs("agent_get_troop_id", agent)
  if trp ~= troop_guard() and trp ~= 50 then
    return false
  end
  local pid = lhs("agent_get_player_id", agent) or -1
  if pid and pid >= 1 then
    return false
  end
  return true
end

local function find_living_agent(pid)
  local found = -1
  for_agents(function(agent)
    if not cf("agent_is_alive", agent) then
      return
    end
    if lhs("agent_get_player_id", agent) == pid then
      found = agent
    end
  end)
  return found
end

local function dump_agents()
  if tick_n ~= 8 and tick_n % 20 ~= 0 then
    return
  end
  local bits = { "agents" }
  local n = 0
  for_agents(function(agent)
    n = n + 1
    bits[#bits + 1] = "a"
      .. tostring(agent)
      .. " h="
      .. tostring(cf("agent_is_human", agent))
      .. " p="
      .. tostring(lhs("agent_get_player_id", agent))
      .. " t="
      .. tostring(lhs("agent_get_troop_id", agent))
  end)
  bits[1] = "agents n=" .. tostring(tick_n) .. " count=" .. tostring(n)
  status(table.concat(bits, " "))
end

local function sweep_strays(humans)
  local canonical = {}
  for _, info in ipairs(humans or {}) do
    local a = info.agent
    if not (a and a >= 0 and cf("agent_is_alive", a)) then
      a = find_living_agent(info.id)
    end
    if a and a >= 0 then
      canonical[info.id] = a
    end
  end
  for_agents(function(agent)
    if not cf("agent_is_active", agent) then
      return
    end
    if not cf("agent_is_alive", agent) then
      if is_npc_guard(agent) then
        return
      end
      local pid = lhs("agent_get_player_id", agent) or -1
      if pid and pid >= 1 then
        return
      end
      kill_agent(agent)
      return
    end
    if is_npc_guard(agent) then
      return
    end
    local pid = lhs("agent_get_player_id", agent)
    if pid and pid >= 1 and cf("player_is_active", pid) then
      local keep = canonical[pid]
      if keep and agent ~= keep then
        status("drop clone agent=" .. tostring(agent) .. " player=" .. tostring(pid) .. " keep=" .. tostring(keep))
        kill_agent(agent)
      end
      return
    end
    kill_agent(agent)
  end)
end

local function pacify_guard(agent)
  pcall(function()
    return game.agent_set_team(agent, PLAYER_TEAM)
  end)
  pcall(function()
    return game.agent_set_is_alarmed(agent, 0)
  end)
  pcall(function()
    return game.agent_ai_set_can_fight(agent, 0)
  end)
  pcall(function()
    return game.agent_ai_set_aggressiveness(agent, 0)
  end)
  pcall(function()
    return game.agent_ai_set_simple_behavior(agent, AISB_HOLD, 3600)
  end)
end

local function adopt_and_pacify_guards()
  pcall(function()
    return game.team_set_relation(0, 0, 1)
  end)
  pcall(function()
    return game.team_set_relation(0, 1, 1)
  end)
  pcall(function()
    return game.team_set_relation(1, 0, 1)
  end)
  for_agents(function(agent)
    if not cf("agent_is_alive", agent) then
      return
    end
    if not is_npc_guard(agent) then
      return
    end
    if not guard_agents[agent] then
      guard_agents[agent] = PROFILE.guard_entries[1] or 6
      status("adopt npc guard agent=" .. tostring(agent) .. " troop=" .. tostring(lhs("agent_get_troop_id", agent)))
    end
    pacify_guard(agent)
  end)
end

local function seat_agent(agent, offset_cm)
  if not agent or agent < 0 then
    return false
  end
  if not cf("agent_is_alive", agent) then
    return false
  end
  fill_entry_pos(1, PROFILE.player_entry or 0, offset_cm or 0)
  local ok, err = pcall(function()
    return game.agent_set_position(agent, 1)
  end)
  status("seat hall agent=" .. tostring(agent) .. " xyz=" .. pos_xyz(1) .. " ok=" .. tostring(ok) .. " err=" .. tostring(err))
  return ok
end

local function seat_guard(agent, entry)
  if not agent or agent < 0 or not cf("agent_is_alive", agent) then
    return false
  end
  fill_entry_pos(1, entry, 0)
  pcall(function()
    return game.agent_set_position(agent, 1)
  end)
  pcall(function()
    return game.agent_set_scripted_destination(agent, 1, 0, 1)
  end)
  pcall(function()
    return game.agent_ai_set_simple_behavior(agent, AISB_HOLD, 3600)
  end)
  return true
end

local function spawn_one_guard(entry)
  fill_entry_pos(1, entry, 0)
  pcall(function()
    return game.set_spawn_position(1)
  end)
  local before = {}
  for_agents(function(a)
    before[a] = true
  end)
  local ok, ret = pcall(function()
    return game.spawn_agent(troop_guard())
  end)
  local agent = -1
  for_agents(function(a)
    if not before[a] and cf("agent_is_human", a) then
      local trp = lhs("agent_get_troop_id", a)
      local pid = lhs("agent_get_player_id", a) or -1
      if trp == troop_guard() and (not pid or pid < 1) then
        agent = a
      end
    end
  end)
  if agent <= 0 and ok and type(ret) == "number" and ret > 0 then
    agent = ret
  end
  if agent <= 0 then
    status("npc guard fail entry=" .. tostring(entry) .. " ok=" .. tostring(ok) .. " ret=" .. tostring(ret))
    return false
  end
  if lhs("agent_get_troop_id", agent) ~= troop_guard() then
    status("npc guard wrong troop agent=" .. tostring(agent) .. " troop=" .. tostring(lhs("agent_get_troop_id", agent)))
    return false
  end
  local pid = lhs("agent_get_player_id", agent) or -1
  if pid and pid >= 1 then
    status("npc guard attached to player=" .. tostring(pid) .. " removing")
    kill_agent(agent)
    return false
  end
  pacify_guard(agent)
  seat_guard(agent, entry)
  guard_agents[agent] = entry
  status(
    "npc guard agent="
      .. tostring(agent)
      .. " entry="
      .. tostring(entry)
      .. " troop="
      .. tostring(lhs("agent_get_troop_id", agent))
      .. " pid="
      .. tostring(pid)
      .. " xyz="
      .. pos_xyz(1)
  )
  return true
end

local function maybe_spawn_guards()
  if guards_spawned or not PROFILE.spawn_npcs then
    return
  end
  local entries = PROFILE.guard_entries or {}
  if #entries < 1 then
    return
  end
  local seated_n = 0
  for _ in pairs(seated) do
    seated_n = seated_n + 1
  end
  if seated_n < 1 then
    return
  end
  guards_spawned = true
  for i = 1, #entries do
    spawn_one_guard(entries[i])
  end
end

local function dedicated_tick()
  load_active_profile()
  tick_n = tick_n + 1
  local humans = active_humans()
  if tick_n == 1 or tick_n % 10 == 0 then
    local bits = { "ded tick n=" .. tick_n, "humans=" .. tostring(#humans) }
    for _, info in ipairs(humans) do
      bits[#bits + 1] = "p" .. info.id .. " t=" .. tostring(info.team) .. " a=" .. tostring(info.agent)
    end
    status(table.concat(bits, " "))
  end
  if #humans > 0 then
    dump_entries()
    adopt_and_pacify_guards()
    sweep_strays(humans)
    dump_agents()
  end
  for i, info in ipairs(humans) do
    local offsets = PROFILE.player_offsets_cm or {0, 90}
    local offset = offsets[i] or offsets[1] or 0
    if info.team ~= PLAYER_TEAM or info.troop ~= troop_mp() then
      pcall(function()
        return game.player_set_team_no(info.id, PLAYER_TEAM)
      end)
      pcall(function()
        return game.player_set_troop_id(info.id, troop_mp())
      end)
      status("force team/troop player=" .. info.id .. " troop=" .. troop_mp())
    end
    pcall(function()
      return game.player_set_gold(info.id, 100000, 0)
    end)
    local agent = info.agent
    if not (agent and agent >= 0 and cf("agent_is_alive", agent)) then
      agent = find_living_agent(info.id)
    end
    local alive = agent and agent >= 0 and cf("agent_is_alive", agent)
    if alive then
      spawned[info.id] = true
      spawn_wait[info.id] = 0
      if not seated[info.id] then
        if seat_agent(agent, offset) then
          seated[info.id] = true
        end
      end
    else
      spawn_wait[info.id] = (spawn_wait[info.id] or 0) + 1
      -- Native DM already spawns one body. Wait for it; a second spawn is the
      -- shirtless "guard" that then dies when we drop the clone.
      if spawn_wait[info.id] >= 12 and not spawned[info.id] then
        seated[info.id] = nil
        local ok, err = pcall(function()
          return game.player_spawn_new_agent(info.id, PROFILE.player_entry or 0)
        end)
        status("spawn fallback player=" .. info.id .. " wait=" .. tostring(spawn_wait[info.id]) .. " ok=" .. tostring(ok) .. " err=" .. tostring(err))
        spawned[info.id] = true
      end
    end
  end
  if #humans > 0 then
    sweep_strays(active_humans())
    maybe_spawn_guards()
    adopt_and_pacify_guards()
  end
end

function poc_connect()
  if is_dedicated() then
    dedicated_tick()
    return
  end
  if leave_done then
    return
  end
  if not read_join_now() then
    return
  end
  frames = frames + 1
  if connect_count < MAX_CONNECTS and frames >= INTERVAL * (connect_count + 1) then
    try_connect("prsnt_game_start frame=" .. frames)
  end
  -- Close join UI only for a few early frames; then leave ESC alone.
  if connect_count >= 1 and not menus_cleared and spawn_tries < PLAY_CLOSE_MENUS_UNTIL then
    close_menus()
  elseif connect_count >= 1 and spawn_tries >= PLAY_CLOSE_MENUS_UNTIL then
    mark_menus_done()
  end
  if connect_count >= 1 then
    try_playable()
  end
end

function poc_arm_connect()
end

function poc_dedicated_tick()
  if is_dedicated() then
    dedicated_tick()
    return
  end
  if leave_done then
    return
  end
  if read_join_now() and connect_count >= 1 and spawn_tries < MAX_PLAY_TRIES then
    try_playable()
  end
end

function game.OnGameLoad()
  if is_dedicated() then
    dedicated_tick()
    return
  end
  status("OnGameLoad connects=" .. connect_count)
  if read_join_now() and connect_count >= 1 and connect_count < MAX_CONNECTS then
    try_connect("OnGameLoad")
  end
  if read_join_now() and connect_count >= 1 then
    try_playable()
  end
end

if type(_G) == "table" then
  _G.poc_connect = poc_connect
  _G.poc_arm_connect = poc_arm_connect
  _G.poc_dedicated_tick = poc_dedicated_tick
  _G.location_mp_quit = location_mp_quit
end

-- The player's Options screen: what the server decides is not on it.
if not is_dedicated() then
  local ok, N = pcall(dofile, "wor_native.lua")
  if ok and type(N) == "table" and N.available then
    N.log = status
    _G.__wor_native = N             -- the hook lives as long as the game
    local okc, cut, err = pcall(N.cut_options)
    status("options left to the server: " .. tostring(okc and cut or err or cut))
    N.hold_options()
    N.join_text = "Entering the town..."
    local veiled, verr = N.hide_server_list()
    status("server list hidden: " .. tostring(veiled or verr))
    N.hook_screen_push(function()
      N.hold_options()
    end)
    if veiled then
      -- The join passes through hidden screens. Whoever stays on one (refused,
      -- no answer) has nothing to click there: back to the map.
      local since, patience = nil, 30
      local box, mission = N.find_screen("message_box"), N.find_screen("mission")
      local loading = N.find_screen("loading")               -- takes as long as it takes
      local on = { [box or -1] = true, [mission or -1] = true }
      for idx in pairs(N.veiled_idx) do
        on[idx] = true
      end
      N.hook_frames(function(idx)
        if idx == loading then
          since = nil
          return false
        end
        if not N.veiled_idx[idx] then
          since, patience = nil, idx == box and 3 or 15      -- 3: he has just read why
          return false
        end
        since = since or os.time()
        if os.time() - since >= patience then
          status("no way into the town, back to the map")
          location_mp_quit()
        end
        return false
      end, on)
    end
  else
    status("native off: " .. tostring(ok and type(N) == "table" and N.err or N))
  end
end

status("lua ready location mp10 dedicated=" .. tostring(is_dedicated()) .. " team=" .. tostring(team_no()))
load_active_profile()
