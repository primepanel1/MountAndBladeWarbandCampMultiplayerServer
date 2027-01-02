-- ---- Taverns, companions and tournaments (NT|epoch|age|town,...;k<troop>,town) ----
-- The world owner rolls who is where. What the players did with it comes from
-- the server for each of them (event TAV, towns.py): mercenaries that are gone,
-- whose companion somebody is, tournaments this player has been in.
_G.wor_nt = {};
(function()
local nt = _G.wor_nt
local TOWN_LO, TOWN_HI = 22, 43
local COMP_LO, COMP_HI = 239, 254
local GUESTS = { 940, 942 }                  -- drunk, fight promoter: local once they have moved
local COPIED = { 446, 95, 96, 97, 98, 99, 443, 156 }     -- after town, roll; the count goes third
local S_ROLL, S_COUNT, S_LEFT, S_PLAYED = 1013, 1014, 447, 1015
local S_OCC, S_CENTER, S_PRICE = 2, 12, 141
local MINE = 5                               -- slot 2 of a troop: the player's companion
local REPLAY_MS = 5000
nt.rows, nt.home, nt.guest = {}, {}, {}      -- town rows; where the world has each companion and guest
nt.taken, nt.owner, nt.played = {}, {}, {}
nt.version, nt.applied, nt.at = 0, 0, 0

local function pslot(p, s)
  return lhs("party_get_slot", p, s) or 0
end

local function tslot(t, s)
  return lhs("troop_get_slot", t, s) or 0
end

local function set(p, s, v)
  if pslot(p, s) ~= v then
    pcall(game.party_set_slot, p, s, v)
  end
end

local function tset(t, s, v)
  if tslot(t, s) ~= v then
    pcall(game.troop_set_slot, t, s, v)
  end
end

-- town,roll,mercenary troop,number,broker,traveller,his faction,bookseller,minstrel,woman,tournament days
function nt.row(c)
  local v = { c, pslot(c, S_ROLL), pslot(c, COPIED[1]), pslot(c, S_COUNT) }
  for i = 2, #COPIED do
    v[#v + 1] = pslot(c, COPIED[i])
  end
  return table.concat(v, ",")
end

function nt.export()
  local parts = {}
  for c = TOWN_LO, TOWN_HI do
    parts[#parts + 1] = nt.row(c)
  end
  for t = COMP_LO, COMP_HI do
    local at = tslot(t, S_CENTER)
    -- hired by a player: where the world had him last
    if at <= 0 and nt.owner[t] then
      at = nt.home[t] or at
    end
    nt.home[t] = at
    parts[#parts + 1] = "k" .. t .. "," .. at
  end
  for _, t in ipairs(GUESTS) do
    parts[#parts + 1] = "k" .. t .. "," .. tslot(t, S_CENTER)
  end
  link.nt_out = "NT|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
end

-- The world's table with what the players did to it.
function nt.show()
  local me = link.me
  for c = TOWN_LO, TOWN_HI do
    local gone = nt.taken[c]
    local n = pslot(c, S_COUNT)
    if gone and gone[1] == pslot(c, S_ROLL) then
      n = math.max(0, n - gone[2])
    end
    if gv("g_rp_hire_town", 0) ~= c and not (nt.asked and nt.asked.town == c) then
      set(c, S_LEFT, n)
    end
    set(c, S_PLAYED, nt.played[c] and 1 or 0)
  end
  if _G.wor_is_host and _G.wor_is_host() then
    return
  end
  for t = COMP_LO, COMP_HI do
    local other = nt.owner[t] and nt.owner[t] ~= me
    local occ = tslot(t, S_OCC)
    if occ == MINE and other then
      nt.let_go(t)
    elseif occ == 0 then
      if other then
        tset(t, S_CENTER, -1)
      elseif nt.home[t] and not nt.owner[t] and tslot(t, 8) <= 0 and tslot(t, 150) == 0 then
        tset(t, S_CENTER, nt.home[t])
      end
    end
  end
end

-- Another player was faster: he leaves again, and the pay comes back.
function nt.let_go(t)
  if (lhs("party_count_companions_of_type", 0, t) or 0) > 0 then
    pcall(game.party_remove_members, 0, t, 1)
  end
  tset(t, S_OCC, 0)
  tset(t, S_CENTER, -1)
  local paid = gv("g_rp_comp_troop", -1) == t and gv("g_rp_comp_paid", 0) or 0
  if paid > 0 then
    pcall(game.troop_add_gold, 0, paid)
    tset(t, S_PRICE, paid)
    sv("g_rp_comp_paid", 0)
  end
  status("companion " .. t .. " belongs to player " .. tostring(nt.owner[t]) .. ", paid back " .. paid)
  pcall(game.display_message, "[WoR] That companion has already joined another player."
    .. (paid > 0 and " You got your " .. paid .. " denars back." or ""), 0xFFFF6666)
end

function nt.apply()
  local t = now_ms()
  if link.nt_in_new then
    link.nt_in_new = false
    nt.rows = {}
    for row in ((link.nt_in or ""):match("^NT|%-?%d+|%-?%d+|(.*)$") or ""):gmatch("[^;]+") do
      local who, at = row:match("^k(%d+),(-?%d+)$")
      if who then
        who, at = tonumber(who), tonumber(at)
        if who >= COMP_LO and who <= COMP_HI then
          nt.home[who] = at
          if npc.mine and tslot(who, S_OCC) == 0 then
            tset(who, S_CENTER, at)
          end
        elseif nt.guest[who] ~= at then
          nt.guest[who] = at
          for _, g in ipairs(GUESTS) do
            if g == who then
              tset(who, S_CENTER, at)
            end
          end
        end
      else
        local v = {}
        for n in row:gmatch("-?%d+") do
          v[#v + 1] = tonumber(n)
        end
        if #v == 3 + #COPIED and v[1] >= TOWN_LO and v[1] <= TOWN_HI then
          nt.rows[#nt.rows + 1] = v
        end
      end
    end
  elseif npc.mine or #nt.rows == 0 or t - nt.at < REPLAY_MS then
    return
  end
  nt.at = t
  nt.applied = nt.applied + 1
  for _, v in ipairs(nt.rows) do
    local c = v[1]
    set(c, S_ROLL, v[2])
    set(c, COPIED[1], v[3])
    set(c, S_COUNT, v[4])
    for i = 2, #COPIED do
      set(c, COPIED[i], v[3 + i])
    end
  end
  nt.show()
end

link_on("TAV", function(data)
  local version, taken, owner, played = tostring(data or ""):match("^(%d+)|([%d:/]*)|([%d:/]*)|([%d/]*)$")
  version = tonumber(version or "")
  if not version or version < nt.version then
    return
  end
  nt.version = version
  nt.taken, nt.owner, nt.played = {}, {}, {}
  for c, roll, n in taken:gmatch("(%d+):(%d+):(%d+)") do
    nt.taken[tonumber(c)] = { tonumber(roll), tonumber(n) }
  end
  for t, s in owner:gmatch("(%d+):(%d+)") do
    nt.owner[tonumber(t)] = tonumber(s)
  end
  for c in played:gmatch("%d+") do
    nt.played[tonumber(c)] = true
  end
  nt.news = true
end)

-- A tournament together with others: who enters it waits for them in the town
-- (arena.py), then all fight in the arena of a battle server.
local function town_name(c)
  pcall(game.str_store_party_name, 1, c)
  return tostring(game.sreg[1] or "")
end

local function arena_say(text, color)
  pcall(game.display_message, "[WoR] " .. text, color or 0xFF66FFCC)
  status("arena: " .. text)
end

link_on("ARENA", function(data)
  local what, town, rest = tostring(data or ""):match("^(%a+)|(%d+)|?(.*)$")
  town = tonumber(town or "")
  if not town then
    return
  end
  if what == "open" then
    local name, sec = rest:match("^(.*)|(%d+)$")
    arena_say(tostring(name) .. " enters the tournament of " .. town_name(town) .. ". Be there within " .. tostring(sec)
      .. " seconds to fight on the same side.")
  elseif what == "in" then
    local names, sec = rest:match("^(.*)|(%d+)$")
    arena_say("Fighting together here: " .. tostring(names) .. ". It begins in " .. tostring(sec)
      .. " seconds, or when all in town have come.")
  elseif what == "alone" then
    arena_say("Nobody else came. You can still join the tournament alone.", 0xFFFFFFAA)
  elseif what == "over" then
    local won, rounds = rest:match("^(%d)|(%d+)$")
    if won ~= "1" then
      arena_say("You are out of the tournament of " .. town_name(town) .. ". Rounds won: " .. tostring(rounds) .. ".", 0xFFFFAAAA)
      return
    end
    -- the prize of the game's own menu town_tournament_won
    nc.call("change_troop_renown", 0, 20)
    nc.call("change_player_relation_with_center", town, 1)
    pcall(game.add_xp_to_troop, 250, 0)
    pcall(game.troop_add_gold, 0, 200)
    arena_say("You have won the tournament of " .. town_name(town) .. "! Your prize: 200 denars, and the crowd knows your name.")
  end
end)

link_on("HIRED", function(data)
  local town, troop, n = tostring(data or ""):match("^(%d+),(%d+),(%d+)$")
  local a = nt.asked
  nt.asked = nil
  if not a or a.town ~= tonumber(town) then
    return
  end
  troop, n = tonumber(troop), tonumber(n)
  if n > 0 then
    pcall(game.troop_remove_gold, 0, math.min(a.cost, lhs("store_troop_gold", 0) or 0))
    pcall(game.party_add_members, 0, troop, n)
    pcall(game.display_message, "[WoR] " .. n .. (n == 1 and " mercenary has" or " mercenaries have") .. " joined you.", 0xFF66FFCC)
  else
    pcall(game.display_message, "[WoR] Another player hired them first. You paid nothing.", 0xFFFF6666)
  end
  status("hired " .. n .. " of troop " .. troop .. " in town " .. town .. " for " .. (n > 0 and a.cost or 0))
  nt.news = true
end)

function nt.mine()
  local list = {}
  for t = COMP_LO, COMP_HI do
    if tslot(t, S_OCC) == MINE then
      list[#list + 1] = t
    end
  end
  return list
end

-- Runs on every screen: men are hired and tournaments begin off the map.
function nt.tick()
  if (_G.wor_is_host and _G.wor_is_host()) or not link.me then
    return
  end
  local town = gv("g_rp_hire_town", 0)
  if town > 0 then
    sv("g_rp_hire_town", 0)
    if link.up then
      nt.asked = { town = town, cost = gv("g_rp_hire_cost", 0) }
      link_send_event("HIRE", town .. "," .. pslot(town, S_ROLL) .. "," .. gv("g_rp_hire_count", 0))
    else
      nt.news = true
      pcall(game.display_message, "[WoR] No connection to the server: they stay here.", 0xFFFF6666)
    end
  end
  town = gv("g_rp_arena_town", 0)
  if town > 0 then
    sv("g_rp_arena_town", 0)
    if link.up then
      link_send_event("ARENA", "enter|" .. town)
    else
      arena_say("No connection to the server.", 0xFFFF6666)
    end
  end
  town = gv("g_rp_tournament_town", 0)
  if town > 0 then
    sv("g_rp_tournament_town", 0)
    if not nt.played[town] then
      nt.played[town] = true
      link_send_event("TOUR", tostring(town))
    end
  end
  if not pstate.done or nt.version == 0 or not _G.wor_quest.done then
    return
  end
  if not nt.back then
    -- One who was away on an errand when the game was closed: he is back.
    nt.back = true
    for t, s in pairs(nt.owner) do
      if s == link.me and t >= COMP_LO and t <= COMP_HI and tslot(t, S_OCC) == 0 then
        nt.join(t)
        pcall(game.party_add_members, 0, t, 1)
        status("companion " .. t .. " is back")
      end
    end
  end
  if nt.news then
    nt.news = false
    nt.show()
  end
  local mine = table.concat(nt.mine(), "/")
  if mine ~= nt.told then
    nt.told = mine
    link_send_event("COMP", mine)
  end
end

-- He is in the player's army (restored from the server) or not any more.
function nt.join(t)
  if t >= COMP_LO and t <= COMP_HI then
    tset(t, S_OCC, MINE)
    tset(t, S_CENTER, -1)
  end
end

function nt.leave(t)
  if t >= COMP_LO and t <= COMP_HI and tslot(t, S_OCC) == MINE then
    tset(t, S_OCC, 0)
  end
end
end)()
