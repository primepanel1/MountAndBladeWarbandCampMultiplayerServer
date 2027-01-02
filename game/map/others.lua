-- ---- The other players ----
-- The module's scripts for "the other player" work on the $g_rp_other_*
-- globals. Every player has its own copy of them here; oth.use loads it before
-- a script runs. Between frames the globals hold the nearest player, for the
-- camp menu and the info line. His party carries his number + 1 in a slot.

-- for the files after this one:
local oth, link_read

oth = {
  by = {},          -- player number -> state
  cur = nil,        -- whose values are in the globals now
  freeze = false, test_speedup = false, freeze_t = -100000, near_t = -1000,
  SLOT_PLAYER = 1010,
  VARS = {
    g_rp_other_party = -1, g_rp_battle_marker = -1, g_rp_other_spawned = 0, g_rp_other_seen = 0,
    g_rp_other_x = 0, g_rp_other_y = 0, g_rp_other_n = 0,
    g_rp_walk_set = 0, g_rp_walk_tx = 0, g_rp_walk_ty = 0,
    g_rp_other_state = 0, g_rp_other_state_shown = -1, g_rp_other_hidden = 0,
  },
}

function oth.use(o)
  if oth.cur == o then
    return
  end
  if oth.cur then
    for k, d in pairs(oth.VARS) do
      oth.cur.v[k] = gv(k, d)
    end
  end
  oth.cur = o
  sv("g_rp_other_no", o.slot + 1)
  for k in pairs(oth.VARS) do
    sv(k, o.v[k])
  end
end

function oth.get(o, k)
  if oth.cur == o then
    return gv(k, oth.VARS[k])
  end
  return o.v[k]
end

function oth.set(o, k, value)
  o.v[k] = value
  if oth.cur == o then
    sv(k, value)
  end
end

-- A loaded or new game: its parties are looked up again by their number.
function oth.reset()
  oth.by, oth.cur = {}, nil
end

function oth.new_corr()
  return {
    last_t = nil, ex = nil, ey = nil, ai_acc = 0, win_t = 0, win_min_err = 1e9, stalled = false,
    log_t = 0, n = 0, err_sum = 0, err_max = 0, leave = 0, soft = 0, slide = 0, tele = 0,
    sw_d = 0, sw_o = 0, sw_t = 0, spd_n = 0, spd_sum = 0,
  }
end

function oth.party_of(slot)
  local o = oth.by[slot]
  return o and oth.get(o, "g_rp_other_party") or -1
end

-- Whose party is this? nil when it is no player's.
function oth.slot_of(party)
  for slot, o in pairs(oth.by) do
    if oth.get(o, "g_rp_other_party") == party then
      return slot
    end
  end
  return nil
end

function oth.name(slot)
  local o = oth.by[slot]
  return o and o.name or "Another player"
end

function oth.say(o, text)
  pcall(game.display_message, "[WoR] " .. o.name .. " " .. text, 0xFF66FFCC)
end

function oth.add(slot, pres)
  local o = { slot = slot, name = "Player " .. (slot + 1), v = {}, corr = oth.new_corr(), said = pres }
  for k, d in pairs(oth.VARS) do
    o.v[k] = d
  end
  oth.by[slot] = o
  oth.use(o)
  run_script("remote_player_find_other") -- his party of a loaded game
  if gv("g_rp_other_party", -1) <= 0 and (pres == 2 or pres == link.CAPTIVE) then
    sv("g_rp_other_hidden", 1) -- nothing on the map to hide
  end
  return o
end

-- What he does, once in the log (not "away": every menu would print it).
function oth.tell(o, pres)
  if pres == o.said or pres == 1 then
    return
  end
  local was = o.said
  o.said = pres
  if pres == 2 then
    oth.say(o, "is not responding; party hidden.")
  elseif pres == 3 then
    oth.say(o, "entered a town/castle/village.")
  elseif pres == 4 then
    oth.say(o, "is in a battle.")
  elseif pres == link.CAPTIVE then
    oth.say(o, "has been taken prisoner.")
  elseif was == link.CAPTIVE then
    oth.say(o, "is free again.")
  elseif was == 2 then
    oth.say(o, "is back.")
  else
    oth.say(o, "is back on the map.")
  end
end

function oth.apply(line, t)
  local slot, name, x, y, n, hours, pres = line:match("^O|(%d+)|([^|]*)|([-%d]+)|([-%d]+)|([-%d]+)|([-%d]+)|([-%d]+)")
  if not slot then
    return
  end
  slot, x, y, n, hours, pres = tonumber(slot), tonumber(x), tonumber(y), tonumber(n), tonumber(hours), tonumber(pres)
  if slot == link.me then
    return
  end
  local o = oth.by[slot] or oth.add(slot, pres)
  if name ~= "" and name ~= o.name then
    o.name, o.named = name, nil
  end
  o.pres = pres
  if x ~= 0 or y ~= 0 then
    o.tx, o.ty = x, y
    oth.trail_add(o, x, y, t)
    -- 12.12.2026: its speed, from the reports that moved, so the copy is
    -- walked to where the player is by now rather than where he was.
    if o.rx and (x ~= o.rx or y ~= o.ry) then
      local dt = t - (o.rt or t)
      if dt > 50 and dt < 3000 then
        local nvx, nvy = (x - o.rx) / dt, (y - o.ry) / dt
        if math.abs(nvx) > 10 or math.abs(nvy) > 10 then
          nvx, nvy = 0, 0 -- a jump, not a walk
        end
        o.ovx = (o.ovx or nvx) * 0.5 + nvx * 0.5
        o.ovy = (o.ovy or nvy) * 0.5 + nvy * 0.5
      end
      o.rt = t
    elseif not o.rx then
      o.rt = t
    end
    o.rx, o.ry = x, y
  end
  oth.use(o)
  -- Presence first: an offline player must not be respawned by the apply below.
  -- A prisoner has no party of his own: for the map he is not there either.
  oth.set(o, "g_rp_other_state", pres == link.CAPTIVE and 2 or pres)
  run_script("remote_player_apply_other_presence")
  if x ~= 0 or y ~= 0 then
    oth.set(o, "g_rp_other_x", x)
    oth.set(o, "g_rp_other_y", y)
    oth.set(o, "g_rp_other_n", n)
    if not oth.freeze then
      run_script("remote_player_apply_other_state")
      run_script("remote_player_apply_other_presence")
    end
  end
  local party = gv("g_rp_other_party", -1)
  if party > 0 and o.named ~= party and cf("party_is_active", party) then
    o.named = party
    pcall(game.party_set_name, party, o.name)
    run_script("remote_player_dress_other")
  end
  if _G.wor_social then
    _G.wor_social.mark(o)
  end
  oth.tell(o, pres)
  -- The server's world clock (CLK) replaces the old player-to-player sync.
  if hours > 0 and not link.world_hours and t - link.last_clock >= 1000 then
    link.last_clock = t
    sv("g_rp_world_hours", hours)
    run_script("remote_player_sync_clock")
  end
end

-- One line per other player, for tests: number|party|shown|x|y|gap|name.
_G.wor_others = function()
  local out = { "me " .. tostring(link.me) }
  pcall(game.set_fixed_point_multiplier, 1000)
  for slot, o in pairs(oth.by) do
    local p = oth.get(o, "g_rp_other_party")
    local x, y = 0, 0
    local shown = p > 0 and cf("party_is_active", p) and oth.get(o, "g_rp_other_hidden") ~= 1
    if shown then
      pcall(game.party_get_position, 7, p)
      x, y = lhs("position_get_x", 7) or 0, lhs("position_get_y", 7) or 0
    end
    local gap = math.sqrt((x - (o.tx or 0)) ^ 2 + (y - (o.ty or 0)) ^ 2)
    out[#out + 1] = string.format("O|%d|%d|%d|%d|%d|%d|%s", slot, p, shown and 1 or 0, x, y, gap, o.name)
  end
  return table.concat(out, "\n")
end

-- For tests: only a click moves the player's own party in the engine, so it
-- is moved here, a step every frame at a riding pace (0.6 map units a second).
function _G.wor_walk(x, y)
  oth.walk = { x = x, y = y }
  return "walking"
end

function oth.walk_tick(t)
  local w = oth.walk
  local dt = math.min(200, t - (w.t or t))
  w.t = t
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.party_get_position, 7, 0)
  w.px = w.px or lhs("position_get_x", 7)
  w.py = w.py or lhs("position_get_y", 7)
  local dx, dy = w.x - w.px, w.y - w.py
  local d = math.sqrt(dx * dx + dy * dy)
  local k = d > 0 and math.min(1, 0.6 * dt / d) or 1
  w.px, w.py = w.px + dx * k, w.py + dy * k
  pcall(game.position_set_x, 7, math.floor(w.px + 0.5))
  pcall(game.position_set_y, 7, math.floor(w.py + 0.5))
  pcall(game.party_set_position, 0, 7)
  if k >= 1 then
    oth.walk = nil
  end
end

-- "ME|number|name": who this client is. One module serves every player.
function oth.me(ln)
  local slot, name = ln:match("^ME|(%d+)|([^|]*)")
  slot = tonumber(slot or "")
  if not slot then
    return
  end
  if link.me ~= slot or gv("g_rp_local_slot", -1) ~= slot then
    link.me = slot
    sv("g_rp_local_slot", slot)
    oth.by[slot] = nil
    status("player number " .. slot)
  end
  if name ~= "" and link.my_name ~= name and cf("party_is_active", 0) then
    link.my_name = name
    pcall(game.party_set_name, 0, name)
  end
end

function link_read(t, in_menu)
  local ok, f = pcall(io.open, LINK_IN, "r")
  if not ok or not f then
    return
  end
  local text = f:read("*a") or ""
  f:close()
  local lines = {}
  for ln in text:gmatch("[^\r\n]+") do
    lines[#lines + 1] = ln
  end
  if #lines < 2 or lines[#lines] ~= "END" or lines[1] == link.in_seq then
    return
  end
  link.in_seq = lines[1]
  local ea = {}
  for i = 2, #lines - 1 do
    local ln = lines[i]
    local tag = ln:sub(1, 2)
    if tag == "L|" then
      link.up = ln == "L|1"
    elseif tag == "CL" then
      local h = tonumber(ln:match("^CLK|(%d+)") or "")
      if h then
        link.world_hours = h
      end
    elseif tag == "O|" then
      -- In a menu the map is not running: leave the line unread so the
      -- newest state is applied on the first map tick after the menu closes.
      local slot = tonumber(ln:match("^O|(%d+)") or "")
      local o = slot and oth.by[slot]
      if slot and link.me and not in_menu and not (o and o.line == ln) then
        oth.apply(ln, t)
        if oth.by[slot] then
          oth.by[slot].line = ln
        end
      end
    elseif tag == "ME" then
      if not in_menu then
        oth.me(ln)
      end
    elseif tag == "OW" then
      local ep, ow = ln:match("^OWN|(-?%d+)|(-?%d+)")
      if ep then
        link.own_epoch, link.own_slot = tonumber(ep), tonumber(ow)
        -- [-%d]+, not -?%d+: after a plain "|" the "-" would be a repeat mark.
        link.own_held = tonumber(ln:match("^OWN|[-%d]+|[-%d]+|(%d+)") or "0")
      end
    elseif tag == "NQ" then
      if ln ~= link.nq_in then
        link.nq_in = ln
        link.nq_in_new = true
        link.nq_in_t = t
      end
    elseif tag == "NC" then
      if ln ~= link.nc_in then
        link.nc_in = ln
        link.nc_in_new = true
      end
    elseif tag == "NL" then
      if ln ~= link.nl_in then
        link.nl_in = ln
        link.nl_in_new = true
      end
    elseif tag == "NF" then
      if ln ~= link.nf_in then
        link.nf_in = ln
        link.nf_in_new = true
      end
    elseif tag == "NT" then
      if ln ~= link.nt_in then
        link.nt_in = ln
        link.nt_in_new = true
      end
    elseif tag == "NP" then
      if ln ~= link.npc_in then
        link.npc_in = ln
        link.npc_in_new = true
        link.npc_in_t = t
      end
    elseif tag == "EV" then
      local id, kind, data = ln:match("^EV|([^|]*)|([^|]*)|(.*)$")
      if id then
        ea[id] = true
        if not link.applied[id] then
          link.applied[id] = true
          link.applied_order[#link.applied_order + 1] = id
          if #link.applied_order > LINK_APPLIED_MAX then
            link.applied[table.remove(link.applied_order, 1)] = nil
          end
          local fn = link.handlers[kind]
          local did, err = true, nil
          if fn then
            did, err = pcall(fn, data, id)
          end
          status("event " .. id .. " " .. kind .. (fn and "" or " (no handler)") .. (did and "" or (" ERROR " .. tostring(err))))
        end
      end
    elseif tag == "AC" then
      local id = ln:match("^ACK|(.*)$")
      if id and link.pending[id] then
        link.pending[id] = nil
      end
    end
  end
  link.ea = ea
end
