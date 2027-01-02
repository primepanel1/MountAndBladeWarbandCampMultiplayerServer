-- ---- Kingdoms the players found (server: kingdom.py) ----
-- "KGT" names them all. Each has a faction here (fac_rp_kingdom_1 ..); the world
-- host gives the land of the members to it and sets it against its enemies,
-- the kingdoms' own rules do the rest. The menu (rp_kingdom) shows what
-- wor_king_text and wor_king_row say.
_G.wor_king = {};
(function()
local kg, sg = _G.wor_king, _G.wor_siege
local LANDS, FIRST, MOST, ROWS = 37, 38, 4, 10
local KING_LO, KING_HI, PLAYER = 15, 20, 13
local HATED, DAY, DUE_MS = -40, 24, 30000
local COLORS = { { "Red", 0xCC3333 }, { "Blue", 0x3366DD }, { "Green", 0x339944 }, { "Gold", 0xDDAA22 },
  { "Purple", 0x8844BB }, { "Orange", 0xEE7722 }, { "White", 0xEEEEEE }, { "Black", 0x555555 } }
local FRIENDS = { 34, 36, 37 }               -- other players' parties and their land
local KNIGHT_LO, KNIGHT_HI = 261, 380        -- the lords who can be won over
local LORD_RANGE = 15000
local S_BANNER, FIRST_BANNER, BANNERS = 13, 252, 151     -- slot_troop_banner_scene_prop, spr_banner_a
kg.lords = {}                                -- lord who changed sides -> his faction
kg.version, kg.all, kg.of, kg.invited, kg.due, kg.at, kg.due_at = 0, {}, {}, {}, 0, 0, 0
kg.page, kg.rows, kg.named = "main", {}, {}
kg.banners = {}                              -- player -> his king's or his own, if one was chosen

local function me()
  return link.me or gv("g_rp_local_slot", -1)
end

local function who(slot)
  return slot == me() and "You" or oth.name(slot)
end

local function relation(a, b)
  return lhs("store_relation", a, b) or 0
end

local function relate(a, b, v)
  if relation(a, b) ~= v then
    pcall(game.set_relation, a, b, v)
  end
end

local function faction_name(f)
  pcall(game.str_store_faction_name, 1, f)
  local name = tostring(game.sreg[1] or "")
  return name ~= "" and name or ("kingdom " .. f)
end

function kg.mine()
  return kg.all[kg.of[me()] or -1]
end

-- The faction a player's land belongs to.
function kg.faction(slot)
  return kg.of[slot] and FIRST + kg.of[slot] or LANDS
end

function kg.is_ours(f)
  return f ~= nil and f >= LANDS and f < FIRST + MOST
end

-- The banner over a player and his land: his king's, or his own. Who has not
-- chosen one in the game's window has the one of his number.
function kg.banner(slot)
  local king = kg.of[slot] and kg.all[kg.of[slot]].king or slot
  if king == me() and not npc.mine then
    local own = (lhs("troop_get_slot", 0, S_BANNER) or 0) - FIRST_BANNER
    if own >= 0 and own < BANNERS then
      return own
    end
  end
  return kg.banners[slot] or king
end

local function pairs_of(text)
  local out = {}
  for a, b in tostring(text):gmatch("(%d+)%.(%d+)") do
    out[tonumber(a)] = tonumber(b)
  end
  return out
end

link_on("KGT", function(data)
  local version, _hour, all, invited, due, lords, banners =
    tostring(data or ""):match("^(%d+)|(%d+)|([^|]*)|([%d,]*)|(%d+)|?([%d%.,]*)|?([%d%.,]*)$")
  version = tonumber(version or "")
  if not version or version < kg.version then
    return
  end
  local before = kg.mine()
  kg.version, kg.all, kg.of, kg.invited, kg.due = version, {}, {}, {}, tonumber(due)
  kg.lords, kg.banners = pairs_of(lords), pairs_of(banners)
  for row in all:gmatch("[^;]+") do
    local k, color, king, members, treasury, tax, wars, truces, offers, heir, name =
      row:match("^(%d+):(%d+):(%d+):([%d,]+):(%d+):(%d+):([%d%.,]*):([%d%.,]*):([%d%.,]*):(%-?%d+):(.+)$")
    if k then
      local v = { color = tonumber(color), king = tonumber(king), members = {}, treasury = tonumber(treasury),
        tax = tonumber(tax), wars = pairs_of(wars), truces = pairs_of(truces), offers = pairs_of(offers),
        heir = tonumber(heir), name = name }
      for s in members:gmatch("%d+") do
        v.members[#v.members + 1] = tonumber(s)
        kg.of[tonumber(s)] = tonumber(k)
      end
      kg.all[tonumber(k)] = v
    end
  end
  for k in invited:gmatch("%d+") do
    kg.invited[#kg.invited + 1] = tonumber(k)
  end
  -- Peace: nobody holds the war against him any more.
  local now = kg.mine()
  if before and now and not npc.mine then
    for f in pairs(before.wars) do
      if f <= KING_HI and not now.wars[f] and relation(f, PLAYER) < 0 then
        nc.call("set_player_relation_with_faction", f, 0)
      end
    end
  end
  kg.at, sg.at = -1e9, -1e9
end)

-- ---- lords of the game who serve a kingdom ----
local function lord_name(t)
  pcall(game.str_store_troop_name, 1, t)
  return tostring(game.sreg[1] or ("lord " .. t))
end

link_on("KLORD", function(data)
  local what, t, name = tostring(data or ""):match("^(%a+)|(%d+)|(.+)$")
  local text = ({ yes = "%s now serves %s.", no = "%s does not want to serve %s.",
    left = "The treasury is empty: %s has left %s.", sent = "%s has been sent away from %s." })[what]
  if text then
    pcall(game.display_message, "[WoR] " .. text:format(lord_name(tonumber(t)), name), what == "yes" and 0xFF66FFCC or 0xFFFFFFAA)
  end
end)

-- The world host: he changes sides, without the land he had from his king.
local TOWN_LORD, ORIGINAL, CENTERS = 7, 14, { 22, 201 }
local function move_lord(t, f)
  for c = CENTERS[1], CENTERS[2] do
    if lhs("party_get_slot", c, TOWN_LORD) == t and lhs("store_faction_of_party", c) ~= f then
      pcall(game.party_set_slot, c, TOWN_LORD, -1)
    end
  end
  nc.call("change_troop_faction", t, f)
  status("lord " .. t .. " now belongs to faction " .. f)
end

function kg.host_lords()
  for t = KNIGHT_LO, KNIGHT_HI do
    local now, want = lhs("store_troop_faction", t) or -1, kg.lords[t]
    if not want and now >= FIRST and now < FIRST + MOST and kg.version > 0 then
      want = lhs("troop_get_slot", t, ORIGINAL)          -- nobody pays him any more
    end
    if want and want > 0 and now > 0 and now ~= want then
      move_lord(t, want)
    end
  end
end

-- ---- the map ----
function kg.show()
  for k = 0, MOST - 1 do
    local v, f = kg.all[k], FIRST + k
    for _, s in ipairs({ 8, 11 }) do         -- marshal and leader: 0 would be this game's own player
      if lhs("faction_get_slot", f, s) ~= -1 then
        pcall(game.faction_set_slot, f, s, -1)
      end
    end
    if v then
      local mark = v.name .. v.color
      if kg.named[k] ~= mark then
        kg.named[k] = mark
        pcall(game.faction_set_name, f, v.name)
        pcall(game.faction_set_color, f, (COLORS[v.color + 1] or COLORS[1])[2])
      end
    end
    for n = KING_LO, KING_HI do
      relate(f, n, v and v.wars[n] and HATED or 0)
    end
    for n = f + 1, FIRST + MOST - 1 do
      relate(f, n, v and v.wars[n] and HATED or 0)
    end
    for _, o in ipairs(FRIENDS) do
      relate(f, o, 100)
    end
    if not npc.mine then
      local own = kg.mine()
      relate(f, PLAYER, v and own == v and 100 or (own and own.wars[f] and HATED or 0))
    end
  end
  local own = kg.mine()
  if own and not npc.mine then
    for f in pairs(own.wars) do
      if f <= KING_HI and relation(f, PLAYER) > HATED then
        nc.call("set_player_relation_with_faction", f, HATED)
      end
    end
  end
end

-- The world host: every place shows the faction of its owner.
function kg.host_tick()
  for c, o in pairs(sg.owners) do
    local now, want = lhs("store_faction_of_party", c) or -1, kg.faction(o.slot)
    if kg.is_ours(now) and now ~= want then
      pcall(game.party_set_faction, c, want)
      status("center " .. c .. " now belongs to faction " .. want)
    end
  end
end

-- ---- how he stands with the kingdoms of the game ----
-- "relation,.. of kingdom 1 to 6|kingdom he serves|by oath|contract until day"
function kg.stand()
  local r = {}
  for f = KING_LO, KING_HI do
    r[#r + 1] = relation(f, PLAYER)
  end
  return string.format("%s|%d|%d|%d", table.concat(r, ","), gv("players_kingdom", 0) or 0,
    gv("player_has_homage", 0) or 0, gv("mercenary_service_next_renew_day", 0) or 0)
end

link_on("STAND", function(data)
  kg.stood = tostring(data or "")
end)

local function stand_tick(t)
  if not kg.stood or not npc.ready then
    return
  end
  if not kg.stand_done then
    kg.stand_done = true
    local rel, serves, oath, day = kg.stood:match("^([%-%d,]+)|(%d+)|(%d+)|(%-?%d+)$")
    if rel then
      serves = tonumber(serves)
      if serves >= KING_LO and serves <= KING_HI and gv("players_kingdom", 0) ~= serves then
        nc.call("player_join_faction", serves)
      end
      sv("player_has_homage", tonumber(oath))
      sv("mercenary_service_next_renew_day", tonumber(day))
      local f = KING_LO
      for v in rel:gmatch("%-?%d+") do
        if relation(f, PLAYER) ~= tonumber(v) then
          nc.call("set_player_relation_with_faction", f, tonumber(v))
        end
        f = f + 1
      end
      status("standing restored " .. kg.stood)
    end
    kg.told = kg.stand()
  elseif t - (kg.stand_at or 0) >= 5000 then
    kg.stand_at = t
    local now = kg.stand()
    if now ~= kg.told then
      kg.told = now
      link_send_event("STAND", now)
    end
  end
end

-- ---- money ----
-- The server needs his state as it is now, like in a trade.
function kg.money(what, gold)
  if not pstate.done or pstate.fix or not npc.ready then
    return false
  end
  local state = pstate.read()
  pstate.last = state
  kg.paying = now_ms()                       -- the new state is not from a trade
  link_send_event("KING", what .. "|" .. (gold and gold .. "|" or "") .. state)
  return true
end

function kg.map_tick()
  local t = now_ms()
  if t - kg.at >= 1000 then
    kg.at = t
    if npc.mine then
      kg.host_tick()
      kg.host_lords()
    end
    kg.show()
  end
  if npc.mine then
    return
  end
  stand_tick(t)
  if kg.ask then
    local ask = kg.ask
    kg.ask = nil
    _G.wor_social.prompt(ask.title, ask.fn)
  end
  if kg.due > 0 and t - kg.due_at >= DUE_MS and (lhs("store_troop_gold", 0) or 0) > 0 then
    if kg.money("due") then
      kg.due_at = t
    end
  end
end

function kg.run()
  local ok, err = pcall(kg.map_tick)
  if not ok and not kg.err_logged then
    kg.err_logged = true
    status("kingdom ERROR " .. tostring(err))
  end
end

-- ---- the menu ----
-- A page returns its text and adds rows: row(text, page or function). A
-- function sends something, and the menu closes.
local page = {}

local function row(text, to)
  kg.rows[#kg.rows + 1] = { text, to }
end

local function send(...)
  local data = table.concat({ ... }, "|")
  return function()
    link_send_event("KING", data)
  end
end

local function names(list)
  local out = {}
  for _, s in ipairs(list) do
    out[#out + 1] = who(s)
  end
  return table.concat(out, ", ")
end

-- His banner: the game's own window for it opens when the menu closes.
local function banner_row(text)
  row(text, function()
    sv("g_rp_king_banner", 1)
  end)
end

local function days_left(until_hour)
  return math.max(1, math.ceil((until_hour - link.hour()) / DAY))
end

function page.main()
  local v = kg.mine()
  if not v then
    local text = "You do not belong to a kingdom of the players."
    for _, k in ipairs(kg.invited) do
      local other = kg.all[k]
      if other then
        text = text .. "^^" .. who(other.king) .. " invites you to join " .. other.name .. "."
        row("Join " .. other.name .. ".", send("yes", k))
        row("Decline " .. other.name .. ".", send("no", k))
      end
    end
    for c, o in pairs(sg.owners) do
      if o.slot == me() and sg.walled(c) then
        row("Found a kingdom.", "color")
        banner_row("Choose the banner over your land.")
        break
      end
    end
    if #kg.rows == 0 then
      text = text .. "^^To found one you need a castle or a town of your own. Or let a king invite you."
    end
    return text
  end
  local text = v.name .. "^^King: " .. who(v.king) .. "^Members: " .. names(v.members)
    .. "^Treasury: " .. v.treasury .. " denars^Tax: " .. v.tax .. "% of the income of a member's land"
  for f in pairs(v.wars) do
    text = text .. "^At war with " .. faction_name(f) .. (v.offers[f] and ", who offers peace" or "")
  end
  if kg.due > 0 then
    text = text .. "^You still owe " .. kg.due .. " denars of tax."
  end
  if v.king == me() then
    row("War and peace.", "war")
    row("Invite somebody.", "invite")
    if #v.members > 1 then
      row("Give land to a member.", "land")
      row("The members.", "members")
    end
    row("Lords.", "lords")
    row("Set the tax.", "tax")
    banner_row("Choose the banner of the kingdom.")
    row("Take gold out of the treasury.", "take")
  end
  row("Pay gold into the treasury.", "pay")
  row("Leave the kingdom.", "leave")
  return text
end

function page.lords()
  local own = kg.of[me()] + FIRST
  local n, near = 0, {}
  for t, f in pairs(kg.lords) do
    if f == own then
      n = n + 1
      row("Send " .. lord_name(t) .. " away.", send("unlord", t))
    end
  end
  pcall(game.set_fixed_point_multiplier, 1000)
  for t = KNIGHT_LO, KNIGHT_HI do
    local p, f = npc_party(t), lhs("store_troop_faction", t) or -1
    if p and f >= KING_LO and f <= KING_HI and not kg.lords[t] then
      pcall(game.party_get_position, 6, 0)
      pcall(game.party_get_position, 7, p)
      local d = lhs("get_distance_between_positions", 6, 7) or 1e9
      if d <= LORD_RANGE then
        near[#near + 1] = { d, t, f }
      end
    end
  end
  table.sort(near, function(a, b) return a[1] < b[1] end)
  for _, l in ipairs(near) do
    row("Ask " .. lord_name(l[2]) .. " of " .. faction_name(l[3]) .. ".", send("lord", l[2]))
  end
  return "Lords who serve you ride with their own men, fight your wars and help on your walls. " .. (n == 0 and "You have none."
    or "You have " .. n .. ".")
    .. "^^A lord wants 2000 denars from your treasury when he joins and 300 every week. Is it empty, he goes back."
    .. " He says yes more easily when your kingdom has much land and he has none. You can have two for each castle or town."
    .. (#near == 0 and "^^No lord of another kingdom is close by." or "")
end

function page.color()
  for i, c in ipairs(COLORS) do
    row(c[1] .. ".", function()
      kg.ask = { title = "The name of your kingdom", fn = function(name)
        link_send_event("KING", "found|" .. (i - 1) .. "|" .. name)
      end }
    end)
  end
  return "Choose the colour of your kingdom. After that you write its name."
end

function page.war()
  local v = kg.mine()
  for k = 0, MOST - 1 do                     -- the other players first
    local f, other = FIRST + k, kg.all[k]
    if other and other ~= v then
      if v.wars[f] then
        row((v.offers[f] and "Accept the peace offer of " or "Offer peace to ") .. other.name .. ".", send("peace", f))
      elseif not v.truces[f] then
        row("Declare war on " .. other.name .. " (" .. who(other.king) .. ").", send("war", f))
      end
    end
  end
  for f = KING_LO, KING_HI do
    local name = faction_name(f)
    if v.wars[f] then
      row((v.offers[f] and "Accept the peace offer of " or "Make peace with ") .. name .. ".", send("peace", f))
    elseif not v.truces[f] then
      row("Declare war on " .. name .. ".", send("war", f))
    end
  end
  local text = "You decide about war and peace for all members."
    .. "^^A kingdom only talks about peace some weeks after the war began. It wants gold from your treasury, more for every castle you took."
    .. " Another player's kingdom has peace as soon as its king accepts your offer."
  for f, till in pairs(v.truces) do
    text = text .. "^Peace with " .. faction_name(f) .. " for " .. days_left(till) .. " more days."
  end
  return text
end

function page.invite()
  local slots = {}
  for slot in pairs(oth.by) do
    if not kg.of[slot] then
      slots[#slots + 1] = slot
    end
  end
  table.sort(slots)
  for _, slot in ipairs(slots) do
    row(oth.name(slot) .. ".", send("invite", slot))
  end
  return #slots > 0 and "Whom do you want to invite?" or "There is nobody without a kingdom."
end

function page.members()
  local v = kg.mine()
  for _, s in ipairs(v.members) do
    if s ~= me() then
      if v.heir ~= s then
        row("Make " .. oth.name(s) .. " your heir.", send("heir", s))
      end
      row("Send " .. oth.name(s) .. " away.", send("kick", s))
    end
  end
  return "Your heir becomes king when you leave. Who is sent away gives back the land he has from you."
    .. (v.heir >= 0 and "^^Your heir is " .. oth.name(v.heir) .. "." or "")
end

function page.land()
  local list = {}
  for c, o in pairs(sg.owners) do
    if o.slot == me() and sg.walled(c) then
      list[#list + 1] = c
    end
  end
  table.sort(list)
  for _, c in ipairs(list) do
    row(sg.place(c) .. ".", function()
      kg.gift, kg.page = c, "gift"
      return "stay"
    end)
  end
  return #list > 0 and "Which of your places do you want to give away? Its villages and its garrison go with it."
    or "You have no castle or town to give away."
end

function page.gift()
  for _, s in ipairs(kg.mine().members) do
    if s ~= me() then
      row(oth.name(s) .. ".", send("give", kg.gift, s))
    end
  end
  return "Who shall have " .. sg.place(kg.gift) .. "?"
end

function page.tax()
  for _, tax in ipairs({ 0, 10, 20, 30, 40, 50 }) do
    if tax ~= kg.mine().tax then
      row(tax .. "%.", send("tax", tax))
    end
  end
  return "How much of their land's weekly income shall the members pay into the treasury? Now it is " .. kg.mine().tax .. "%."
end

local function amounts(what, most)
  for _, n in ipairs({ 100, 500, 1000, 5000, 10000, 50000 }) do
    if n < most then
      row(n .. " denars.", function() kg.money(what, n) end)
    end
  end
  if most > 0 then
    row("All: " .. most .. " denars.", function() kg.money(what, most) end)
  end
end

function page.pay()
  amounts("pay", lhs("store_troop_gold", 0) or 0)
  return "The treasury has " .. kg.mine().treasury .. " denars. How much do you want to pay?"
end

function page.take()
  amounts("take", kg.mine().treasury)
  return "The treasury has " .. kg.mine().treasury .. " denars. How much do you want to take?"
end

function page.leave()
  row("Yes, leave " .. kg.mine().name .. ".", send("leave"))
  return "Do you really want to leave? You keep the land you took yourself. What the king gave you goes back to him."
end

_G.wor_king_open = function()
  kg.page, kg.from = "main", 0
end

_G.wor_king_text = function()
  if kg.page ~= "main" and kg.page ~= "color" and not kg.mine() then
    kg.page = "main"
  end
  kg.rows = {}
  local text = page[kg.page]()
  row(kg.page == "main" and "Back." or "Go back.", function()
    if kg.page ~= "main" then
      kg.page, kg.from = "main", 0
      return "stay"
    end
  end)
  -- more rows than the menu has: leaf through them
  local from = kg.from or 0
  if #kg.rows > ROWS then
    local cut = {}
    for i = from + 1, math.min(from + ROWS - 1, #kg.rows) do
      cut[#cut + 1] = kg.rows[i]
    end
    local next_from = from + ROWS - 1 < #kg.rows and from + ROWS - 1 or 0
    cut[#cut + 1] = { "More ...", function()
      kg.from = next_from
      return "stay"
    end }
    kg.rows = cut
  end
  sv("g_rp_king_rows", #kg.rows)
  return text
end

_G.wor_king_row = function(i)
  local r = kg.rows[tonumber(i) + 1]
  return r and r[1] or " "
end

_G.wor_king_pick = function(i)
  local r, stay = kg.rows[tonumber(i) + 1], false
  if r and type(r[2]) == "string" then
    kg.page, kg.from, stay = r[2], 0, true
  elseif r then
    stay = r[2]() == "stay"
  end
  sv("g_rp_king_stay", stay and 1 or 0)
end

-- Tests: "" the state, "ask" the window for the name, "do|<order>" as if the menu sent it, "menu" the page now, "pick|<row>"
function kg.command(a, b)
  if a == "ask" then
    kg.ask = { title = "The name of your kingdom", fn = function(name) status("name " .. name) end }
    return "opens"
  elseif a == "do" then
    b = tostring(b):gsub(",", "|")
    local what, gold = b:match("^(%a+)|?(%d*)")
    if what == "pay" or what == "take" then
      return tostring(kg.money(what, tonumber(gold)))
    end
    link_send_event("KING", b)
    return "sent " .. b
  elseif a == "lords" then
    local out = {}
    for t, f in pairs(kg.lords) do
      local p = npc_party(t)
      out[#out + 1] = string.format("%d want=%d is=%s party=%s of=%s size=%s kind=%s", t, f, tostring(lhs("store_troop_faction", t)),
        tostring(p), tostring(p and lhs("store_faction_of_party", p)), tostring(p and lhs("party_get_num_companions", p)),
        tostring(lhs("troop_get_slot", t, 2)))
    end
    return #out > 0 and table.concat(out, "\n") or "none"
  elseif a == "pick" then
    _G.wor_king_pick(tonumber(b))
    a = "menu"
  end
  if a == "menu" then
    local out = { _G.wor_king_text() }
    for i, r in ipairs(kg.rows) do
      out[#out + 1] = (i - 1) .. " " .. r[1]
    end
    return table.concat(out, "\n")
  end
  local out = { "version " .. kg.version .. " due " .. kg.due .. " invited " .. table.concat(kg.invited, ",") .. " stand " .. kg.stand() }
  for k, v in pairs(kg.all) do
    local r = {}
    for f = KING_LO, KING_HI do
      r[#r + 1] = relation(FIRST + k, f)
    end
    out[#out + 1] = string.format("K %d %d %s %d %d %s %s", k, v.king, table.concat(v.members, ","), v.treasury, v.tax,
      table.concat(r, ","), v.name)
  end
  return table.concat(out, "\n")
end
end)()
