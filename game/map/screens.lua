
do
local function native_cmd_poll()
  local now = os.time()
  if now < native_cmd_next then
    return
  end
  native_cmd_next = now + 1
  local f = io.open(NATIVE_CMD_FILE, "r")
  if not f then
    return
  end
  local line = f:read("*l")
  f:close()
  if not line or line == "" or line == native_cmd_last then
    return
  end
  native_cmd_last = line
  local id, cmd, a, b = line:match("^([^|]*)|([^|]*)|?([^|]*)|?(.*)$")
  local okc, out = pcall(function()
    if cmd == "dump" then
      return N_.dump_screens()
    elseif cmd == "nqdump" then
      -- nqdump: every shared map party (nid) with its type, position and
      -- attachment, to nqdump.txt, for comparing the clients
      local f = io.open("nqdump.txt", "w")
      local n = 0
      pcall(game.set_fixed_point_multiplier, 1000)
      for nid, p in pairs(nq.pid_of) do
        if cf("party_is_active", p) then
          pcall(game.party_get_position, 7, p)
          f:write(string.format("%d,%d,%d,%d,%d,%d,%d\n", nid, p, lhs("party_get_slot", p, nq.s_type) or -1,
            lhs("position_get_x", 7) or 0, lhs("position_get_y", 7) or 0,
            lhs("party_get_attached_to", p) or -1, lhs("party_get_slot", p, 1001) or 0))
          n = n + 1
        end
      end
      f:close()
      return "nqdump " .. n .. " at " .. now_ms()
    elseif cmd == "gv" then
      -- gv|<global variable name without $>|<new value, optional>
      if tonumber(b) then
        sv(a, tonumber(b))
      end
      return "gv " .. a .. " = " .. tostring(gv(a, nil))
    elseif cmd == "msgbox" then
      local text = (b or ""):gsub("\\n", "\n")
      return tostring(N_.msgbox(a ~= "" and a or WOR_TITLE, text))
    elseif cmd == "push" or cmd == "push!" then
      -- push!|n skips the safety list (screens that need data crash when pushed bare)
      local n = tonumber(a)
      if cmd == "push" and not (N_.SAFE_PUSH and N_.SAFE_PUSH[n]) then
        return "refused: screen " .. tostring(a) .. " not in SAFE_PUSH (use push!)"
      end
      N_.push_screen(n)
      return "pushed " .. a
    elseif cmd == "set" then
      N_.set_screen(tonumber(a))
      return "set " .. a
    elseif cmd == "pop" then
      return tostring(N_.pop_screen())
    elseif cmd == "op" then
      -- op|<game function>|n,n,... : e.g. op|change_screen_view_character|
      local fn = game[a]
      if type(fn) ~= "function" then
        return "no op " .. tostring(a)
      end
      local args = {}
      for v in (b or ""):gmatch("[^,]+") do
        args[#args + 1] = tonumber(v)
      end
      local r = { pcall(fn, unpack(args)) }
      return "op " .. a .. " -> " .. tostring(r[1]) .. " " .. tostring(r[2])
    elseif cmd == "stacks" then
      -- stacks|<lord troop id>: party and army as this client has it
      local tid = tonumber(a)
      local p = tid and _G.wor_npc_party and _G.wor_npc_party(tid)
      return "lord " .. tostring(tid) .. " party " .. tostring(p) .. " "
        .. ((p and p > 0) and _G.wor_lord_stacks_str(p) or "none")
        .. " fixes=" .. tostring(_G.wor_npc_stack_fixes and _G.wor_npc_stack_fixes() or "?")
    elseif cmd == "lordstate" then
      -- lordstate|<lord tid>: faction, prisoner slot and place (map units x 1000) here
      local tid = tonumber(a)
      local at, p = "", tid and _G.wor_npc_party(tid)
      if p and p > 0 then
        pcall(game.set_fixed_point_multiplier, 1000)
        pcall(game.party_get_position, 7, p)
        at = " x=" .. tostring(lhs("position_get_x", 7)) .. " y=" .. tostring(lhs("position_get_y", 7))
      end
      return "lord " .. tostring(tid) .. " fac=" .. tostring(lhs("store_troop_faction", tid))
        .. " prisoner_of=" .. tostring(lhs("troop_get_slot", tid, 8)) .. " party=" .. tostring(_G.wor_npc_party(tid))
        .. " applied=" .. _G.wor_nl.applied .. " changes=" .. _G.wor_nl.changes .. at
    elseif cmd == "prisoners" then
      -- prisoners|<troop id>: how many of them the main party holds
      return "prisoners " .. tostring(lhs("party_count_prisoners_of_type", 0, tonumber(a)))
    elseif cmd == "pve" then
      -- pve|<party>|<mode>: what the encounter menu option sets (tests)
      sv("g_encountered_party", tonumber(a))
      sv("g_rp_pve_party", tonumber(a))
      sv("g_rp_pve_mode", tonumber(b) or 2)
      return "pve flag set for party " .. tostring(a)
    elseif cmd == "king" then
      return _G.wor_king.command(a, b)
    elseif cmd == "siege" then
      -- siege: every town and castle; siege|<1..4>|<center>: what its menu sets;
      -- siege|men|<center>,<troop>,<n>: soldiers from the army into the garrison (tests)
      return _G.wor_siege.command(a, b)
    elseif cmd == "help" then
      -- help|1 or help|2: click Join / Stay out in the open help menu (tests)
      local ui = gv("g_rp_help_open", 0)
      sv("g_rp_help_open", 0)
      sv("g_rp_help_answer", tonumber(a) or 2)
      if ui == 2 then
        game.change_screen_return()
      end
      return "help menu state was " .. tostring(ui)
    elseif cmd == "capt" then
      -- capt|<escape %>: a lord's escape chance after his defeat (tests; Native 70)
      local L = _G.wor_lordcap
      if L and tonumber(a) then
        L.ESCAPE_PCT = tonumber(a)
      end
      return "lord escape pct " .. tostring(L and L.ESCAPE_PCT)
    elseif cmd == "near" then
      -- near: the closest world parties (lords and stand-ins) to the player
      local W = _G.wor_pve_near
      return W and W() or "n/a"
    elseif cmd == "others" then
      -- others: the other players' parties as this client shows them
      return _G.wor_others()
    elseif cmd == "walk" then
      -- walk|<x>|<y>: the player's own party goes there (map units x 1000)
      return _G.wor_walk(tonumber(a), tonumber(b))
    elseif cmd == "facrel" then
      -- facrel|<faction a>|<faction b>: relation and treaty slots here
      local fa, fb = tonumber(a), tonumber(b)
      local f = _G.wor_nf
      local s = {}
      for _, base in ipairs(f.BASES) do
        s[#s + 1] = string.format("s%d=%d/%d", base, f.fslot(fa, f.pslot(base, fb)), f.fslot(fb, f.pslot(base, fa)))
      end
      return string.format("%d-%d relation=%s %s applied=%d changes=%d", fa, fb,
        tostring(lhs("store_relation", fa, fb)), table.concat(s, " "), f.applied, f.changes)
    elseif cmd == "center" then
      -- center|<party id>: this client's row for it, and the apply counters
      local n = _G.wor_nc
      return "center " .. tostring(a) .. " " .. n.row(tonumber(a)) .. " applied=" .. n.applied .. " changes=" .. n.changes
    elseif cmd == "script" then
      -- script|<module script name>|n,n,..: run a module script (tests, admin)
      local no = game.script and game.script[a]
      local args = {}
      for v in tostring(b or ""):gmatch("-?%d+") do
        args[#args + 1] = tonumber(v)
      end
      local ok, err = false, "no such script"
      if no then
        ok, err = pcall(game.call_script, no, unpack(args))
      end
      return "script " .. tostring(a) .. " ok=" .. tostring(ok) .. (ok and "" or (" " .. tostring(err))) .. " reg0=" .. tostring(game.reg[0])
    elseif cmd == "spawnlord" then
      -- spawnlord|<lord tid>|<center>: the game's own lord party script (tests)
      local no = game.script and game.script["create_kingdom_hero_party"]
      local ok = no and pcall(game.call_script, no, tonumber(a), tonumber(b))
      return "spawnlord " .. tostring(a) .. " at " .. tostring(b) .. " ok=" .. tostring(ok)
        .. " party=" .. tostring(_G.wor_npc_party and _G.wor_npc_party(tonumber(a)))
    elseif cmd == "stackdiff" then
      -- lords whose army here differs from the owner's last table
      return _G.wor_stackdiff and _G.wor_stackdiff() or "n/a"
    elseif cmd == "quests" then
      -- quests: what the server is told about this player's quests
      -- quests|<the same text>: take these on as well (tests)
      if a and a ~= "" then
        _G.wor_quest.apply(a)
      end
      return "quests " .. _G.wor_quest.read()
    elseif cmd == "town" then
      -- town|<party id>: who is in the tavern here, and whose the companions are
      -- town|<party id>|hire or tour: what the dialog and the menu do (tests)
      -- town|all: every town
      local n = _G.wor_nt
      if a == "all" then
        local rows = {}
        for c = 22, 43 do
          rows[#rows + 1] = n.row(c) .. ":" .. tostring(lhs("party_get_slot", c, 447))
        end
        return "towns " .. table.concat(rows, ";")
      end
      if b == "hire" then
        sv("g_rp_hire_count", lhs("party_get_slot", tonumber(a), 447) or 0)
        sv("g_rp_hire_cost", 10)
        sv("g_rp_hire_town", tonumber(a))
      elseif b == "tour" then
        sv("g_rp_tournament_town", tonumber(a))
      elseif b == "arena" then
        sv("g_rp_arena_town", tonumber(a))
      end
      local own = {}
      for t, s in pairs(n.owner) do
        own[#own + 1] = t .. ":" .. s
      end
      table.sort(own)
      return "town " .. n.row(tonumber(a)) .. " left=" .. tostring(lhs("party_get_slot", tonumber(a), 447))
        .. " played=" .. tostring(lhs("party_get_slot", tonumber(a), 1015)) .. " applied=" .. n.applied
        .. " mine=" .. table.concat(n.mine(), "/") .. " owners=" .. table.concat(own, "/")
    elseif cmd == "social" or cmd == "offer" or cmd == "trade" or cmd == "allies" or cmd:sub(1, 4) == "chat" then
      return _G.wor_social.command(cmd, a, b)
    elseif cmd == "panel" then
      if a == "close" then
        return panel_close()
      end
      panel.server_lines, panel.title = nil, nil
      return panel_open()
    end
    return "unknown cmd " .. tostring(cmd)
  end)
  status("NATIVE CMD " .. line .. " -> ok=" .. tostring(okc))
  local fo = io.open(NATIVE_OUT_FILE, "w")
  if fo then
    fo:write(tostring(id) .. "\n" .. (okc and "ok\n" or "error\n") .. tostring(out)
      .. "\nstack=" .. table.concat(N_.screen_stack(), ",") .. "\n")
    fo:close()
  end
end

local MAP_SCREEN, TALK_SCREEN = 6, 12
local link_io_err_logged = false
local HOST_SCREEN_MS = 1500
local host_screen_idx, host_screen_since = nil, 0
-- The game starts itself from the engine's main menu (2027-01-02). Before, a
-- program moved the mouse there and clicked; about once in twenty starts that
-- click came to nothing. It still waits behind, for a game without wor_native.
link.start = { frames = 0, READY = 5, AGAIN = 60 }
function link.start.frame(idx)
  local s = link.start
  if world_started or s.done or N_.screen_name(idx) ~= "main_menu" or want_launcher() then
    return
  end
  s.frames = s.frames + 1
  if s.frames >= s.READY and (s.frames - s.READY) % s.AGAIN == 0 then
    local ok, clicked, why = pcall(N_.click_start)
    s.clicked = ok and clicked == true
    status("main menu: start " .. tostring(s.clicked and "clicked" or why or clicked))
  end
end
function link.start.push(name)                   -- the next screen after our click: it worked
  local s = link.start
  if s.clicked and not s.done and name ~= "main_menu" and name ~= "message_box" then
    s.done = true
    local f = io.open("menu_ready.txt", "w")
    if f then
      f:write("started\n")
      f:close()
    end
  end
end

local function native_on_frame(idx)
  N_.hold_options()
  native_cmd_poll()
  link.start.frame(idx)
  if idx == MAP_SCREEN then
    link.bar_frame()
  else
    local ok, err = pcall(link_io_tick)
    if not ok and not link_io_err_logged then
      link_io_err_logged = true
      status("menu link ERROR " .. tostring(err))
    end
    local name, save = N_.screen_name(idx), nil
    if name == "party" then
      _G.wor_siege.screen(name)
    end
    if name == "esc_menu" then
      save = pstate.esc_tick
    elseif name == "mission" or name == "game_menu" or idx == TALK_SCREEN then      -- the talk has no name
      save = pstate.inside_tick
    end
    if save and world_started and not is_host() then
      _G.wor_siege.screen(name)
      ok, err = pcall(save, name)
      if not ok and not pstate.err_logged then
        pstate.err_logged = true
        status("player state ERROR " .. tostring(err))
      end
    end
  end
  if box_close_at and idx == 0 and os.time() >= box_close_at then
    box_close_at = nil
    N_.pop_screen()
    return true
  end
  -- World host: nobody can answer a menu or a dialog, and the world stops
  -- while one is open. Back to the map after HOST_SCREEN_MS (loading, mission
  -- and the start screens are left alone; a message box is popped).
  if world_started and _G.wor_is_host and _G.wor_is_host() and idx ~= MAP_SCREEN then
    local name = N_.screen_name(idx)
    if name ~= "loading" and name ~= "mission" and name ~= "main_menu" and name ~= "splash" then
      local t = now_ms()
      if host_screen_idx ~= idx then
        host_screen_idx, host_screen_since = idx, t
      elseif t - host_screen_since > HOST_SCREEN_MS then
        host_screen_idx = nil
        if name == "message_box" then
          N_.pop_screen()
        else
          pcall(game.change_screen_return)
          N_.set_screen(MAP_SCREEN)
        end
        status("world host: closed screen " .. tostring(idx) .. " " .. tostring(name))
        return true
      end
    end
  end
  return false
end

-- Screen routing: every push is logged and, once the world runs, reported to
-- the server (link status "screen"), so it knows what each player has open
-- (map, game_menu, inventory, party, character, esc_menu...). Per-screen WoR
-- rules go in SCREEN_ROUTES[name](idx).
local SCREEN_ROUTES = {}
-- 15.12.2026: once the world runs, the engine main menu (Load Game, Custom
-- Battle, Multiplayer ...) is never shown: Save & Exit / Quit close the game.
-- The world is saved on the server (PSAVE), not in a local save.
SCREEN_ROUTES.main_menu = function(idx)
  if world_started and not (_G.wor_is_host and _G.wor_is_host()) then
    status("WOR main menu after the world started, exit")
    os.exit(0)
  end
end
_G.wor_report_screen = function()
  local top = N_ and N_.top_screen()
  if top then
    link_send_event("SCREEN", tostring(top) .. " " .. (N_.screen_name(top) or "?"))
  end
end
local function native_on_push(idx)
  local name = N_ and N_.screen_name(idx) or ""
  status("SCREEN push " .. tostring(idx) .. " " .. tostring(name))
  link.start.push(name)
  if world_started then
    pcall(link_send_event, "SCREEN", tostring(idx) .. " " .. (name ~= "" and name or "?"))
  end
  local route = SCREEN_ROUTES[name]
  if route then
    local ok, err = pcall(route, idx)
    if not ok then
      status("SCREEN route " .. name .. " ERROR " .. tostring(err))
    end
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
  _G.__wor_native = N
  N_ = N
  local fc = io.open(NATIVE_CMD_FILE, "r")
  if fc then
    native_cmd_last = fc:read("*l")
    fc:close()
  end
  local okc, cut, cerr = pcall(N.cut_options)
  status("options left to the server: " .. tostring(okc and cut or cerr or cut))
  N.hold_options()
  local hp, perr = N.hook_screen_push(native_on_push)
  local okf, nf = pcall(N.hook_frames, native_on_frame)
  status(string.format("native ui: base=0x%x push=%s err=%s frames=%s top=%s",
    N.base, tostring(hp and hp.name), tostring(perr), tostring(nf), tostring(N.top_screen())))
end

local okni, errni = pcall(install_native)
if not okni then
  status("native install failed: " .. tostring(errni))
end

-- Server-side duel state (controller note_duel): "accepted" goes to the
-- defender, "closed" (declined / battle over) to both. If the invite menu is
-- still open (accepted elsewhere, cancelled, battle already over) close it
-- WITHOUT uploading anything: the server already decided.
link_on("DUEL", function(data)
  local d = tostring(data or "")
  local ui = gv("g_rp_fight_ui", 0)
  status("DUEL " .. d .. " fight_ui=" .. tostring(ui))
  if d == "closed" and ui == 2 then
    -- the battle is over: ready for the next one
    sv("g_rp_fight_ui", 0)
    sv("g_rp_lua_armed", 0)
  end
  if ui ~= 1 then
    return
  end
  sv("g_rp_fight_ui", 0)
  if d == "closed" then
    sv("g_rp_lua_armed", 0)
  end
  local ok, err = pcall(game.change_screen_return)
  status("DUEL invite menu closed ok=" .. tostring(ok) .. " " .. tostring(err or ""))
  pcall(game.display_message, d == "accepted" and "[WoR] Battle accepted." or "[WoR] The battle invitation has ended.")
end)

link_on("BOX", function(data)
  local text = tostring(data or ""):gsub("\\n", "\n")
  panel_note(text)
  wor_box(text)
end)
end
