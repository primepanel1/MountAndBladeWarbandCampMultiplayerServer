-- ---- The other map parties: caravans, bandits, villagers, ... (NQ table) ----
-- These have no leader that is the same on every client, so the owner gives
-- each one a network id (nid = server epoch * 10000 + counter; the epoch comes
-- from the server, so two owners can never hand out the same id). A follower
-- keeps a stand-in party per nid, spawned from the same template, and hides
-- the parties its own game spawned. The owner's AI order travels with each
-- row and is put back when a follower becomes the owner.
-- Row: nid,tpl,fac,type,x,y,town,bhvr,objkind,objid,tx,ty,vx,vy,s4,s5,s123,s126,stacks
--   vx,vy: speed measured by the owner, fixed units per second
--   s4,s5,s123,s126: the party slots the module's own scripts steer these
--   parties by (AI state, AI object, home center, 126; see
--   create_village_farmer_party). -1 where the value is not a fixed party.
-- A village remembers its farmer party in slot 122 and makes a new one when
-- that party is gone, so a follower points the village at the stand-in.

-- for the files after this one:
local nq, npc_tick

do
local NQ_SLOT_VILLAGE_FARMER = 122
local NQ_TYPE_FARMER = 15
local NQ_TYPE_LAIR = 18
local NQ_TYPE_PATROL, NQ_SLOT_ORDERED_BY = 7, 300
local NQ_GAP_MS = 500 -- a pause of the map tick this long was a menu, dialog or battle
--   objkind 0 none, 1 fixed party (town...), 2 lord (troop id), 3 nid,
--           4 the owner's player, 5 the other player
local NQ_PER_TICK = 20
local NQ_STACKS_EVERY = 16
local NQ_DISCOVER_EVERY = 20 -- passes between full scans for new parties
nq = {
  ready = false, spe = 245, tpl_skip = {}, s_rep = 401, s_type = 0, t_lord = 13, t_rp = 19,
  ids = nil, i = 0, pass = 0, first_pass = false, hide_new = false, discover = true, vel = {},
  slots = {}, have_table = false, castle_lo = 0,
  nid_of = {}, pid_of = {}, counter = 0, cur = {}, seen = {}, stacks = {}, info = {},
  queue = {}, qi = 0, table_nids = nil,
  exported = 0, adopted = 0, hidden = 0, applied = 0, spawned = 0, removed = 0, missing = 0,
  err_sum = 0, err_max = 0, tele = 0, soft = 0, measured = 0,
  alive = {}, gen = 0,
}

-- Parties that exist in this frame (rebuilt every tick in npc_tick). An
-- operation on a party that was removed since a list was made is a script
-- error on screen, and there is no operation that tests an id quietly.
local function nq_alive(p)
  -- The id list is built once and scanned over several ticks; a party removed
  -- in between gave "Invalid Party ID" (12.12.2026), so ask the engine too.
  return p ~= nil and nq.alive[p] == nq.gen and cf("party_is_active", p)
end

-- For the scan. A party the game just made is disabled until it is adopted
-- (script remote_player_hide_map_npcs) and a disabled party reads inactive, so
-- nq_alive turned every new caravan, farmer and bandit away and a new world
-- stayed empty (29.12.2026). The engine's list leaves out removed parties only.
local function nq_exists(p)
  if nq_alive(p) then
    return true
  end
  if p == nil or nq.alive[p] ~= nq.gen then
    return false
  end
  for q in game.partiesIt() do
    if q == p then
      return true
    end
  end
  return false
end

local function nq_init()
  -- remote_player_npc_consts ran in npc_init; the registers are read once.
  if not run_script("remote_player_npc_consts") then
    return false
  end
  local r = game.reg
  nq.spe = r[7] or 245
  nq.tpl_skip = { [r[8] or -1] = true, [r[9] or -1] = true }
  nq.s_rep, nq.s_type, nq.t_lord, nq.t_rp = r[10] or 401, r[11] or 0, r[12] or 13, r[13] or 19
  nq.castle_lo = r[14] or 0
  -- Bandit lairs stay each client's own: the module keeps them hidden until
  -- found and remembers them in a slot of the bandit template, so a stand-in
  -- left that slot pointing at a removed party (script errors, 11.12.2026).
  for tpl = r[15] or 0, (r[16] or 0) - 1 do
    local lair = lhs("party_template_get_slot", tpl, 3) or 0
    if lair > 0 then
      nq.tpl_skip[lair] = true
    end
  end
  nq.ready = true
  return true
end

local function nq_script_party(name, p)
  sv("g_rp_nq_party", p)
  return run_script(name)
end

local function nq_stacks(p)
  local n = lhs("party_get_num_companion_stacks", p) or 0
  local parts = {}
  for i = 0, math.min(n, 12) - 1 do
    local tid = lhs("party_stack_get_troop_id", p, i)
    local sz = lhs("party_stack_get_size", p, i)
    if tid and sz and sz > 0 then
      parts[#parts + 1] = tid .. ":" .. sz
    end
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

-- Orders that have an object party (travel to / patrol / attack / avoid /
-- negotiate / in town / escort). For the others the engine reports whatever
-- is in that field, which is not a party id.
local NQ_OBJ_BHVR = { [1] = true, [3] = true, [4] = true, [5] = true, [7] = true, [8] = true, [10] = true }

local function nq_obj_out(p, bhvr)
  if not NQ_OBJ_BHVR[bhvr] then
    return 0, 0
  end
  local o = lhs("get_party_ai_object", p)
  if not o or o < 0 then
    return 0, 0
  end
  if o == 0 then
    return 4, link.me or 0
  end
  local who = oth.slot_of(o)
  if who then
    return 5, who
  end
  if o <= nq.spe then
    return 1, o
  end
  if nq.nid_of[o] then
    return 3, nq.nid_of[o]
  end
  -- Only ids known to exist: an operation on any other number is a script error.
  if npc.lord_of and npc.lord_of[o] then
    return 2, npc.lord_of[o]
  end
  return 0, 0
end

local function nq_obj_in(kind, id)
  if kind == 1 then
    return id
  elseif kind == 2 then
    return npc_party(id)
  elseif kind == 3 then
    local p = nq.pid_of[id]
    return nq_alive(p) and p or nil
  elseif kind == 4 then
    return oth.party_of(id) -- the owner's own player
  elseif kind == 5 then
    return id == link.me and 0 or oth.party_of(id)
  end
  return nil
end

-- One party of the local scan. Owner: publish it. Follower: hide strangers.
local function nq_scan_one(p, owner)
  if not nq_exists(p) then
    return -- removed since the id list was made
  end
  if p <= nq.spe then
    return
  end
  local ty = lhs("party_get_slot", p, nq.s_type) or 0
  if ty == nq.t_lord or ty == nq.t_rp or ty == NQ_TYPE_LAIR then
    return
  end
  local tpl = lhs("party_get_template_id", p) or -1
  -- Template 0 is "none": parties made by hand, nothing a follower could spawn.
  if tpl <= 0 or nq.tpl_skip[tpl] then
    return
  end
  local st = lhs("party_get_slot", p, nq.s_rep) or 0
  if st ~= 1 then
    -- A party of this client's own game, not part of the shared world.
    local adopt
    if not owner then
      adopt = false
    elseif nq.first_pass and st ~= 3 then
      -- Taking over: with a world to continue, own parties go; the first
      -- owner of an empty world publishes its own.
      adopt = not nq.hide_new
    else
      adopt = true -- spawned by the game while this client owns the world
    end
    if adopt then
      nq_script_party("remote_player_npc_show_party", p)
      nq.adopted = nq.adopted + 1
    elseif st == 3 then
      return -- this player's own (quest) party: stays as it is
    elseif not owner and nq.swept and nq.gap_pass and nq.pass - nq.gap_pass <= 1 then
      -- New right after a menu or dialog: made for this player there (quest
      -- target, spy, runaway serfs...). Map triggers do not run in menus.
      nq_script_party("remote_player_npc_keep_party", p)
      nq.kept = (nq.kept or 0) + 1
      status("npc: party " .. p .. " (template " .. tpl .. ") appeared in a menu or dialog, kept as this player's own")
      return
    else
      -- Removed only once there is a world to replace it.
      if owner or nq.have_table then
        nq_script_party("remote_player_npc_drop_party", p)
        nq.alive[p] = nil
        nq.hidden = nq.hidden + 1
      end
      return
    end
  end
  if not owner or not cf("party_is_active", p) then
    return
  end
  local nid = nq.nid_of[p]
  if not nid then
    nq.counter = nq.counter + 1
    nid = npc.epoch * 10000 + nq.counter
    nq.nid_of[p], nq.pid_of[nid] = nid, p
  end
  pcall(game.party_get_position, 4, p)
  local x, y = lhs("position_get_x", 4), lhs("position_get_y", 4)
  if not x or not y then
    return
  end
  local town = lhs("party_get_attached_to", p) or -1
  if town < npc.town_lo or town >= npc.town_hi then
    town = -1
  end
  local bhvr = lhs("get_party_ai_behavior", p) or 0
  local ok, oid = nq_obj_out(p, bhvr)
  local tx, ty2 = x, y
  if pcall(game.party_get_ai_target_position, 5, p) then
    tx, ty2 = lhs("position_get_x", 5) or x, lhs("position_get_y", 5) or y
  end
  if not nq.stacks[nid] or nq.pass % NQ_STACKS_EVERY == 0 then
    nq.stacks[nid] = nq_stacks(p)
    local function fixed(slot)
      local v = lhs("party_get_slot", p, slot) or -1
      return (v > 0 and v <= nq.spe) and v or -1
    end
    nq.slots[nid] = string.format("%d,%d,%d,%d", lhs("party_get_slot", p, 4) or 0, fixed(5), fixed(123), fixed(126))
  end
  -- Speed between two looks at this party, for the followers' prediction.
  local now = npc.now or 0
  local v = nq.vel[nid]
  local vx, vy = 0, 0
  if v and now > v.t then
    vx, vy = (x - v.x) * 1000 / (now - v.t), (y - v.y) * 1000 / (now - v.t)
    if math.abs(vx) > 10000 or math.abs(vy) > 10000 then
      vx, vy = 0, 0 -- a jump, not a walk
    end
  else
    v = {}
    nq.vel[nid] = v
  end
  v.x, v.y, v.t = x, y, now
  nq.cur[nid] = string.format("%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%s,%s", nid, tpl,
    lhs("store_faction_of_party", p) or 0, ty, x, y, town, bhvr, ok, oid, tx, ty2, vx, vy, nq.slots[nid], nq.stacks[nid])
  nq.seen[nid] = nq.pass
end

local function nq_scan(owner)
  if not nq.ids then
    nq.ids, nq.i = {}, 0
    nq.discover = not owner or nq.first_pass or nq.pass % NQ_DISCOVER_EVERY == 0
    if nq.discover then
      for p in game.partiesIt() do
        if type(p) == "number" then
          nq.ids[#nq.ids + 1] = p
        end
      end
    else
      -- Between full scans only the published parties are read, so a row is
      -- about a tenth of a second old when the table is built.
      for p in pairs(nq.nid_of) do
        nq.ids[#nq.ids + 1] = p
      end
    end
  end
  for _ = 1, NQ_PER_TICK do
    nq.i = nq.i + 1
    if nq.i > #nq.ids then
      nq.ids = nil
      if owner then
        local parts = {}
        for nid, row in pairs(nq.cur) do
          if nq.seen[nid] == nq.pass then
            parts[#parts + 1] = row
          else
            -- Gone here (destroyed, merged): it leaves the table.
            local p = nq.pid_of[nid]
            nq.cur[nid], nq.seen[nid], nq.stacks[nid], nq.pid_of[nid], nq.vel[nid] = nil, nil, nil, nil, nil
            nq.slots[nid] = nil
            if p then
              nq.nid_of[p] = nil
            end
          end
        end
        link.nq_out = "NQ|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
        link.nq_fresh = true
        nq.exported = #parts
        nq.hide_new, nq.first_pass = false, false -- takeover rules: first pass only
      end
      -- The first full follower pass with a table clears this game's own
      -- world; only after it can a new party be told from an old one.
      if not owner and nq.have_table and nq.discover then
        nq.swept = true
      end
      nq.pass = nq.pass + 1
      return
    end
    nq_scan_one(nq.ids[nq.i], owner)
  end
end

local function nq_apply_stacks(p, nid, stacks)
  local info = nq.info[nid]
  if info.stacks == stacks or stacks == "-" then
    return
  end
  info.stacks = stacks
  pcall(game.party_clear, p)
  for tid, n in stacks:gmatch("(%d+):(%d+)") do
    pcall(game.party_add_members, p, tonumber(tid), tonumber(n))
  end
end

local function nq_apply_one(row)
  local nid, tpl, fac, ty, x, y, town = row[1], row[2], row[3], row[4], row[5], row[6], row[7]
  local p = nq.pid_of[nid]
  if p and not nq_alive(p) then
    nq.nid_of[p], nq.pid_of[nid], p = nil, nil, nil
  end
  if not p then
    sv("g_rp_nq_tpl", tpl)
    sv("g_rp_nq_x", x)
    sv("g_rp_nq_y", y)
    sv("g_rp_nq_fac", fac)
    sv("g_rp_nq_type", ty)
    pcall(function()
      game.reg[0] = -1
    end)
    run_script("remote_player_npc_proxy_spawn")
    p = game.reg[0]
    -- The template check guards against a stale register after a failed call.
    if not p or p <= nq.spe or lhs("party_get_template_id", p) ~= tpl then
      nq.missing = nq.missing + 1
      return
    end
    nq.pid_of[nid], nq.nid_of[p] = p, nid
    nq.info[nid] = {}
    if nq.obj_set then
      nq.obj_set[p] = nil -- engine reuses party ids: a new stand-in needs its object set
    end
    nq.alive[p] = nq.gen
    nq.spawned = nq.spawned + 1
    if ty == NQ_TYPE_PATROL then
      -- Whose soldiers they are. Without it they would be troop 0's, the
      -- player's: he paid every patrol of the world and was told they left him.
      pcall(game.party_set_slot, p, NQ_SLOT_ORDERED_BY, math.max(1, lhs("faction_get_slot", fac, 11) or 1))
    end
  end
  nq.applied = nq.applied + 1
  local info = nq.info[nid] or {}
  nq.info[nid] = info
  info.bhvr, info.ok, info.oid, info.tx, info.ty = row[8], row[9], row[10], row[11], row[12]
  nq_apply_stacks(p, nid, row[19])
  local sig = row[15] .. "," .. row[16] .. "," .. row[17] .. "," .. row[18]
  if info.slots ~= sig then
    info.slots = sig
    pcall(game.party_set_slot, p, 4, row[15])
    for i, slot in ipairs({ 5, 123, 126 }) do
      if row[15 + i] > 0 then
        pcall(game.party_set_slot, p, slot, row[15 + i])
      end
    end
  end
  if ty == NQ_TYPE_FARMER and row[17] > 0 and info.home ~= row[17] then
    info.home = row[17]
    pcall(game.party_set_slot, row[17], NQ_SLOT_VILLAGE_FARMER, p)
  end
  nq.dbg = NPC_DEBUG and string.format("nid=%d tpl=%d type=%d bhvr=%d obj=%d/%d", nid, tpl, ty, row[8], row[9], row[10])
  local obj = NQ_OBJ_BHVR[info.bhvr or 0] and nq_obj_in(info.ok or 0, info.oid or 0) or nil
  npc_place(p, x, y, town, nq, row[13] / 1000, row[14] / 1000, obj)
end

local function nq_apply()
  if link.nq_in_new and nq.qi >= #nq.queue then
    link.nq_in_new = false
    local _, age, body = (link.nq_in or ""):match("^NQ|(-?%d+)|(-?%d+)|(.*)$")
    nq.queue, nq.qi, nq.table_nids = {}, 0, {}
    nq.age0, nq.line_t = tonumber(age) or 0, link.nq_in_t or 0
    if body then
      for rowtext in body:gmatch("[^;]+") do
        local row, n = {}, 0
        for field in rowtext:gmatch("[^,]+") do
          n = n + 1
          row[n] = n < 19 and tonumber(field) or field
        end
        local whole = n == 19
        for i = 1, 18 do
          whole = whole and row[i] ~= nil
        end
        if whole then -- a row of another shape (older client) is skipped
          nq.queue[#nq.queue + 1] = row
          nq.table_nids[row[1]] = true
        end
      end
    end
  end
  for _ = 1, NQ_PER_TICK do
    if nq.qi >= #nq.queue then
      break
    end
    nq.qi = nq.qi + 1
    nq_apply_one(nq.queue[nq.qi])
  end
  -- Whole table applied: stand-ins the owner no longer has are removed.
  if nq.table_nids and nq.qi >= #nq.queue and #nq.queue > 0 then
    for nid, p in pairs(nq.pid_of) do
      if not nq.table_nids[nid] then
        if nq_alive(p) then
          nq_script_party("remote_player_npc_proxy_remove", p)
        end
        nq.alive[p] = nil
        nq.pid_of[nid], nq.nid_of[p], nq.info[nid] = nil, nil, nil
        nq.removed = nq.removed + 1
      end
    end
    nq.table_nids = nil
    nq.have_table = true -- from here on this client's own spawns are dropped
  end
end

-- This client became the owner: its stand-ins become the real parties and
-- get back the AI order the old owner last reported for them.
local function nq_release()
  local n = 0
  for nid, p in pairs(nq.pid_of) do
    local info = nq.info[nid]
    if info and info.bhvr and nq_alive(p) then
      -- An object only for the orders that use one (travel to / patrol /
      -- attack / avoid / negotiate / in town / escort); elsewhere the engine
      -- reports 0, which is also the player's party id.
      local o = NQ_OBJ_BHVR[info.bhvr] and nq_obj_in(info.ok or 0, info.oid or 0) or nil
      pcall(game.party_set_ai_initiative, p, 100)
      pcall(game.party_set_ai_behavior, p, info.bhvr)
      if o and o >= 0 then
        pcall(game.party_set_ai_object, p, o)
      end
      pcall(game.party_get_position, 5, p)
      pcall(game.position_set_x, 5, info.tx)
      pcall(game.position_set_y, 5, info.ty)
      pcall(game.party_set_ai_target_position, p, 5)
      n = n + 1
    end
    nq.stacks[nid] = info and info.stacks or nil
  end
  -- Ids handed out from now on carry the new epoch, so they cannot clash.
  nq.counter, nq.cur, nq.seen, nq.ids, nq.vel = 0, {}, {}, nil, {}
  -- Check for the log: villages whose farmer party is alive here. A low
  -- number next to many farmer stand-ins means the village trigger will
  -- spawn duplicates.
  local farms = 0
  for v = nq.castle_lo, npc.town_hi - 1 do
    local fp = lhs("party_get_slot", v, NQ_SLOT_VILLAGE_FARMER) or 0
    if fp > 0 and nq_alive(fp) and cf("party_is_active", fp) then
      farms = farms + 1
    end
  end
  nq.farms = farms
  return n
end

function npc_tick(t)
  if not link.up or not link.own_epoch or link.own_epoch <= 0 then
    return
  end
  if not npc.ready and not npc_init(t) then
    return
  end
  if not nq.ready and not nq_init() then
    return
  end
  if nq.last_t and t - nq.last_t > NQ_GAP_MS then
    nq.gap_pass = nq.pass
  end
  nq.last_t = t
  nq.gen = nq.gen + 1
  for p in game.partiesIt() do
    nq.alive[p] = nq.gen
  end
  pcall(game.set_fixed_point_multiplier, 1000)
  npc.now = t
  local me = link.me
  if not me then
    return -- the server has not said yet who this is
  end
  if link.own_epoch ~= npc.epoch then
    npc.epoch = link.own_epoch
    npc.mine = link.own_slot == me
    npc.scan, npc.cur = 0, {}
    nc.scan, nc.cur = 0, {}
    link.npc_out, link.nc_out, link.nl_out, link.nf_out, link.nt_out = nil, nil, nil, nil, nil
    link.nq_out, link.nq_fresh = nil, false
    nq.ids = nil
    status("npc owner epoch " .. npc.epoch .. ": " .. (npc.mine and "I simulate the lords" or ("following slot " .. tostring(link.own_slot))))
    -- The module's world triggers (bandit/farmer/caravan spawns, party AI,
    -- sieges, raids) run only on the owner; see module_rp_quiet.
    sv("g_rp_world_sim", npc.mine and 1 or 0)
    if npc.mine then
      -- A seed table from the previous owner may arrive in the next moments;
      -- it is applied before the lords are handed back to the game's AI.
      npc.release_at = t + 800
    end
  end
  if npc.mine then
    npc_apply() -- only ever the seed from the previous owner
    nq_apply()
    nc.apply()
    nl.apply()
    nf.apply()
    _G.wor_nt.apply()
    if npc.release_at and t >= npc.release_at and npc.qi >= #npc.queue and nq.qi >= #nq.queue
        and nc.qi >= #nc.queue and not link.nc_in_new and nl.qi >= #nl.queue and not link.nl_in_new
        and not link.nf_in_new and not link.nt_in_new
        and not link.nq_in_new then
      npc.release_at = nil
      npc_release()
      -- With a world already running (server table or stand-ins here), the
      -- parties this client's own game spawned stay hidden; a first owner
      -- adopts them instead.
      nq.hide_new = (link.own_held or 0) > 0 or next(nq.pid_of) ~= nil
      nq.first_pass = true
      status("npc takeover: " .. nq_release() .. " stand-ins got their AI order back, own parties "
        .. (nq.hide_new and "removed" or "published") .. ", villages with a live farmer party: " .. tostring(nq.farms))
    end
    if not npc.release_at then
      npc_export()
      nq_scan(true)
      nc.export()
      if t - (nl.export_at or 0) >= 1000 then
        nl.export_at = t
        nl.export()
        nf.export()
        _G.wor_nt.export()
      end
    end
  else
    npc_apply()
    nq_apply()
    nc.apply()
    nl.apply()
    nf.apply()
    _G.wor_nt.apply()
    nq_scan(false)
  end
  if t - npc.log_t >= 2000 or t < npc.log_t then
    npc.log_t = t
    local ok, f = pcall(io.open, NPC_LOG, "a")
    if ok and f then
      if npc.mine then
        f:write(string.format("%s OWNER epoch=%d exported=%d\n", os.date("%H:%M:%S"), npc.epoch, npc.exported))
      else
        f:write(string.format("%s FOLLOW epoch=%d applied=%d missing=%d gap_avg=%.2f gap_max=%.2f soft=%d teleport=%d\n",
          os.date("%H:%M:%S"), npc.epoch, npc.applied, npc.missing,
          npc.measured > 0 and npc.err_sum / npc.measured / 1000 or 0, npc.err_max / 1000, npc.soft, npc.tele))
      end
      if npc.mine then
        f:write(string.format("%s OWNER others exported=%d adopted=%d dropped=%d\n", os.date("%H:%M:%S"),
          nq.exported, nq.adopted, nq.hidden))
      else
        f:write(string.format("%s FOLLOW others applied=%d spawned=%d removed=%d missing=%d dropped=%d gap_avg=%.2f gap_max=%.2f soft=%d teleport=%d moving=%d along=%.2f speed=%.2f/s still_far=%d raw_age=%d queue=%d speed_fixes=%d speed_dev=%.2f\n",
          os.date("%H:%M:%S"), nq.applied, nq.spawned, nq.removed, nq.missing, nq.hidden,
          nq.measured > 0 and nq.err_sum / nq.measured / 1000 or 0, nq.err_max / 1000, nq.soft, nq.tele,
          nq.al_n or 0, (nq.al_n or 0) > 0 and nq.al_sum / nq.al_n / 1000 or 0,
          (nq.al_n or 0) > 0 and nq.sp_sum / nq.al_n or 0, nq.still_far or 0,
          (nq.al_n or 0) > 0 and nq.age_sum / nq.al_n or 0, (nq.al_n or 0) > 0 and nq.age_q / nq.al_n or 0,
          nq.spd_n or 0, (nq.spd_n or 0) > 0 and nq.spd_sum / nq.spd_n or 0))
        nq.al_sum, nq.al_n, nq.sp_sum, nq.still_far, nq.age_sum, nq.age_q = 0, 0, 0, 0, 0, 0
        nq.spd_n, nq.spd_sum = 0, 0
      end
      f:close()
    end
    npc.applied, npc.missing, npc.err_sum, npc.err_max, npc.tele, npc.soft, npc.measured = 0, 0, 0, 0, 0, 0, 0
    nq.adopted, nq.hidden, nq.applied, nq.spawned, nq.removed, nq.missing = 0, 0, 0, 0, 0, 0
    nq.err_sum, nq.err_max, nq.tele, nq.soft, nq.measured = 0, 0, 0, 0, 0
    nq.dbg_n = 0
  end
end
end
