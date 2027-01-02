-- ---- Chat, trade and alliances with other players ----
-- The server decides everything here (social.py, trade.py). The menus of the
-- module (remote_player_encounter, remote_player_offer) only say what the
-- player chose; map_tick picks that up. The windows are presentations made of
-- the game's own parts: its backgrounds, its buttons, its item pictures.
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
-- Colours of the log on the map. (Pure white would be -1, which the engine draws black.)
local WHITE, PINK, ROSE = 0xF4F4F4, 0xFFA0E0, 0xFFAAAA
-- Ink on the game's paper and boards.
local INK, INK_PRIVATE, INK_RED, INK_GREEN = 0x000000, 0x5A1A6A, 0x8A1408, 0x0A4A0A
local LOG_MAX = 60
-- Parts of the game's own windows (ID_meshes of LitdumSrc).
local MESH_LOAD_WINDOW, MESH_NOTE_WINDOW, MESH_INV_SLOT = 64, 66, 585
local MESH_PARTY_WINDOW, MESH_MEMBER, MESH_MEMBER_PRESSED = 645, 646, 647
local TI_PRSNT_MOUSE = -63                           -- the pointer came or left
local TF_SCROLLABLE = 0x20000                        -- tf_scrollable_style_2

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
-- A window: { id, mesh = its background, draw(w), run(w, t), changed(w, overlay,
-- value), closed(w) }. w.on[overlay] = what a click does; w.over[overlay] = what
-- happens when the pointer comes (true) or leaves (false).
local function shown(w)
  return now_ms() - (w.last_run or -1e9) < 600
end

-- The stone button at the foot of the game's own windows.
local function button(w, text, x, y, fn)
  local id = game.create_game_button_overlay(0, text)
  game.overlay_set_position(id, ppos(x, y))
  w.on[id] = fn
  return id
end

-- Written words that can be clicked, like the names in the game's notes.
local function link_text(w, text, fn)
  local id = game.create_button_overlay(0, text, TF_LEFT_ALIGN)
  w.on[id] = fn
  return id
end

-- A box whose content scrolls. What inside(box, fn) makes belongs to it,
-- measured from its lower left corner.
local function scroll_box(x, y, width, height)
  local id = game.create_text_overlay(0, "", TF_SCROLLABLE)
  game.overlay_set_position(id, ppos(x, y))
  game.overlay_set_area_size(id, ppos(width, height))
  return id
end

-- How high its content reaches. Only ever more while the window is open: the
-- engine loses its place when it gets less.
local function room(t, name, height)
  t[name] = math.max(t[name] or 0, height)
  return t[name]
end

local function inside(box, fn)
  game.set_container_overlay(box)
  local ok, err = pcall(fn)
  game.set_container_overlay(-1)
  assert(ok, err)
end

local function set_text(w, id, text)
  if id and w.texts[id] ~= text then
    w.texts[id] = text
    game.overlay_set_text(id, text)
  end
end

-- The engine does not break lines by itself. Width: in small letters.
local function broad(s)
  return #s + 0.4 * #s:gsub("[^%umw@]", "")
end

local function wrapped(text, width)
  local out, line = {}, ""
  for word in text:gmatch("%S+") do
    if broad(word) > width and line ~= "" then
      out[#out + 1], line = line, ""
    end
    while broad(word) > width do
      local n = math.floor(width * #word / broad(word) * 0.9)
      while n > 1 and (word:byte(n + 1) or 0) >= 0x80 and word:byte(n + 1) < 0xC0 do
        n = n - 1          -- not through the middle of a letter
      end
      out[#out + 1] = word:sub(1, n)
      word = word:sub(n + 1)
    end
    if broad(line) + broad(word) + 1 > width and line ~= "" then
      out[#out + 1], line = line, "          " .. word
    else
      line = line == "" and word or line .. " " .. word
    end
  end
  out[#out + 1] = line
  return out
end

local function open_window(w)
  if shown(w) then
    return "already open"
  end
  if not w.idx then
    w.idx = game.addPrsnt({
      id = w.id,
      flags = { PRSNTF_MANUAL_END_ONLY },
      mesh = w.mesh,
      triggers = {
        [TI_PRSNT_LOAD] = guard(function()
          w.on, w.over, w.texts, w.shut = {}, {}, {}, false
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
          if w.changed and w:changed(obj, game.store_trigger_param_2(0)) then
            return
          end
          local fn = w.on and w.on[obj]
          if fn then
            fn()
          end
        end),
        [TI_PRSNT_MOUSE] = guard(function()
          local fn = w.over and w.over[game.store_trigger_param_1(0)]
          if fn then
            fn(game.store_trigger_param_2(0) == 0)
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
local chat = { id = "wor_chat", mesh = MESH_NOTE_WINDOW, to = nil, text = "" }
social.chat = chat

function chat.note(text, color)
  local log = social.log
  log[#log + 1] = { os.date("%H:%M") .. "  " .. text, color }
  if #log > LOG_MAX then
    table.remove(log, 1)
  end
  chat.dirty = true
end

-- On the map too, unless the window already shows it.
function chat.log(text, color)
  if not shown(chat) then
    say(text, color)
  end
end

function chat.send(to, text)
  text = tostring(text or ""):gsub("[%c]", " "):gsub("^%s+", ""):gsub("%s+$", "")
  if text ~= "" then
    link_send_event("CHAT", (to and tostring(to) or "*") .. "|" .. text:sub(1, 800))
  end
  return text ~= ""
end

-- The left page of the game's notes: what was said. The right one: who reads it.
local LINE, PAGE_W, PAGE_H = 0.028, 0.61, 0.448

function chat:draw()
  ov_text("Chat", 0.345, 0.69, TF_CENTER_JUSTIFY, 1.3, INK)
  ov_text("Who reads it", 0.835, 0.69, TF_CENTER_JUSTIFY, 1.1, INK)
  self.rows, self.names, self.top, self.names_top, self.at_end = {}, {}, nil, nil, false
  self.page = scroll_box(0.045, 0.222, PAGE_W, PAGE_H)
  self.list = scroll_box(0.72, 0.11, 0.23, 0.56)
  self.box = game.create_simple_text_box_overlay(0)
  game.overlay_set_position(self.box, ppos(0.05, 0.178))
  game.overlay_set_size(self.box, ppos(0.61, 1))     -- its width on the screen, and the size of its letters
  game.overlay_set_text(self.box, self.text)
  pcall(game.overlay_obtain_focus, self.box)
  ov_text("Enter: send.  Esc: back to the map.", 0.055, 0.145, TF_LEFT_ALIGN, 0.8, INK)
  button(self, "Send", 0.60, 0.015, function() self:submit() end)
  button(self, "Return", 0.90, 0.015, function() self.shut = true end)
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

function chat:run(t)
  if cf("key_clicked", KEY_ENTER) then
    self.enter_at = t + 60      -- the box hands its text over with this key press
  end
  if self.enter_at and t >= self.enter_at then
    self.enter_at = nil
    self:submit()
  end
  if t >= (self.names_at or 0) then
    self.names_at = t + 1000
    self:readers()             -- somebody came or left
  end
  if not self.dirty then
    return
  end
  self.dirty = false
  local lines = {}
  for _, l in ipairs(social.log) do
    for _, part in ipairs(wrapped(l[1], 100)) do
      lines[#lines + 1] = { part, l[2] }
    end
  end
  inside(self.page, function()
    for i = #self.rows + 1, #lines do
      self.rows[i] = ov_text("", 0, 0, TF_LEFT_ALIGN, 0.9, INK)
    end
  end)
  local top = room(self, "top", math.max(PAGE_H, #lines * LINE))
  for i, id in ipairs(self.rows) do
    local l = lines[i]
    set_text(self, id, l and l[1] or "")
    game.overlay_set_position(id, ppos(0, top - math.min(i, #lines) * LINE))
    game.overlay_set_color(id, l and l[2] or INK)
  end
  -- 0 is the end of the page. Who reads further up stays there.
  if top > PAGE_H and (not self.at_end or (game.overlay_get_scroll_pos(0, self.page) or 0) < 30) then
    self.at_end = true
    game.overlay_set_scroll_pos(self.page, 0)
  end
  self:readers()
end

-- Everybody, or one player: the one in red reads it. He stays chosen when he
-- leaves, so that a private word never goes to everybody.
function chat:readers()
  local slots = {}
  for slot in pairs(oth.by) do
    slots[#slots + 1] = slot
  end
  if self.to and not oth.by[self.to] then
    slots[#slots + 1] = self.to
  end
  table.sort(slots)
  inside(self.list, function()
    for i = #self.names + 1, #slots + 1 do
      self.names[i] = link_text(self, "", function()
        self.to, self.dirty = self.readers_now[i], true
        pcall(game.overlay_obtain_focus, self.box)
      end)
    end
  end)
  self.readers_now = {}
  local top = room(self, "names_top", math.max(0.56, #self.names * 0.035))
  for i, id in ipairs(self.names) do
    local slot = slots[i - 1]
    self.readers_now[i] = slot
    if slot and slot == self.to and oth.by[slot] then
      self.to_name = oth.name(slot)
    end
    set_text(self, id, i == 1 and "Everybody" or slot and (slot == self.to and self.to_name or oth.name(slot)) or "")
    game.overlay_set_position(id, ppos(0.01, top - i * 0.035))
    game.overlay_set_color(id, self.to == slot and (i == 1 or slot) and INK_RED or INK)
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
    chat.note(name .. ": " .. text, INK)
    chat.log(name .. ": " .. text, WHITE)
  elseif kind == "pm" then
    chat.last_pm = tonumber(slot)
    chat.note(name .. " to you: " .. text, INK_PRIVATE)
    chat.log(name .. " to you: " .. text, PINK)
  elseif kind == "sent" then
    chat.note("You to " .. name .. ": " .. text, INK_PRIVATE)
  else
    chat.note(text, INK_RED)
    say("[WoR] " .. text, ROSE)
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
  local flag = _G.wor_king.banner(o.slot)
  local key = party .. ":" .. marker .. ":" .. code .. ":" .. flag
  if party <= 0 or o.ally_mark == key or not cf("party_is_active", party) then
    return
  end
  o.ally_mark = key
  pcall(game.party_set_slot, party, SLOT_ALLY, code)
  if marker > 0 then
    pcall(game.party_set_slot, marker, SLOT_ALLY, code)
  end
  run_script("remote_player_dress_other")
  nc.call("remote_player_land_flag", party, flag)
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
local tr = { id = "wor_trade", mesh = MESH_PARTY_WINDOW }
social.trade = tr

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
  for s, i, m, a in pstate.inv_str(0):gmatch("(%d+):(%d+):(%d+):(%d+)") do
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

-- What a column shows: gold, items and men, each with what a click does.
function tr.content(what)
  local o = tr.mine
  if what == "own" then
    o = { gold = tr.stock.gold - tr.mine.gold, items = {}, men = {} }
    for _, i in ipairs(tr.stock.items) do
      if not find(tr.mine.items, i[1]) then
        o.items[#o.items + 1] = i
      end
    end
    for _, m in ipairs(tr.stock.men) do
      local _, given = find(tr.mine.men, m[1])
      local left = m[2] - (given and given[2] or 0)
      if left > 0 then
        o.men[#o.men + 1] = { m[1], left }
      end
    end
  elseif what == "his" then
    return offer_read((tr.view and tr.view.his or "0|-|-"):match("^([^|]*)|([^|]*)|(.*)$"))
  end
  return o, function(i) tr.give_item(i[1]) end, function(m) tr.give_men(m[1], what == "own" and tr.step() or -tr.step()) end
end

function tr.step()
  return (cf("key_is_down", KEY_SHIFT) or cf("key_is_down", KEY_RSHIFT)) and 10 or 1
end

-- Item pictures in the game's own slots. An overlay keeps its item for ever, so
-- those not needed now are hidden and taken again when the item comes back.
local CELL, MEMBER = 0.064, 0.034

local function show_items(w, col, items, click)
  for _, cells in pairs(col.cells) do
    cells.used = 0
  end
  local top = room(col, "top", math.max(col.height, math.ceil(#items / col.across) * CELL))
  inside(col.item_box, function()
    for n, i in ipairs(items) do
      local cells = col.cells[i[2]] or { used = 0 }
      col.cells[i[2]], cells.used = cells, cells.used + 1
      local c = cells[cells.used]
      if not c then
        c = { slot = game.create_image_button_overlay(0, MESH_INV_SLOT, MESH_INV_SLOT), pic = game.create_mesh_overlay_with_item_id(0, i[2]),
          count = ov_text("", 0, 0, 0x8, 0.7, INK) }
        game.overlay_set_size(c.slot, ppos(CELL * 9.7, CELL * 9.7))
        game.overlay_set_size(c.pic, ppos(CELL * 10, CELL * 10))
        cells[cells.used] = c
        local function over(here)
          w.details = here
          if here then
            game.show_item_details_with_modifier(c.item[2], c.item[3], ppos(c.at[1], c.at[2]), 100)
          else
            game.close_item_details()
          end
        end
        w.over[c.slot], w.over[c.pic] = over, over
        w.on[c.slot] = function()
          if c.click then
            c.click(c.item)
          end
        end
        w.on[c.pic] = w.on[c.slot]
      end
      local x, y = (n - 1) % col.across * CELL, top - (math.floor((n - 1) / col.across) + 1) * CELL
      c.item, c.click, c.at = i, click, { col.x + x + CELL / 2, col.y + y - (top - col.height) }
      game.overlay_set_position(c.slot, ppos(x, y))
      game.overlay_set_position(c.pic, ppos(x + CELL / 2, y + CELL / 2))
      game.overlay_set_position(c.count, ppos(x + CELL * 0.92, y + 0.002))
      set_text(w, c.count, i[4] > 0 and tostring(i[4]) or "")
      for _, id in pairs({ c.slot, c.pic, c.count }) do
        game.overlay_set_display(id, 1)
      end
    end
  end)
  for _, cells in pairs(col.cells) do
    for n = cells.used + 1, #cells do
      for _, id in pairs({ cells[n].slot, cells[n].pic, cells[n].count }) do
        game.overlay_set_display(id, 0)
      end
    end
  end
end

-- Soldiers on the plates of the game's party window.
local function show_men(w, col, men, click)
  local top = room(col, "men_top", math.max(col.men_height, #men * MEMBER))
  inside(col.men_box, function()
    for n = 1, math.max(#men, #col.plates) do
      local p = col.plates[n]
      if not p then
        p = { plate = game.create_image_button_overlay(0, MESH_MEMBER, MESH_MEMBER_PRESSED), name = ov_text("", 0, 0, TF_LEFT_ALIGN, 0.8, INK) }
        game.overlay_set_size(p.plate, ppos(0.44, 0.44))
        w.on[p.plate] = function()
          if p.click then
            p.click(p.man)
          end
        end
        col.plates[n] = p
      end
      local m = men[n]
      p.man, p.click = m, m and click
      game.overlay_set_position(p.plate, ppos(0.031, top - n * MEMBER + 0.004))
      game.overlay_set_position(p.name, ppos(0.03, top - n * MEMBER + 0.006))
      set_text(w, p.name, m and troop_name(m[1], m[2]) or "")
      game.overlay_set_display(p.plate, m and 1 or 0)
      game.overlay_set_display(p.name, m and 1 or 0)
    end
  end)
end

-- The game's party window: what you have on the left, what he gives on the
-- right, what you give in the middle.
function tr:draw()
  local function column(x, y, across, height, men_y, men_height)
    return { x = x, y = y, across = across, height = height, men_height = men_height, cells = {}, plates = {},
      item_box = scroll_box(x, y, across * CELL + 0.002, height), men_box = scroll_box(x, men_y, across * CELL + 0.002, men_height) }
  end
  self.cols = {
    own = column(0.033, 0.30, 4, 0.345, 0.108, 0.135),
    mine = column(0.365, 0.345, 4, 0.255, 0.205, 0.135),
    his = column(0.688, 0.30, 4, 0.345, 0.108, 0.135),
  }
  ov_text("Your goods", 0.17, 0.714, TF_CENTER_JUSTIFY, 0.9, INK)
  ov_text("Your soldiers", 0.17, 0.259, TF_CENTER_JUSTIFY, 0.9, INK)
  ov_text("You give", 0.5, 0.711, TF_CENTER_JUSTIFY, 1.1, INK)
  ov_text(tostring(self.name) .. " gives", 0.83, 0.714, TF_CENTER_JUSTIFY, 0.9, INK)
  ov_text("Soldiers", 0.83, 0.259, TF_CENTER_JUSTIFY, 0.9, INK)
  self.cols.own.gold = ov_text("", 0.16, 0.655, TF_CENTER_JUSTIFY, 1, INK)
  self.cols.his.gold = ov_text("", 0.815, 0.655, TF_CENTER_JUSTIFY, 1, INK)
  ov_text("Denars", 0.47, 0.655, 0x8, 1, INK)
  self.gold_box = game.create_number_box_overlay(0, 0, self.stock.gold + 1)
  game.overlay_set_position(self.gold_box, ppos(0.49, 0.65))
  self.gold_bar = game.create_slider_overlay(0, 0, self.stock.gold)
  game.overlay_set_position(self.gold_bar, ppos(0.5, 0.625))
  self.gold_shown = nil
  self.state = { ov_text("", 0.5, 0.155, TF_CENTER_JUSTIFY, 1, INK), ov_text("", 0.5, 0.125, TF_CENTER_JUSTIFY, 1, INK) }
  self.agree_btn = button(self, "Agree", 0.42, 0.025, function() tr.agree() end)
  button(self, "Cancel", 0.58, 0.025, function() tr.leave() end)
  self.dirty = true
end

-- The box and the slide bar for the gold report their number.
function tr:changed(obj, value)
  if obj ~= self.gold_box and obj ~= self.gold_bar then
    return false
  end
  if value ~= self.mine.gold then
    tr.give_gold(value - self.mine.gold)
  end
  return true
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
  tr.hide_details()
  for what, col in pairs(self.cols) do
    local o, item_click, men_click = tr.content(what)
    show_items(self, col, o.items, item_click)
    show_men(self, col, o.men, men_click)
    if col.gold then
      set_text(self, col.gold, o.gold .. " denars")
    end
  end
  if self.gold_shown ~= self.mine.gold then
    self.gold_shown = self.mine.gold
    game.overlay_set_val(self.gold_box, self.mine.gold)
    game.overlay_set_val(self.gold_bar, self.mine.gold)
  end
  local v = self.view or {}
  local text = self.hint or (v.my_ok and "You agreed. Waiting for " .. tostring(self.name) .. ".")
    or (v.his_ok and tostring(self.name) .. " agreed. Do you?")
  local parts = text and wrapped(text, 44) or { "Click what you want to give.", "Shift: ten soldiers at once." }
  for i, id in ipairs(self.state) do
    set_text(self, id, parts[i] or "")
    game.overlay_set_color(id, self.hint and INK_RED or (v.my_ok or v.his_ok) and INK_GREEN or INK)
  end
  set_text(self, self.agree_btn, v.my_ok and "Take back" or "Agree")
end

-- The item under the pointer may be another one in a moment.
function tr.hide_details()
  if tr.details then
    tr.details = false
    game.close_item_details()
  end
end

function tr:closed()
  tr.hide_details()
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
    tr.view, tr.hint, tr.send_at = nil, nil, nil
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
-- As in the game's own "name your kingdom" window.
local ask = { id = "wor_ask", mesh = MESH_LOAD_WINDOW, text = "" }

function ask:draw()
  ov_text(self.title, 0.5, 0.5, TF_CENTER_JUSTIFY, 1.2, INK)
  self.box = game.create_simple_text_box_overlay(0)
  game.overlay_set_position(self.box, ppos(0.4, 0.4))
  game.overlay_set_text(self.box, self.text)
  pcall(game.overlay_obtain_focus, self.box)
  button(self, "Done", 0.4, 0.15, function() self:finish() end)
  button(self, "Cancel", 0.6, 0.15, function() self.shut = true end)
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
