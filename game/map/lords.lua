-- ---- NPC replication, server-owned (coop technique #4) ----
-- The server names one client the owner (OWN|epoch|slot). The owner lets the
-- game simulate the lord parties and reports them (NP|epoch|tid,x,y,town;...).
-- Every other client turns its own lords into followers of that table. Lords
-- are keyed by leader troop id, which is the same number on every client.
-- A new owner first applies the table the server kept from the old one.

-- for the files after this one:
local NPC_PER_TICK, NPC_LOG, NPC_DEBUG, npc, npc_init, npc_party, lord_stack_list, lord_stacks_str,
  army_add, lord_apply_stacks, stacks_key, npc_export, npc_place, S_TROOP_PARTY, S_TROOP_PRISONER_OF, lord_spawn,
  lord_reap

do
NPC_PER_TICK = 12
-- 12.12.2026 (user: NPCs stutter and teleport, coop was smooth): at 1 and 3
-- units ~40% of updates pulled a party and a few teleported it, chasing a
-- noisy owner speed (one party: 0.3..1.2 u/s between rows). The speed is now
-- smoothed and small gaps are left to the walk.
local NPC_SOFT = 2500
local NPC_TELE = 6000
local NPC_LATENCY_MS = 120 -- file hand-overs and scan time no hop can report
local NPC_LEAD_MS = 1500   -- walk target this far ahead, so it does not stop between rows
-- Speed match (12.12.2026). The copy's pace comes from Litdum's speed
-- multiplier (party slot 1001, read by game_get_party_speed_multiplier). On a
-- follower Litdum's own calibration no longer touches the copies (module gate);
-- here each copy's multiplier is steered so it walks as fast as the owner's
-- party plus whatever closes its along-track gap in SPD.CLOSE_MS. The game
-- keeps walking it (the walk animation stays), nothing is slid.
-- (constants in SPD, defined with the other player's correction above)
NPC_LOG = "link_npc.log"
NPC_DEBUG = false -- true: log the parties that lag on a follower
npc = {
  ready = false, tried = -100000, lords = {}, slot_party = 10, town_lo = 0, town_hi = 0,
  epoch = -1, mine = false, scan = 0, cur = {}, queue = {}, qi = 0, follow = {},
  log_t = 0, applied = 0, missing = 0, err_sum = 0, err_max = 0, tele = 0, soft = 0, exported = 0, measured = 0,
}

function npc_init(t)
  if t - npc.tried < 2000 and t >= npc.tried then
    return false
  end
  npc.tried = t
  if not run_script("remote_player_npc_consts") then
    return false
  end
  local r = game.reg
  local b, e, s_occ, hero = r[0], r[1], r[2], r[3]
  npc.slot_party, npc.town_lo, npc.town_hi = r[4], r[5], r[6]
  if not b or not e or e <= b or e - b > 2000 then
    return false
  end
  npc.lords = {}
  for tid = b, e - 1 do
    if lhs("troop_get_slot", tid, s_occ) == hero then
      npc.lords[#npc.lords + 1] = tid
    end
  end
  if #npc.lords == 0 then
    return false
  end
  run_script("remote_player_npc_rep_enable")
  npc.ready = true
  status("npc replication ready: " .. #npc.lords .. " lords, " .. tostring(game.reg[0]) .. " parties shown")
  return true
end

function npc_party(tid)
  local p = lhs("troop_get_slot", tid, npc.slot_party)
  if p and p > 0 and cf("party_is_active", p) then
    return p
  end
  return nil
end

-- Troop stacks of a lord party, heroes left out (the lord himself and his
-- companions are the same troop on every client and must never be moved).
-- Order kept as in the party; "-" for none. Format: troop:count:wounded/...
local LORD_STACKS_MAX = 40
function lord_stack_list(p)
  local n = lhs("party_get_num_companion_stacks", p) or 0
  local list = {}
  for i = 0, math.min(n, LORD_STACKS_MAX) - 1 do
    local tid = lhs("party_stack_get_troop_id", p, i)
    local sz = lhs("party_stack_get_size", p, i)
    if tid and sz and sz > 0 and not cf("troop_is_hero", tid) then
      list[#list + 1] = { tid, sz, lhs("party_stack_get_num_wounded", p, i) or 0 }
    end
  end
  return list
end

function lord_stacks_str(p)
  local parts = {}
  for _, s in ipairs(lord_stack_list(p)) do
    parts[#parts + 1] = s[1] .. ":" .. s[2] .. ":" .. s[3]
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

-- Soldiers for the player's own party, whatever its limit. The engine takes
-- nobody once it is as big as game_get_party_companion_limit allows, and says
-- nothing. A game that has just started has the limit of a new character: the
-- army the server gave back was lost there. Renown (slot 7) raises the limit.
function army_add(tid, n)
  local renown = lhs("troop_get_slot", 0, 7) or 0
  pcall(game.troop_set_slot, 0, 7, 1000000)
  pcall(game.party_add_members, 0, tid, n)
  pcall(game.troop_set_slot, 0, 7, renown)
end

-- Follower: make the lord's army equal to the owner's, as a difference
-- (add / remove / wound / heal per troop) so the party itself, its leader
-- and its AI stay untouched. Returns the number of changes.
function lord_apply_stacks(p, stacks)
  local want, order = {}, {}
  if stacks ~= "-" then
    for tid, n, w in stacks:gmatch("(%d+):(%d+):?(%d*)") do      -- a new player's have no wounded
      tid = tonumber(tid)
      want[tid] = { tonumber(n), tonumber(w) or 0 }
      order[#order + 1] = tid
    end
  end
  local have = {}
  for _, s in ipairs(lord_stack_list(p)) do
    have[s[1]] = { s[2], s[3] }
    if not want[s[1]] then
      order[#order + 1] = s[1]
    end
  end
  local changes = 0
  for _, tid in ipairs(order) do
    local w, h = want[tid] or { 0, 0 }, have[tid] or { 0, 0 }
    if w[1] > h[1] then
      if p == 0 then
        army_add(tid, w[1] - h[1])
      else
        pcall(game.party_add_members, p, tid, w[1] - h[1])
      end
      changes = changes + 1
    elseif w[1] < h[1] then
      pcall(game.party_remove_members, p, tid, h[1] - w[1])
      changes = changes + 1
    end
    if w[1] > 0 then
      -- added members come in healthy; removals take healthy ones first
      local now_w = 0
      for _, s in ipairs(lord_stack_list(p)) do
        if s[1] == tid then
          now_w = now_w + s[3]
        end
      end
      if w[2] > now_w then
        pcall(game.party_wound_members, p, tid, w[2] - now_w)
        changes = changes + 1
      elseif w[2] < now_w and game.party_heal_members then
        pcall(game.party_heal_members, p, tid, now_w - w[2])
        changes = changes + 1
      end
    end
  end
  return changes
end
function stacks_key(s)
  local parts = {}
  for part in s:gmatch("[^/]+") do
    if part ~= "-" then
      parts[#parts + 1] = part
    end
  end
  table.sort(parts)
  return table.concat(parts, "/")
end
_G.wor_lord_stacks_str = lord_stacks_str
_G.wor_npc_party = function(tid)
  return lhs("troop_get_slot", tid, npc.slot_party)
end
_G.wor_stackdiff = function()
  local _, _, body = (link.npc_in or ""):match("^NP|(-?%d+)|(-?%d+)|(.*)$")
  if not body then
    return "no table"
  end
  local out, n, rows = {}, 0, 0
  for row in body:gmatch("[^;]+") do
    local tid, stacks = row:match("^(-?%d+),[-%d]+,[-%d]+,[-%d]+,?([%d:/%-]*)$")
    tid = tonumber(tid)
    if tid and stacks ~= "" then
      rows = rows + 1
      local p = lhs("troop_get_slot", tid, npc.slot_party)
      if p and p > 0 then
        local here = lord_stacks_str(p)
        if stacks_key(here) ~= stacks_key(stacks) then
          n = n + 1
          if #out < 3 then
            out[#out + 1] = tid .. " want " .. stacks .. " have " .. here
          end
        end
      end
    end
  end
  return rows .. " rows, " .. n .. " differ; " .. table.concat(out, " | ")
end
_G.wor_npc_stack_fixes = function()
  return (npc.stack_fixes or 0) .. " spawned=" .. (npc.spawned or 0) .. " reaped=" .. (npc.reaped or 0)
end

-- Owner: read a few lords per frame; publish the table after each full pass.
function npc_export()
  for _ = 1, NPC_PER_TICK do
    npc.scan = npc.scan + 1
    if npc.scan > #npc.lords then
      npc.scan = 0
      local parts = {}
      for i = 1, #npc.lords do
        local row = npc.cur[npc.lords[i]]
        if row then
          parts[#parts + 1] = row
        end
      end
      link.npc_out = "NP|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
      npc.exported = #parts
      return
    end
    local tid = npc.lords[npc.scan]
    local p = npc_party(tid)
    if p then
      pcall(game.party_get_position, 4, p)
      local x, y = lhs("position_get_x", 4), lhs("position_get_y", 4)
      local town = lhs("party_get_attached_to", p) or -1
      if town < npc.town_lo or town >= npc.town_hi then
        town = -1
      end
      if x and y then
        npc.cur[tid] = string.format("%d,%d,%d,%d,%s", tid, x, y, town, lord_stacks_str(p))
        npc.lord_of = npc.lord_of or {}
        npc.lord_of[p] = tid
      end
    else
      npc.cur[tid] = nil
    end
  end
end

-- Put a follower party where the owner has it: in its town, or on the map
-- with the walk / soft pull / teleport tiers. st collects the numbers.
function npc_place(p, x, y, town, st, own_vx, own_vy, obj)
  local att = lhs("party_get_attached_to", p) or -1
  if town > 0 then
    -- In a town/castle: sit inside it like on the owner's map.
    if att ~= town then
      if att > 0 then
        pcall(game.party_detach, p)
      end
      pcall(game.party_attach_to_party, p, town, 0)
    end
    return
  end
  if att > 0 then
    pcall(game.party_detach, p)
  end
  pcall(game.party_get_position, 4, p)
  local px, py = lhs("position_get_x", 4), lhs("position_get_y", 4)
  if not px or not py then
    return
  end
  -- The row is already old when it gets here (owner scan + relay + slicing),
  -- so the party's speed is measured between rows and the position carried
  -- forward: compare against where the owner has it by now, and walk toward
  -- where it will be shortly (coop v110, CO.prever).
  local now = npc.now or 0
  st.prev = st.prev or {}
  local pv = st.prev[p]
  local vx, vy = 0, 0
  if pv and now > pv.t and now - pv.t < 3000 then
    vx, vy = (x - pv.x) / (now - pv.t), (y - pv.y) / (now - pv.t) -- fixed units per ms
    if math.abs(vx) > 10 or math.abs(vy) > 10 then
      vx, vy = 0, 0 -- a jump on the owner, not a walk
    end
  else
    pv = {}
    st.prev[p] = pv
  end
  pv.x, pv.y, pv.t = x, y, now
  if own_vx then
    vx, vy = own_vx, own_vy -- measured by the owner: no relay jitter in it
  end
  -- Smooth it: the owner's look-to-look speed jumps (frame steps). A sharp
  -- turn or a stop starts over.
  if pv.svx and (vx * pv.svx + vy * pv.svy) > 0 and (vx ~= 0 or vy ~= 0) then
    vx, vy = pv.svx * 0.7 + vx * 0.3, pv.svy * 0.7 + vy * 0.3
  end
  pv.svx, pv.svy = vx, vy
  -- Age of this row: what the hops reported, the wait in this client's
  -- queue, and the two file hand-overs (NPC_LATENCY_MS).
  local age = math.min(2000, (st.age0 or 0) + math.max(0, now - (st.line_t or now)) + NPC_LATENCY_MS)
  local ax, ay = math.floor(x + vx * (age + NPC_LEAD_MS) + 0.5), math.floor(y + vy * (age + NPC_LEAD_MS) + 0.5)
  x, y = math.floor(x + vx * age + 0.5), math.floor(y + vy * age + 0.5)
  local dx, dy = x - px, y - py
  local err = math.sqrt(dx * dx + dy * dy)
  st.err_sum = st.err_sum + err
  st.measured = st.measured + 1
  -- diagnosis (12.12.2026): along-track gap of moving parties (+ = behind)
  local sp = math.sqrt(vx * vx + vy * vy)
  if sp > 0 then
    st.al_sum = (st.al_sum or 0) + (dx * vx + dy * vy) / sp
    st.al_n = (st.al_n or 0) + 1
    st.sp_sum = (st.sp_sum or 0) + sp
    st.age_sum = (st.age_sum or 0) + (st.age0 or 0) + math.max(0, now - (st.line_t or now))
    st.age_q = (st.age_q or 0) + math.max(0, now - (st.line_t or now))
  elseif err > NPC_SOFT then
    st.still_far = (st.still_far or 0) + 1
  end
  if err > st.err_max then
    st.err_max = err
  end
  if NPC_DEBUG and err > NPC_SOFT and st.dbg and (st.dbg_n or 0) < 6 then
    st.dbg_n = (st.dbg_n or 0) + 1
    local ok, f = pcall(io.open, NPC_LOG, "a")
    if ok and f then
      f:write(string.format("   lag p=%d %s gap=%.2f v=%.0f,%.0f/s age=%dms\n", p, st.dbg, err / 1000, vx * 1000, vy * 1000, age))
      f:close()
    end
  end
  -- Speed match: what the copy walked by itself since the last row against
  -- what the owner's party did, over SPD.WIN_MS.
  local spd = math.sqrt(vx * vx + vy * vy)
  if pv.lx and now > pv.lt and now - pv.lt < 3000 then
    local ddt = now - pv.lt
    local mdx, mdy = px - pv.lx, py - pv.ly
    pv.wd = (pv.wd or 0) + math.sqrt(mdx * mdx + mdy * mdy)
    pv.wo = (pv.wo or 0) + spd * ddt
    pv.wt = (pv.wt or 0) + ddt
  else
    pv.wd, pv.wo, pv.wt = 0, 0, 0
  end
  if pv.wt >= SPD.WIN_MS then
    if pv.wo > 300 and spd > 0 then
      local along = (dx * vx + dy * vy) / spd
      local close = math.max(-0.5 * spd, math.min(0.5 * spd, along / SPD.CLOSE_MS))
      local want = pv.wo / pv.wt + close
      local have = pv.wd / pv.wt
      local ratio = have > 0.02 and want / have or 1.5
      ratio = math.max(0.6, math.min(1.6, ratio))
      local m = lhs("party_get_slot", p, SPD.SLOT) or 0
      if m < SPD.MIN then
        m = 100
      end
      m = math.max(SPD.MIN, math.min(SPD.MAX, math.floor(m * ratio + 0.5)))
      pcall(game.party_set_slot, p, SPD.SLOT, m)
      st.spd_n = (st.spd_n or 0) + 1
      st.spd_sum = (st.spd_sum or 0) + math.abs(ratio - 1)
    end
    pv.wd, pv.wo, pv.wt = 0, 0, 0
  end
  -- Same tiers as the other player's party: walk, soft pull, teleport.
  local lx, ly = px, py
  if err > NPC_TELE then
    pcall(game.position_set_x, 4, x)
    pcall(game.position_set_y, 4, y)
    pcall(game.party_set_position, p, 4)
    st.tele = st.tele + 1
    lx, ly = x, y
  elseif err > NPC_SOFT then
    lx, ly = math.floor(px + dx * 0.35 + 0.5), math.floor(py + dy * 0.35 + 0.5)
    pcall(game.position_set_x, 4, lx)
    pcall(game.position_set_y, 4, ly)
    pcall(game.party_set_position, p, 4)
    st.soft = st.soft + 1
  end
  pv.lx, pv.ly, pv.lt = lx, ly, now
  -- Follower: no decisions of its own, it walks to where the owner has it.
  pcall(game.position_set_x, 4, ax)
  pcall(game.position_set_y, 4, ay)
  pcall(game.party_set_ai_initiative, p, 0)
  pcall(game.party_set_ai_behavior, p, 6) -- ai_bhvr_travel_to_point
  pcall(game.party_set_ai_target_position, p, 4)
  -- travel_to_point leaves the AI object field as junk (a coordinate). The
  -- module still reads it as a party for some types (Diplomacy trigger 59,
  -- type 14 escorted caravans: "Invalid Party ID: 1138575832"). Give it the
  -- owner's real object when known, else the party itself; the point order
  -- ignores the field, so movement does not change.
  if not obj or obj < 0 then
    obj = p
  end
  if st.obj_set == nil then
    st.obj_set = {}
  end
  if st.obj_set[p] ~= obj then
    st.obj_set[p] = obj
    pcall(game.party_set_ai_object, p, obj)
  end
end


-- A lord the owner has on the map but this client has not (he respawned or
-- was released there): make his party with the game's own script, at the
-- nearest town; npc_place moves it and the stacks pass fills the army.
local LORD_SPAWN_MS = 500
local LORD_REAP_TABLES = 3 -- tables in a row without the lord before his party goes
S_TROOP_PARTY, S_TROOP_PRISONER_OF = 10, 8

local function nearest_town(x, y)
  local best, bd = nil, nil
  for c = npc.town_lo, npc.town_hi - 1 do
    if cf("party_is_active", c) then
      pcall(game.party_get_position, 5, c)
      local cx, cy = lhs("position_get_x", 5), lhs("position_get_y", 5)
      if cx and cy then
        local d = (cx - x) * (cx - x) + (cy - y) * (cy - y)
        if not bd or d < bd then
          best, bd = c, d
        end
      end
    end
  end
  return best
end

function lord_spawn(tid, x, y, town)
  local t = npc.now or now_ms()
  if t - (npc.spawn_at or -1e9) < LORD_SPAWN_MS then
    return nil
  end
  local no = game.script and game.script["create_kingdom_hero_party"]
  if not no then
    return nil
  end
  -- held prisoner here: let him go first, as the game does on release
  local jail = lhs("troop_get_slot", tid, S_TROOP_PRISONER_OF) or -1
  if jail == 0 then
    -- the player's own prisoner: not ours to take (battle results decide)
    return nil
  end
  npc.spawn_at = t
  if jail >= 0 then
    if cf("party_is_active", jail) then
      pcall(game.party_remove_prisoners, jail, tid, 1)
    end
    local rel = game.script["remove_troop_from_prison"]
    if rel then
      pcall(game.call_script, rel, tid)
    else
      pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, -1)
    end
  end
  local center = (town >= npc.town_lo and town < npc.town_hi) and town or nearest_town(x, y)
  if not center then
    return nil
  end
  local ok = pcall(game.call_script, no, tid, center)
  local p = npc_party(tid)
  npc.spawned = (npc.spawned or 0) + 1
  status("npc lord " .. tid .. " spawned at " .. center .. " party=" .. tostring(p) .. " ok=" .. tostring(ok)
    .. (jail >= 0 and (" (was prisoner of " .. jail .. ")") or ""))
  return p
end

-- A lord this client still has on the map but the owner has not (defeated,
-- taken prisoner there): remove his party. Only after several tables, and
-- never the party the player is meeting right now.
function lord_reap(in_table)
  npc.absent = npc.absent or {}
  local n = 0
  for i = 1, #npc.lords do
    local tid = npc.lords[i]
    if in_table[tid] then
      npc.absent[tid] = nil
    else
      local p = npc_party(tid)
      if p then
        npc.absent[tid] = (npc.absent[tid] or 0) + 1
        if npc.absent[tid] >= LORD_REAP_TABLES and n < 2 and p ~= gv("g_encountered_party", -1) then
          n = n + 1
          local ok = pcall(game.remove_party, p)
          pcall(game.troop_set_slot, tid, S_TROOP_PARTY, -1)
          npc.follow[tid] = nil
          npc.absent[tid] = nil
          npc.reaped = (npc.reaped or 0) + 1
          status("npc lord " .. tid .. " party " .. p .. " removed (owner has none) ok=" .. tostring(ok))
        end
      else
        npc.absent[tid] = nil
      end
    end
  end
end
end
