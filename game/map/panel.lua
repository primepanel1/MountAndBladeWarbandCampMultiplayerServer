-- WoR native layer (FFI lua51.dll + wor_native.lua): screen API, our own
-- message box, screen-change log, native_cmd.txt for no-click tests / admin,
-- and BOX events from the server (/warband/event/<slot|all>/BOX/<text>,
-- "\n" = new line). The server keeps the stock DLL: native stays off there.

-- for the files after this one:
local WOR_TITLE, NATIVE_CMD_FILE, NATIVE_OUT_FILE, N_, native_cmd_last, native_cmd_next, box_close_at,
  wor_box, TI_PRSNT_LOAD, TI_PRSNT_RUN, TI_PRSNT_STATE, PRSNTF_MANUAL_END_ONLY, TF_LEFT_ALIGN,
  TF_CENTER_JUSTIFY, KEY_F9, KEY_ESCAPE, panel, panel_note, panel_is_open, ppos, ov_rect, ov_text, guard,
  panel_open, panel_close

do
tick_n_native = 0
tick_ms_sum = 0
WOR_TITLE = "War of Realms"
NATIVE_CMD_FILE = "native_cmd.txt"
NATIVE_OUT_FILE = "native_out.txt"
N_ = nil
native_cmd_last = nil
native_cmd_next = 0
box_close_at = nil

function wor_box(text, auto_close)
  if not N_ then
    pcall(game.display_message, tostring(text))
    return false
  end
  local ok, r, err = pcall(N_.msgbox, WOR_TITLE, text)
  status("WOR BOX ok=" .. tostring(ok and r) .. " " .. tostring(err or (not ok and r) or "") .. " : " .. tostring(text))
  box_close_at = (ok and r and auto_close) and (os.time() + auto_close) or nil
  return ok and r
end
_G.wor_box = wor_box

-- WoR panel: our own window, drawn with WSE2 game.addPrsnt (overlays), not a
-- module presentation. F9 on the map toggles it; the server can open it with
-- its own content: /warband/event/<slot|all>/PANEL/<title>|<line>\n<line>...
-- Constants (header_triggers / header_presentations / ID_meshes of LitdumSrc):
TI_PRSNT_LOAD, TI_PRSNT_RUN, TI_PRSNT_STATE = -60, -61, -62
PRSNTF_MANUAL_END_ONLY = 2
TF_LEFT_ALIGN, TF_CENTER_JUSTIFY = 0x4, 0x10
local MESH_WHITE_PLANE = 75 -- 0.02 x 0.02 screen units at size 1
KEY_F9, KEY_ESCAPE = 0x43, 0x01
local PANEL_ROWS = 12
panel = { idx = nil, ov = {}, rows = {}, last_run = -1e9, next_draw = 0,
  log = {}, title = nil, server_lines = nil, want_close = false }

function panel_note(text)
  local ts = "?"
  pcall(function()
    ts = os.date("%H:%M")
  end)
  table.insert(panel.log, ts .. "  " .. tostring(text):gsub("\n", " "))
  while #panel.log > 6 do
    table.remove(panel.log, 1)
  end
end

_G.wor_panel_note = panel_note

function panel_is_open()
  return now_ms() - panel.last_run < 600
end

function ppos(x, y)
  local p = game.pos.new()
  p.o.x, p.o.y = x, y
  return p
end

function ov_rect(x, y, w, h, color, alpha)
  local id = game.create_mesh_overlay(0, MESH_WHITE_PLANE)
  game.overlay_set_position(id, ppos(x, y))
  game.overlay_set_size(id, ppos(w * 50, h * 50))
  game.overlay_set_color(id, color)
  game.overlay_set_alpha(id, alpha)
  return id
end

function ov_text(text, x, y, flags, size, color)
  local id = game.create_text_overlay(0, text, flags)
  game.overlay_set_position(id, ppos(x, y))
  game.overlay_set_size(id, ppos(size, size))
  game.overlay_set_color(id, color or 0xFFFFFF)
  return id
end

-- The Esc menu's own look: another picture every time, and the board its
-- buttons stand on. game/esc_menu.py makes both and writes esc_menu.txt.
do -- a block: the whole file may have only 200 locals of its own
local MESH_PICTURE = 567 -- mesh_main_menu_background: 1 x 1, whole texture
local esc_last = nil

local ESC_INK, ESC_RED = 0x201C18, 0x9E4A37
local esc_words, esc_plate, esc_x = {}, { 0, 0 }, 0

-- How much larger than the game's screen a picture must be to cover the window:
-- the screen is the 16:9 middle of it, and the rest stays black.
local function window_cover()
  local cover = 1
  pcall(function()
    local ffi = N_.ffi
    if not _G.wor_rect_known then
      ffi.cdef [[
        typedef struct { long l, t, r, b; } wor_rect;
        void* GetActiveWindow(void);
        int GetClientRect(void*, wor_rect*);
      ]]
      _G.wor_rect_known = true
    end
    local user, r = ffi.load("user32"), ffi.new("wor_rect")
    if user.GetClientRect(user.GetActiveWindow(), r) ~= 0 and r.b > 0 and r.r > 0 then
      local shape = tonumber(r.r) / tonumber(r.b) / (16 / 9)
      cover = math.min(3, math.max(shape, 1 / shape))
    end
  end)
  return cover * 1.002
end

local function ov_picture(material, x, y, w, h)
  local id = game.create_mesh_overlay(0, MESH_PICTURE)
  game.overlay_set_material(id, material)
  game.overlay_set_position(id, ppos(x, y))
  game.overlay_set_size(id, ppos(w, h))
  return id
end

_G.wor_esc_menu = function()
  local ok, err = pcall(function()
    local f = io.open("esc_menu.txt", "r")
    if not f then
      return
    end
    local many, board = f:read("*n"), {}
    for i = 1, 4 do
      board[i] = f:read("*n")
    end
    esc_plate = { f:read("*n"), f:read("*n") }
    f:read("*l")
    esc_words, esc_x = {}, board[1] + board[3] / 2
    for line in f:lines() do
      local y, text = line:match("^(%S+) (.+)$")
      esc_words[#esc_words + 1] = { y = tonumber(y), text = text }
    end
    f:close()
    if not esc_last then
      math.randomseed(os.time())    -- or every start of the game shows them in the same order
    end
    local n = math.random(many)
    if n == esc_last then
      n = n % many + 1
    end
    esc_last = n
    local s = window_cover()
    ov_picture("wor_esc_" .. n, 0.5 - s / 2, 0.375 - s * 0.375, s, s * 0.75)
    ov_picture("wor_esc_board", board[1], board[2], board[3], board[4])
    for _, word in ipairs(esc_words) do     -- over the game's own, which the board hides
      word.id = ov_text(word.text, esc_x, word.y - 0.015, TF_CENTER_JUSTIFY, 1.25, ESC_INK)
    end
    status(string.format("ESC menu picture %d of %d, cover %.3f", n, many, s))
  end)
  if not ok then
    status("ESC menu ERROR " .. tostring(err))
  end
end

-- Every frame: the word under the mouse turns red.
_G.wor_esc_frame = function()
  local ok, err = pcall(function()
    game.set_fixed_point_multiplier(1000)
    game.mouse_get_position(50)
    local x, y = lhs("position_get_x", 50) / 1000, lhs("position_get_y", 50) / 1000
    for _, word in ipairs(esc_words) do
      local on = math.abs(x - esc_x) < esc_plate[1] / 2 and math.abs(y - word.y) < esc_plate[2] / 2
      if on ~= word.on then
        word.on = on
        game.overlay_set_color(word.id, on and ESC_RED or ESC_INK)
      end
    end
  end)
  if not ok and #esc_words > 0 then
    esc_words = {}                  -- once, not every frame
    status("ESC menu mouse ERROR " .. tostring(err))
  end
end
end

local function panel_lines()
  local out = { "Server: " .. (link.up and "connected" or "no connection"), "" }
  if panel.server_lines then
    for _, l in ipairs(panel.server_lines) do
      out[#out + 1] = l
    end
  else
    out[#out + 1] = "Server messages:"
    if #panel.log == 0 then
      out[#out + 1] = "  (none yet)"
    end
    for _, l in ipairs(panel.log) do
      out[#out + 1] = "  " .. l
    end
  end
  return out
end

local function panel_draw()
  local lines = panel_lines()
  for i = 1, PANEL_ROWS do
    local text = lines[i] or ""
    if panel.rows[i] ~= text and panel.ov["row" .. i] then
      panel.rows[i] = text
      game.overlay_set_text(panel.ov["row" .. i], text)
    end
  end
end

local function panel_on_load()
  panel.ov, panel.rows = {}, {}
  panel.last_run = now_ms()
  game.presentation_set_duration(999999)
  -- window: dark body, gold title bar, thin gold frame
  ov_rect(0.18, 0.12, 0.64, 0.56, 0x000000, 0xD0)
  ov_rect(0.18, 0.62, 0.64, 0.06, 0x6B4A16, 0xF0)
  ov_rect(0.18, 0.12, 0.64, 0.004, 0xC9A04A, 0xFF)
  ov_rect(0.18, 0.676, 0.64, 0.004, 0xC9A04A, 0xFF)
  ov_rect(0.18, 0.12, 0.003, 0.56, 0xC9A04A, 0xFF)
  ov_rect(0.817, 0.12, 0.003, 0.56, 0xC9A04A, 0xFF)
  panel.ov.title = ov_text(panel.title or "War of Realms", 0.5, 0.637, TF_CENTER_JUSTIFY, 1.3, 0xF5E2B0)
  panel.shown_title = panel.title
  for i = 1, PANEL_ROWS do
    panel.ov["row" .. i] = ov_text("", 0.21, 0.585 - (i - 1) * 0.034, TF_LEFT_ALIGN, 0.9,
      i == 1 and 0xE8E8E8 or 0xC8C8C8)
  end
  panel.ov.close = game.create_game_button_overlay(0, "Close")
  game.overlay_set_position(panel.ov.close, ppos(0.5, 0.14))
  ov_text("F9 / Esc", 0.79, 0.135, 0x8, 0.7, 0x9A9A9A)
  panel_draw()
end

local function panel_on_run()
  local t = now_ms()
  panel.last_run = t
  if panel.want_close or cf("key_clicked", KEY_ESCAPE) or cf("key_clicked", KEY_F9) then
    panel.want_close = false
    game.presentation_set_duration(0)
    return
  end
  if t >= panel.next_draw then
    panel.next_draw = t + 250
    if panel.shown_title ~= panel.title then
      panel.shown_title = panel.title
      game.overlay_set_text(panel.ov.title, panel.title or "War of Realms")
    end
    panel_draw()
  end
end

local function panel_on_state()
  local obj = game.store_trigger_param_1(0)
  if obj == panel.ov.close then
    game.presentation_set_duration(0)
  end
end

local panel_err_logged = false
function guard(f)
  return function()
    local ok, err = pcall(f)
    if not ok and not panel_err_logged then
      panel_err_logged = true
      status("PANEL ERROR " .. tostring(err))
    end
  end
end

function panel_open()
  if panel_is_open() then
    return "already open"
  end
  if not panel.idx then
    panel.idx = game.addPrsnt({
      id = "wor_panel",
      flags = { PRSNTF_MANUAL_END_ONLY },
      triggers = {
        [TI_PRSNT_LOAD] = guard(panel_on_load),
        [TI_PRSNT_RUN] = guard(panel_on_run),
        [TI_PRSNT_STATE] = guard(panel_on_state),
      },
    })
    status("PANEL addPrsnt idx=" .. tostring(panel.idx))
  end
  game.start_presentation(panel.idx)
  panel.last_run = now_ms() -- the first key press must not reopen it
  status("PANEL open")
  return "open " .. tostring(panel.idx)
end

function panel_close()
  if panel_is_open() then
    panel.want_close = true
    return "closing"
  end
  return "not open"
end

local panel_key_block = 0
local function panel_key_tick()
  if panel_is_open() or now_ms() < panel_key_block then
    return
  end
  if cf("key_clicked", KEY_F9) then
    panel_key_block = now_ms() + 400
    local ok, r = pcall(panel_open)
    if not ok then
      status("PANEL open ERROR " .. tostring(r))
    end
  end
end

_G.wor_panel_key_tick = panel_key_tick

link_on("PANEL", function(data)
  local d = tostring(data or "")
  local title, body = d:match("^([^|]*)|(.*)$")
  panel.title = (title and title ~= "") and title or nil
  panel.server_lines = {}
  for l in ((body or d):gsub("\\n", "\n") .. "\n"):gmatch("([^\n]*)\n") do
    panel.server_lines[#panel.server_lines + 1] = l
  end
  if #panel.server_lines == 0 then
    panel.server_lines, panel.title = nil, nil
  end
  if panel_is_open() then
    panel.next_draw = 0 -- the run trigger redraws title and rows
  else
    local ok, r = pcall(panel_open)
    status("PANEL from server ok=" .. tostring(ok) .. " " .. tostring(r))
  end
end)
end
