-- ---- Quests of this player, kept by the server (QST, QRESTORE) ----
-- Every quest runs in this player's game only, its parties too (slot 401 = 3).
-- A game starts from nothing each time, so what a quest is made of is sent to
-- the server and put back: text, quest slots, the module's $qst_ values, the
-- quest's parties and companions who are away. Entries joined by ";":
--   q<no>,<state>,<giver>,<text>,<slot>=<v>,...     s<no>,<days until offered again>
--   (slot 8=n<id>: a party of the shared world, by its number there)
--   g<name>,<v>    p<no>,<template>,<x>,<y>,<army>,<behaviour>,<object>,<flags>,<who means it>
--   a<companion>,<slot>=<v>,...
_G.wor_quest = {};
(function()
local qu = _G.wor_quest
local QUESTS, SLOTS = 95, 30
local S_WAIT, S_PARTY = 25, 8
local LEND_COMPANION, TROUBLE, LOOTERS_Q, T_LOOTERS = 11, 31, 34, 10
local TRACK_DOWN, FIND_MS = 53, 60000
local TROUBLE_LAND, TROUBLE_SEA = 26, 20
local PF_DEFAULT, PF_QUEST = 0x10000, 0x40000
local SAVE_MS = 4000
local COMP_LO, COMP_HI, AWAY_LO, AWAY_HI = 239, 254, 150, 156
local PARTY_GLOBALS = { "qst_bring_back_runaway_serfs_party_1", "qst_bring_back_runaway_serfs_party_2",
  "qst_bring_back_runaway_serfs_party_3", "qst_follow_spy_spy_party", "qst_follow_spy_spy_partners_party" }
local GLOBALS = { "qst_bring_back_runaway_serfs_num_parties_fleed", "qst_bring_back_runaway_serfs_num_parties_returned",
  "qst_collect_taxes_currently_collecting", "qst_collect_taxes_halve_taxes", "qst_collect_taxes_hourly_income",
  "qst_collect_taxes_menu_counter", "qst_collect_taxes_total_hours", "qst_collect_taxes_unrest_counter",
  "qst_deliver_wine_debt", "qst_eliminate_bandits_infesting_village_num_bandits",
  "qst_eliminate_bandits_infesting_village_num_villagers", "qst_follow_spy_meeting_counter",
  "qst_follow_spy_meeting_state", "qst_follow_spy_no_active_parties", "qst_follow_spy_partner_back_in_town",
  "qst_follow_spy_run_away", "qst_follow_spy_spy_back_in_town", "qst_kill_local_merchant_center",
  "qst_train_peasants_against_bandits_currently_training", "qst_train_peasants_against_bandits_num_hours_trained",
  "escort_merchant_caravan_mode", "debt_to_merchants_guild" }
-- These count parties destroyed since the game began: kept as "how many since the quest began".
local COUNTED = { qst_troublesome_bandits_eliminated = "store_num_parties_destroyed",
  qst_troublesome_bandits_eliminated_by_player = "store_num_parties_destroyed_by_player" }
qu.text = {}
qu.wanted = {}                 -- quest -> number of a party that has not come over from the world yet

local function enc(s)
  return (tostring(s or ""):gsub("[^%w _.'!?-]", function(c) return string.format("%%%02X", c:byte()) end))
end

local function dec(s)
  return (tostring(s):gsub("%%(%x%x)", function(h) return string.char(tonumber(h, 16)) end))
end

local function qslot(q, s)
  return lhs("quest_get_slot", q, s) or 0
end

local function state_of(q)
  if not cf("check_quest_active", q) then
    return 0
  end
  return cf("check_quest_failed", q) and 3 or cf("check_quest_succeeded", q) and 2
    or cf("check_quest_concluded", q) and 4 or 1
end

-- Called by the module inside script_start_quest: the text is gone afterwards.
_G.wor_quest_started = function(q, _giver, text)
  qu.text[tonumber(q)] = tostring(text or "")
end

-- Called by the module while a quest is put back.
_G.wor_quest_text = function()
  return qu.say or ""
end

local function trouble_template()
  return qslot(TROUBLE, 28) == 1 and TROUBLE_SEA or TROUBLE_LAND
end

function qu.read()
  pcall(game.set_fixed_point_multiplier, 1000)
  local out, parties, no, active = {}, {}, {}, false
  local function mean(p, who)
    if not p or p <= 0 or not cf("party_is_active", p) or lhs("party_get_slot", p, 401) ~= 3 then
      return false
    end
    if not no[p] then
      parties[#parties + 1] = p
      no[p] = #parties
      parties["who" .. p] = {}
    end
    local w = parties["who" .. p]
    w[#w + 1] = who
    return true
  end
  for q = 0, QUESTS - 1 do
    local st = state_of(q)
    if st > 0 then
      active = true
      local e = { "q" .. q, st, qslot(q, 6), enc(qu.text[q]) }
      for s = 0, SLOTS do
        local v = qslot(q, s)
        if s == S_PARTY and mean(v, "q" .. q) then
          v = 0
        elseif s == S_PARTY and (qu.wanted[q] or nq.nid_of[v]) then
          e[#e + 1] = s .. "=n" .. (qu.wanted[q] or nq.nid_of[v])
          v = 0
        elseif s == 10 and q == LEND_COMPANION then
          v = v - (lhs("store_current_day") or 0)       -- the day he may leave
        end
        if v ~= 0 then
          e[#e + 1] = s .. "=" .. v
        end
      end
      out[#out + 1] = table.concat(e, ",")
    elseif qslot(q, S_WAIT) > 0 then
      out[#out + 1] = "s" .. q .. "," .. qslot(q, S_WAIT)
    end
  end
  if active then
    for _, name in ipairs(PARTY_GLOBALS) do
      mean(gv(name, -1), name)
    end
    if state_of(LOOTERS_Q) > 0 then
      for p in game.partiesIt() do
        if lhs("party_get_slot", p, 401) == 3 and lhs("party_get_template_id", p) == T_LOOTERS then
          mean(p, "looters")
        end
      end
    end
    for _, name in ipairs(GLOBALS) do
      if gv(name, 0) ~= 0 then
        out[#out + 1] = "g" .. name .. "," .. gv(name, 0)
      end
    end
    if state_of(TROUBLE) > 0 then
      for name, op in pairs(COUNTED) do
        out[#out + 1] = "g" .. name .. "," .. (gv(name, 0) - (lhs(op, trouble_template()) or 0))
      end
    end
    for i, p in ipairs(parties) do
      pcall(game.party_get_position, pstate.POS, p)
      local obj = lhs("get_party_ai_object", p) or -1
      out[#out + 1] = table.concat({ "p" .. i, lhs("party_get_template_id", p) or -1,
        lhs("position_get_x", pstate.POS) or 0, lhs("position_get_y", pstate.POS) or 0, lord_stacks_str(p),
        lhs("get_party_ai_behavior", p) or 0, no[obj] and ("p" .. no[obj]) or obj < npc.town_hi and obj or -1,
        lhs("store_faction_of_party", p) or 0, table.concat(parties["who" .. p], "+") }, ",")
    end
  elseif gv("debt_to_merchants_guild", 0) ~= 0 then
    out[#out + 1] = "gdebt_to_merchants_guild," .. gv("debt_to_merchants_guild", 0)
  end
  for t = COMP_LO, COMP_HI do
    if lhs("troop_get_slot", t, 2) == 5 and (lhs("troop_get_slot", t, AWAY_LO) or 0) > 0 then
      local e = { "a" .. t }
      for s = AWAY_LO, AWAY_HI do
        e[#e + 1] = s .. "=" .. (lhs("troop_get_slot", t, s) or 0)
      end
      out[#out + 1] = table.concat(e, ",")
    end
  end
  table.sort(out)
  return #out > 0 and table.concat(out, ";") or "-"
end

local function split(s)
  local f = {}
  for v in (s .. ","):gmatch("([^,]*),") do
    f[#f + 1] = v
  end
  return f
end

function qu.apply(data)
  local n, made, objects = 0, {}, {}
  pcall(game.set_fixed_point_multiplier, 1000)
  for e in tostring(data):gmatch("[^;]+") do
    local kind, f = e:sub(1, 1), split(e:sub(2))
    local q = tonumber(f[1])
    if kind == "a" and q and q >= COMP_LO and q <= COMP_HI then
      for i = 2, #f do
        local s, v = f[i]:match("^(%d+)=(-?%d+)$")
        if s then
          pcall(game.troop_set_slot, q, tonumber(s), tonumber(v))
        end
      end
      _G.wor_nt.join(q)
    elseif kind == "s" and q and q < QUESTS then
      pcall(game.quest_set_slot, q, S_WAIT, tonumber(f[2]) or 0)
    elseif kind == "q" and q and q < QUESTS and not cf("check_quest_active", q) then
      local function slots()
        for s = 0, SLOTS do                      -- what is not named was 0
          pcall(game.quest_set_slot, q, s, 0)
        end
        for i = 5, #f do
          local s, v = f[i]:match("^(%d+)=(-?%d+)$")
          s, v = tonumber(s), tonumber(v)
          local nid = f[i]:match("^" .. S_PARTY .. "=n(%d+)$")
          if nid then
            qu.wanted[q], qu.wanted_at = tonumber(nid), now_ms()
          end
          if s and s == 10 and q == LEND_COMPANION then
            v = v + (lhs("store_current_day") or 0)
          end
          if s and s <= SLOTS then
            pcall(game.quest_set_slot, q, s, v)
          end
        end
      end
      slots()
      qu.say = dec(f[4])
      sv("g_rp_quest_no", q)
      sv("g_rp_quest_giver", tonumber(f[3]) or -1)
      sv("g_rp_quest_state", tonumber(f[2]) or 1)
      run_script("remote_player_quest_restore")
      slots()                                    -- starting it set some of them again
      n = n + 1
    elseif kind == "g" then
      for _, name in ipairs(GLOBALS) do
        if name == f[1] then
          sv(name, tonumber(f[2]) or 0)
        end
      end
      if COUNTED[f[1]] then
        qu.counted = qu.counted or {}
        qu.counted[f[1]] = tonumber(f[2]) or 0
      end
    elseif kind == "p" and #f == 9 and tonumber(f[2]) and tonumber(f[2]) >= 0 then
      sv("g_rp_nq_tpl", tonumber(f[2]))
      sv("g_rp_nq_x", tonumber(f[3]) or 0)
      sv("g_rp_nq_y", tonumber(f[4]) or 0)
      sv("g_rp_nq_fac", tonumber(f[8]) or 0)
      sv("g_rp_nq_type", 0)
      run_script("remote_player_npc_proxy_spawn")
      local p = game.reg[0]
      if p and p > 0 then
        sv("g_rp_nq_party", p)
        run_script("remote_player_npc_keep_party")
        lord_apply_stacks(p, f[5])
        made[f[1]], objects[p] = p, { tonumber(f[6]) or 0, f[7], f[9] }
      end
    end
  end
  for name, v in pairs(qu.counted or {}) do      -- the quest's slots say which template
    sv(name, v + (lhs(COUNTED[name], trouble_template()) or 0))
  end
  qu.counted = nil
  for p, o in pairs(objects) do
    local target = o[2]:match("^p(%d+)$")
    target = target and made[target] or tonumber(o[2]) or -1
    pcall(game.party_set_ai_behavior, p, o[1])
    if target >= 0 then
      pcall(game.party_set_ai_object, p, target)
    end
    pcall(game.party_get_position, pstate.POS, p)
    pcall(game.party_set_ai_target_position, p, pstate.POS)
    pcall(game.party_set_flags, p, PF_DEFAULT, 0)
    for who in o[3]:gmatch("[^+]+") do
      local q = who:match("^q(%d+)$")
      if q then
        pcall(game.quest_set_slot, tonumber(q), S_PARTY, p)
      elseif who == "looters" then
        pcall(game.party_set_flags, p, PF_QUEST, 1)
        pcall(game.party_set_ai_patrol_radius, p, 2)
      else
        for _, name in ipairs(PARTY_GLOBALS) do
          if name == who then
            sv(name, p)
          end
        end
      end
    end
  end
  return n
end

link_on("QRESTORE", function(data)
  if not qu.done then
    qu.pending = tostring(data or "-")
  end
end)

-- The parties of the shared world arrive a moment after the quests do.
function qu.find()
  for q, nid in pairs(qu.wanted) do
    local p = nq.pid_of[nid]
    if p then
      pcall(game.quest_set_slot, q, S_PARTY, p)
      qu.wanted[q] = nil
    elseif now_ms() - qu.wanted_at > FIND_MS then
      qu.wanted[q] = nil
      nc.call("abort_quest", q, 0)
      pcall(game.display_message, "[WoR] The party one of your quests was about is gone. The quest is over.")
    end
  end
end

-- A battle won on the server never sees the menu that ends this quest.
function qu.won(p)
  if p and state_of(TRACK_DOWN) == 1 and not qu.wanted[TRACK_DOWN] and qslot(TRACK_DOWN, S_PARTY) == p then
    nc.call("succeed_quest", TRACK_DOWN)
  end
end

-- On the map only: a quest that is being talked about is not whole yet.
function qu.tick()
  if (_G.wor_is_host and _G.wor_is_host()) or not pstate.done or not npc.ready then
    return
  end
  if not qu.done then
    if qu.pending then
      local n = qu.apply(qu.pending)
      qu.done, qu.pending = true, nil
      status("quests put back: " .. n)
      if n > 0 then
        pcall(game.display_message, "[WoR] Your " .. n .. (n == 1 and " quest was" or " quests were") .. " restored from the server.")
      end
    end
    return
  end
  qu.find()
  local t = now_ms()
  if t - (qu.at or -SAVE_MS) >= SAVE_MS then
    qu.at = t
    local s = qu.read()
    if s ~= qu.told then
      qu.told = s
      link_send_event("QST", s)
    end
  end
  local freed = gv("g_rp_freed_lord", 0)
  if freed > 0 then
    sv("g_rp_freed_lord", 0)
    link_send_event("FREE", freed .. "," .. gv("g_rp_freed_at", 0))
  end
end
end)()

-- World owner: "tid,center" -- a player got this lord out of that prison.
link_on("FREE", function(data)
  local tid, at = tostring(data or ""):match("^(%d+),(%d+)$")
  tid, at = tonumber(tid), tonumber(at)
  if not tid or not npc.mine or lhs("troop_get_slot", tid, S_TROOP_PRISONER_OF) ~= at then
    status("freeing lord " .. tostring(tid) .. " ignored")
    return
  end
  pcall(game.party_remove_prisoners, at, tid, 1)
  if not nc.call("remove_troop_from_prison", tid) then
    pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, -1)
  end
  status("lord " .. tid .. " freed from the prison of " .. at)
end)
