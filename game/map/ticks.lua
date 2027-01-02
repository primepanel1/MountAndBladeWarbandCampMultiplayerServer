-- ---- Speed-up block (coop main.lua:3237) ----
-- Ctrl+Space runs the campaign clock fast on one client only, which pulls the
-- two worlds apart. While the keys are held the module opens a menu (a menu
-- stops the world) and the server is told.

-- for the files after this one:
local link_tick, world_started, link_io_tick, host, is_host, host_tick, clock_sync

do
local KEY_SPACE, KEY_LCTRL, KEY_RCTRL = 0x39, 0x1d, 0x9d
local speed = { told = -100000, checked = false }

local function speed_tick(t)
  local okS, sp = pcall(game.key_is_down, KEY_SPACE)
  local ok1, c1 = pcall(game.key_is_down, KEY_LCTRL)
  local ok2, c2 = pcall(game.key_is_down, KEY_RCTRL)
  if not speed.checked then
    speed.checked = true
    status("speed-up watch: keys readable=" .. tostring(okS and ok1 and ok2) .. " space=" .. tostring(sp) .. " ctrl=" .. tostring(c1))
  end
  local held = okS and sp == true and ((ok1 and c1 == true) or (ok2 and c2 == true))
  if oth.test_speedup then
    held = true
  end
  if not held then
    return
  end
  if t - speed.told >= 3000 or t < speed.told then
    speed.told = t
    status("speed-up blocked")
    link_send_event("SPEEDUP", "blocked")
    link_write(t) -- the menu below stops this tick, so hand the event over now
  end
  run_script("remote_player_block_speedup")
end

-- ---- The buttons under the map ----
-- Who stands still waits (module: pause_poc_simple_triggers), so that his map goes
-- on. The engine takes the first click then as the end of the waiting, and half a
-- second later he waits again: Camp, Reports, Inventory and Party never opened.
-- So the waiting ends as soon as the mouse is on the buttons, for BAR_MS at most:
-- the time stands still meanwhile. The same for the keys of these screens.
local BAR_HIGH, BAR_MS, KEY_MS, BAR_FRAMES = 0.045, 4000, 1000, 24
local KEYS, MOUSE_LEFT = { 0x17, 0x19, 0x2e, 0x31, 0x10 }, 0xe0      -- i p c n q
local bar = { on = false, till = 0 }

local function bar_tick()
  local t = now_ms()
  game.set_fixed_point_multiplier(1000)
  game.mouse_get_position(50)
  local on = lhs("position_get_y", 50) / 1000 < BAR_HIGH
  if on ~= bar.on or (on and cf("key_clicked", MOUSE_LEFT)) then
    bar.on, bar.till = on, on and t + BAR_MS or 0
  end
  for _, key in ipairs(KEYS) do
    if cf("key_clicked", key) then
      bar.till = math.max(bar.till, t + KEY_MS)
    end
  end
  if t < bar.till then
    if gv("g_pause_poc_waiting", 0) ~= 0 then
      game.rest_for_hours(0, 0, 0)
    end
    sv("g_pause_poc_grace", BAR_FRAMES)
  end
end

-- Every frame on the map, in a player's game.
function link.bar_frame()
  if bar.off or not world_started or is_host() then
    return
  end
  local ok, err = pcall(bar_tick)
  if not ok then
    bar.off = true
    status("map buttons ERROR " .. tostring(err))
  end
end

function link_tick()
  local t = now_ms()
  if not link.me and gv("g_rp_local_slot", -1) == 100 then
    link.me = 100 -- the world host: its number is in its module, not in the login
  end
  if t < link.last_in or t < link.last_out then
    link.last_in, link.last_out, link.last_clock = -1000, -1000, -100000  -- timer restarted
  end
  if t - link.last_in >= LINK_IN_MS then
    link.last_in = t
    link_read(t)
  end
  if link.up and not link.hello then
    link.hello = true
    link_send_event("HELLO", "lua")
  end
  if t - link.last_out >= LINK_OUT_MS then
    link.last_out = t
    link_write(t)
  end
  if oth.walk then
    oth.walk_tick(t)
  end
  corr_tick(t)
  npc_tick(t)
  _G.wor_quest.tick()            -- first: a companion who is away is not brought back
  _G.wor_nt.tick()
  speed_tick(t)
end

-- Off the world map (town/village/camp/invite menus, message boxes) the
-- engine runs no OnWorldTrigger, so without this the link stood still: server
-- events (BOX, DUEL ...) waited until the player left the menu and lua_age
-- grew without bound. Called from the native frame hook. Only the link I/O
-- runs here; map work (other party, NPCs, correction, speed) waits for the map.
world_started = false
function link_io_tick()
  if not world_started then
    return -- startup screens: no player party yet ("Invalid Party ID: 0")
  end
  local t = now_ms()
  if t < link.last_in or t < link.last_out then
    link.last_in, link.last_out, link.last_clock = -1000, -1000, -100000
  end
  if t - link.last_in >= LINK_IN_MS then
    link.last_in = t
    link_read(t, true)
  end
  if t - link.last_out >= LINK_OUT_MS then
    link.last_out = t
    link_write(t)
  end
  _G.wor_nt.tick()
end

-- Diagnostic: report the other player's party and the battle marker to the
-- server log (fixed read-only report, nothing is executed from the data).
link_on("DBG", function()
  local function info(p)
    if not p or p <= 0 then
      return "none"
    end
    pcall(game.set_fixed_point_multiplier, 1000)
    pcall(game.party_get_position, 3, p)
    local fac = lhs("store_faction_of_party", p)
    return string.format("id=%d active=%s pos=%s,%s fac=%s bhvr=%s obj=%s opp=%s n=%s",
      p, tostring(cf("party_is_active", p)), tostring(lhs("position_get_x", 3)), tostring(lhs("position_get_y", 3)),
      tostring(fac), tostring(lhs("get_party_ai_behavior", p)), tostring(lhs("get_party_ai_object", p)),
      tostring(lhs("party_get_battle_opponent", p)), tostring(lhs("party_get_num_companions", p)))
  end
  local g, m = gv("g_rp_other_party", -1), gv("g_rp_battle_marker", -1)
  local rel = "?"
  if g > 0 and m > 0 then
    rel = tostring(lhs("store_relation", lhs("store_faction_of_party", g), lhs("store_faction_of_party", m)))
  end
  link_send_event("DBG", "ghost " .. info(g) .. " ; marker " .. info(m) .. " ; rel=" .. rel
    .. " state=" .. tostring(gv("g_rp_other_state", -1)) .. " hidden=" .. tostring(gv("g_rp_other_hidden", -1)))
end)

-- Server text for the message log (test / admin announcements).
link_on("MSG", function(data)
  game.display_message(tostring(data))
  if _G.wor_panel_note then
    _G.wor_panel_note(data)
  end
end)

function game.OnGameLoad()
  -- Runs during "Loading setting data": no party exists yet, so party ops
  -- here raised "Invalid Party ID: 0". The first OnWorldTrigger dumps.
  status("OnGameLoad armed=" .. tostring(armed))
  oth.reset()
  link.my_name = nil
end

-- World host (number 100, module LitdumSrcW, runs on the server machine): no
-- player. It always simulates the world (the link server makes it the NPC
-- owner) and its clock is the world clock. Its own party waits attached to a
-- town (attached parties cannot be attacked) and rests, so map time runs on
-- its own; any menu or dialog the game opens is closed back to the map.
local HOST_SLOT = 100
host = { checked = false, on = false, attached = false, last_hours = -1,
  hours_at = 0, rest_at = -1e9, rest_n = 0, log_at = 0 }
local HOST_REST_HOURS = 24 * 30
local HOST_REST_SPEED = 1
local HOST_STALL_MS = 15000
-- 12.12.2026: Litdum pulls every party onto the player's pace by measuring how
-- far the player's own party went in 0.25 h ($g_litdum_speed_dist). The host's
-- party never moves, so there no party was pulled and all walked at native
-- speed (~2.4x the player; the user saw them fast). A guessed distance (750)
-- was in the wrong unit and drove them to the cap. Now: no feedback on the
-- host, every party gets the player's own multiplier (42% of native).
local HOST_PARTY_MULT = 42
local HOST_MULT_EVERY_MS = 5000

function is_host()
  if not host.checked then
    local slot = gv("g_rp_local_slot", -1)
    if slot == nil or slot < 0 then
      return false
    end
    host.checked = true
    host.on = slot == HOST_SLOT
    status("world host mode=" .. tostring(host.on) .. " slot=" .. tostring(slot))
  end
  return host.on
end
_G.wor_is_host = function()
  return host.checked and host.on
end

function host_tick()
  local t = now_ms()
  if not host.attached then
    local town = gv("g_starting_town", -1)
    if town and town > 0 then
      local ok = pcall(game.party_attach_to_party, 0, town)
      host.attached = ok
      status("world host: party attached to town " .. tostring(town) .. " ok=" .. tostring(ok))
    end
  end
  if gv("g_litdum_speed_dist", 0) ~= 0 then
    sv("g_litdum_speed_dist", 0) -- Litdum's feedback loop stays off here
  end
  if t - (host.mult_at or -1e9) >= HOST_MULT_EVERY_MS then
    host.mult_at = t
    for p in game.partiesIt() do
      if p ~= 0 and (lhs("party_get_slot", p, 1001) or 0) ~= HOST_PARTY_MULT then
        pcall(game.party_set_slot, p, 1001, HOST_PARTY_MULT)
      end
    end
  end
  local hours = lhs("store_current_hours") or 0
  if hours ~= host.last_hours then
    host.last_hours, host.hours_at = hours, t
  end
  -- Clock stopped (rest ended or never started): rest again. One game hour
  -- takes a few real seconds, so only a long stall means the rest is over;
  -- re-issuing a running rest stacks its speed (12.12.2026: 15 -> 100 h/min).
  if t - host.hours_at > HOST_STALL_MS and t - host.rest_at > HOST_STALL_MS then
    host.rest_at = t
    host.rest_n = host.rest_n + 1
    local ok, err = pcall(game.rest_for_hours, HOST_REST_HOURS, HOST_REST_SPEED, 0)
    status("world host: rest #" .. host.rest_n .. " at hour " .. hours .. " ok=" .. tostring(ok) .. " " .. tostring(err or ""))
  end
  if t - host.log_at > 60000 then
    host.log_at = t
    status("world host: hour " .. hours .. " owner=" .. tostring(link.own_slot))
  end
end

-- World clock from the server (CLK|hours): forward only, as soon as we are
-- more than CLOCK_LAG_HOURS behind. Done here, not in the module script, so
-- the routine catch-up of a waiting player prints nothing; big jumps
-- (joining, host restart) say so once.
local CLOCK_LAG_HOURS = 1
local CLOCK_NOTE_HOURS = 24
local clock = { at = -1e9 }
function clock_sync()
  local world = link.world_hours
  if not world or world <= 0 then
    return
  end
  -- Captivity (12.12.2026): Native counts the hours on this game's clock,
  -- which stands still in the menus and runs fast while resting, so the
  -- captivity ended at once (+101 h catch-up; then +25 h of rest in 5 s).
  -- Once the wilderness check is armed (menu 160) the hours left are counted
  -- on the world clock: the check is held off until the world gets there.
  if gv("g_player_is_captive", 0) == 1 and gv("auto_menu", -1) == 160 then
    local here = lhs("store_current_hours") or 0
    if not clock.cap then
      local left = math.max(1, gv("g_check_autos_at_hour", 0) - here)
      clock.cap = world + left
      clock.cap_rest = true
      status("captivity: " .. left .. " h, until world hour " .. clock.cap)
    end
    if world < clock.cap then
      if gv("g_check_autos_at_hour", 0) < here + 500 then
        sv("g_check_autos_at_hour", here + 1000)
      end
    elseif gv("g_check_autos_at_hour", 0) > here then
      sv("g_check_autos_at_hour", here)
      status("captivity: world hour " .. world .. " reached, check now")
    end
  elseif clock.cap and gv("g_player_is_captive", 0) ~= 1 then
    clock.cap = nil
  end
  local t = now_ms()
  if t - clock.at < 1000 then
    return
  end
  clock.at = t
  local here = lhs("store_current_hours") or 0
  local behind = world - here
  if is_host() and behind < CLOCK_NOTE_HOURS then
    -- 12.12.2026: the world host owns the clock. Only the start-up catch-up
    -- to the saved world hour (a day or more) is taken; its small catch-ups
    -- to a server clock a moment ahead were +15 h jumps every ~25 s, the
    -- whole map lurched and every follower with it.
    if behind >= 2 and t - (clock.host_note or 0) > 60000 then
      clock.host_note = t
      status("world host: server clock " .. world .. " is " .. behind .. " h ahead, ignored")
    end
    return
  end
  if behind > CLOCK_LAG_HOURS then
    local ok = pcall(game.set_campaign_time, world * 100000)
    if behind >= CLOCK_NOTE_HOURS then
      status("clock: +" .. behind .. "h to world hour " .. world .. " ok=" .. tostring(ok))
      pcall(game.display_message, "[WoR] World time: day " .. (math.floor(world / 24) + 1) .. ".")
    end
  end
  if clock.cap_rest then
    -- the catch-up also ends Native's captivity rest: sit out the rest
    clock.cap_rest = nil
    -- at the map's own pace (Native's rest runs the local clock fast)
    pcall(game.rest_for_hours, 1000, 1, 0)
  end
end
end
