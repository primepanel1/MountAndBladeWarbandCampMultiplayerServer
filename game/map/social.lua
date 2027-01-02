-- ---- Chat, trade and alliances with other players ----
-- The server decides everything here (social.py, trade.py). The menus of the
-- module (remote_player_encounter, remote_player_offer) only say what the
-- player chose; map_tick picks that up. The two windows are our own, drawn
-- like the panel above.
-- (A function of its own: Lua allows 200 local names in one.)
_G.wor_social = {};
(function()
local social = _G.wor_social
social.code = {}            -- player number -> how we stand (slot_party_rp_ally)
social.log = {}             -- the last chat lines: { text, color }
social.asks = {}            -- questions from others that wait for the menu
local SLOT_ALLY = 1012
local ALLIED, HE_ASKED = 3, 2
local KEY_ENTER, KEY_SHIFT, KEY_RSHIFT = 0x1c, 0x2a, 0x36
-- (Pure white would be -1 for the log on the map, which the engine draws black.)
local WHITE, GOLD, GREEN, PINK, GREY = 0xF4F4F4, 0xF5E2B0, 0x88FF66, 0xFFA0E0, 0x9A9A9A
local LOG_MAX, CHAT_ROWS = 60, 13

local function say(text, color)
  pcall(game.display_message, text, 0xFF000000 + (color or 0x66FFCC))
end

local function fields(data)
  local f = {}
  for v in (tostring(data) .. "|"):gmatch("([^|]*)|") do
    f[#f + 1] = v
  end
  return f
end

-- ---- windows ----
-- A window: { id, draw(w), run(w, t), click(w, overlay), closed(w) }.
-- Buttons made with w:button know what they do.
local function shown(w)
  return now_ms() - (w.last_run or -1e9) < 600
end

local function button(w, text, x, y, fn)
  ov_rect(x - 0.075, y, 0.15, 0.04, 0x6B4A16, 0xFF)
  local id = game.create_button_overlay(0, text, TF_CENTER_JUSTIFY)
  game.overlay_set_position(id, ppos(x, y + 0.008))
  game.overlay_set_size(id, ppos(1.1, 1.1))
  game.overlay_set_color(id, GOLD)
  game.overlay_set_hilight_color(id, WHITE)
  w.on[id] = fn
  return id
end

-- Text that can be clicked.
local function link_text(w, text, x, y, fn, size)
  local id = game.create_button_overlay(0, text, TF_LEFT_ALIGN)
  game.overlay_set_position(id, ppos(x, y))
  game.overlay_set_size(id, ppos(size, size))
  game.overlay_set_color(id, 0xE8E8E8)
  game.overlay_set_hilight_color(id, 0xFFD060)
  w.on[id] = fn
  return id
end

-- The screen is 1 wide and 0.75 high.
local function frame(x, y, width, height, title)
  ov_rect(x, y, width, height, 0x000000, 0xD8)
  ov_rect(x, y + height - 0.06, width, 0.06, 0x6B4A16, 0xF0)
  ov_rect(x, y, width, 0.004, 0xC9A04A, 0xFF)
  ov_rect(x, y + height - 0.004, width, 0.004, 0xC9A04A, 0xFF)
  ov_rect(x, y, 0.003, height, 0xC9A04A, 0xFF)
  ov_rect(x + width - 0.003, y, 0.003, height, 0xC9A04A, 0xFF)
  ov_text(title, x + width / 2, y + height - 0.045, TF_CENTER_JUSTIFY, 1.2, GOLD)
end

local function set_text(w, id, text)
  if id and w.texts[id] ~= text then
    w.texts[id] = text
    game.overlay_set_text(id, text)
  end
end

local function open_window(w)
  if shown(w) then
    return "already open"
  end
  if not w.idx then
    w.idx = game.addPrsnt({
      id = w.id,
      flags = { PRSNTF_MANUAL_END_ONLY },
      triggers = {
        [TI_PRSNT_LOAD] = guard(function()
          w.on, w.texts, w.shut = {}, {}, false
          w.last_run = now_ms()
          game.presentation_set_duration(999999)
          w:draw()
        end),
        [TI_PRSNT_RUN] = guard(function()
          local t = now_ms()
          w.last_run = t
          if w.shut or cf("key_clicked", KEY_ESCAPE) then
            w.last_run = -1e9
            game.presentation_set_duration(0)
            social.quiet_until = t + 400     -- the same key press must not open it again
            w:closed()
            return
          end
          w:run(t)
        end),
        [TI_PRSNT_STATE] = guard(function()
          local obj = game.store_trigger_param_1(0)
          if w.changed and w:changed(obj) then
            return
          end
          local fn = w.on and w.on[obj]
          if fn then
            fn()
          end
        end),
      },
    })
  end
  game.start_presentation(w.idx)
  w.last_run = now_ms()
  status("WINDOW " .. w.id .. " open")
  return "open"
end

-- ---- chat ----
local chat = { id = "wor_chat", to = nil, text = "" }
social.chat = chat

function chat.note(text, color)
  local log = social.log
  log[#log + 1] = { os.date("%H:%M") .. "  " .. text, color }
  if #log > LOG_MAX then
    table.remove(log, 1)
  end
  chat.dirty = true
end

function chat.send(to, text)
  text = tostring(text or ""):gsub("[%c]", " "):gsub("^%s+", ""):gsub("%s+$", "")
  if text ~= "" then
    link_send_event("CHAT", (to and tostring(to) or "*") .. "|" .. text:sub(1, 800))
  end
  return text ~= ""
end

function chat:draw()
  frame(0.16, 0.05, 0.68, 0.66, "Chat")
  self.rows = {}
  for i = 1, CHAT_ROWS do
    self.rows[i] = ov_text("", 0.18, 0.61 - (i - 1) * 0.031, TF_LEFT_ALIGN, 0.85, 0xE8E8E8)
  end
  self.to_btn = link_text(self, "", 0.18, 0.185, function()
    -- everybody, then one player after the other
    local slots, at = {}, 0
    for slot in pairs(oth.by) do
      slots[#slots + 1] = slot
    end
    table.sort(slots)
    for i, s in ipairs(slots) do
      if s == self.to then
        at = i
      end
    end
    self.to = slots[at + 1]
    self.dirty = true
  end, 0.95)
  ov_rect(0.18, 0.125, 0.50, 0.04, 0x4A3A1C, 0xFF)      -- the engine writes in white
  self.box = game.create_simple_text_box_overlay(0)
  game.overlay_set_position(self.box, ppos(0.185, 0.13))
  game.overlay_set_text(self.box, self.text)
  pcall(game.overlay_obtain_focus, self.box)
  button(self, "Send", 0.76, 0.12, function() self:submit() end)
  ov_text("Enter: send    Esc: close    Click the name to choose who reads it", 0.5, 0.075, TF_CENTER_JUSTIFY, 0.7, GREY)
  self.dirty = true
end

-- The box reports its text in string register 0.
function chat:changed(obj)
  if obj ~= self.box then
    return false
  end
  self.text = tostring(game.sreg[0] or "")
  return true
end

function chat:submit()
  if chat.send(self.to, self.text) then
    self.text = ""
    game.overlay_set_text(self.box, "")
    pcall(game.overlay_obtain_focus, self.box)
  end
end

-- The engine does not break lines by itself.
local function wrapped(text, width)
  local out, line = {}, ""
  for word in text:gmatch("%S+") do
    while #word > width do
      out[#out + 1] = (line ~= "" and line .. " " or "") .. word:sub(1, width)
      word, line = word:sub(width + 1), ""
    end
    if #line + #word + 1 > width and line ~= "" then
      out[#out + 1], line = line, "       " .. word
    else
      line = line == "" and word or line .. " " .. word
    end
  end
  out[#out + 1] = line
  return out
end

function chat:run(t)
  if cf("key_clicked", KEY_ENTER) then
    self.enter_at = t + 60      -- the box hands its text over with this key press
  end
  if self.enter_at and t >= self.enter_at then
    self.enter_at = nil
    self:submit()
  end
  if not self.dirty then
    return
  end
  self.dirty = false
  set_text(self, self.to_btn, "To: " .. (self.to and oth.name(self.to) or "everybody"))
  local lines = {}
  for _, l in ipairs(social.log) do
    for _, part in ipairs(wrapped(l[1], 88)) do
      lines[#lines + 1] = { part, l[2] }
    end
  end
  for i = 1, CHAT_ROWS do
    local l = lines[#lines - CHAT_ROWS + i] or { "", WHITE }
    if #lines < CHAT_ROWS then
      l = lines[i] or { "", WHITE }
    end
    set_text(self, self.rows[i], l[1])
    game.overlay_set_color(self.rows[i], l[2])
  end
end

function chat:closed()
end

link_on("CHAT", function(data)
  local kind, slot, name, text = tostring(data):match("^([^|]*)|(%d+)|([^|]*)|(.*)$")
  if not kind then
    return
  end
  if kind == "all" then
    chat.note(name .. ": " .. text, WHITE)
    say(name .. ": " .. text, WHITE)
  elseif kind == "pm" then
    chat.last_pm = tonumber(slot)
    chat.note(name .. " to you: " .. text, PINK)
    say(name .. " to you: " .. text, PINK)
  elseif kind == "sent" then
    chat.note("You to " .. name .. ": " .. text, PINK)
  else
    chat.note(text, 0xFFAAAA)
    say("[WoR] " .. text, 0xFFAAAA)
  end
end)

-- ---- alliances ----
link_on("ALLY", function(data)
  local code = {}
  for slot, c in tostring(data):gmatch("(%d+):(%d+):%d+") do
    code[tonumber(slot)] = tonumber(c)
  end
  for slot, c in pairs(code) do
    if c == HE_ASKED and social.code[slot] ~= HE_ASKED then
      social.asks[#social.asks + 1] = { kind = 2, slot = slot }
    end
  end
  social.code = code
  if social.open and social.open.kind == 2 and code[social.open.slot] ~= HE_ASKED then
    social.close_offer()
  end
end)

-- His party and his battle symbol carry how we stand, for the menus and the
-- colour. Called after every report of that player.
function social.mark(o)
  local party, marker = gv("g_rp_other_party", -1), gv("g_rp_battle_marker", -1)
  local code = social.code[o.slot] or 0
  local key = party .. ":" .. marker .. ":" .. code
  if party <= 0 or o.ally_mark == key or not cf("party_is_active", party) then
    return
  end
  o.ally_mark = key
  pcall(game.party_set_slot, party, SLOT_ALLY, code)
  if marker > 0 then
    pcall(game.party_set_slot, marker, SLOT_ALLY, code)
  end
  run_script("remote_player_dress_other")
  oth.set(o, "g_rp_other_state_shown", -1)      -- the text under the name again
  run_script("remote_player_apply_other_presence")
end

-- ---- questions from others (menu remote_player_offer) ----
function social.close_offer()
  local ui = gv("g_rp_offer_open", 0)
  sv("g_rp_offer_open", 0)
  social.open = nil
  if ui == 2 then
    pcall(game.change_screen_return)
  end
end

function social.offer_tick()
  local open, answer = social.open, gv("g_rp_offer_answer", 0)
  if open and answer ~= 0 then
    social.open = nil
    if open.kind == 1 then
      link_send_event("TRD", (answer == 1 and "yes|" or "no|") .. open.id)
    else
      link_send_event("ALLY", (answer == 1 and "yes|" or "no|") .. open.slot)
    end
    status("offer kind " .. open.kind .. " from " .. open.slot .. " answer " .. answer)
  end
  sv("g_rp_offer_answer", 0)
  local ask = not social.open and gv("g_rp_help_open", 0) == 0 and table.remove(social.asks, 1)
  if ask then
    if ask.kind == 2 and social.code[ask.slot] ~= HE_ASKED then
      return       -- taken back in the meantime
    end
    social.open = ask
    sv("g_rp_offer_kind", ask.kind)
    sv("g_rp_offer_player", ask.slot + 1)
    sv("g_rp_offer_open", 1)
  end
end

-- ---- trade ----
local MODS = { [0] = "", "Cracked ", "Rusty ", "Bent ", "Chipped ", "Battered ", "Poor ", "Crude ", "Old ", "Cheap ",
  "Fine ", "Well Made ", "Sharp ", "Balanced ", "Tempered ", "Deadly ", "Exquisite ", "Masterwork ", "Heavy ",
  "Strong ", "Powerful ", "Tattered ", "Ragged ", "Rough ", "Sturdy ", "Thick ", "Hardened ", "Reinforced ",
  "Superb ", "Lordly ", "Lame ", "Swaybacked ", "Stubborn ", "Timid ", "Meek ", "Spirited ", "Champion ",
  "Fresh ", "Day-old ", "Two Days-old ", "Smelling ", "Rotten ", "Large Bag of " }
local ROWS = 11
local tr = { id = "wor_trade" }
social.trade = tr

local function item_name(it, imod, amount)
  local ok = pcall(game.str_store_item_name, 1, it)
  local name = ok and tostring(game.sreg[1]) or ("item " .. it)
  return (MODS[imod] or "") .. name:gsub("_", " ") .. (amount > 0 and " (" .. amount .. ")" or "")
end

local function troop_name(tid, n)
  local ok = pcall(game.str_store_troop_name_by_count, 1, tid, n)
  return n .. " " .. (ok and tostring(game.sreg[1]) or ("troop " .. tid)):gsub("_", " ")
end

-- An offer as text and as a table: gold, items = { { slot, item, modifier,
-- amount } }, men = { { troop, n } }.
local function offer_text(o)
  local items, men = {}, {}
  table.sort(o.items, function(a, b) return a[1] < b[1] end)
  for _, i in ipairs(o.items) do
    items[#items + 1] = table.concat(i, ":")
  end
  for _, m in ipairs(o.men) do
    men[#men + 1] = m[1] .. ":" .. m[2]
  end
  return o.gold .. "|" .. (#items > 0 and table.concat(items, "/") or "-") .. "|" .. (#men > 0 and table.concat(men, "/") or "-")
end

local function offer_read(gold, items, men)
  local o = { gold = tonumber(gold) or 0, items = {}, men = {} }
  for s, i, m, a in tostring(items):gmatch("(%d+):(%d+):(%d+):(%d+)") do
    o.items[#o.items + 1] = { tonumber(s), tonumber(i), tonumber(m), tonumber(a) }
  end
  for t, n in tostring(men):gmatch("(%d+):(%d+)") do
    o.men[#o.men + 1] = { tonumber(t), tonumber(n) }
  end
  return o
end

-- What the player owns now, without what he wears and without the wounded.
function tr.own()
  local o = { gold = lhs("store_troop_gold", 0) or 0, items = {}, men = {} }
  for s, i, m, a in pstate.inv_str():gmatch("(%d+):(%d+):(%d+):(%d+)") do
    if tonumber(s) >= 10 then
      o.items[#o.items + 1] = { tonumber(s), tonumber(i), tonumber(m), tonumber(a) }
    end
  end
  for _, st in ipairs(lord_stack_list(0)) do
    if st[2] - st[3] > 0 then
      o.men[#o.men + 1] = { st[1], st[2] - st[3] }
    end
  end
  return o
end

local function find(list, key)
  for i, v in ipairs(list) do
    if v[1] == key then
      return i, v
    end
  end
end

function tr.changed_offer()
  tr.send_at = tr.send_at or now_ms() + 250
  tr.dirty = true
end

function tr.give_gold(n)
  tr.mine.gold = math.max(0, math.min(tr.stock.gold, tr.mine.gold + n))
  tr.changed_offer()
end

function tr.give_item(slot)
  local _, have = find(tr.stock.items, slot)
  local at = find(tr.mine.items, slot)
  if at then
    table.remove(tr.mine.items, at)
  elseif have then
    tr.mine.items[#tr.mine.items + 1] = have
  end
  tr.changed_offer()
end

function tr.give_men(troop, n)
  local _, have = find(tr.stock.men, troop)
  local at, row = find(tr.mine.men, troop)
  local want = math.max(0, math.min(have and have[2] or 0, (row and row[2] or 0) + n))
  if want == 0 then
    if at then
      table.remove(tr.mine.men, at)
    end
  elseif row then
    row[2] = want
  else
    tr.mine.men[#tr.mine.men + 1] = { troop, want }
  end
  tr.changed_offer()
end

local function men_in(o)
  local n = 0
  for _, m in ipairs(o.men) do
    n = n + m[2]
  end
  return n
end

-- Agree to exactly the two offers on the screen: the server refuses it when
-- one of them has changed since (rev). It carries what this player owns now.
function tr.agree()
  local v = tr.view
  if not v or tr.send_at or v.mine ~= offer_text(tr.mine) then
    return "the offer is still on its way"
  end
  if v.my_ok then
    link_send_event("TRD", "back|" .. tr.tid)
    return "taken back"
  end
  local get = offer_read(v.his:match("^([^|]*)|([^|]*)|(.*)$"))
  if v.mine == "0|-|-" and v.his == "0|-|-" then
    tr.hint = "There is nothing to exchange yet."
  elseif men_in(get) - men_in(tr.mine) > math.max(0, lhs("party_get_free_companions_capacity", 0) or 0) then
    tr.hint = "Your party has no room for that many soldiers."
  elseif not npc.ready then
    tr.hint = "The world is still loading. Try again in a moment."
  else
    tr.hint = nil
    link_send_event("TRD", table.concat({ "ok", tr.tid, v.rev, lhs("troop_get_inventory_capacity", 0) or 0, pstate.read() }, "|"))
  end
  tr.dirty = true
  return tr.hint or "agreed"
end

function tr.leave()
  if tr.tid then
    link_send_event("TRD", "end|" .. tr.tid)
  end
  tr.tid = nil
  tr.shut = true
end

-- The rows of a column: { text, click }.
function tr.rows_of(what)
  local out = {}
  if what == "own" then
    if tr.tab == "men" then
      for _, m in ipairs(tr.stock.men) do
        local _, given = find(tr.mine.men, m[1])
        local left = m[2] - (given and given[2] or 0)
        if left > 0 then
          out[#out + 1] = { troop_name(m[1], left), function() tr.give_men(m[1], tr.step()) end }
        end
      end
    else
      for _, i in ipairs(tr.stock.items) do
        if not find(tr.mine.items, i[1]) then
          out[#out + 1] = { item_name(i[2], i[3], i[4]), function() tr.give_item(i[1]) end }
        end
      end
    end
    return out
  end
  local o = tr.mine
  if what == "his" then
    o = offer_read((tr.view and tr.view.his or "0|-|-"):match("^([^|]*)|([^|]*)|(.*)$"))
  end
  out[1] = { o.gold .. " denars" }
  for _, m in ipairs(o.men) do
    out[#out + 1] = { troop_name(m[1], m[2]), what == "mine" and function() tr.give_men(m[1], -tr.step()) end or nil }
  end
  for _, i in ipairs(o.items) do
    out[#out + 1] = { item_name(i[2], i[3], i[4]), what == "mine" and function() tr.give_item(i[1]) end or nil }
  end
  return out
end

function tr.step()
  return (cf("key_is_down", KEY_SHIFT) or cf("key_is_down", KEY_RSHIFT)) and 10 or 1
end

function tr:draw()
  frame(0.04, 0.03, 0.92, 0.69, "Trade with " .. tostring(self.name))
  self.cols = {}
  local places = { { "own", 0.06 }, { "mine", 0.37 }, { "his", 0.68 } }
  for _, p in ipairs(places) do
    local col = { what = p[1], page = 0, rows = {}, act = {} }
    self.cols[p[1]] = col
    col.head = ov_text("", p[2], 0.615, TF_LEFT_ALIGN, 1, GOLD)
    for i = 1, ROWS do
      col.rows[i] = link_text(self, "", p[2], 0.575 - (i - 1) * 0.031, function()
        if col.act[i] then
          col.act[i]()
        end
      end, 0.8)
    end
    col.more = link_text(self, "", p[2], 0.575 - ROWS * 0.031, function()
      col.page = col.page + 1
      self.dirty = true
    end, 0.8)
  end
  link_text(self, "Items", 0.21, 0.617, function()
    self.tab, self.cols.own.page, self.dirty = "items", 0, true
  end, 0.85)
  link_text(self, "Soldiers", 0.275, 0.617, function()
    self.tab, self.cols.own.page, self.dirty = "men", 0, true
  end, 0.85)
  ov_text("Your gold:", 0.06, 0.185, TF_LEFT_ALIGN, 0.85, 0xE8E8E8)
  for i, n in ipairs({ -1000, -100, -10, 10, 100, 1000 }) do
    link_text(self, (n > 0 and "+" or "") .. n, 0.15 + (i - 1) * 0.055, 0.185, function() tr.give_gold(n) end, 0.85)
  end
  ov_text("Click to add or take back. Shift: 10 soldiers at once.", 0.52, 0.185, TF_LEFT_ALIGN, 0.75, GREY)
  self.state = ov_text("", 0.5, 0.135, TF_CENTER_JUSTIFY, 0.95, WHITE)
  self.agree_btn = button(self, "Agree", 0.38, 0.055, function() tr.agree() end)
  button(self, "Cancel", 0.62, 0.055, function() tr.leave() end)
  self.dirty = true
end

function tr:run(t)
  if self.send_at and t >= self.send_at and self.tid then
    self.send_at = nil
    link_send_event("TRD", "offer|" .. self.tid .. "|" .. offer_text(self.mine))
  end
  if not self.dirty then
    return
  end
  self.dirty = false
  local heads = { own = "You have " .. (self.stock.gold - self.mine.gold), mine = "You give", his = tostring(self.name) .. " gives" }
  for what, col in pairs(self.cols) do
    set_text(self, col.head, heads[what])
    local rows = tr.rows_of(what)
    local pages = math.max(1, math.ceil(#rows / ROWS))
    col.page = col.page % pages
    for i = 1, ROWS do
      local r = rows[col.page * ROWS + i]
      set_text(self, col.rows[i], r and r[1] or "")
      col.act[i] = r and r[2]
    end
    -- Nobody may overlook something on another page.
    set_text(self, col.more, pages > 1 and string.format("Page %d of %d - click for more", col.page + 1, pages) or "")
  end
  local v = self.view or {}
  local text = self.hint or (v.my_ok and "You agreed. Waiting for " .. tostring(self.name) .. "...")
    or (v.his_ok and tostring(self.name) .. " agreed. Do you?") or "Any change takes both agreements back."
  set_text(self, self.state, text)
  game.overlay_set_color(self.state, self.hint and 0xFFAAAA or (v.my_ok or v.his_ok) and GREEN or WHITE)
  set_text(self, self.agree_btn, v.my_ok and "Take back" or "Agree")
end

function tr:closed()
  if self.tid then
    link_send_event("TRD", "end|" .. self.tid)
    self.tid = nil
  end
end

link_on("TRD", function(data)
  local what, rest = tostring(data):match("^(%a+)|(.*)$")
  local f = fields(rest or "")
  if what == "ask" then                      -- id|player|seconds|name
    social.asks[#social.asks + 1] = { kind = 1, id = f[1], slot = tonumber(f[2]) }
  elseif what == "wait" then
    say("[WoR] You asked " .. f[4] .. " to trade.")
  elseif what == "open" then                 -- id|player|name
    tr.tid, tr.other, tr.name = f[1], tonumber(f[2]), f[3]
    tr.view, tr.hint, tr.send_at, tr.tab = nil, nil, nil, "items"
    tr.mine, tr.want_open = { gold = 0, items = {}, men = {} }, true
  elseif what == "view" and f[1] == tr.tid then
    -- id|rev|I agreed|he agreed|my offer (3)|his offer (3)
    if tr.view and tr.view.rev ~= f[2] then
      tr.hint = nil
    end
    tr.view = { rev = f[2], my_ok = f[3] == "1", his_ok = f[4] == "1", mine = table.concat(f, "|", 5, 7), his = table.concat(f, "|", 8, 10) }
    tr.dirty = true
  elseif what == "end" then
    for i = #social.asks, 1, -1 do
      if social.asks[i].id == f[1] then
        table.remove(social.asks, i)
      end
    end
    if social.open and social.open.id == f[1] then
      social.close_offer()
    end
    if tr.tid == f[1] then
      tr.tid, tr.want_open, tr.shut = nil, false, true
    end
    say("[WoR] " .. tostring(f[2]), 0xFFFFAA)
  elseif what == "done" then                 -- number|the whole new state
    local number, state = rest:match("^(%d+)|(.*)$")
    tr.tid, tr.want_open, tr.shut = nil, false, true
    if pstate.done and tonumber(number) > (pstate.trade or 0) then
      local paid = now_ms() - (_G.wor_king.paying or -1e9) < 15000
      pstate.fix, pstate.fix_text = state, paid and "[WoR] Your purse is up to date." or "[WoR] The trade is done."
    end
  end
end)

-- ---- one line of text (the name of a kingdom) ----
local ask = { id = "wor_ask", text = "" }

function ask:draw()
  frame(0.25, 0.28, 0.50, 0.24, self.title)
  ov_rect(0.29, 0.385, 0.42, 0.04, 0x4A3A1C, 0xFF)
  self.box = game.create_simple_text_box_overlay(0)
  game.overlay_set_position(self.box, ppos(0.295, 0.39))
  game.overlay_set_text(self.box, self.text)
  pcall(game.overlay_obtain_focus, self.box)
  button(self, "Done", 0.41, 0.31, function() self:finish() end)
  button(self, "Cancel", 0.59, 0.31, function() self.shut = true end)
end

function ask:changed(obj)
  if obj ~= self.box then
    return false
  end
  self.text = tostring(game.sreg[0] or "")
  return true
end

function ask:finish()
  local text = self.text:gsub("[%c]", " "):gsub("^%s+", ""):gsub("%s+$", "")
  self.shut = true
  if text ~= "" then
    self.fn(text)
  end
end

function ask:run()
  if cf("key_clicked", KEY_ENTER) then
    self:finish()
  end
end

function ask:closed()
end

function social.prompt(title, fn)
  ask.title, ask.fn, ask.text = title, fn, ""
  return open_window(ask)
end

-- ---- every map tick ----
function social.act(action, slot)
  if action == 1 then
    link_send_event("TRD", "ask|" .. slot)
  elseif action == 2 then
    chat.to = slot
    chat.want_open = true
  elseif action == 3 then
    link_send_event("ALLY", (social.code[slot] == HE_ASKED and "yes|" or "ask|") .. slot)
  elseif action == 4 then
    link_send_event("ALLY", "no|" .. slot)
  elseif action == 5 then
    link_send_event("ALLY", "break|" .. slot)
  elseif action == 6 then
    link_send_event("JOIN", tostring(slot))
  end
  status("social action " .. action .. " player " .. slot)
end

function social.map_tick()
  local action = gv("g_rp_social_action", 0)
  if action ~= 0 then
    sv("g_rp_social_action", 0)
    local party = gv("g_rp_social_party", -1)
    for slot, o in pairs(oth.by) do
      if oth.get(o, "g_rp_other_party") == party or oth.get(o, "g_rp_battle_marker") == party then
        social.act(action, slot)
        break
      end
    end
  end
  social.offer_tick()
  if panel_is_open() or shown(chat) or shown(tr) or shown(ask) then
    return
  end
  if tr.want_open and tr.tid and pstate.done and not pstate.fix then
    tr.want_open = false
    tr.stock = tr.own()
    open_window(tr)
  elseif chat.want_open or (cf("key_clicked", KEY_ENTER) and now_ms() > (social.quiet_until or 0)) then
    chat.want_open = false
    open_window(chat)
  end
end

-- For tests: social|<action>|<player>, offer|1 or 2, chat|<to>|<text>,
-- trade|gold / item / men / agree / leave / show|<n>[,<n>]
function social.command(cmd, a, b)
  if cmd == "social" then
    social.act(tonumber(a), tonumber(b))
    return "done"
  elseif cmd == "offer" then
    local open = social.open
    local ui = gv("g_rp_offer_open", 0)
    sv("g_rp_offer_open", 0)
    sv("g_rp_offer_answer", tonumber(a) or 2)
    if ui == 2 then
      game.change_screen_return()
    end
    return "offer menu state was " .. tostring(ui) .. " kind " .. tostring(open and open.kind)
  elseif cmd == "chat" then
    return tostring(chat.send(tonumber(a), b))
  elseif cmd == "chatlog" then
    local out = {}
    for _, l in ipairs(social.log) do
      out[#out + 1] = l[1]
    end
    return table.concat(out, "\n")
  elseif cmd == "chatwin" then
    chat.want_open = a ~= "close"
    chat.shut = a == "close"
    return "chat window, text " .. chat.text
  elseif cmd == "trade" then
    local x, y = tostring(b):match("^(-?%d+),?(-?%d*)")
    x, y = tonumber(x), tonumber(y)
    if a == "gold" then
      tr.give_gold(x)
    elseif a == "item" then
      tr.give_item(x)
    elseif a == "men" then
      tr.give_men(x, y)
    elseif a == "agree" then
      return tr.agree()
    elseif a == "leave" then
      tr.leave()
    end
    local v = tr.view or {}
    return string.format("trade %s window=%s fix=%s number=%s\nmine %s\nview rev=%s ok=%s/%s mine=%s his=%s\nstate %s", tostring(tr.tid),
      tostring(shown(tr)), tostring(pstate.fix ~= nil), tostring(pstate.trade), tr.mine and offer_text(tr.mine) or "-", tostring(v.rev), tostring(v.my_ok),
      tostring(v.his_ok), tostring(v.mine), tostring(v.his), pstate.read())
  elseif cmd == "allies" then
    local out = {}
    for slot, o in pairs(oth.by) do
      local p = oth.get(o, "g_rp_other_party")
      out[#out + 1] = string.format("%d code=%d party=%d faction=%s", slot, social.code[slot] or 0, p, tostring(p > 0 and lhs("store_faction_of_party", p)))
    end
    return table.concat(out, "\n")
  end
end
end)()
