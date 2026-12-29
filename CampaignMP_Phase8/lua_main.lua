-- Phase 8 Native Battle: client connect + dedicated army/equipment.
-- Do not call connect / start_presentation / sleep_ms from lua init.
-- player_add_spawn_item has no modifier. Vanilla bots are random MP AI;
-- exact stacks require add_visitors_to_current_scene.

local FLAG_FILE = "poc_status.txt"
local ADDR_FILE = "connect_addr.txt"
local STATE_FILE = "campaign_state.txt"
local JOIN_FILE = "join_now.txt"

local EVENT_CHANGE_TEAM = 19
local EVENT_CHANGE_TROOP = 20
local PRSNT_TEAM_SELECT = 5
local PRSNT_TROOP_SELECT = 6
local PRSNT_GAME_START = 49
local EK_ITEM0, EK_ITEM1, EK_ITEM2, EK_ITEM3 = 0, 1, 2, 3
local EK_HEAD, EK_BODY, EK_FOOT, EK_GLOVES, EK_HORSE = 4, 5, 6, 7, 8
local SLOT_SELECTED_BEGIN = 2
local MT_BATTLE = 42
local MAX_CONNECTS = 2
local INTERVAL = 90

local tick_n = 0
local frames = 0
local connect_count = 0
local spawn_tries = 0
local gear_ticks = {}
local equipped_agents = {}
local army_done = false
local state = nil
local cached_team = nil
local spawn_queue = {}
local spawn_index = 1
local scene_ok = false
local army_done_tick = 0
local result_written = false
local peak_a = 0
local peak_b = 0
local snap_a_alive = 0
local snap_a_dead = 0
local snap_b_alive = 0
local snap_b_dead = 0
local snap_a_alive_trp = {}
local snap_b_alive_trp = {}
local client_quit_tried = false
local RESULT_FILE = "battle_result.txt"
local QUIT_FILE = "quit_now.txt"

-- LHS ops need game.op so the first lua arg is not eaten as <destination>.
-- CF ops (agent_is_active, etc.) return boolDidNotFail as the first value.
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

local function read_addr()
  local ok, f = pcall(io.open, ADDR_FILE, "r")
  if not ok or not f then
    return "127.0.0.1:7248"
  end
  local line = f:read("*l") or ""
  f:close()
  line = line:gsub("%s+", "")
  if line == "" then
    return "127.0.0.1:7248"
  end
  return line
end

local function load_state()
  if state then
    return state
  end
  local ok, f = pcall(io.open, STATE_FILE, "r")
  if not ok or not f then
    status("campaign_state missing")
    state = { a = { stacks = {} }, b = { stacks = {} } }
    return state
  end
  local a = { stacks = {} }
  local b = { stacks = {} }
  for line in f:lines() do
    line = line:gsub("%s+", "")
    if line ~= "" and line:sub(1, 1) ~= "#" then
      local key, val = line:match("^([^=]+)=(.+)$")
      if key and val then
        local who = a
        local k = key
        if key:sub(1, 2) == "a_" then
          k = key:sub(3)
          who = a
        elseif key:sub(1, 2) == "b_" then
          k = key:sub(3)
          who = b
        end
        if k == "stack" then
          local tid, n = val:match("^(%d+),(%d+)$")
          if tid then
            who.stacks[#who.stacks + 1] = { troop = tonumber(tid), count = tonumber(n) }
          end
        else
          who[k] = tonumber(val)
        end
      end
    end
  end
  f:close()
  state = { a = a, b = b }
  status("state loaded a_stacks=" .. tostring(#a.stacks) .. " b_stacks=" .. tostring(#b.stacks))
  return state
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

local function try_playable()
  if connect_count < 2 or spawn_tries >= 20 then
    return
  end
  spawn_tries = spawn_tries + 1
  local st = load_state()
  local team = team_no()
  local side = (team == 1) and st.b or st.a
  local troop = side.troop_mp or 871
  pcall(function()
    return game.presentation_set_duration(0)
  end)
  local ok1, err1 = pcall(function()
    return game.multiplayer_send_int_to_server(EVENT_CHANGE_TEAM, team)
  end)
  local ok2, err2 = pcall(function()
    return game.multiplayer_send_int_to_server(EVENT_CHANGE_TROOP, troop)
  end)
  local ui = "skip"
  if spawn_tries == 2 then
    local ok3, err3 = pcall(function()
      return game.start_presentation(PRSNT_TEAM_SELECT)
    end)
    ui = tostring(ok3) .. "/" .. tostring(err3)
  elseif spawn_tries == 3 then
    local ok3, err3 = pcall(function()
      return game.start_presentation(PRSNT_TROOP_SELECT)
    end)
    ui = tostring(ok3) .. "/" .. tostring(err3)
  end
  status(
    "play try=" .. spawn_tries
      .. " team=" .. team
      .. " troop=" .. troop
      .. " t_ok=" .. tostring(ok1) .. "/" .. tostring(err1)
      .. " tr_ok=" .. tostring(ok2) .. "/" .. tostring(err2)
      .. " ui=" .. ui
  )
end

local function slot_item(side, ek)
  if ek == EK_ITEM0 then return side.item0 end
  if ek == EK_ITEM1 then return side.item1 end
  if ek == EK_ITEM2 then return side.item2 end
  if ek == EK_ITEM3 then return side.item3 end
  if ek == EK_HEAD then return side.head end
  if ek == EK_BODY then return side.body end
  if ek == EK_FOOT then return side.foot end
  if ek == EK_GLOVES then return side.gloves end
  if ek == EK_HORSE then return side.horse end
  return -1
end

local function apply_gear(player, side)
  if not side then
    return
  end
  pcall(function()
    return game.player_set_gold(player, 100000, 0)
  end)
  local eks = { EK_ITEM0, EK_ITEM1, EK_ITEM2, EK_ITEM3, EK_HEAD, EK_BODY, EK_FOOT, EK_GLOVES, EK_HORSE }
  for i = 1, #eks do
    local ek = eks[i]
    local item = slot_item(side, ek)
    if not item then
      item = -1
    end
    pcall(function()
      return game.player_set_slot(player, SLOT_SELECTED_BEGIN + ek, item)
    end)
    if item >= 0 then
      pcall(function()
        return game.player_add_spawn_item(player, ek, item)
      end)
    end
  end
end

local function equip_agent(agent, side)
  if not side or not agent or agent < 0 or equipped_agents[agent] then
    return
  end
  local map = {
    { 0, side.item0 },
    { 1, side.item1 },
    { 2, side.item2 },
    { 3, side.item3 },
    { 4, side.head },
    { 5, side.body },
    { 6, side.foot },
    { 7, side.gloves },
  }
  for i = 1, #map do
    local slot = map[i][1]
    local want = map[i][2]
    if want and want >= 0 then
      local okh, have = pcall(function()
        return game.agent_get_item_slot(agent, slot)
      end)
      if okh and have and have >= 0 and have ~= want then
        if slot <= 3 then
          pcall(function()
            return game.agent_unequip_item(agent, have, slot + 1)
          end)
        else
          pcall(function()
            return game.agent_unequip_item(agent, have)
          end)
        end
      end
      if not okh or have ~= want then
        if slot <= 3 then
          pcall(function()
            return game.agent_equip_item(agent, want, slot + 1)
          end)
        else
          pcall(function()
            return game.agent_equip_item(agent, want)
          end)
        end
      end
    end
  end
  if side.horse and side.horse >= 0 then
    local okh, horse = pcall(function()
      return game.agent_get_horse(agent)
    end)
    if not okh or not horse or horse < 0 then
      pcall(function()
        return game.agent_equip_item(agent, side.horse)
      end)
    end
  end
  equipped_agents[agent] = true
  status("agent equipped id=" .. tostring(agent))
end

local function active_humans()
  local list = {}
  local maxp = lhs("get_max_players")
  if not maxp then
    return list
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

local function side_for_player(info, st)
  if info.team == 1 then
    return st.b
  end
  if info.team == 0 then
    return st.a
  end
  return nil
end

local function enqueue_armies()
  local st = load_state()
  local function add_side(side, team, entry)
    if not side or not side.stacks then
      return
    end
    for _, stack in ipairs(side.stacks) do
      local n = stack.count or 0
      local troop = stack.troop
      local i = 1
      while i <= n do
        spawn_queue[#spawn_queue + 1] = { entry = entry, troop = troop, n = 1, team = team }
        i = i + 1
      end
    end
  end
  add_side(st.a, 0, 0)
  add_side(st.b, 1, 32)
  status("army queue " .. tostring(#spawn_queue))
end

local function stack_total(side)
  local n = 0
  if side and side.stacks then
    for _, stack in ipairs(side.stacks) do
      n = n + (stack.count or 0)
    end
  end
  return n
end

local function bump(t, troop)
  if not troop or troop <= 0 then
    return
  end
  t[troop] = (t[troop] or 0) + 1
end

local function count_team_humans()
  local a_alive, a_dead, b_alive, b_dead = 0, 0, 0, 0
  local a_alive_trp, a_dead_trp, b_alive_trp, b_dead_trp = {}, {}, {}, {}
  local function tally(agent)
    if not cf("agent_is_human", agent) then
      return
    end
    if not cf("agent_is_non_player", agent) then
      return
    end
    local team = lhs("agent_get_team", agent)
    local alive = cf("agent_is_alive", agent)
    local trp = lhs("agent_get_troop_id", agent)
    if team == 0 then
      if alive then
        a_alive = a_alive + 1
        bump(a_alive_trp, trp)
      else
        a_dead = a_dead + 1
        bump(a_dead_trp, trp)
      end
    elseif team == 1 then
      if alive then
        b_alive = b_alive + 1
        bump(b_alive_trp, trp)
      else
        b_dead = b_dead + 1
        bump(b_dead_trp, trp)
      end
    end
  end
  local it_ok = false
  pcall(function()
    for agent in game.agentsIt() do
      it_ok = true
      tally(agent)
    end
  end)
  if not it_ok then
    local i = 0
    while i <= 500 do
      if cf("agent_is_active", i) then
        tally(i)
      end
      i = i + 1
    end
  end
  return a_alive, a_dead, b_alive, b_dead, a_alive_trp, a_dead_trp, b_alive_trp, b_dead_trp
end

local function round_ended_flag()
  local ok, v = pcall(function()
    return game.gvar.g_round_ended
  end)
  return ok and v and v ~= 0
end

local function stack_lines(prefix, side, alive_trp)
  local lines = {}
  local alive_sum, dead_sum, spawned_sum = 0, 0, 0
  if side and side.stacks then
    for _, stack in ipairs(side.stacks) do
      local troop = stack.troop or 0
      local spawned = stack.count or 0
      local alive = 0
      if alive_trp and troop then
        alive = alive_trp[troop] or 0
      end
      if alive > spawned then
        alive = spawned
      end
      local dead = spawned - alive
      spawned_sum = spawned_sum + spawned
      alive_sum = alive_sum + alive
      dead_sum = dead_sum + dead
      lines[#lines + 1] = (
        prefix .. "_stack=" .. tostring(troop) .. ","
          .. tostring(spawned) .. "," .. tostring(alive) .. "," .. tostring(dead)
      )
    end
  end
  return lines, spawned_sum, alive_sum, dead_sum
end

local function write_battle_result(winner, a_alive, a_dead, b_alive, b_dead, score_a, score_b, a_alive_trp, b_alive_trp)
  if result_written then
    return
  end
  result_written = true
  local st = load_state()
  local a_lines, a_spawned, a_al, a_de = stack_lines("a", st.a, a_alive_trp)
  local b_lines, b_spawned, b_al, b_de = stack_lines("b", st.b, b_alive_trp)
  if a_spawned > 0 then
    a_alive = a_al
    a_dead = a_de
  end
  if b_spawned > 0 then
    b_alive = b_al
    b_dead = b_de
  end
  local lines = {
    "winner=" .. winner,
    "a_spawned=" .. tostring(a_spawned),
    "a_alive=" .. tostring(a_alive),
    "a_dead=" .. tostring(a_dead),
    "b_spawned=" .. tostring(b_spawned),
    "b_alive=" .. tostring(b_alive),
    "b_dead=" .. tostring(b_dead),
    "score_a=" .. tostring(score_a),
    "score_b=" .. tostring(score_b),
  }
  for i = 1, #a_lines do
    lines[#lines + 1] = a_lines[i]
  end
  for i = 1, #b_lines do
    lines[#lines + 1] = b_lines[i]
  end
  local text = table.concat(lines, "\n") .. "\n"
  local ok, f = pcall(io.open, RESULT_FILE, "w")
  if ok and f then
    f:write(text)
    f:close()
  end
  local okq, q = pcall(io.open, QUIT_FILE, "w")
  if okq and q then
    q:write("1\n")
    q:close()
  end
  status("ROUND END winner=" .. winner .. " A " .. a_alive .. "/" .. a_spawned .. " B " .. b_alive .. "/" .. b_spawned)
end

local function maybe_finish_round()
  if result_written or not army_done then
    return
  end
  if army_done_tick == 0 then
    army_done_tick = tick_n
  end
  if tick_n < army_done_tick + 10 then
    return
  end
  local a_alive, a_dead, b_alive, b_dead, a_alive_trp, _a_dead_trp, b_alive_trp, _b_dead_trp = count_team_humans()
  if a_alive > peak_a then
    peak_a = a_alive
  end
  if b_alive > peak_b then
    peak_b = b_alive
  end
  if a_alive + b_alive > 0 then
    snap_a_alive = a_alive
    snap_a_dead = a_dead
    snap_b_alive = b_alive
    snap_b_dead = b_dead
    snap_a_alive_trp = a_alive_trp
    snap_b_alive_trp = b_alive_trp
  end
  local score_a = lhs("team_get_score", 0) or 0
  local score_b = lhs("team_get_score", 1) or 0
  local ended = round_ended_flag()
  if tick_n % 10 == 0 then
    status(
      "living A=" .. a_alive .. "/" .. peak_a
        .. " B=" .. b_alive .. "/" .. peak_b
        .. " dead A=" .. a_dead .. " B=" .. b_dead
        .. " score=" .. tostring(score_a) .. "-" .. tostring(score_b)
        .. " round_ended=" .. tostring(ended)
    )
  end
  local both_in = peak_a >= 1 and peak_b >= 1
  local round_over = false
  local winner = "draw"
  if score_a > score_b then
    round_over = true
    winner = "A"
  elseif score_b > score_a then
    round_over = true
    winner = "B"
  elseif both_in and a_alive == 0 and b_alive > 0 then
    round_over = true
    winner = "B"
  elseif both_in and b_alive == 0 and a_alive > 0 then
    round_over = true
    winner = "A"
  elseif both_in and a_alive == 0 and b_alive == 0 then
    if snap_a_alive == 0 and snap_b_alive > 0 then
      round_over = true
      winner = "B"
    elseif snap_b_alive == 0 and snap_a_alive > 0 then
      round_over = true
      winner = "A"
    elseif ended then
      round_over = true
      winner = "draw"
    end
  elseif ended and both_in then
    round_over = true
    if snap_b_alive > snap_a_alive then
      winner = "B"
    elseif snap_a_alive > snap_b_alive then
      winner = "A"
    else
      winner = "draw"
    end
  end
  if not round_over then
    return
  end
  if a_alive + b_alive == 0 and snap_a_alive + snap_b_alive > 0 then
    a_alive = snap_a_alive
    a_dead = snap_a_dead
    b_alive = snap_b_alive
    b_dead = snap_b_dead
    a_alive_trp = snap_a_alive_trp
    b_alive_trp = snap_b_alive_trp
  end
  write_battle_result(winner, a_alive, a_dead, b_alive, b_dead, score_a, score_b, a_alive_trp, b_alive_trp)
  local humans = active_humans()
  for _, info in ipairs(humans) do
    pcall(function()
      return game.kick_player(info.id)
    end)
  end
end

local function maybe_client_quit()
  if is_dedicated() or client_quit_tried then
    return
  end
  local ok, f = pcall(io.open, QUIT_FILE, "r")
  if not ok or not f then
    return
  end
  f:close()
  client_quit_tried = true
  status("quit_now seen, closing client")
  pcall(function()
    return game.change_screen_quit()
  end)
end

local function flush_visitors(limit)
  local scene = nil
  local oks, sc = pcall(function()
    return game.store_current_scene()
  end)
  if oks and sc and sc >= 0 then
    scene = sc
    pcall(function()
      return game.modify_visitors_at_site(scene)
    end)
  end
  local n = 0
  while spawn_index <= #spawn_queue and n < limit do
    local job = spawn_queue[spawn_index]
    if scene then
      pcall(function()
        return game.modify_visitors_at_site(scene)
      end)
    end
    local ok, err = pcall(function()
      return game.add_visitors_to_current_scene(job.entry, job.troop, job.n, job.team, -1)
    end)
    status(
      "visitor e=" .. job.entry
        .. " trp=" .. job.troop
        .. " n=" .. job.n
        .. " team=" .. job.team
        .. " ok=" .. tostring(ok) .. " err=" .. tostring(err)
    )
    spawn_index = spawn_index + 1
    n = n + 1
  end
  if spawn_index > #spawn_queue and #spawn_queue > 0 then
    army_done = true
    status("army spawn finished")
  end
end

local function scene_ready()
  if scene_ok then
    return true
  end
  local okm, mt = pcall(function()
    return game.store_cur_mission_template_no()
  end)
  if okm and mt == MT_BATTLE then
    scene_ok = true
    status("battle mission mt=" .. tostring(mt))
    return true
  end
  local oks, sc = pcall(function()
    return game.store_current_scene()
  end)
  if oks and sc and sc > 0 then
    scene_ok = true
    status("scene=" .. tostring(sc) .. " mt=" .. tostring(mt))
    return true
  end
  return false
end

local function dedicated_tick()
  if not is_dedicated() then
    return
  end
  tick_n = tick_n + 1
  local st = load_state()
  local humans = active_humans()
  if tick_n == 1 or tick_n % 10 == 0 then
    local bits = { "ded tick n=" .. tick_n, "humans=" .. tostring(#humans) }
    local maxp = lhs("get_max_players")
    bits[#bits + 1] = "maxp=" .. tostring(maxp)
    if maxp then
      for i = 0, math.min(maxp - 1, 7) do
        if cf("player_is_active", i) then
          bits[#bits + 1] = "p" .. i .. " t=" .. tostring(lhs("player_get_team_no", i))
        end
      end
    end
    status(table.concat(bits, " "))
  end
  local agents = 0
  local teams = {}
  for _, info in ipairs(humans) do
    local side = side_for_player(info, st)
    if not side then
      if info.id == humans[1].id then
        side = st.a
      else
        side = st.b
      end
    end
    if info.team ~= 0 and info.team ~= 1 then
      pcall(function()
        return game.player_set_team_no(info.id, side.team or 0)
      end)
      pcall(function()
        return game.player_set_troop_id(info.id, side.troop_mp or 871)
      end)
      status("force team/troop player=" .. info.id .. " want_team=" .. tostring(side.team))
    end
    gear_ticks[info.id] = (gear_ticks[info.id] or 0) + 1
    if gear_ticks[info.id] <= 20 then
      apply_gear(info.id, side)
      if gear_ticks[info.id] == 1 then
        status(
          "gear player=" .. info.id
            .. " team=" .. tostring(info.team)
            .. " troop=" .. tostring(info.troop)
        )
      end
    end
    if info.agent and info.agent >= 0 then
      agents = agents + 1
      equip_agent(info.agent, side)
    end
    if info.team == 0 or info.team == 1 then
      teams[info.team] = true
    end
  end
  if not army_done and scene_ready() and #humans >= 2 then
    if #spawn_queue == 0 then
      enqueue_armies()
    end
    flush_visitors(8)
  end
  maybe_finish_round()
end

function poc_connect()
  if is_dedicated() then
    dedicated_tick()
    return
  end
  if not read_join_now() then
    return
  end
  frames = frames + 1
  if connect_count < MAX_CONNECTS and frames >= INTERVAL * (connect_count + 1) then
    try_connect("prsnt_game_start frame=" .. frames)
  end
  if connect_count >= 2 then
    try_playable()
  end
end

function poc_dedicated_tick()
  if is_dedicated() then
    dedicated_tick()
    return
  end
  maybe_client_quit()
  if read_join_now() and connect_count >= 2 then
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
  if connect_count >= 2 then
    try_playable()
    pcall(function()
      return game.start_presentation(PRSNT_GAME_START)
    end)
  end
end

status("lua ready phase8 dedicated=" .. tostring(is_dedicated()) .. " team=" .. tostring(team_no()))
