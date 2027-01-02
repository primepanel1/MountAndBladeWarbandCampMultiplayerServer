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
local PRSNT_GAME_START = 72
local EK_ITEM0, EK_ITEM1, EK_ITEM2, EK_ITEM3 = 0, 1, 2, 3
local EK_HEAD, EK_BODY, EK_FOOT, EK_GLOVES, EK_HORSE = 4, 5, 6, 7, 8
local SLOT_SELECTED_BEGIN = 2
local MT_BATTLE = 42
local MAX_CONNECTS = 1
local INTERVAL = 5           -- frames of the (hidden) main menu before the join

local tick_n = 0
local frames = 0
local connect_count = 0
local spawn_tries = 0
local gear_ticks = {}
local kicked = {}
local equipped_agents = {}
local army_done = false
-- 12.12.2026: armies back on (section 1). The dedicated server spawns them
-- (add_visitors_to_current_scene) and counts the dead; the old note said they
-- desynced across clients: native_cmd `agents` on each battle client checks it.
-- Who fights is the server's decision (campaign_state human= and army= rows,
-- join_battle.py): st.humans[slot] = {slot, team, name, ...}, st.armies =
-- {owner slot (-1: world party), team, troop, count}.
local TEAM_NAME = { [0] = "A", [1] = "B" }
local NPC_OWNER = -1
-- dedicated_tick runs about once a second.
local FORFEIT_GRACE_TICKS = 45
-- A player who has not loaded by then finds his army already fighting.
local JOIN_WAIT_TICKS = 60
local first_ready = 0
local gone_since = {}
local score_base = { [0] = 0, [1] = 0 }
local state = nil
local cached_team = nil
-- Soldiers still to come, per team. A siege lets only so many of a side stand
-- at the same time (most0=, most1=); the others come as those fall.
local spawn_queue = { [0] = {}, [1] = {} }
local spawn_begun = false
local spawned = { [0] = 0, [1] = 0 }
local fallen = { [0] = 0, [1] = 0 }
local scene_ok = false
local army_done_tick = 0
local result_written = false
local peak = { [0] = 0, [1] = 0 }   -- most standing at once, per team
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
-- How the battle would end if its last player left now (say_how_it_stands).
local NOW_FILE, NOW_TICKS = "battle_now.txt", 5
local QUIT_FILE = "quit_now.txt"

-- LHS ops need game.op so the first lua arg is not eaten as <destination>.
-- CF ops (agent_is_active, etc.) return boolDidNotFail as the first value.
local function lhs(name, ...)
  local op = game.op and game.op[name]
  if op then
    local ok, result, value = pcall(op, ...)
    if ok and type(result) == "boolean" then
      return result and value or nil          -- one that can fail (scene_prop_get_instance): did it, then the value
    elseif ok then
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
  return ok and did ~= nil and did ~= false and did ~= 0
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

-- Client: this battle's password, from the server over the link.
local function read_pass()
  local ok, f = pcall(io.open, "connect_pass.txt", "r")
  if not ok or not f then
    return ""
  end
  local line = f:read("*l") or ""
  f:close()
  return (line:gsub("%s+", ""))
end

-- "slot,item0,item1,item2,item3,head,body,foot,gloves,horse", -1 for none
local function read_gear(val, gear)
  local n = {}
  for v in val:gmatch("-?%d+") do
    n[#n + 1] = tonumber(v)
  end
  if #n == 10 then
    gear[n[1]] = { item0 = n[2], item1 = n[3], item2 = n[4], item3 = n[5], head = n[6], body = n[7],
      foot = n[8], gloves = n[9], horse = n[10] }
  end
end

local function load_state()
  if state then
    return state
  end
  local ok, f = pcall(io.open, STATE_FILE, "r")
  if not ok or not f then
    status("campaign_state missing")
    state = { a = {}, b = {}, humans = {}, armies = {} }
    return state
  end
  local a, b, humans, armies = {}, {}, {}, {}
  local siege, entries = false, {}
  local rounds, fighters = {}, { [0] = {}, [1] = {} }
  local gear = {}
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
        if key == "human" then
          local slot, team, name = val:match("^(%d+),(%d+),(.+)$")
          if slot then
            humans[tonumber(slot)] = { slot = tonumber(slot), team = tonumber(team), name = name }
          end
        elseif key == "gear" then
          read_gear(val, gear)
        elseif key == "siege" then
          siege = tonumber(val) == 1
        elseif key == "entries0" or key == "entries1" or key == "walls" then
          local list = {}
          for e in val:gmatch("%d+") do
            list[#list + 1] = tonumber(e)
          end
          entries[key] = list
        elseif key == "round" then           -- a tournament: number,team,troop,count
          local r, team, troop, n = val:match("^(%d+),(%d+),(%d+),(%d+)$")
          r = tonumber(r)
          if r then
            rounds[r] = rounds[r] or {}
            table.insert(rounds[r], { owner = NPC_OWNER, team = tonumber(team), troop = tonumber(troop), count = tonumber(n) })
          end
        elseif key == "fighter" then         -- and what its fighters carry: team,item,...
          local kit = {}
          for item in val:gmatch("%d+") do
            kit[#kit + 1] = tonumber(item)
          end
          table.insert(fighters[table.remove(kit, 1)], kit)
        elseif key == "army" then
          local owner, team, troop, n = val:match("^(-?%d+),(%d+),(%d+),(%d+)$")
          if owner then
            armies[#armies + 1] = { owner = tonumber(owner), team = tonumber(team), troop = tonumber(troop), count = tonumber(n) }
          end
        else
          who[k] = tonumber(val)
        end
      end
    end
  end
  f:close()
  if siege then
    a.horse, b.horse = -1, -1      -- nobody rides up a ladder
  end
  if rounds[1] then
    armies = rounds[1]
  end
  for slot, h in pairs(humans) do
    h.gear = gear[slot]
  end
  state = { a = a, b = b, humans = humans, armies = armies, siege = siege, entries = entries, belfry = a.belfry,
    rounds = rounds[1] and rounds, round = 1, fighters = fighters,
    most = { [0] = a.most0 or 1000, [1] = a.most1 or 1000 } }
  local who = {}
  for slot, h in pairs(humans) do
    who[#who + 1] = slot .. ":" .. (TEAM_NAME[h.team] or "?")
  end
  status("state loaded humans=" .. table.concat(who, ",") .. " army rows=" .. #armies
    .. " agent_is_wounded=" .. tostring(game.agent_is_wounded ~= nil))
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
    return game.multiplayer_connect_to_server(addr, read_pass())
  end)
  status("CONNECT result ok=" .. tostring(ok) .. " err=" .. tostring(err))
end

local DRESS_SEC = 3
local ready_since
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
  -- The server dresses him first: armour given to a man who already stands on
  -- the field is not seen (2.1.2027, players fought half naked).
  ready_since = ready_since or os.time()
  if os.time() - ready_since < DRESS_SEC then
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
  status(
    "play try=" .. spawn_tries
      .. " team=" .. team
      .. " troop=" .. troop
      .. " t_ok=" .. tostring(ok1) .. "/" .. tostring(err1)
      .. " tr_ok=" .. tostring(ok2) .. "/" .. tostring(err2)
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

-- What a player fights with: his own things; a tournament gives him its arms.
local function kit_of(st, who)
  local side = who.team == 1 and st.b or st.a
  if st.rounds or not who.gear then
    return side
  end
  who.gear.troop_mp = side.troop_mp
  if st.siege then
    who.gear.horse = -1
  end
  return who.gear
end

local function apply_gear(player, side)
  if not side then
    return
  end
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

-- Which campaign player a connected player is, by the name his bridge set.
local function player_name(id)
  local ok, name = pcall(function()
    game.str_store_player_username(1, id)
    return game.sreg[1]
  end)
  return ok and name and tostring(name) or nil
end

local slot_of = {}      -- player id -> {name, slot}
local pid_of = {}       -- slot -> player id, this tick
local function identify(list, st)
  pid_of = {}
  local seen = {}
  for _, info in ipairs(list) do
    seen[info.id] = true
    local name = player_name(info.id)
    local known = slot_of[info.id]
    if not known or known.name ~= name then
      known = { name = name }
      for slot, h in pairs(st.humans) do
        if h.name == name then
          known.slot = slot
        end
      end
      slot_of[info.id] = known
      status("player " .. info.id .. " is " .. tostring(name) .. " slot=" .. tostring(known.slot))
    end
    info.slot = known.slot
    if info.slot then
      pid_of[info.slot] = info.id
    end
  end
  for id in pairs(slot_of) do
    if not seen[id] then
      slot_of[id] = nil
    end
  end
end

-- Who commands an army: its owner while he lives, else a living player of
-- the same team, else nobody (the soldiers fight on by themselves). In a
-- multiplayer mission an agent obeys the player whose id is its group.
local function commander_of(owner, team, list)
  local other = -1
  for _, info in ipairs(list) do
    local up = info.slot and info.team == team
      and (not info.agent or info.agent < 0 or cf("agent_is_alive", info.agent))
    if up then
      if info.slot == owner then
        return info.id
      end
      other = info.id
    end
  end
  return owner == NPC_OWNER and -1 or other
end

-- Where the next soldier of a team appears. A field battle has one place per
-- team. A siege names its own (campaign_state entries0=, entries1=, walls=:
-- scene entry points), used in turn; the defenders' archers go on the walls.
local entry_turn = {}
local function entry_for(team, troop)
  local entries = load_state().entries or {}
  local key = "entries" .. team
  if team == 1 and entries.walls and cf("troop_is_guarantee_ranged", troop) then
    key = "walls"
  end
  local list = entries[key]
  if not list or #list == 0 then
    return team == 1 and 32 or 0
  end
  entry_turn[key] = (entry_turn[key] or 0) % #list + 1
  return list[entry_turn[key]]
end

-- A soldier who would come on horseback comes on foot to a siege. The server
-- process runs for this one battle, so its troops may be changed.
-- In a tournament he brings nothing of his own.
local on_foot = {}
local function dismount(troop, everything)
  if on_foot[troop] then
    return
  end
  on_foot[troop] = true
  local ITP_HORSE = 1
  for i = 0, (lhs("troop_get_inventory_capacity", troop) or 0) - 1 do
    local item = lhs("troop_get_inventory_slot", troop, i) or -1
    if item >= 0 and (everything or lhs("item_get_type", item) == ITP_HORSE) then
      pcall(game.troop_set_inventory_slot, troop, i, -1)
    end
  end
end

local function waiting()
  return #spawn_queue[0] + #spawn_queue[1]
end

local function enqueue_armies(armies)
  spawn_begun = true
  for _, a in ipairs(armies) do
    if load_state().siege or load_state().rounds then
      dismount(a.troop, load_state().rounds)
    end
    local q = spawn_queue[a.team]
    for _ = 1, a.count do
      q[#q + 1] = { entry = entry_for(a.team, a.troop), troop = a.troop, team = a.team, owner = a.owner }
    end
  end
  status("army queue " .. waiting())
end

-- An ally may join a battle that has begun (helpers.txt, from the battle
-- daemon). He is let in at once; his soldiers come when he is here.
local helpers = {}      -- slot -> {rows}
local function read_helpers(st)
  local ok, f = pcall(io.open, "helpers.txt", "r")
  if not ok or not f then
    return
  end
  local text = f:read("*a") or ""
  f:close()
  pcall(os.remove, "helpers.txt")
  for slot, team, name in text:gmatch("human=(%d+),(%d+),(%w+)") do
    slot = tonumber(slot)
    if not st.humans[slot] then
      st.humans[slot] = { slot = slot, team = tonumber(team), name = name }
      helpers[slot] = {}
      status("helper " .. name .. " slot=" .. slot .. " may join team " .. team)
    end
  end
  local gear = {}
  for val in text:gmatch("gear=([-%d,]+)") do
    read_gear(val, gear)
  end
  for slot, own in pairs(gear) do
    if st.humans[slot] then
      st.humans[slot].gear = own
    end
  end
  for owner, team, troop, n in text:gmatch("army=(%d+),(%d+),(%d+),(%d+)") do
    local rows = helpers[tonumber(owner)]
    if rows then
      rows[#rows + 1] = { owner = tonumber(owner), team = tonumber(team), troop = tonumber(troop), count = tonumber(n) }
    end
  end
  slot_of = {}      -- somebody who came before this file was read is known now
  kicked = {}
end

local function bring_helpers(st)
  if not army_done or result_written then
    return
  end
  for slot, rows in pairs(helpers) do
    if pid_of[slot] then
      helpers[slot] = nil
      for _, a in ipairs(rows) do
        st.armies[#st.armies + 1] = a
      end
      status("helper slot=" .. slot .. " is here, his army comes")
      army_done = false
      enqueue_armies(rows)
      return
    end
  end
end

-- Fate of every counted agent by id (12.12.2026): the engine takes corpses
-- out of the agent list after a while, so an instant count lost them (test:
-- A 29 alive + 19 dead of 60, the dead count then fell 19 -> 16). An agent
-- is "killed" or "wounded" the first time it is seen down; one that was
-- alive and is gone without being seen down counts as killed (logged as
-- vanished). Only a helper's army comes later: its numbers may be used ones.
local fate = {}
local vanished_n = 0
-- Each agent belongs to one army row: the group it was spawned with names the
-- owner; failing that, the first row of its team and troop with room left.
local function claim(st, team, troop, group)
  local free
  for _, a in ipairs(st.armies) do
    if a.team == team and a.troop == troop and (a.claimed or 0) < a.count then
      if a.owner >= 0 and group >= 0 and pid_of[a.owner] == group then
        free = a
        break
      end
      free = free or a
    end
  end
  if free then
    free.claimed = (free.claimed or 0) + 1
  end
  return free
end

-- A tournament's fighter gets the arena's own arms and the colour of his team.
local kit_turn = { [0] = 0, [1] = 0 }
local function dress(agent, st)
  local team = lhs("agent_get_team", agent)
  local kits, side = st.fighters[team], team == 1 and st.b or st.a
  if not kits or #kits == 0 then
    return
  end
  for slot = 0, 7 do
    local have = lhs("agent_get_item_slot", agent, slot) or -1
    if have >= 0 then
      pcall(game.agent_unequip_item, agent, have, slot <= 3 and slot + 1 or nil)
    end
  end
  kit_turn[team] = kit_turn[team] % #kits + 1
  for i, item in ipairs(kits[kit_turn[team]]) do
    pcall(game.agent_equip_item, agent, item, i)
  end
  for _, item in ipairs({ side.head or -1, side.body or -1, side.foot or -1 }) do
    if item >= 0 then
      pcall(game.agent_equip_item, agent, item)
    end
  end
end

local function count_team_humans(st)
  local seen = {}
  local function tally(agent)
    if not cf("agent_is_human", agent) or not cf("agent_is_non_player", agent) then
      return
    end
    seen[agent] = true
    local f = fate[agent]
    if f and f.st ~= "alive" and cf("agent_is_alive", agent) then
      -- A helper's soldier with the number of one who fell and was cleared away.
      fate["fell " .. agent .. " " .. tick_n] = f
      f = nil
    end
    if not f then
      f = { team = lhs("agent_get_team", agent), trp = lhs("agent_get_troop_id", agent), st = "alive" }
      f.group = lhs("agent_get_group", agent) or -1
      f.row = claim(st, f.team, f.trp, f.group)
      fate[agent] = f
      if st.rounds then
        dress(agent, st)
      end
    end
    if f.st == "alive" and not cf("agent_is_alive", agent) then
      -- Casualty rule (decided 2026-12-11): only soldiers actually killed come
      -- off the army. Knocked-out (wounded) agents are not dead.
      f.st = cf("agent_is_wounded", agent) and "wounded" or "killed"
    end
  end
  local it_ok = pcall(function()
    for agent in game.agentsIt() do
      tally(agent)
    end
  end)
  if not it_ok then
    for i = 0, 500 do
      if cf("agent_is_active", i) then
        tally(i)
      end
    end
  end
  local n = { [0] = { alive = 0, killed = 0, wounded = 0 }, [1] = { alive = 0, killed = 0, wounded = 0 } }
  for _, a in ipairs(st.armies) do
    a.killed, a.wounded = 0, 0
  end
  for agent, f in pairs(fate) do
    if f.st == "alive" and not seen[agent] and it_ok then
      f.st = "killed"
      vanished_n = vanished_n + 1
    end
    if n[f.team] then
      n[f.team][f.st] = n[f.team][f.st] + 1
    end
    if f.row and f.st ~= "alive" then
      f.row[f.st] = f.row[f.st] + 1
    end
  end
  return n
end

-- Keep every living soldier under his commander: a player who died, left or
-- came back (with a new player id) changes who that is.
local function sync_commanders(list)
  local by = {}
  for agent, f in pairs(fate) do
    if f.st == "alive" and f.row and f.row.owner ~= NPC_OWNER then
      local key = f.row.owner .. ":" .. f.team
      by[key] = by[key] or { id = commander_of(f.row.owner, f.team, list), n = 0 }
      if f.group ~= by[key].id then
        pcall(game.agent_set_group, agent, by[key].id)
        f.group = by[key].id
        by[key].n = by[key].n + 1
      end
    end
  end
  for key, c in pairs(by) do
    if c.n > 0 then
      status("army " .. key .. " (" .. c.n .. " soldiers) now obeys player " .. c.id)
    end
  end
end

local function round_ended_flag()
  local ok, v = pcall(function()
    return game.gvar.g_round_ended
  end)
  return ok and v and v ~= 0
end

-- The losses so far, as the controller reads them (battle.parse_result).
local function result_lines(winner, st)
  local lines = { "winner=" .. winner, "vanished=" .. vanished_n }
  if st.rounds then
    lines[#lines + 1] = "rounds=" .. (winner == "A" and st.round or st.round - 1)
  end
  for _, a in ipairs(st.armies) do
    local killed = math.min(a.killed or 0, a.count)
    local wounded = math.min(a.wounded or 0, a.count - killed)
    lines[#lines + 1] = "army=" .. table.concat({ a.owner, a.team, a.troop, a.count, a.count - killed, killed, wounded }, ",")
  end
  return lines
end

local function write_lines(file, lines)
  local ok, f = pcall(io.open, file, "w")
  if ok and f then
    f:write(table.concat(lines, "\n") .. "\n")
    f:close()
  end
end

-- An empty server stands still, and this script with it: once the last player
-- is gone nobody here can end the battle. Whoever waits for the result takes
-- this one when it no longer moves (battle.Watch).
local function say_how_it_stands(st)
  if result_written or tick_n % NOW_TICKS ~= 0 or not (spawn_begun or st.pause or (st.round or 1) > 1) then
    return
  end
  local on = {}
  for _, h in pairs(st.humans) do
    on[h.team] = true
  end
  local lines = result_lines(on[0] and on[1] and "draw" or on[0] and "B" or "A", st)
  lines[#lines + 1] = "tick=" .. tick_n
  write_lines(NOW_FILE, lines)
end

local function write_battle_result(winner, st)
  if result_written then
    return
  end
  result_written = true
  local lines = result_lines(winner, st)
  write_lines(RESULT_FILE, lines)
  status("BATTLE RESULT " .. table.concat(lines, " "))
  local okq, q = pcall(io.open, QUIT_FILE, "w")
  if okq and q then
    q:write("1\n")
    q:close()
  end
  status("ROUND END winner=" .. winner)
end

local function end_round(winner, st, list, why)
  status("round over: " .. why)
  write_battle_result(winner, st)
  for _, info in ipairs(list) do
    pcall(function()
      return game.kick_player(info.id)
    end)
  end
end

-- Log line per army: soldiers standing and the middle of where they are (m),
-- to see who follows whose orders.
local function log_armies()
  local by, keys = {}, {}
  -- Siege: how many stand higher than half way up from the attackers' place
  -- to the defenders' (entry 10): who has come up the ladders.
  local half
  if load_state().siege then
    local z = {}
    for i, e in ipairs({ 4, 10 }) do
      z[i] = pcall(game.entry_point_get_position, 12, e) and lhs("position_get_z", 12) or 0
    end
    half = (z[1] + z[2]) / 2
  end
  for agent, f in pairs(fate) do
    if f.st == "alive" and f.row then
      local key = f.row.owner .. ":" .. f.team
      if not by[key] then
        by[key] = { n = 0, x = 0, y = 0, up = 0 }
        keys[#keys + 1] = key
      end
      local a = by[key]
      if pcall(game.agent_get_position, 11, agent) then
        a.n = a.n + 1
        a.x = a.x + (lhs("position_get_x", 11) or 0) / 100
        a.y = a.y + (lhs("position_get_y", 11) or 0) / 100
        if half and (lhs("position_get_z", 11) or 0) > half then
          a.up = a.up + 1
        end
      end
    end
  end
  table.sort(keys)
  for i, key in ipairs(keys) do
    local a = by[key]
    keys[i] = string.format("%s n=%d at %.0f,%.0f", key, a.n, a.x / math.max(a.n, 1), a.y / math.max(a.n, 1))
      .. (half and " up=" .. a.up or "")
  end
  status("armies " .. table.concat(keys, " | "))
end

-- What the players of this battle read in the corner of their screen.
local function tell(text)
  status("told: " .. text)
  for _, id in pairs(pid_of) do
    pcall(function()
      game.sreg[0] = text
      game.multiplayer_send_string_to_player(id, 111, 0)     -- multiplayer_event_show_server_message
    end)
  end
end

-- A tournament goes on: the engine clears the arena some seconds after a round
-- and brings the players back, then the next fighters come in.
local ROUND_PAUSE_TICKS = 60
local placed = {}                            -- player id -> agent brought to his place
local function next_round(st)
  st.round = st.round + 1
  st.pause, st.cleared = tick_n, false
  tell("You have won this round. Round " .. st.round .. " of " .. #st.rounds .. " begins in a moment.")
end

-- true while the arena is being cleared.
local function between_rounds(st, list)
  if not st.pause then
    return false
  end
  if round_ended_flag() then
    st.cleared = true
  elseif st.cleared then
    st.pause = nil
    st.armies = st.rounds[st.round]
    fate, equipped_agents, gear_ticks, placed = {}, {}, {}, {}
    spawn_queue, spawn_begun = { [0] = {}, [1] = {} }, false
    spawned, fallen, peak = { [0] = 0, [1] = 0 }, { [0] = 0, [1] = 0 }, { [0] = 0, [1] = 0 }
    army_done, army_done_tick = false, 0
    status("round " .. st.round .. " begins")
    return false
  elseif tick_n - st.pause > ROUND_PAUSE_TICKS then
    end_round("draw", st, list, "the next round did not begin")
  end
  return true
end

-- A side is beaten when neither its soldiers nor its players stand.
-- The last of the enemy may stand where nobody gets at them (on a wall, 2027-01-01:
-- one man of 392 held up a won siege for seven minutes). When nobody has fallen for
-- a minute, they are put next to a soldier of the other side and the fight goes on.
local STUCK_TICKS, STUCK_MEN = 60, 5
local calm = { fallen = -1, since = 0 }

local function free_the_stuck(n)
  local fell = n[0].killed + n[0].wounded + n[1].killed + n[1].wounded
  if fell ~= calm.fallen then
    calm.fallen, calm.since = fell, tick_n
  end
  if tick_n - calm.since < STUCK_TICKS or waiting() > 0 then
    return
  end
  calm.since = tick_n
  for team = 0, 1 do
    local last, other = {}, nil
    for agent, f in pairs(fate) do
      if f.st == "alive" and f.team == team and f.row and f.row.owner == NPC_OWNER then
        last[#last + 1] = agent
      elseif f.st == "alive" and f.team == 1 - team then
        other = other or agent
      end
    end
    if other and #last == n[team].alive and #last > 0 and #last <= STUCK_MEN
      and pcall(game.agent_get_position, 11, other) then
      for _, agent in ipairs(last) do
        pcall(game.agent_set_position, agent, 11)
      end
      status("nobody fell for " .. STUCK_TICKS .. " s: the last " .. #last .. " of side " .. TEAM_NAME[team] .. " are put next to the enemy")
      return
    end
  end
end

-- Nobody of that side is left standing or to come, but its army has soldiers nobody ever
-- saw (2 of 314 in a castle, 2027-01-01): the castle then counted as still held.
local function count_the_unseen(st, team)
  for _, a in ipairs(st.armies) do
    local unseen = a.count - (a.killed or 0) - (a.wounded or 0)
    if a.team == team and a.owner == NPC_OWNER and unseen > 0 then
      status("troop " .. a.troop .. ": " .. unseen .. " never seen on the field, counted as wounded")
      a.wounded = (a.wounded or 0) + unseen
    end
  end
end

local function maybe_finish_round(st, list, n)
  if result_written or not army_done then
    return
  end
  if army_done_tick == 0 then
    army_done_tick = tick_n
  end
  if tick_n < army_done_tick + 10 then
    return
  end
  local up = { [0] = n[0].alive + #spawn_queue[0], [1] = n[1].alive + #spawn_queue[1] }
  for _, info in ipairs(list) do
    if up[info.team] and info.agent and info.agent >= 0 and cf("agent_is_alive", info.agent) then
      up[info.team] = up[info.team] + 1
    end
  end
  peak[0], peak[1] = math.max(peak[0], up[0]), math.max(peak[1], up[1])
  -- The always-on server may still carry the score of its last battle.
  local score_a = (lhs("team_get_score", 0) or 0) - score_base[0]
  local score_b = (lhs("team_get_score", 1) or 0) - score_base[1]
  local ended = round_ended_flag()
  if tick_n % 10 == 0 then
    status(string.format("living A=%d/%d B=%d/%d dead A=%d B=%d wounded A=%d B=%d vanished=%d score=%s-%s round_ended=%s",
      up[0], peak[0], up[1], peak[1], n[0].killed, n[1].killed, n[0].wounded, n[1].wounded, vanished_n,
      tostring(score_a), tostring(score_b), tostring(ended)))
    log_armies()
  end
  local winner
  if score_a ~= score_b then
    winner = score_a > score_b and "A" or "B"
  elseif peak[0] > 0 and peak[1] > 0 and (up[0] == 0 or up[1] == 0) then
    winner = up[0] > 0 and "A" or (up[1] > 0 and "B" or "draw")
  elseif ended and peak[0] > 0 and peak[1] > 0 then
    winner = "draw"
  end
  if winner and not st.rounds then
    for team = 0, 1 do
      if up[team] == 0 and up[1 - team] > 0 then
        count_the_unseen(st, team)
      end
    end
  end
  if winner == "A" and st.rounds and st.round < #st.rounds then
    next_round(st)
  elseif winner then
    end_round(winner, st, list, "score " .. score_a .. "-" .. score_b .. " standing " .. up[0] .. "-" .. up[1])
  elseif not winner then
    free_the_stuck(n)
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
  local n, most = 0, load_state().most
  local function next_job()
    for _, team in ipairs(n % 2 == 0 and { 0, 1 } or { 1, 0 }) do
      if #spawn_queue[team] > 0 and spawned[team] - fallen[team] < most[team] then
        spawned[team] = spawned[team] + 1
        return table.remove(spawn_queue[team], 1)
      end
    end
  end
  local job = next_job()
  while job do
    if scene then
      pcall(function()
        return game.modify_visitors_at_site(scene)
      end)
    end
    local group = job.owner ~= NPC_OWNER and pid_of[job.owner] or -1
    local ok, err = pcall(function()
      return game.add_visitors_to_current_scene(job.entry, job.troop, 1, job.team, group)
    end)
    status(
      "visitor e=" .. job.entry
        .. " trp=" .. job.troop
        .. " team=" .. job.team .. " owner=" .. job.owner .. " group=" .. group
        .. " ok=" .. tostring(ok) .. " err=" .. tostring(err)
    )
    n = n + 1
    job = n < limit and next_job() or nil
  end
  if not army_done and n < limit then
    army_done = true
    status("army spawn finished" .. (waiting() > 0 and ", " .. waiting() .. " wait for their turn" or ""))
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

local siege_tick
local tower = {}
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
  army_done = false
  first_ready, gone_since = 0, {}
  slot_of, pid_of = {}, {}
  spawn_queue, spawn_begun = { [0] = {}, [1] = {} }, false
  spawned, fallen = { [0] = 0, [1] = 0 }, { [0] = 0, [1] = 0 }
  on_foot, placed, tower = {}, {}, {}
  scene_ok = false
  army_done_tick = 0
  calm.fallen = -1
  result_written = false
  peak = { [0] = 0, [1] = 0 }
  equipped_agents = {}
  gear_ticks = {}
  kicked = {}
  fate, vanished_n = {}, 0
  helpers = {}
  status("battle reload — new campaign_state")
  load_state()
end

-- Siege: a player appears where the field battle puts him; bring him to his
-- side's place.

-- The siege tower. The scene has it standing at the wall with its bridge down,
-- where the entry points 50 to 55 are its way there (50 far out, 55 the wall).
-- It begins at 50 with the bridge up and moves while attackers push it: six
-- soldiers take hold of it, players push by standing close. As in the
-- campaign's own sieges (script_cf_siege_move_belfry), but on the server.
local TOWER_WAY, TOWER_WALL = 50, 55
local TOWER_PARTS = { { 703, 3 }, { 704, 3 }, { 706, 5 } }     -- spr_belfry_platform_a, _b, spr_belfry_wheel
local TOWER_BRIDGE = 703
local TOWER_PLACES = { { -600, 0 }, { -600, -200 }, { -600, -400 }, { 600, 0 }, { 600, -200 }, { 600, -400 } }
local TOWER_PACE, TOWER_MOST = 15, 10        -- hundredths of a second for a cm and a man; men who count
local function distance(a, b)
  return lhs("get_distance_between_positions", a, b) or 1e9
end

-- Every part to where it is when the tower stands at this entry point.
local function tower_to(entry, duration)
  pcall(game.entry_point_get_position, 50, TOWER_WALL)
  pcall(game.entry_point_get_position, 51, entry)
  for _, part in ipairs(tower.parts) do
    pcall(game.prop_instance_get_starting_position, 52, part.id)
    if part.bridge then
      pcall(game.position_rotate_x, 52, 90)
    end
    pcall(game.position_transform_position_to_local, 53, 50, 52)
    pcall(game.position_transform_position_to_parent, 54, 51, 53)
    pcall(game.prop_instance_animate_to_position, part.id, 54, duration)
  end
end

local function tower_begin(st)
  tower.parts = {}
  local kinds = { { st.belfry, 3 } }
  for _, k in ipairs(TOWER_PARTS) do
    kinds[#kinds + 1] = k
  end
  for _, k in ipairs(kinds) do
    for i = 0, k[2] - 1 do
      local id = lhs("scene_prop_get_instance", k[1], i) or -1
      if id >= 0 then
        tower.parts[#tower.parts + 1] = { id = id, bridge = k[1] == TOWER_BRIDGE and i == 0 }
      end
    end
  end
  if (lhs("scene_prop_get_instance", st.belfry, 0) or -1) < 0 then
    tower.state = "none"
    status("no siege tower in this scene")
    return
  end
  status("siege tower: prop " .. st.belfry .. " with " .. #tower.parts .. " parts")
  tower.state, tower.at, tower.men, tower.push, tower.since = "way", TOWER_WAY, 0, {}, tick_n
  tower_to(TOWER_WAY, 1)
  tell("Push the siege tower to the wall: stay close to it. Your soldiers help.")
end

-- Its pushers: six living soldiers, archers only when there are no others (the
-- army comes a few at a time, so not in the first seconds).
local function tower_crew()
  for i = 1, #TOWER_PLACES do
    local a = tower.push[i]
    if a and not (cf("agent_is_active", a) and cf("agent_is_alive", a)) then
      tower.push[i] = nil
    end
  end
  local busy = {}
  for i = 1, #TOWER_PLACES do
    busy[tower.push[i] or -1] = true
  end
  for _, archers in ipairs(tick_n - tower.since < 30 and { false } or { false, true }) do
    for agent, f in pairs(fate) do
      if f.st == "alive" and f.team == 0 and not busy[agent] and cf("troop_is_guarantee_ranged", f.trp) == archers then
        for i = 1, #TOWER_PLACES do
          if not tower.push[i] then
            tower.push[i], busy[agent] = agent, true
            break
          end
        end
      end
    end
  end
end

local function tower_men(humans)
  local men = 0
  for i, place in ipairs(TOWER_PLACES) do
    local a = tower.push[i]
    if a then
      pcall(game.init_position, 55)
      pcall(game.position_move_x, 55, place[1])
      pcall(game.position_move_y, 55, place[2])
      pcall(game.position_transform_position_to_parent, 56, 57, 55)
      pcall(game.agent_get_position, 58, a)
      pcall(game.agent_set_scripted_destination, a, 56, 1)
      men = men + (distance(58, 56) <= 300 and 1 or 0)
    end
  end
  for _, info in ipairs(humans) do
    if info.team == 0 and info.agent and info.agent >= 0 and cf("agent_is_alive", info.agent) then
      pcall(game.agent_get_position, 58, info.agent)
      men = men + (distance(58, 57) <= 900 and 1 or 0)
    end
  end
  return math.min(men, TOWER_MOST)
end

local function tower_tick(st, humans)
  if not st.belfry or tower.state == "none" or tower.state == "done" then
    return
  end
  pcall(game.set_fixed_point_multiplier, 100)
  if not tower.state then
    tower_begin(st)
    return
  end
  if tower.state == "bridge" then
    if tick_n - tower.since >= 5 then
      tower.state = "done"
      tell("The siege tower stands at the wall. Climb it!")
    end
    return
  end
  local main = tower.parts[1].id
  pcall(game.prop_instance_get_position, 57, main)
  local function left(entry)                 -- cm from the tower to its place at an entry point
    pcall(game.entry_point_get_position, 50, TOWER_WALL)
    pcall(game.entry_point_get_position, 51, entry)
    pcall(game.prop_instance_get_starting_position, 52, main)
    pcall(game.position_transform_position_to_local, 53, 50, 52)
    pcall(game.position_transform_position_to_parent, 54, 51, 53)
    return distance(57, 54)
  end
  local way = left(tower.at)
  local moved = way <= 15
  if moved and tower.at == TOWER_WALL then
    for i in pairs(tower.push) do
      pcall(game.agent_clear_scripted_mode, tower.push[i])
    end
    for _, part in ipairs(tower.parts) do
      if part.bridge then
        pcall(game.prop_instance_get_starting_position, 52, part.id)
        pcall(game.prop_instance_animate_to_position, part.id, 52, 400)
      end
    end
    tower.state, tower.since = "bridge", tick_n
    return
  elseif moved then
    tower.at = tower.at + 1
    way = left(tower.at)
  end
  tower_crew()
  local men = tower_men(humans)
  if men == 0 and tower.men > 0 then
    for _, part in ipairs(tower.parts) do
      pcall(game.prop_instance_stop_animating, part.id)
    end
  elseif men > 0 and (moved or men ~= tower.men) then
    tower_to(tower.at, math.max(1, math.floor(way * TOWER_PACE / men)))
  end
  tower.men = men
  if tick_n % 10 == 0 then
    status(string.format("siege tower: to entry %d, %.0f cm left, %d men push", tower.at, way, men))
  end
end

function siege_tick(st, humans)
  for i, info in ipairs(humans) do
    local list = st.entries and st.entries["entries" .. info.team]
    if list and info.agent and info.agent >= 0 and placed[info.id] ~= info.agent and cf("agent_is_alive", info.agent) then
      local entry = list[st.siege and 1 or (i - 1) % #list + 1]
      if pcall(game.entry_point_get_position, 13, entry) then
        placed[info.id] = info.agent
        pcall(game.agent_set_position, info.agent, 13)
        status("player " .. info.id .. " stands at entry " .. entry)
      end
    end
  end
  if not st.siege then
    return
  end
  local fine, err = xpcall(function() tower_tick(st, humans) end, debug and debug.traceback or tostring)
  if not fine then                            -- the battle goes on without it
    tower.state = "none"
    status("siege tower: " .. tostring(err))
  end
end

local function dedicated_tick()
  if not is_dedicated() then
    return
  end
  check_reload()
  tick_n = tick_n + 1
  local st = load_state()
  read_helpers(st)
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
  identify(humans, st)
  -- Two friends on one side must not be "balanced" onto the other.
  pcall(function()
    game.gvar.g_multiplayer_auto_team_balance_limit = 1000
  end)
  for _, info in ipairs(humans) do
    local want = st.humans[info.slot or -1]
    if want then
      local side = kit_of(st, want)
      if info.team ~= want.team then
        pcall(function()
          return game.player_set_team_no(info.id, want.team)
        end)
        pcall(function()
          return game.player_set_troop_id(info.id, side.troop_mp or 968)
        end)
        status("team of player " .. info.id .. " (slot " .. want.slot .. ") " .. tostring(info.team) .. " -> " .. want.team)
        info.team = want.team
      end
      -- The mission lets him carry what its money buys. It is shown in the
      -- corner, where it means nothing: none while he is on the field.
      local stands = not st.rounds and info.agent and info.agent >= 0 and cf("agent_is_alive", info.agent)
      pcall(game.player_set_gold, info.id, stands and 0 or 1000000, 0)
      gear_ticks[info.id] = (gear_ticks[info.id] or 0) + 1
      if gear_ticks[info.id] <= 20 then
        apply_gear(info.id, side)
        if gear_ticks[info.id] == 1 then
          status("gear player=" .. info.id .. " team=" .. info.team .. " troop=" .. tostring(info.troop))
        end
      end
      if info.agent and info.agent >= 0 then
        equip_agent(info.agent, side)
      end
    elseif not result_written and next(st.humans) and not kicked[info.id] then
      kicked[info.id] = true
      status("player " .. info.id .. " is not part of this battle, kicked")
      pcall(function()
        return game.kick_player(info.id)
      end)
    end
  end
  for id in pairs(gear_ticks) do
    if not slot_of[id] then
      gear_ticks[id] = nil      -- the next player with this id starts afresh
    end
  end
  bring_helpers(st)
  say_how_it_stands(st)
  if not result_written and between_rounds(st, humans) then
    return
  end
  -- Per side: how many players it should have, and how many are here.
  local want_n, here_n = { [0] = 0, [1] = 0 }, { [0] = 0, [1] = 0 }
  for slot, h in pairs(st.humans) do
    want_n[h.team] = want_n[h.team] + 1
    if pid_of[slot] then
      here_n[h.team] = here_n[h.team] + 1
    end
  end
  if not army_done and scene_ready() and #st.armies > 0 then
    local sides_in = (want_n[0] == 0 or here_n[0] > 0) and (want_n[1] == 0 or here_n[1] > 0) and here_n[0] + here_n[1] > 0
    if sides_in and first_ready == 0 then
      first_ready = tick_n
    end
    local all_in = here_n[0] == want_n[0] and here_n[1] == want_n[1]
    if spawn_begun or (sides_in and (all_in or tick_n - first_ready >= math.max(JOIN_WAIT_TICKS, 30 + 4 * (want_n[0] + want_n[1])))) then
      if not spawn_begun then
        enqueue_armies(st.armies)
        score_base = { [0] = lhs("team_get_score", 0) or 0, [1] = lhs("team_get_score", 1) or 0 }
      end
      flush_visitors(8)
    end
  elseif army_done and waiting() > 0 and not result_written then
    flush_visitors(8)
  end
  if not spawn_begun or result_written then
    return
  end
  local n = count_team_humans(st)
  for team = 0, 1 do
    fallen[team] = n[team].killed + n[team].wounded
  end
  siege_tick(st, humans)
  sync_commanders(humans)
  -- ESC/disconnect: a side whose players are all gone forfeits, but one
  -- player left on it fights on. Grace first: the client bridge relaunches a
  -- dropped client, which needs ~30 s to load and rejoin.
  for team = 0, 1 do
    if want_n[team] > 0 and here_n[team] == 0 and army_done then
      if not gone_since[team] then
        gone_since[team] = tick_n
        status("side " .. TEAM_NAME[team] .. " has no player - forfeit in " .. FORFEIT_GRACE_TICKS .. " ticks unless one rejoins")
      elseif tick_n - gone_since[team] >= FORFEIT_GRACE_TICKS then
        local other = 1 - team
        local both = want_n[other] > 0 and here_n[other] == 0
        end_round(both and "draw" or TEAM_NAME[other], st, humans, "side " .. TEAM_NAME[team] .. " left")
        return
      end
    elseif gone_since[team] then
      status("side " .. TEAM_NAME[team] .. " is back after " .. (tick_n - gone_since[team]) .. " ticks")
      gone_since[team] = nil
    end
  end
  maybe_finish_round(st, humans, n)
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
    return game.multiplayer_connect_to_server(addr, read_pass())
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
    elseif cmd == "prop" then
      -- prop|<scene prop kind>|<number>: where this client shows it (cm)
      local prop = lhs("scene_prop_get_instance", tonumber(a), tonumber(b) or 0)
      if not prop then
        return "no such prop"
      end
      pcall(game.set_fixed_point_multiplier, 100)
      pcall(game.prop_instance_get_position, 50, prop)
      pcall(game.prop_instance_get_starting_position, 51, prop)
      return string.format("prop x=%d y=%d from_start=%d", lhs("position_get_x", 50) or 0, lhs("position_get_y", 50) or 0,
        lhs("get_distance_between_positions", 50, 51) or -1)
    elseif cmd == "retreat" then
      -- the escape menu's Quit
      _G.wor_battle_quit()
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

-- Before the battle the main menu and the profile are only passed through,
-- hidden. Whoever is still on one after a while would look at an empty window:
-- close it, the bridge shows the map again and joins once more.
local MENU_GUARD_S = 10
local menu_since = nil
local function menu_guard(idx)
  local name = N_.screen_name(idx)
  if name ~= "main_menu" and (name ~= "profile" or mission_ever or net_wait_until or exit_at
      or os.time() < connecting_until or N_.net_error_code() ~= 0) then
    menu_since = nil
    return
  end
  menu_since = menu_since or os.time()
  if os.time() - menu_since >= MENU_GUARD_S then
    status("WOR " .. name .. " for " .. MENU_GUARD_S .. " s without a join, exit")
    os.exit(0)
  end
end

local function on_frame(idx, this, dt)
  if exit_at and os.time() >= exit_at then
    status("WOR exit after box")
    os.exit(0)
  end
  N_.hold_options()
  native_cmd_poll()
  profile_guard(idx)
  menu_guard(idx)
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
  local okc, cut, cerr = pcall(N.cut_options)
  status("options left to the server: " .. tostring(okc and cut or cerr or cut))
  N.hold_options()
  local h, err = N.hook_net_error(on_net_error)
  status(string.format("native hook=%s err=%s base=0x%x", tostring(h and h.name), tostring(err), N.base))
  N_ = N
  local fc = io.open(NATIVE_CMD_FILE, "r")
  if fc then
    cmd_last = fc:read("*l")
    fc:close()
  end
  server_list_idx = N.find_screen("server_list")
  N.join_text = "Joining the battle..."
  local veiled, verr = N.hide_server_list()
  status("server list hidden: " .. tostring(veiled or verr))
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
