-- ---- What the player has made of himself (the last two fields of PSAVE) ----
-- Honour, relations with towns and people, enterprises, marriage, his court and
-- the books he has read are notes of his own game, which starts from nothing
-- each time. They travel with his state (player.lua) and are put back with it:
--   w<week>   g<name>,<v>   c<place>,<slot>=<v>,...   t<person>,<slot>=<v>,...   b<book>,<slot>=<v>,...
-- joined by ";", and his boxes: "<whose>,<gold>,<slot>:<item>:<modifier>:<amount>/...;..."
_G.wor_deeds = {};
(function()
local de = _G.wor_deeds
local WEEK, LATE = 168, 24
local PLACE_LO, TOWN_HI, PLACE_HI = 22, 43, 201
local S_RELATION, S_LORD, S_ENTERPRISE = 26, 7, 137
local ENTERPRISE, INCOME = { 137, 138, 139 }, { 47, 48 }     -- what it makes, where that goes, days to build; rents, tariffs
local COMP_LO, COMP_HI, PEOPLE_HI = 239, 254, 891
local S_SPOUSE, S_BETROTHED = 30, 34
local MINE = { 13, S_SPOUSE, S_BETROTHED, 494, 495 }         -- banner, wife or husband, promised to, court
local PERSON = { 5, 38, 40 }                                 -- met and courted, may visit his daughter, tournament won for her
-- A companion's quarrels, complaints and stories: whatever is no longer as a
-- new game has it. Not his price, which the world has for everybody.
local STORY_LO, STORY_HI, S_PRICE = 60, 149, 141
local BOOK_LO, BOOK_HI, BOOK = 81, 87, { 2, 3 }              -- how far, read
local CHEST, WORKSHOP = 921, 893                             -- trp_household_possessions, trp_town_1_master_craftsman
local GLOBALS = { "player_honor", "player_right_to_rule", "g_player_court", "g_player_minister", "g_player_chamberlain",
  "g_player_chancellor", "g_player_constable", "g_player_debt_to_party_members", "g_player_reading_book",
  "players_oath_renounced_against_kingdom", "players_oath_renounced_begin_time", "players_oath_renounced_given_center",
  "players_oath_renounced_terms_state", "allegoric_poem_recitations", "comic_poem_recitations", "heroic_poem_recitations",
  "mystic_poem_recitations", "tragic_poem_recitations" }

local function pslot(p, s)
  return lhs("party_get_slot", p, s) or 0
end

local function tslot(t, s)
  return lhs("troop_get_slot", t, s) or 0
end

-- What a game that has just begun says: only what is different is a deed.
local function fresh()
  if de.was then
    return
  end
  de.was = { g = {}, mine = {} }
  for _, name in ipairs(GLOBALS) do
    de.was.g[name] = gv(name, 0)
  end
  for t = COMP_LO, PEOPLE_HI do
    local row = {}
    for _, s in ipairs(PERSON) do
      row[s] = tslot(t, s)
    end
    for s = STORY_LO, t <= COMP_HI and STORY_HI or 0 do
      row[s] = tslot(t, s)
    end
    de.was[t] = row
  end
  for _, s in ipairs(MINE) do
    de.was.mine[s] = tslot(0, s)
  end
end

local function entry(out, head, row)
  if #row > 0 then
    out[#out + 1] = head .. "," .. table.concat(row, ",")
  end
end

local function lords()
  local out = {}
  for i = 1, #npc.lords do
    out[npc.lords[i]] = true
  end
  return out
end

function de.read()
  fresh()
  local out = { "w" .. (pstate.week or 0) }
  for _, name in ipairs(GLOBALS) do
    local v = gv(name, 0)
    if v ~= de.was.g[name] then
      out[#out + 1] = "g" .. name .. "," .. v
    end
  end
  for c = PLACE_LO, PLACE_HI do
    local e = {}
    local function put(s)
      local v = pslot(c, s)
      if v ~= 0 then
        e[#e + 1] = s .. "=" .. v
      end
    end
    put(S_RELATION)
    if c <= TOWN_HI and pslot(c, S_ENTERPRISE) > 0 then
      for _, s in ipairs(ENTERPRISE) do
        put(s)
      end
    end
    if lhs("party_get_slot", c, S_LORD) == 0 then
      for _, s in ipairs(INCOME) do
        put(s)
      end
    end
    entry(out, "c" .. c, e)
  end
  local e = {}
  for _, s in ipairs(MINE) do
    if tslot(0, s) ~= de.was.mine[s] then
      e[#e + 1] = s .. "=" .. tslot(0, s)
    end
  end
  entry(out, "t0", e)
  local is_lord = lords()
  for t = COMP_LO, PEOPLE_HI do
    e = {}
    for _, s in ipairs(PERSON) do
      if tslot(t, s) ~= de.was[t][s] then
        e[#e + 1] = s .. "=" .. tslot(t, s)
      end
    end
    if t <= COMP_HI then
      for s = STORY_LO, STORY_HI do
        if s ~= S_PRICE and tslot(t, s) ~= de.was[t][s] then
          e[#e + 1] = s .. "=" .. tslot(t, s)
        end
      end
    end
    if not is_lord[t] and tslot(t, pstate.S_REL) ~= 0 then      -- the lords' are a field of their own
      e[#e + 1] = pstate.S_REL .. "=" .. tslot(t, pstate.S_REL)
    end
    entry(out, "t" .. t, e)
  end
  for b = BOOK_LO, BOOK_HI do
    e = {}
    for _, s in ipairs(BOOK) do
      local v = lhs("item_get_slot", b, s) or 0
      if v ~= 0 then
        e[#e + 1] = s .. "=" .. v
      end
    end
    entry(out, "b" .. b, e)
  end
  return table.concat(out, ";")
end

-- The chest at his court, and the store of each of his enterprises.
local function boxes()
  local list = { CHEST }
  for c = PLACE_LO, TOWN_HI do
    if pslot(c, S_ENTERPRISE) > 0 then
      list[#list + 1] = WORKSHOP + c - PLACE_LO
    end
  end
  return list
end

function de.read_boxes()
  local out = {}
  for _, t in ipairs(boxes()) do
    local gold, things = t == CHEST and lhs("store_troop_gold", t) or 0, pstate.inv_str(t)
    if gold > 0 or things ~= "-" then
      out[#out + 1] = t .. "," .. gold .. "," .. things
    end
  end
  return #out > 0 and table.concat(out, ";") or "-"
end

-- He is married to, or promised to, this person: both sides say so.
local function tie(s)
  local who = tslot(0, s)
  if who < COMP_LO or who > PEOPLE_HI then
    return
  end
  pcall(game.troop_set_slot, who, s, 0)
  if s == S_SPOUSE then
    pcall(game.troop_set_slot, who, S_BETROTHED, -1)
    pcall(game.troop_set_faction, who, gv("players_kingdom", 0))
  end
end

local function known(name)
  for _, n in ipairs(GLOBALS) do
    if n == name then
      return true
    end
  end
  return false
end

function de.apply(data)
  fresh()
  local want = { c = {}, t = {}, b = {} }
  for e in tostring(data or ""):gmatch("[^;]+") do
    local kind, id, rest = e:sub(1, 1), e:match("^.([%w_]+),?(.*)$")
    if kind == "w" then
      pstate.week = tonumber(id)
    elseif kind == "g" and known(id) then
      want[id] = tonumber(rest)
    elseif want[kind] and tonumber(id) then
      local row = {}
      for s, v in rest:gmatch("(%d+)=(-?%d+)") do
        row[tonumber(s)] = tonumber(v)
      end
      want[kind][tonumber(id)] = row
    end
  end
  for _, name in ipairs(GLOBALS) do
    sv(name, want[name] or de.was.g[name])
  end
  -- What is not named is as in a new game: this may also be a step back (PFIX).
  local function put(op, now, id, s, v)
    if now ~= v then
      pcall(op, id, s, v)
    end
  end
  for c = PLACE_LO, PLACE_HI do
    local row = want.c[c] or {}
    put(game.party_set_slot, pslot(c, S_RELATION), c, S_RELATION, row[S_RELATION] or 0)
    for _, s in ipairs(c <= TOWN_HI and ENTERPRISE or {}) do
      put(game.party_set_slot, pslot(c, s), c, s, row[s] or 0)
    end
    for _, s in ipairs(INCOME) do              -- the server may not have said yet that the place is his
      if row[s] or lhs("party_get_slot", c, S_LORD) == 0 then
        pcall(game.party_set_slot, c, s, row[s] or 0)
      end
    end
  end
  for _, s in ipairs(MINE) do
    put(game.troop_set_slot, tslot(0, s), 0, s, (want.t[0] or {})[s] or de.was.mine[s])
  end
  local is_lord = lords()
  for t = COMP_LO, PEOPLE_HI do
    local row = want.t[t] or {}
    for _, s in ipairs(PERSON) do
      put(game.troop_set_slot, tslot(t, s), t, s, row[s] or de.was[t][s])
    end
    if t <= COMP_HI then
      for s = STORY_LO, STORY_HI do
        if s ~= S_PRICE then
          put(game.troop_set_slot, tslot(t, s), t, s, row[s] or de.was[t][s])
        end
      end
    end
    if not is_lord[t] then
      put(game.troop_set_slot, tslot(t, pstate.S_REL), t, pstate.S_REL, row[pstate.S_REL] or 0)
    end
  end
  for b = BOOK_LO, BOOK_HI do
    for _, s in ipairs(BOOK) do
      put(game.item_set_slot, lhs("item_get_slot", b, s) or 0, b, s, (want.b[b] or {})[s] or 0)
    end
  end
  tie(S_SPOUSE)
  tie(S_BETROTHED)
end

function de.apply_boxes(data)
  local want = {}
  for t, gold, things in tostring(data or ""):gmatch("(%d+),(%d+),([%d:/%-]+)") do
    want[tonumber(t)] = { tonumber(gold), things }
  end
  for _, t in ipairs(boxes()) do
    local w = want[t] or { 0, "-" }
    pstate.set_gold(t, w[1])
    pstate.set_inv(t, w[2])
  end
end

-- The end of a week: wages, enterprises, the income of his land, his people at
-- court. The game does it in a window that would hold the map, so the module
-- has the same account without the window (script_remote_player_week_account).
function de.account(week)
  local before = gv("g_player_debt_to_party_members", 0)
  sv("g_rp_week_net", 0)
  run_script("remote_player_week_account")
  local net, debt, gone = gv("g_rp_week_net", 0), gv("g_player_debt_to_party_members", 0), gv("g_rp_week_gone", 0)
  if before > 0 then
    net = net + before                         -- what this week has brought, without the old debt
  end
  status(string.format("week %d: account %d, debt %d, %d men gone", week, net, debt, gone))
  if net ~= 0 then
    pcall(game.display_message, string.format("[WoR] The week is over. Your account: %s%d denars. (Reports, weekly budget)",
      net > 0 and "+" or "", net), net > 0 and 0xFF66FF66 or 0xFFFFCC66)
  end
  if debt > 0 then
    pcall(game.display_message, "[WoR] You could not pay everybody. You owe your people " .. debt .. " denars.", 0xFFFF6666)
  end
  if gone > 0 then
    pcall(game.display_message, "[WoR] " .. gone .. " of your men do not believe any more that you will pay them, and have left.", 0xFFFF6666)
  end
end

-- By the world's calendar. Who was away when the week ended has his account
-- when he is back: one, however long he was gone.
function de.calendar()
  local hours = lhs("store_current_hours") or 0
  if link.world_hours and hours < link.world_hours - LATE then
    return                                     -- this game has not caught up with the world yet
  end
  local week = math.floor(hours / WEEK)
  sv("g_next_pay_time", (week + 1) * WEEK)
  if pstate.week and pstate.week > 0 and week > pstate.week then
    if week == pstate.week + 1 then
      pstate.fade()
    end
    de.account(week)
  end
  pstate.week = week
end
end)()
