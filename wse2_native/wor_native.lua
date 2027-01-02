-- wor_native.lua : WoR yerel katman (FFI'li lua51.dll gerekir)
-- Exe adresleri Ghidra'daki VA ile verilir (taban 0x400000); ASLR icin calisma
-- anindaki tabana tasinir.  Kancalar: hedefin ilk N baytini (adres icermeyen,
-- tam komut sinirinda) trambolin'e kopyalar, basina JMP rel32 yazar.

local ok, ffi = pcall(require, "ffi")
if not ok then
  return { available = false, err = tostring(ffi) }
end

ffi.cdef [[
  void* GetModuleHandleA(const char*);
  int VirtualProtect(void*, size_t, unsigned long, unsigned long*);
  void* VirtualAlloc(void*, size_t, unsigned long, unsigned long);
  void* GetCurrentProcess(void);
  int FlushInstructionCache(void*, const void*, size_t);
]]

local C = ffi.C
local M = { available = true, ffi = ffi, hooks = {} }
local IMAGE_BASE = 0x400000
M.base = tonumber(ffi.cast("uintptr_t", C.GetModuleHandleA(nil)))

function M.addr(va) return M.base + (va - IMAGE_BASE) end
function M.ptr(va, ct) return ffi.cast(ct or "uint8_t*", M.addr(va)) end

function M.u32(p, off) return ffi.cast("uint32_t*", ffi.cast("uint8_t*", p) + (off or 0))[0] end
function M.i32(p, off) return ffi.cast("int32_t*", ffi.cast("uint8_t*", p) + (off or 0))[0] end
function M.set_i32(p, off, v) ffi.cast("int32_t*", ffi.cast("uint8_t*", p) + (off or 0))[0] = v end
function M.cstr(p) return ffi.string(ffi.cast("const char*", p)) end

local PAGE_EXECUTE_READWRITE = 0x40
local old = ffi.new("unsigned long[1]")

local function write_code(dst, bytes, n)
  assert(C.VirtualProtect(dst, n, PAGE_EXECUTE_READWRITE, old) ~= 0, "VirtualProtect")
  ffi.copy(dst, bytes, n)
  local tmp = ffi.new("unsigned long[1]")
  C.VirtualProtect(dst, n, old[0], tmp)
  C.FlushInstructionCache(C.GetCurrentProcess(), dst, n)
end

local function jmp_bytes(from, to)
  local b = ffi.new("uint8_t[5]")
  b[0] = 0xE9
  ffi.cast("int32_t*", b + 1)[0] = ffi.cast("int32_t", to - (from + 5))
  return b
end

local function nojit_cb(f)
  if jit and jit.off then jit.off(f, true) end
  return f
end

-- hook(name, va, nbytes, expect_hex, ctype, fn)
--   ctype : "void(__thiscall*)(void*)" gibi; fn(orig, ...) cagirilir,
--   orig(...) cagrilirsa asil fonksiyon calisir.
-- expect_hex: hedefin ilk nbytes'i (surum kontrolu; uyusmazsa kanca atilmaz).
function M.hook(name, va, nbytes, expect_hex, ctype, fn)
  if M.hooks[name] then return M.hooks[name] end
  local target = M.ptr(va)
  local have = {}
  for i = 0, nbytes - 1 do have[#have + 1] = string.format("%02x", target[i]) end
  have = table.concat(have)
  if have ~= expect_hex then
    return nil, ("%s: prologue mismatch %s ~= %s"):format(name, have, expect_hex)
  end
  -- trambolin: kopyalanan baytlar + JMP geri
  local tramp = ffi.cast("uint8_t*", C.VirtualAlloc(nil, 64, 0x3000, PAGE_EXECUTE_READWRITE))
  assert(tramp ~= nil, "VirtualAlloc")
  ffi.copy(tramp, target, nbytes)
  local back = jmp_bytes(tonumber(ffi.cast("uintptr_t", tramp + nbytes)), M.addr(va) + nbytes)
  ffi.copy(tramp + nbytes, back, 5)
  local orig = ffi.cast(ctype, tramp)
  local cb = ffi.cast(ctype, nojit_cb(function(...)
    local okc, r = pcall(fn, orig, ...)
    if not okc then
      M.last_error = tostring(r)
      if M.log then M.log(name .. " hook error: " .. M.last_error) end
      return orig(...)
    end
    return r
  end))
  local cbaddr = tonumber(ffi.cast("uintptr_t", cb))
  local patch = ffi.new("uint8_t[?]", nbytes)
  ffi.fill(patch, nbytes, 0x90)
  ffi.copy(patch, jmp_bytes(M.addr(va), cbaddr), 5)
  write_code(target, patch, nbytes)
  local h = { name = name, va = va, orig = orig, cb = cb, tramp = tramp, saved = have }
  M.hooks[name] = h
  return h
end

-- ============ WoR kancalari ============

-- 0x54efb0: ag hata kutusu (thiscall, this+0x78 = kod).  Kodlar:
-- 1 auth, 2 full, 3 full non-private, 4 password, 5 authorization key, 6 serial,
-- 7 username taken, 8/10 unable to connect, 9 connection lost, 11 banned,
-- 12 kicked, 13 username/password, 14 data mismatch, 15 bind socket, 16 sync error
M.NET_ERROR_VA = 0x54efb0
M.NET_ERROR_PROLOGUE = "558bec64a100000000"

-- handler(code, this) donusu:
--   true   -> yerel kutu gosterilmez, kod 0'a cekilir
--   sayi n -> kutu gosterilmez, kod n'e cekilir.  Profil ekrani (0x53a450) ve
--             sunucu listesi (0x51dfa0) kod sifir olmadikca bu fonksiyonu HER
--             karede cagirir; aralik disi bir kod (M.NET_TICK_CODE) birakmak
--             kancayi kare tikine cevirir (bekle / yeniden dene icin).
--   diger  -> asil fonksiyon calisir (yerel kutu).
M.NET_TICK_CODE = 0x7701  -- 1..16 disinda: asil fonksiyon bunu yalnizca sifirlar
function M.hook_net_error(handler)
  return M.hook("net_error", M.NET_ERROR_VA, 9, M.NET_ERROR_PROLOGUE,
    "void(__thiscall*)(void*)",
    function(orig, this)
      local code = M.i32(this, 0x78)
      if code ~= 0 then
        local r = handler(code, this)
        if r == true then
          M.set_i32(this, 0x78, 0)
          return
        elseif type(r) == "number" then
          M.set_i32(this, 0x78, r)
          return
        end
      end
      return orig(this)
    end)
end

-- ============ Ekran yoneticisi ============
-- 0xac35b8: ekran nesneleri dizisi (38 adet, indeks -> nesne).  0xac3650/54:
-- etkin ekran yigini (int indeks vektoru, begin/end).  Ana dongu (0x479ce0) her
-- karede ustteki ekranin vtable[+0x14]'unu cagirir: thiscall(this, float dt).
-- vtable: +4 kapanis, +8 ustune ekran gelince, +0xc acilis, +0x10 geri donus,
-- +0x14 kare, +0x24 "yigini temizle?", +0x28 imlec gorunur mu.
M.SCREENS_VA     = 0xac35b8
M.SCREEN_COUNT   = 38
M.STACK_BEGIN_VA = 0xac3650
M.STACK_END_VA   = 0xac3654
M.SCREEN_PUSH_VA = 0x4cbce0  -- stdcall(int): ekrani yigina iter
M.SCREEN_SET_VA  = 0x4cbc50  -- stdcall(int): gerekirse yigini bosaltip iter
M.SCREEN_POP_VA  = 0x4cbde0  -- void: ustteki ekrani kapatir
M.SCREEN_PUSH_PROLOGUE = "558bec8b4d0856"
M.FRAME_SLOT     = 5         -- vtable[+0x14]
M.MSGBOX_SET_VA  = 0x5f1db0  -- thiscall(screens[0], rgl_str* baslik, rgl_str* metin)
M.NET_STATE_VA   = 0xaff310  -- ag durum nesnesi (hata kodu +0x78)

-- vtable VA -> ad (bilinenler; digerleri dump ile cikarilir)
M.VT_NAMES = {
  [0x9eaca0] = "server_list",
  [0x9ef5d8] = "profile",
  [0x9f2a78] = "message_box",  -- ekran 0
  [0x9f23b4] = "mission",      -- ekran 10 (savas/gorev)
  [0x9ed184] = "map",          -- ekran 6 (dunya haritasi)
  -- 2026-12-12: kampanyada tek tek acilip ekran goruntusuyle tanindi
  [0x9ef610] = "popup",        -- ekran 1 (bos acilir pencere)
  [0x9eaf38] = "splash",       -- ekran 2 (ilk acilis)
  [0x9eaf0c] = "loading",      -- ekran 3 (yukleme)
  [0x9ebf44] = "main_menu",    -- ekran 4 (ana menu)
  [0x9eaee0] = "esc_menu",     -- ekran 5 (oyun ici Esc: Options/Save/Save As/Save & Exit)
  [0x9eaeb4] = "inventory",    -- ekran 7 (envanter/ganimet/ticaret)
  [0x9eae88] = "party",        -- ekran 8 (parti/asker degis-tokus)
  [0x9eae5c] = "window",       -- ekran 9, 23, 24 (tam ekran cerceveli pencere)
  [0x9e3310] = "character",    -- ekran 11 (karakter)
  [0x9ead50] = "game_menu",    -- ekran 18 (oyun menusu, acilista da)
  [0x9eacf8] = "notes",        -- ekran 21 (notlar/ansiklopedi)
  [0x9eaccc] = "presentation", -- ekran 22 (start_presentation tasiyicisi; WoR paneli)
}

-- Baglamsiz itilince guvenli olduklari denenmis ekranlar. Digerleri veri
-- bekliyor (ornek: 12 bos itilince cokme, 12.12.2026 15:50).
M.SAFE_PUSH = { [0] = true, [1] = true, [5] = true, [6] = true, [9] = true, [11] = true, [21] = true }

local u32p = function(va) return ffi.cast("uint32_t*", M.addr(va)) end

function M.to_va(rt) return rt - M.base + IMAGE_BASE end

function M.screen(i)
  if i < 0 or i >= M.SCREEN_COUNT then return nil end
  local p = u32p(M.SCREENS_VA)[i]
  if p == 0 then return nil end
  return ffi.cast("void*", p)
end

function M.screen_vt(i)
  local s = M.screen(i)
  if not s then return nil end
  return M.to_va(M.u32(s, 0))
end

function M.screen_name(i)
  local vt = M.screen_vt(i)
  return vt and M.VT_NAMES[vt] or nil
end

function M.find_screen(name_or_vt)
  for i = 0, M.SCREEN_COUNT - 1 do
    local vt = M.screen_vt(i)
    if vt and (vt == name_or_vt or M.VT_NAMES[vt] == name_or_vt) then return i end
  end
  return nil
end

function M.screen_stack()
  local b, e = u32p(M.STACK_BEGIN_VA)[0], u32p(M.STACK_END_VA)[0]
  local out = {}
  if b == 0 or e <= b then return out end
  local p = ffi.cast("int32_t*", b)
  for k = 0, (e - b) / 4 - 1 do out[#out + 1] = p[k] end
  return out
end

function M.top_screen(under)                     -- under: so many below the top
  local st = M.screen_stack()
  return st[#st - (under or 0)]
end

function M.push_screen(i)
  ffi.cast("void(__stdcall*)(int)", M.addr(M.SCREEN_PUSH_VA))(i)
end

function M.set_screen(i)
  ffi.cast("void(__stdcall*)(int)", M.addr(M.SCREEN_SET_VA))(i)
end

-- Yigin tek ekransa reddeder (bos yigin = ana dongu cop okur, cokme).
function M.pop_screen()
  if #M.screen_stack() <= 1 then return false end
  ffi.cast("void(*)(void)", M.addr(M.SCREEN_POP_VA))()
  return true
end

local function stack_sig()
  return tostring(u32p(M.STACK_END_VA)[0]) .. ":" .. tostring(M.top_screen())
end

-- Butun ekranlarin dokumu (yeni ekranlari adlandirmak icin)
function M.dump_screens()
  local lines = {}
  for i = 0, M.SCREEN_COUNT - 1 do
    local s = M.screen(i)
    if s then
      local vt = M.u32(s, 0)
      local h = M.frame_hooks[vt]
      local frame = h and h.origp or ffi.cast("uint32_t*", vt)[M.FRAME_SLOT]
      lines[#lines + 1] = ("%2d obj=%08x vt=%06x frame=%06x %s"):format(
        i, tonumber(ffi.cast("uintptr_t", s)), M.to_va(vt), M.to_va(frame),
        M.VT_NAMES[M.to_va(vt)] or "")
    end
  end
  lines[#lines + 1] = "stack=" .. table.concat(M.screen_stack(), ",")
  return table.concat(lines, "\n")
end

-- ---- motor dizesi (rgl string: {int, char*, kapasite, uzunluk, ic tampon[48]}) ----
ffi.cdef [[
  typedef struct { int32_t tag; char* p; int32_t cap; int32_t len; char buf[48]; } wor_rglstr;
]]
local function rgl(s)
  s = tostring(s)
  local st = ffi.new("wor_rglstr")
  local b = ffi.new("char[?]", #s + 1)
  ffi.copy(b, s, #s)
  st.p, st.cap, st.len = b, #s + 1, #s
  return st, b  -- b canli tutulmali (cagri bitene kadar)
end
M.rgl = rgl

-- Motorun kendi mesaj kutusu, kendi baslik/metnimizle (yerellestirme yok).
-- 0x54efb0 ile ayni sira: 5f1db0(screens[0], baslik, metin) + ekran 0'i it.
function M.msgbox(title, text)
  local s0 = M.screen(0)
  if not s0 then return nil, "screen0 yok" end
  local t, tb = rgl(title)
  local m, mb = rgl(text)
  ffi.cast("void(__thiscall*)(void*, void*, void*)", M.addr(M.MSGBOX_SET_VA))(s0, t, m)
  M.push_screen(0)
  local _ = tb, mb
  return true
end

function M.net_error_code() return M.i32(M.ptr(M.NET_STATE_VA), 0x78) end

-- Ag hata kutusunu (kancali) motorun yaptigi gibi cagir: kendi ciziminde
-- yerel kareyi atlayan ekranlar icin.
function M.pump_net_error()
  ffi.cast("void(__thiscall*)(void*)", M.addr(M.NET_ERROR_VA))(M.ptr(M.NET_STATE_VA))
end

-- ============ The engine's own menus while a game joins ============
-- A join passes through screens nobody needs to see: the main menu, the server
-- list (the connect runs from its frame, so it has to be open) and the profile.
-- Everything on them is hidden and cannot be clicked; the last two keep their
-- background, which wears our picture (mp_ui_bg.dds and mp_ui_profile.dds,
-- install_boot_art.py). The engine's own loading screen comes in between, with
-- another logo, a hint and no bar. All four get the logo, the bar and
-- the line of text of the very first loading screen, so that they look like one;
-- the main menu, black without its buttons, gets the picture too.
-- A screen keeps its window at +0x58, a window its parts at +0x270 (a vector).
-- Of a part: bit 0 of +0x16c, not drawn (0x68c430 sets it); +0xd8, what the
-- mouse did to it since the last frame (0x68af50 reads it).
M.PART_HIDE_VA = 0x68c430
M.PART_ADD_VA  = 0x621300
M.PART_EVENT_VA = 0x68af50
M.VEILED_SCREENS = { "server_list", "main_menu", "profile", "loading" }
M.list_idx = nil
M.veiled_idx = {}                                -- index -> name

-- The bar is made the way the loading screen makes its own (0x4e4fa0).
M.BAR_CODE = {
  new   = { 0x858194, "558bec83ec10eb0d" },      -- operator new
  part  = { 0x689840, "558bec83ec0856d9053c39a0", 8 },  -- a part's constructor (an address follows)
  mesh  = { 0x6699b0, "558bec83ec50538b5d08568b" },     -- finds a mesh by its name
  copy  = { 0x647f80, "558bec515356576890020000" },
  place = { 0x64be70, "558bec83e4f883ec24535657" },     -- a mesh's corners: from, to
}
M.MESHES_VA = 0xa5a630
-- left, bottom, right, top; the screen is 1 wide and 0.75 high. Where the first
-- loading screen (0x5c2d20) has them: its bar is at 0.1, 0.07, the meshes
-- stretched by 0.8/0.642 and 0.03/0.02; the logo is starting_game_logo_* in
-- game_variables.txt.
M.BAR_FRAME = { 0.0838, 0.0685, 0.9125, 0.1105 }
M.BAR_FILL  = { 0.0925, 0.0775, 0.9012, 0.1000 }
M.LOGO_BOX  = { 0, 0.65, 0.32, 0.73 }
M.TEXT_COLOUR = 0xffbbaa22
M.PART_VTABLE = 0x9fa5a0
M.join_text = "Joining..."
M.bar = nil
M.join_since = nil                               -- one bar for the whole join

local function starts(va, hex)
  return ffi.string(M.ptr(va), #hex / 2) == (hex:gsub("%x%x", function(h) return string.char(tonumber(h, 16)) end))
end

-- The engine's string: ?, text, room, length, room for 48. It copies what it keeps.
local function engine_string(words)
  words = words:sub(1, 47)
  local str = ffi.new("uint32_t[16]")
  local text = ffi.cast("char*", str + 4)
  ffi.copy(text, words)
  str[1], str[2], str[3] = tonumber(ffi.cast("uintptr_t", text)), 0x30, #words
  return str
end

local function bar_mesh(name)
  local str = engine_string(name)
  local found = ffi.cast("void*(__thiscall*)(void*, void*)", M.ptr(M.BAR_CODE.mesh[1]))(M.ptr(M.MESHES_VA), str)
  if found == nil then return nil end
  local copy = ffi.cast("void*(__thiscall*)(void*)", M.ptr(M.BAR_CODE.copy[1]))(found)
  return copy ~= nil and copy or nil
end

local function bar_place(mesh, box, share)
  local from, to = ffi.new("float[2]", box[1], box[2]), ffi.new("float[2]", box[1] + (box[3] - box[1]) * share, box[4])
  ffi.cast("void(__thiscall*)(void*, float*, float*)", M.ptr(M.BAR_CODE.place[1]))(mesh, from, to)
end

local function new_part(bottom)
  local part = ffi.cast("void*(__cdecl*)(size_t)", M.ptr(M.BAR_CODE.new[1]))(0x230)
  part = ffi.cast("void*(__thiscall*)(void*)", M.ptr(M.BAR_CODE.part[1]))(part)
  assert(M.ptr(M.PART_VTABLE) == ffi.cast("uint8_t*", M.u32(part, 0)), "not the part we know")
  local function method(slot, kind)
    return ffi.cast(kind, ffi.cast("void*", M.u32(ffi.cast("uint8_t*", M.u32(part, 0)), slot)))
  end
  method(0xf8, "void(__thiscall*)(void*, float*)")(part, ffi.new("float[2]", 0, bottom))    -- position
  method(0x78, "void(__thiscall*)(void*, float*)")(part, ffi.new("float[2]", 1, 0.04))      -- size
  return part, method
end

-- In the game's own letters, in the middle under the bar.
local function text_part(window, words)
  local part, method = new_part(0.025)
  ffi.cast("void(__thiscall*)(void*, void*)", M.ptr(M.PART_ADD_VA))(window, part)
  method(0x88, "void(__thiscall*)(void*, int)")(part, 0x10)                                 -- centred
  method(0x80, "void(__thiscall*)(void*, float*)")(part, ffi.new("float[2]", 0.03, 0.03))   -- letters
  method(0xc0, "void(__thiscall*)(void*, uint32_t)")(part, M.TEXT_COLOUR)
  -- last: the letters are made now, in the size set before
  method(0xcc, "void*(__thiscall*)(void*, float*, void*)")(part, ffi.new("float[4]"), engine_string(words))
  return tonumber(ffi.cast("uintptr_t", part))
end

local function bar_part(window, mesh, box, share)
  local part, method = new_part(0)
  method(0x94, "void(__thiscall*)(void*, int, void*)")(part, 0, mesh)
  bar_place(mesh, box, share)
  ffi.cast("void(__thiscall*)(void*, void*)", M.ptr(M.PART_ADD_VA))(window, part)
  return tonumber(ffi.cast("uintptr_t", part))
end

-- How full after so many seconds: it goes on where the first loading screen
-- ends, quick at first, never quite full.
function M.bar_share(seconds)
  return 0.97 - 0.27 * math.exp(-seconds / 4)
end

function M.make_bar(window, name)
  local bar = { mine = {} }
  if name == "main_menu" then
    local picture = bar_mesh("mp_ui_bg")
    if picture then bar.mine[bar_part(window, picture, { 0, 0, 1, 0.75 }, 1)] = true end
  end
  local logo = bar_mesh("warrider_logo")
  if logo then bar.mine[bar_part(window, logo, M.LOGO_BOX, 1)] = true end
  bar.mine[text_part(window, M.join_text)] = true
  local frame, fill = bar_mesh("progressbar"), bar_mesh("progressbar_handle")
  if not frame or not fill then return bar end
  bar.fill = fill
  bar.mine[bar_part(window, frame, M.BAR_FRAME, 1)] = true
  bar.mine[bar_part(window, fill, M.BAR_FILL, M.bar_share(os.clock() - M.join_since))] = true
  return bar
end

-- The parts of the screen on top, if it is one of ours to hide. A box with a
-- message leaves the screen under it in sight, every other one destroys it.
local function veiled_parts()
  local idx = M.top_screen()
  if idx and idx == M.box_idx then idx = M.top_screen(1) end
  if not idx or not M.veiled_idx[idx] then return nil end
  local at = M.u32(M.screen(idx), 0x58)
  if at == 0 then return nil end
  local window = ffi.cast("uint8_t*", at)
  local first, last = M.u32(window, 0x270), M.u32(window, 0x274)
  if first == 0 or last < first or last - first > 4 * 500 then return nil end
  local parts = {}
  for p = first, last - 4, 4 do
    local part = M.u32(ffi.cast("uint8_t*", p))
    if part ~= 0 then parts[#parts + 1] = part end
  end
  return parts, window, idx
end

function M.veil_list()
  local parts, window, idx = veiled_parts()
  if not parts then return 0 end
  local name = M.veiled_idx[idx]
  if name == "main_menu" then                   -- it shows itself as a film, with black stripes
    M.ptr(0xa86335)[0], M.ptr(0xa7ed95)[0], M.ptr(0xa7ed96)[0] = 0, 0, 0
  end
  if M.bar_on then
    M.join_since = M.join_since or os.clock()
    if not M.bar then
      M.bar = {}                                 -- one try for each time it opens
      local ok, bar = pcall(M.make_bar, window, name)
      if ok then M.bar = bar elseif M.log then M.log("no loading bar: " .. tostring(bar)) end
    elseif M.bar.fill then
      bar_place(M.bar.fill, M.BAR_FILL, M.bar_share(os.clock() - M.join_since))
    end
  end
  local n, mine = 0, M.bar and M.bar.mine or {}
  for _, part in ipairs(parts) do
    if not mine[part] then
      local flags = ffi.cast("uint8_t*", part) + 0x16c
      if flags[0] % 2 == 0 then flags[0] = flags[0] + 1 end
      n = n + 1
    end
  end
  return n
end

-- Before the screen's own frame looks: nobody clicked anything.
function M.deafen()
  for _, part in ipairs(veiled_parts() or {}) do
    ffi.cast("uint32_t*", part + 0xd8)[0] = 0
  end
end

-- ---- "Start a New Game" without the mouse ----
-- The main menu keeps its buttons at +0x98 (tutorial), +0x9c (start a new game),
-- +0xa0 (multiplayer) ... and asks each of them in its own frame: +0x5c of the
-- button with 0x10000, "were you clicked since the last frame?" (MENU_ASKS).
-- The same mark put there by us, before that frame, is a click: it needs no
-- mouse, no window in front and no screen.
M.MENU_ASKS = { 0x4d8924, "8b8e9c00000085c9747e8b0168000001008b405cffd084c0" }
M.START_BUTTON, M.PART_ASK_SLOT, M.CLICKED = 0x9c, 0x5c, 0x10000

-- Call it from the frame hook of the main menu. true: the button has the click.
function M.click_start()
  local idx = M.top_screen()
  if not idx or M.screen_name(idx) ~= "main_menu" then return false, "not in the main menu" end
  if not (starts(M.MENU_ASKS[1], M.MENU_ASKS[2]) and starts(M.PART_EVENT_VA, "558bec8b91d8000000568b750885d6")) then
    return false, "another engine version"
  end
  local button = M.u32(M.screen(idx), M.START_BUTTON)
  if button == 0 then return false, "no such button" end
  local methods = ffi.cast("uint8_t*", M.u32(ffi.cast("uint8_t*", button)))
  if M.to_va(M.u32(methods, M.PART_ASK_SLOT)) ~= M.PART_EVENT_VA then return false, "not a button" end
  local mark = ffi.cast("uint32_t*", ffi.cast("uint8_t*", button) + 0xd8)
  if math.floor(mark[0] / M.CLICKED) % 2 == 0 then mark[0] = mark[0] + M.CLICKED end
  return true
end

-- From now on these screens are never seen. Needs hook_screen_push and hook_frames.
function M.hide_server_list()
  if not (starts(M.PART_HIDE_VA, "83896c01000001c3") and starts(M.PART_ADD_VA, "558bec568bf18d4508508d8e70020000")
      and starts(M.PART_EVENT_VA, "558bec8b91d8000000568b750885d6")) then
    return nil, "another engine version: the server list stays as it is"
  end
  M.list_idx = M.find_screen("server_list")
  M.box_idx = M.find_screen("message_box")
  for _, name in ipairs(M.VEILED_SCREENS) do
    local idx = M.find_screen(name)
    if idx then M.veiled_idx[idx] = name end
  end
  M.bar_on = true
  for _, code in pairs(M.BAR_CODE) do
    M.bar_on = M.bar_on and starts(code[1], code[3] and code[2]:sub(1, 2 * code[3]) or code[2])
  end
  return M.list_idx
end

local function veil()
  local ok, err = pcall(M.veil_list)
  if ok and err > 0 and err ~= M.veiled then
    M.veiled = err
    if M.log then M.log(tostring(M.veiled_idx[M.top_screen()]) .. ": " .. err .. " parts hidden, bar " .. tostring(M.bar and M.bar.fill ~= nil)) end
  end
  if not ok then
    M.veiled_idx = {}
    if M.log then M.log("server list not hidden: " .. tostring(err)) end
  end
end

-- handler(index) -> nil (devam) | sayi (baska ekrana yonlendir)
function M.hook_screen_push(handler)
  return M.hook("screen_push", M.SCREEN_PUSH_VA, 7, M.SCREEN_PUSH_PROLOGUE,
    "void(__stdcall*)(int)",
    function(orig, i)
      local r = handler(i)
      if type(r) == "number" then i = r end
      if i ~= M.box_idx then M.bar = nil end     -- it went with the last screen's window
      orig(i)
      if M.screen_name(i) == "mission" then M.join_since = nil end
      veil()                                     -- before its first picture
    end)
end

-- Her ekranin kare slotunu (vtable[+0x14]) degistirir.
-- handler(index, this, dt) -> true ise yerel kare atlanir (ekrani biz yonetiriz).
M.frame_hooks = {}
local function patch_u32(p, v)
  assert(C.VirtualProtect(p, 4, PAGE_EXECUTE_READWRITE, old) ~= 0, "VirtualProtect")
  ffi.cast("uint32_t*", p)[0] = v
  local tmp = ffi.new("unsigned long[1]")
  C.VirtualProtect(p, 4, old[0], tmp)
end

-- only: { [index] = anything } of the screens it is for, or nil for all of them
function M.hook_frames(handler, only)
  local by_obj = {}
  for i = 0, M.SCREEN_COUNT - 1 do
    local s = M.screen(i)
    if s then by_obj[tonumber(ffi.cast("uintptr_t", s))] = i end
  end
  local n = 0
  for i = 0, M.SCREEN_COUNT - 1 do
    local s = M.screen(i)
    if s and (only == nil or only[i]) then
      local vt = M.u32(s, 0)
      if not M.frame_hooks[vt] then
        local slot = ffi.cast("uint32_t*", vt) + M.FRAME_SLOT
        local origp = slot[0]
        local orig = ffi.cast("void(__thiscall*)(void*, float)", origp)
        local cb = ffi.cast("void(__thiscall*)(void*, float)", nojit_cb(function(this, dt)
          local idx = by_obj[tonumber(ffi.cast("uintptr_t", this))] or -1
          local before = stack_sig()
          local okc, skip = pcall(handler, idx, this, dt)
          -- Kanca yigini degistirdiyse bu ekranin yerel karesi calismaz:
          -- ornegin kapatilmis mesaj kutusunun karesi kendini bir daha kapatir.
          if stack_sig() ~= before then skip = true end
          if not okc then
            M.last_error = tostring(skip)
            if M.log then M.log("frame hook error: " .. M.last_error) end
            skip = false
          end
          local hidden = M.veiled_idx[idx]
          if hidden then pcall(M.deafen) end
          if skip ~= true then orig(this, dt) end
          if hidden then veil() end              -- its frame shows some parts again
        end))
        patch_u32(slot, tonumber(ffi.cast("uintptr_t", cb)))
        M.frame_hooks[vt] = { slot = slot, origp = origp, orig = orig, cb = cb }
        n = n + 1
      end
    end
  end
  return n
end

-- ============ Map parties ============
-- WSE2's own multiplayer campaign moves another player's party by writing its
-- position and, apart from it, the spot it is walking to. The script operation
-- party_set_position also resets that spot to the new position, so the horse
-- stops and starts again. These calls write the two the engine's way.
M.GAME_VA       = 0xa556e8  -- mbGame*
M.GET_PARTY_VA  = 0x4b9e00  -- thiscall(game, id) -> party
M.GET_FACE_VA   = 0x4ba5d0  -- thiscall(-, float xy[2], near face) -> map face or nil
M.REPLICATE_VA  = 0x575560  -- thiscall(party, float pos[4]): position, height, face
M.PARTY_PROLOGUES = { [0x4b9e00] = "558bec56ff7508", [0x575560] = "558bec83ec108b4508" }

local P_POS, P_NEXT, P_FACE = 0x90, 0x210, 0x5220
local P_PATH, P_REPATH, P_MODE, P_GOAL, P_GOAL_FACE = 0x5228, 0x5230, 0x5240, 0x5244, 0x524c

-- True when this is the game build the addresses belong to.
function M.party_ready()
  if M.party_ok == nil then
    M.party_ok = true
    for va, want in pairs(M.PARTY_PROLOGUES) do
      local p, have = M.ptr(va), {}
      for i = 0, #want / 2 - 1 do have[#have + 1] = string.format("%02x", p[i]) end
      if table.concat(have) ~= want then M.party_ok = false end
    end
    if M.party_ok then
      M.c_party = ffi.cast("uint8_t*(__thiscall*)(void*, int)", M.addr(M.GET_PARTY_VA))
      M.c_face = ffi.cast("void*(__thiscall*)(void*, float*, void*)", M.addr(M.GET_FACE_VA))
      M.c_place = ffi.cast("void(__thiscall*)(void*, float*)", M.addr(M.REPLICATE_VA))
      M.v_pos, M.v_goal = ffi.new("float[4]"), ffi.new("float[4]")
    end
  end
  return M.party_ok
end

-- Put an ACTIVE party at x,y, walking to gx,gy (map units; gx nil: it stands).
-- False when a spot is off the map; nothing is changed then.
function M.party_walk(id, x, y, gx, gy)
  if not M.party_ready() then return false end
  local game = ffi.cast("void**", M.addr(M.GAME_VA))[0]
  if game == nil then return false end
  local p = M.c_party(game, id)
  if p == nil or M.i32(p, 8) ~= id then return false end
  local near = ffi.cast("void**", p + P_FACE)[0]
  local pos, goal = M.v_pos, M.v_goal
  pos[0], pos[1], pos[2], pos[3] = x, y, 0, 0
  if M.c_face(game, pos, near) == nil then return false end
  goal[0], goal[1] = gx or x, gy or y
  local face = M.c_face(game, goal, near)
  if face == nil then
    goal[0], goal[1], gx = x, y, nil
  end
  M.c_place(p, pos)
  local nxt, to = ffi.cast("float*", p + P_NEXT), ffi.cast("float*", p + P_GOAL)
  nxt[0], nxt[1], to[0], to[1] = goal[0], goal[1], goal[0], goal[1]
  M.set_i32(p, P_PATH, 0)    -- straight there, no path of its own
  M.set_i32(p, P_REPATH, 0)
  M.set_i32(p, P_MODE, gx and 1 or 0)
  if gx then ffi.cast("void**", p + P_GOAL_FACE)[0] = face end
  return true
end

-- JIT kapali (global).  Derlenmis koddan yapilan bir C cagrisi (FFI ya da
-- trace stitching ile game.* gibi klasik C fonksiyonlari) bizim geri
-- cagrimizi tetiklerse LuaJIT "bad callback" ile cokuyor; game.* cagrilari
-- ekran degistirip kancalarimizi tetikleyebildigi icin hedefli kapatma
-- yetmiyor.  Yorumlayici yeterince hizli (canli olculdu).
-- ============ Options the server decides ============
-- The Options screen is the engine's own code. What belongs to a game of one
-- (damage, AI, battle size, campaign AI), the cheats and the Edit Mode are
-- left out: a jump goes over the code that makes a row or a tab, and over the
-- code that reads that row every frame. Both ends of every jump are checked
-- first; with another build of the game nothing is changed.
--   { from, its bytes, to, its bytes }
M.OPTION_CUTS = {
  { 0x465487, "f30f10878c000000", 0x466be2, "f30f10878c000000" },  -- Battle: make damage ... battle size
  { 0x469312, "8b8f4c0100006800", 0x4696ee, "8b8f840100006800" },  -- Battle: read them
  { 0x52cd40, "8d4424306a138d4c", 0x52cdf0, "8d8424b00000006a" },  -- the Campaign tab
  { 0x52d158, "8d4424706a148d4c", 0x52d215, "8b5d08ff77048b03" },  -- the Edit Mode tab
  { 0x52ef08, "0f8498000000", 0x52efa6, "8b4e108b01ff90dc" }  ,  -- the difficulty in percent
}

-- { address, type, value }: the same for everybody.
M.OPTION_VALUES = {
  { 0xa555f5, "uint8_t*", 0 },   -- cheats: off
  { 0xa5562c, "uint8_t*", 0 },   -- Edit Mode: off
  { 0xa4adbc, "float*", 1.0 },   -- damage to the player: normal
  { 0xa4adb8, "float*", 1.0 },   -- damage to friends: normal
  { 0xa4adc4, "int32_t*", 0 },   -- combat AI: good
  { 0xa4ad30, "int32_t*", 2 },   -- combat speed: normal
  { 0xa4aef8, "float*", 1.0 },   -- battle size: the largest
  { 0xa4af14, "int32_t*", 2 },   -- campaign AI: what the world has always run with
}

local function bytes_at(va, n)
  local p, have = M.ptr(va), {}
  for i = 0, n - 1 do have[#have + 1] = string.format("%02x", p[i]) end
  return table.concat(have)
end

function M.cut_options()
  for _, c in ipairs(M.OPTION_CUTS) do
    for i = 1, 3, 2 do
      local have = bytes_at(c[i], #c[i + 1] / 2)
      if have ~= c[i + 1] then
        return nil, string.format("options: 0x%x is %s, not %s", c[i], have, c[i + 1])
      end
    end
  end
  for _, c in ipairs(M.OPTION_CUTS) do
    write_code(M.ptr(c[1]), jmp_bytes(M.addr(c[1]), M.addr(c[3])), 5)
  end
  M.options_cut = true
  return true
end

-- Called every frame, so neither the settings file nor the console counts.
function M.hold_options()
  if M.options_cut then
    for _, v in ipairs(M.OPTION_VALUES) do
      M.ptr(v[1], v[2])[0] = v[3]
    end
  end
end

local function nojit(f) if jit and jit.off then jit.off(f, true) end return f end
M.nojit = nojit
if jit and jit.off then jit.off() end

return M
