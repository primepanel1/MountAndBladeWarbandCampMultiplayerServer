-- LitdumBattle: client connect + dedicated army/equipment (Litdum art/IDs).
-- Phase 8 lua copied; PRSNT_GAME_START is Litdum 72 (Native 49).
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
local PRSNT_GAME_START = 72
local EK_ITEM0, EK_ITEM1, EK_ITEM2, EK_ITEM3 = 0, 1, 2, 3
local EK_HEAD, EK_BODY, EK_FOOT, EK_GLOVES, EK_HORSE = 4, 5, 6, 7, 8
local SLOT_SELECTED_BEGIN = 2
local MT_BATTLE = 42
local MAX_CONNECTS = 1
local INTERVAL = 90

local tick_n = 0
local frames = 0
local connect_count = 0
local spawn_tries = 0
local gear_ticks = {}
local equipped_agents = {}
local army_done = false
-- 12.12.2026: armies back on (section 1). The dedicated server spawns them
-- (add_visitors_to_current_scene) and counts the dead; the old note said they
-- desynced across clients: native_cmd `agents` on each battle client checks it.
local SPAWN_NPC_ARMIES = true
-- knocked out (wounded) per team in the last count, for the log and result
local wounded_a, wounded_b = 0, 0
-- PvE battle (campaign_state pve=1): one human, the other army has none.
local pve_mode = nil
local function humans_needed()
  return (pve_mode and pve_mode.pve == 1) and 1 or 2
end
local had_two_humans = false
-- dedicated_tick runs about once a second.
local FORFEIT_GRACE_TICKS = 45
local short_since = 0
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
local snap_a_killed_trp = {}
local snap_b_killed_trp = {}
local client_quit_tried = false
-- While our own connect is in flight the engine shows the server list and
-- connects from that screen's frame, so the native frame must run then.
local CONNECT_WINDOW = 20
local connecting_until = 0
-- Team/troop requests are SERVER-side events (script 89, events 19/20). Sent
-- before the client is connected and in the mission, the engine loops them
-- back to this client with player -1: SCRIPT ERROR "Invalid Player ID: -1"
-- and the engine's own team setter crashes (0x519ab0, 13:24:50). So
-- try_playable waits for our own player and (with the native layer) the
-- mission screen.
local mission_seen = false
-- true once this process has been inside a battle mission (never reset)
local mission_ever = false
local native_ui_on = false
local play_wait_logged = 0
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
        if key == "pve" or key == "pve_slot" then
          -- PvE (12.12.2026): one human against a world party's army
          pve_mode = pve_mode or {}
          pve_mode[key] = tonumber(val)
        elseif k == "stack" then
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
  status("state loaded a_stacks=" .. tostring(#a.stacks) .. " b_stacks=" .. tostring(#b.stacks)
    .. " armies=" .. tostring(SPAWN_NPC_ARMIES) .. " agent_is_wounded=" .. tostring(game.agent_is_wounded ~= nil))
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
  connecting_until = os.time() + CONNECT_WINDOW
  local ok, err = pcall(function()
    return game.multiplayer_connect_to_server(addr, "")
  end)
  status("CONNECT result ok=" .. tostring(ok) .. " err=" .. tostring(err))
end

local function try_playable()
  if connect_count < 1 or spawn_tries >= 20 then
    return
  end
  local me = lhs("multiplayer_get_my_player")
  if type(me) ~= "number" or me < 0 or (native_ui_on and not mission_seen) then
    local now = os.time()
    if now ~= play_wait_logged then
      play_wait_logged = now
      status("play wait my_player=" .. tostring(me) .. " mission=" .. tostring(mission_seen))
    end
    return
  end
  spawn_tries = spawn_tries + 1
  local st = load_state()
  local team = team_no()
  local side = (team == 1) and st.b or st.a
  local troop = side.troop_mp or 968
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
      -- through lhs: a bare game.agent_get_item_slot(agent, slot) eats the
      -- agent as <destination> and asks the engine for agent <slot>
      local have = lhs("agent_get_item_slot", agent, slot)
      local okh = have ~= nil
      if okh and have >= 0 and have ~= want then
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
    local horse = lhs("agent_get_horse", agent)
    if not horse or horse < 0 then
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

-- Fate of every counted agent by id (12.12.2026): the engine takes corpses
-- out of the agent list after a while, so an instant count lost them (test:
-- A 29 alive + 19 dead of 60, the dead count then fell 19 -> 16). An agent
-- is "killed" or "wounded" the first time it is seen down; one that was
-- alive and is gone without being seen down counts as killed (logged as
-- vanished). The battle spawns no agents after the armies, so ids are not
-- reused.
local fate = {}
local vanished_n = 0
-- Wounded per troop and team (12.12.2026): world-party wounded become the
-- winner's prisoners.
local wounded_trp = { [0] = {}, [1] = {} }

local function count_team_humans()
  local seen = {}
  local function tally(agent)
    if not cf("agent_is_human", agent) then
      return
    end
    -- With NPC armies off, count player agents so 1v1 can end.
    if SPAWN_NPC_ARMIES and not cf("agent_is_non_player", agent) then
      return
    end
    seen[agent] = true
    local f = fate[agent]
    if not f then
      f = { team = lhs("agent_get_team", agent), trp = lhs("agent_get_troop_id", agent), st = "alive" }
      fate[agent] = f
    end
    if f.st == "alive" and not cf("agent_is_alive", agent) then
      -- Casualty rule (decided 2026-12-11): only soldiers actually killed come
      -- off the army. Knocked-out (wounded) agents are not dead.
      f.st = cf("agent_is_wounded", agent) and "wounded" or "killed"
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
  local a_alive, a_dead, b_alive, b_dead = 0, 0, 0, 0
  local a_alive_trp, a_dead_trp, b_alive_trp, b_dead_trp = {}, {}, {}, {}
  local w_a, w_b = 0, 0
  wounded_trp = { [0] = {}, [1] = {} }
  for agent, f in pairs(fate) do
    if f.st == "alive" and not seen[agent] and it_ok then
      f.st = "killed"
      vanished_n = vanished_n + 1
    end
    if f.team == 0 then
      if f.st == "alive" then
        a_alive = a_alive + 1
        bump(a_alive_trp, f.trp)
      elseif f.st == "killed" then
        a_dead = a_dead + 1
        bump(a_dead_trp, f.trp)
      else
        w_a = w_a + 1
        bump(wounded_trp[0], f.trp)
      end
    elseif f.team == 1 then
      if f.st == "alive" then
        b_alive = b_alive + 1
        bump(b_alive_trp, f.trp)
      elseif f.st == "killed" then
        b_dead = b_dead + 1
        bump(b_dead_trp, f.trp)
      else
        w_b = w_b + 1
        bump(wounded_trp[1], f.trp)
      end
    end
  end
  wounded_a, wounded_b = w_a, w_b
  return a_alive, a_dead, b_alive, b_dead, a_alive_trp, a_dead_trp, b_alive_trp, b_dead_trp
end

local function round_ended_flag()
  local ok, v = pcall(function()
    return game.gvar.g_round_ended
  end)
  return ok and v and v ~= 0
end

local function stack_lines(prefix, side, killed_trp, wounded_of)
  local lines = {}
  local alive_sum, dead_sum, spawned_sum = 0, 0, 0
  if side and side.stacks then
    for _, stack in ipairs(side.stacks) do
      local troop = stack.troop or 0
      local spawned = stack.count or 0
      local dead = 0
      if killed_trp and troop then
        dead = killed_trp[troop] or 0
      end
      if dead > spawned then
        dead = spawned
      end
      local alive = spawned - dead
      local wnd = math.min((wounded_of and wounded_of[troop]) or 0, alive)
      spawned_sum = spawned_sum + spawned
      alive_sum = alive_sum + alive
      dead_sum = dead_sum + dead
      lines[#lines + 1] = (
        prefix .. "_stack=" .. tostring(troop) .. ","
          .. tostring(spawned) .. "," .. tostring(alive) .. "," .. tostring(dead)
          .. "," .. tostring(wnd)
      )
    end
  end
  return lines, spawned_sum, alive_sum, dead_sum
end

local function write_battle_result(winner, a_alive, a_dead, b_alive, b_dead, score_a, score_b, a_killed_trp, b_killed_trp)
  if result_written then
    return
  end
  result_written = true
  local st = load_state()
  local a_lines, a_spawned, a_al, a_de = stack_lines("a", st.a, a_killed_trp, wounded_trp[0])
  local b_lines, b_spawned, b_al, b_de = stack_lines("b", st.b, b_killed_trp, wounded_trp[1])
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
    "a_wounded=" .. tostring(wounded_a),
    "b_wounded=" .. tostring(wounded_b),
    "vanished=" .. tostring(vanished_n),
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
  status("BATTLE RESULT winner=" .. winner)
  status("a_spawned=" .. tostring(a_spawned) .. " a_alive=" .. tostring(a_alive) .. " a_dead=" .. tostring(a_dead))
  status("b_spawned=" .. tostring(b_spawned) .. " b_alive=" .. tostring(b_alive) .. " b_dead=" .. tostring(b_dead))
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
  local a_alive, a_dead, b_alive, b_dead, _a_alive_trp, a_killed_trp, _b_alive_trp, b_killed_trp = count_team_humans()
  if a_dead >= snap_a_dead then
    snap_a_killed_trp = a_killed_trp
  end
  if b_dead >= snap_b_dead then
    snap_b_killed_trp = b_killed_trp
  end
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
  end
  local score_a = lhs("team_get_score", 0) or 0
  local score_b = lhs("team_get_score", 1) or 0
  local ended = round_ended_flag()
  if tick_n % 10 == 0 then
    status(
      "living A=" .. a_alive .. "/" .. peak_a
        .. " B=" .. b_alive .. "/" .. peak_b
        .. " dead A=" .. a_dead .. " B=" .. b_dead
        .. " wounded A=" .. wounded_a .. " B=" .. wounded_b .. " vanished=" .. vanished_n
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
  end
  write_battle_result(winner, a_alive, a_dead, b_alive, b_dead, score_a, score_b, snap_a_killed_trp, snap_b_killed_trp)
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
  -- Soft quit leaves Choose Profile menu alive; hard-exit so campaign returns.
  if os and os.exit then
    os.exit(0)
  end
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

local function check_reload()
  local ok, f = pcall(io.open, "reload_battle.txt", "r")
  if not ok or not f then
    return
  end
  f:close()
  pcall(function()
    os.remove("reload_battle.txt")
  end)
  state = nil
  pve_mode = nil
  army_done = false
  had_two_humans = false
  short_since = 0
  spawn_queue = {}
  spawn_index = 1
  scene_ok = false
  army_done_tick = 0
  result_written = false
  peak_a = 0
  peak_b = 0
  snap_a_dead = 0
  snap_b_dead = 0
  snap_a_killed_trp = {}
  snap_b_killed_trp = {}
  equipped_agents = {}
  gear_ticks = {}
  wounded_a, wounded_b = 0, 0
  fate, vanished_n = {}, 0
  status("battle reload — new campaign_state")
  load_state()
end

local function dedicated_tick()
  if not is_dedicated() then
    return
  end
  check_reload()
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
        return game.player_set_troop_id(info.id, side.troop_mp or 968)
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
  if #humans >= humans_needed() then
    had_two_humans = true
  end
  if not army_done and scene_ready() and #humans >= humans_needed() then
    if SPAWN_NPC_ARMIES then
      if #spawn_queue == 0 then
        enqueue_armies()
      end
      flush_visitors(8)
    else
      army_done = true
      status("NPC armies disabled — 1v1 humans only")
    end
  end
  -- ESC/disconnect mid-fight: remaining player wins, both clients get quit_now.
  -- Grace period first: the client bridge relaunches a dropped client, which
  -- needs ~30 s to load and rejoin.
  local short_handed = not result_written and army_done and had_two_humans and #humans < humans_needed()
  if short_handed then
    if short_since == 0 then
      short_since = tick_n
      status("player missing humans=" .. #humans .. " — forfeit in " .. FORFEIT_GRACE_TICKS .. " ticks unless they rejoin")
    end
  elseif short_since ~= 0 then
    if #humans >= 2 then
      status("player rejoined after " .. (tick_n - short_since) .. " ticks")
    end
    short_since = 0
  end
  if short_handed and tick_n - short_since >= FORFEIT_GRACE_TICKS then
    local winner = "draw"
    if #humans == 1 then
      local t = humans[1].team
      if t == 0 then
        winner = "A"
      elseif t == 1 then
        winner = "B"
      end
    end
    status("forfeit humans=" .. #humans .. " winner=" .. winner)
    write_battle_result(winner, 0, 0, 0, 0, 0, 0, {}, {})
    for _, info in ipairs(humans) do
      pcall(function()
        return game.kick_player(info.id)
      end)
    end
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
  if connect_count < MAX_CONNECTS and frames >= INTERVAL then
    try_connect("prsnt_game_start frame=" .. frames)
  end
  if connect_count >= 1 then
    try_playable()
  end
end

-- Campaign leftover script may lua_call this. Must exist on _G.
function poc_arm_connect()
end

function poc_dedicated_tick()
  if is_dedicated() then
    dedicated_tick()
    return
  end
  maybe_client_quit()
  if read_join_now() and connect_count >= 1 then
    try_playable()
  end
end

function game.OnGameLoad()
  if is_dedicated() then
    dedicated_tick()
    return
  end
  status("OnGameLoad connects=" .. connect_count)
  if read_join_now() and connect_count >= 1 then
    try_playable()
    pcall(function()
      return game.start_presentation(PRSNT_GAME_START)
    end)
  end
end

-- WoR native layer (FFI lua51.dll + wor_native.lua, clients only).
-- The engine's network error box (0x54efb0) runs from the profile/server-list
-- screen after the link drops. We take it over:
--   9 (connection lost): reconnect in-process at once
--   8/10 (unable to connect): reconnect after NET_RETRY_DELAY s
--     (8/9/10 share NET_RECONNECTS tries, then exit: disconnect costs nothing,
--     the bridge restores the campaign)
--   7 (username taken: the server still holds our previous, dead session
--     until it times out): reconnect every NAME_RETRY_DELAY s, NAME_RETRIES
--     times, then exit
--   11/12 (banned / kicked = battle over): exit without the box
-- Waiting: the hook leaves the out-of-range code N.NET_TICK_CODE in place, so
-- the screen calls the hook every frame until we reconnect.
-- net_event.txt tells start_battle_bridge.py what happened.
local NET_RECONNECTS = 3
local NET_RETRY_DELAY = 3
local NAME_RETRIES = 8
local NAME_RETRY_DELAY = 5
local NET_EVENT_FILE = "net_event.txt"
local net_reconnects = 0
local name_retries = 0
local net_tick_code = nil
local net_wait_until = nil
local net_wait_code = 0

local function net_event(kind, code)
  local ok, f = pcall(io.open, NET_EVENT_FILE, "w")
  if ok and f then
    f:write(kind .. " " .. tostring(code) .. " " .. tostring(os.time()) .. "\n")
    f:close()
  end
end

local function reconnect_now(code)
  spawn_tries = 0
  mission_seen = false
  net_event("reconnect", code)
  local addr = read_addr()
  status("RECONNECT after code=" .. tostring(code) .. " addr=" .. addr)
  connecting_until = os.time() + CONNECT_WINDOW
  local ok, err = pcall(function()
    return game.multiplayer_connect_to_server(addr, "")
  end)
  status("RECONNECT result ok=" .. tostring(ok) .. " err=" .. tostring(err))
  return true
end

local function reconnect_later(code, delay)
  net_wait_until = os.time() + delay
  net_wait_code = code
  -- Keep our connect window open over the wait: otherwise a reconnect started
  -- from the server list (code 7 while the server still holds the old session,
  -- ~20 s) outlives CONNECT_WINDOW and server_list_frame takes the screen back.
  connecting_until = math.max(connecting_until, net_wait_until + CONNECT_WINDOW)
  net_event("reconnect", code)
  status("NETERR code=" .. code .. " wait " .. delay .. "s then reconnect")
  return net_tick_code
end

-- WoR UI (wor_native): our own message box instead of a silent exit,
-- the server list replaced, native_cmd.txt for no-click tests / admin.
local WOR_TITLE = "War of Realms"
local EXIT_DELAY = 4
local NATIVE_CMD_FILE = "native_cmd.txt"
local NATIVE_OUT_FILE = "native_out.txt"
local N_ = nil
local frames_hooked = false
local exit_at = nil
local server_list_idx = nil
local server_list_state = 0
local cmd_last = nil
local cmd_next_check = 0

local box_close_at = nil

-- auto_close: seconds; the box closes itself (the screen under it, e.g. the
-- server list that carries a connect, only runs while it is on top).
local function wor_box(text, auto_close)
  if not N_ then
    return false
  end
  local ok, r, err = pcall(N_.msgbox, WOR_TITLE, text)
  status("WOR BOX ok=" .. tostring(ok and r) .. " " .. tostring(err or (not ok and r) or "") .. " : " .. text)
  box_close_at = (ok and r and auto_close) and (os.time() + auto_close) or nil
  return ok and r
end

-- Show the box, then exit after EXIT_DELAY s (frame hook ticks the timer).
local function leave_battle(text)
  if frames_hooked and wor_box(text) then
    exit_at = os.time() + EXIT_DELAY
    return true
  end
  os.exit(0)
end

local function give_up(code, why)
  net_event("giveup", code)
  status("NETERR code=" .. code .. " " .. why .. ", exit")
  return leave_battle("Savas sunucusuna baglanilamadi.\nKampanyaya donuluyor...")
end

local function on_net_error(code)
  if net_tick_code and code == net_tick_code then
    if not net_wait_until or os.time() >= net_wait_until then
      net_wait_until = nil
      return reconnect_now(net_wait_code)
    end
    return net_tick_code
  end
  if not read_join_now() then
    status("NETERR code=" .. code .. " join_now=0 -> engine box")
    return false
  end
  if code == 8 or code == 9 or code == 10 then
    if net_reconnects >= NET_RECONNECTS then
      return give_up(code, "giving up after " .. net_reconnects .. " reconnects")
    end
    net_reconnects = net_reconnects + 1
    status("NETERR code=" .. code .. " reconnect " .. net_reconnects .. "/" .. NET_RECONNECTS)
    if code == 9 or not net_tick_code then
      return reconnect_now(code)
    end
    return reconnect_later(code, NET_RETRY_DELAY)
  elseif code == 7 then
    if name_retries >= NAME_RETRIES or not net_tick_code then
      return give_up(code, "name still taken after " .. name_retries .. " retries")
    end
    name_retries = name_retries + 1
    status("NETERR code=7 name taken, retry " .. name_retries .. "/" .. NAME_RETRIES)
    return reconnect_later(code, NAME_RETRY_DELAY)
  elseif code == 11 or code == 12 then
    net_event("kicked", code)
    status("NETERR code=" .. code .. " kicked, exit")
    return leave_battle("Savas sona erdi.\nKampanyaya donuluyor...")
  end
  status("NETERR code=" .. code .. " -> engine box")
  return false
end

local function write_native_out(id, text)
  local ok, f = pcall(io.open, NATIVE_OUT_FILE, "w")
  if ok and f then
    f:write(tostring(id) .. "\n" .. tostring(text) .. "\nstack=" .. table.concat(N_.screen_stack(), ",") .. "\n")
    f:close()
  end
end

-- native_cmd.txt, one line "id|cmd|a|b"; a new id runs once:
--   dump | msgbox|title|text | push|n | set|n | pop | server_list | code
local function native_cmd_poll()
  local now = os.time()
  if now < cmd_next_check then
    return
  end
  cmd_next_check = now + 1
  local f = io.open(NATIVE_CMD_FILE, "r")
  if not f then
    return
  end
  local line = f:read("*l")
  f:close()
  if not line or line == "" or line == cmd_last then
    return
  end
  cmd_last = line
  local id, cmd, a, b = line:match("^([^|]*)|([^|]*)|?([^|]*)|?(.*)$")
  local okc, out = pcall(function()
    if cmd == "dump" then
      return N_.dump_screens()
    elseif cmd == "msgbox" then
      local text = (b or ""):gsub("\\n", "\n")
      return tostring(N_.msgbox(a ~= "" and a or WOR_TITLE, text))
    elseif cmd == "push" then
      N_.push_screen(tonumber(a))
      return "pushed " .. a
    elseif cmd == "set" then
      N_.set_screen(tonumber(a))
      return "set " .. a
    elseif cmd == "pop" then
      N_.pop_screen()
      return "popped"
    elseif cmd == "server_list" then
      N_.push_screen(server_list_idx)
      return "pushed server_list " .. tostring(server_list_idx)
    elseif cmd == "code" then
      return "net code=" .. N_.net_error_code()
    elseif cmd == "agents" then
      -- agents: human agents this client sees, per team: alive/down and
      -- troop:count of the living (compare across battle clients)
      local by = { [0] = { alive = 0, down = 0, trp = {} }, [1] = { alive = 0, down = 0, trp = {} } }
      for agent in game.agentsIt() do
        if cf("agent_is_human", agent) then
          local s = by[lhs("agent_get_team", agent) or -1]
          if s then
            if cf("agent_is_alive", agent) then
              s.alive = s.alive + 1
              local tr = lhs("agent_get_troop_id", agent) or -1
              s.trp[tr] = (s.trp[tr] or 0) + 1
            else
              s.down = s.down + 1
            end
          end
        end
      end
      local out = {}
      for team = 0, 1 do
        local keys = {}
        for tr in pairs(by[team].trp) do
          keys[#keys + 1] = tr
        end
        table.sort(keys)
        local parts = {}
        for _, tr in ipairs(keys) do
          parts[#parts + 1] = tr .. ":" .. by[team].trp[tr]
        end
        out[#out + 1] = string.format("team%d alive=%d down=%d [%s]", team, by[team].alive, by[team].down, table.concat(parts, " "))
      end
      return table.concat(out, " | ") .. " wounded_op=" .. tostring(game.agent_is_wounded ~= nil)
    elseif cmd == "me" then
      -- me: this client's own player team / troop (as the server set them)
      local me = lhs("multiplayer_get_my_player")
      return "player=" .. tostring(me)
        .. " team=" .. tostring(me and lhs("player_get_team_no", me))
        .. " troop=" .. tostring(me and lhs("player_get_troop_id", me))
    elseif cmd == "send" then
      -- send|event|value: a raw client event to the server (tests the
      -- server-side refusal in script_cf_wor_mp_event_allowed)
      game.multiplayer_send_int_to_server(tonumber(a), tonumber(b) or 0)
      return "sent " .. a .. " " .. tostring(b)
    end
    return "unknown cmd " .. tostring(cmd)
  end)
  status("NATIVE CMD " .. line .. " -> ok=" .. tostring(okc))
  write_native_out(id, (okc and "ok\n" or "error\n") .. tostring(out))
end

-- Server list replacement. The engine itself passes through the server list
-- while connecting (our connect -> screen 26 -> connect runs from its frame),
-- so inside CONNECT_WINDOW (ends when the mission screen opens) the native
-- frame runs untouched. Opened any other way (main menu -> Multiplayer) the
-- native list (master-server query, list UI) never runs; a WoR box instead:
--   battle waiting -> box closes itself, we connect (the list's native frame
--     carries the connect inside the window)
--   otherwise -> once the box is closed, leave like the native Back button
--     does: set_screen(profile), never pop (popping it crashes the engine)
-- A list on top of a running mission does not happen in the game (only by
-- pushing it by hand); it is left native.
local PROFILE_SCREEN = 25

-- Engine menus a battle client must never show once it has been in the
-- battle (15.12.2026). "exit": the push closes the client at once (no frame
-- of the screen is drawn). The profile screen (Choose Profile / Multiplayer)
-- is also where the engine reports network errors and where our reconnect
-- runs, so it is guarded in on_frame instead (PROFILE_GUARD_S).
local SCREEN_POLICY = { main_menu = "exit" }
local PROFILE_GUARD_S = 2
local profile_since = nil

-- Escape menu Quit (module: lua_call @wor_battle_quit): retreat. The bridge
-- sees net_event "quit", restores the campaign and does not rejoin.
local function wor_battle_quit()
  net_event("quit", 0)
  status("WOR quit from escape menu, exit")
  os.exit(0)
end

local function profile_guard(idx)
  if idx ~= PROFILE_SCREEN or not mission_ever then
    profile_since = nil
    return
  end
  local now = os.time()
  if now < connecting_until or net_wait_until or exit_at or N_.net_error_code() ~= 0 then
    profile_since = nil
    return
  end
  profile_since = profile_since or now
  if now - profile_since >= PROFILE_GUARD_S then
    net_event("left", 0)
    status("WOR profile screen after the battle (no reconnect), exit")
    os.exit(0)
  end
end

local function mission_on_stack()
  for _, i in ipairs(N_.screen_stack()) do
    if N_.screen_name(i) == "mission" then
      return true
    end
  end
  return false
end

local function server_list_frame()
  if os.time() < connecting_until or mission_on_stack() then
    return false
  end
  if server_list_state == 0 then
    server_list_state = 1
    if read_join_now() then
      wor_box("Sunucu listesi War of Realms'te kapali.\nSavas sunucusuna baglaniliyor: " .. read_addr(), 2)
      reconnect_now(0)
    else
      wor_box("Sunucu listesi War of Realms'te kapali.\nSavaslara kampanya haritasindan katilinir.")
    end
    return true
  end
  server_list_state = 0
  status("WOR server_list closed -> profile")
  N_.set_screen(PROFILE_SCREEN)
  return true
end

local function on_frame(idx, this, dt)
  if exit_at and os.time() >= exit_at then
    status("WOR exit after box")
    os.exit(0)
  end
  native_cmd_poll()
  profile_guard(idx)
  if box_close_at and idx == 0 and os.time() >= box_close_at then
    box_close_at = nil
    status("WOR box auto-closed")
    N_.pop_screen()
    return true
  end
  if server_list_idx and idx == server_list_idx then
    return server_list_frame()
  end
  return false
end

local function on_screen_push(idx)
  status("SCREEN push " .. tostring(idx) .. " " .. tostring(N_ and N_.screen_name(idx) or ""))
  local name = N_ and N_.screen_name(idx)
  if mission_ever and SCREEN_POLICY[name] == "exit" then
    net_event("left", 0)
    status("WOR blocked screen " .. tostring(name) .. " after the battle, exit")
    os.exit(0)
  end
  if idx == server_list_idx then
    server_list_state = 0
  elseif name == "mission" then
    mission_seen = true
    mission_ever = true
    connecting_until = 0  -- connected: a server list opened from now on is manual
  end
end

local function install_native()
  if is_dedicated() then
    return
  end
  local okn, N = pcall(dofile, "wor_native.lua")
  if not okn or type(N) ~= "table" or not N.available then
    status("native off: " .. tostring(okn and type(N) == "table" and N.err or N))
    return
  end
  N.log = status
  -- Keep the module (FFI callbacks, trampolines) alive for the process.
  _G.__wor_native = N
  net_tick_code = N.NET_TICK_CODE
  local h, err = N.hook_net_error(on_net_error)
  status(string.format("native hook=%s err=%s base=0x%x", tostring(h and h.name), tostring(err), N.base))
  N_ = N
  local fc = io.open(NATIVE_CMD_FILE, "r")
  if fc then
    cmd_last = fc:read("*l")
    fc:close()
  end
  server_list_idx = N.find_screen("server_list")
  local hp, perr = N.hook_screen_push(on_screen_push)
  local okf, nf = pcall(N.hook_frames, on_frame)
  frames_hooked = okf and nf > 0
  native_ui_on = frames_hooked and hp ~= nil
  status(string.format("native ui: push=%s err=%s frames=%s server_list=%s top=%s",
    tostring(hp and hp.name), tostring(perr), tostring(nf), tostring(server_list_idx), tostring(N.top_screen())))
end

local okni, errni = pcall(install_native)
if not okni then
  status("native install failed: " .. tostring(errni))
end

if type(_G) == "table" then
  _G.poc_connect = poc_connect
  _G.wor_battle_quit = wor_battle_quit
  _G.poc_arm_connect = poc_arm_connect
  _G.poc_dedicated_tick = poc_dedicated_tick
end

status("lua ready litdum battle dedicated=" .. tostring(is_dedicated()) .. " team=" .. tostring(team_no()))
