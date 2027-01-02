-- ---- Centers table (section 2 step 7) ----
-- The owner (world host) reports every center: owner faction, lord,
-- prosperity, village state and garrison (non-hero stacks), as
-- NC|epoch|age|c,fac,lord,pros,vstate,stacks;...  Followers no longer run
-- the triggers that change these (module_rp_quiet) and apply the owner's
-- values with the game's own scripts, so a captured castle changes hands on
-- every screen and is saved with the world (world_state.json).

-- for the files after this one:
local nc, lordcap, nl, nf, npc_apply, npc_release

do
nc = { scan = 0, cur = {}, queue = {}, qi = 0, PER_TICK = 8, applied = 0, changes = 0, logged = 0,
  S_LORD = 7, S_PROSPERITY = 50, S_VILLAGE_STATE = 35, REPLAY_MS = 5000 }

function nc.row(c)
  return string.format("%d,%d,%d,%d,%d,%s", c,
    lhs("store_faction_of_party", c) or -1,
    lhs("party_get_slot", c, nc.S_LORD) or -1,
    lhs("party_get_slot", c, nc.S_PROSPERITY) or 0,
    lhs("party_get_slot", c, nc.S_VILLAGE_STATE) or 0,
    lord_stacks_str(c))
end

function nc.export()
  for _ = 1, nc.PER_TICK do
    local c = npc.town_lo + nc.scan
    if c >= npc.town_hi then
      nc.scan = 0
      local parts = {}
      for k = npc.town_lo, npc.town_hi - 1 do
        if nc.cur[k] then
          parts[#parts + 1] = nc.cur[k]
        end
      end
      link.nc_out = "NC|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
      return
    end
    nc.scan = nc.scan + 1
    if cf("party_is_active", c) then
      nc.cur[c] = nc.row(c)
    end
  end
end

function nc.call(name, ...)
  local no = game.script and game.script[name]
  return no and pcall(game.call_script, no, ...)
end

function nc.apply_one(c, fac, lord, pros, vst, stacks)
  if not cf("party_is_active", c) then
    return
  end
  nc.applied = nc.applied + 1
  local what = {}
  if fac >= 37 and fac <= 41 then      -- players' lands: only the owner's game calls it his
    lord = _G.wor_siege.lord(c)
  end
  if fac >= 0 and (lhs("store_faction_of_party", c) or -1) ~= fac then
    if not nc.call("give_center_to_faction", c, fac) then
      pcall(game.party_set_faction, c, fac)
    end
    what[#what + 1] = "faction " .. fac
  end
  if (lhs("party_get_slot", c, nc.S_LORD) or -1) ~= lord then
    -- troop 0 is the player: "no lord" (0 / -1) is written as is, never
    -- given through the script, or the center would go to this player.
    if not (lord > 0 and nc.call("give_center_to_lord", c, lord, 0)) then
      pcall(game.party_set_slot, c, nc.S_LORD, lord)
    end
    what[#what + 1] = "lord " .. lord
  end
  if (lhs("party_get_slot", c, nc.S_PROSPERITY) or 0) ~= pros then
    pcall(game.party_set_slot, c, nc.S_PROSPERITY, pros)
    nc.changes = nc.changes + 1
  end
  if (lhs("party_get_slot", c, nc.S_VILLAGE_STATE) or 0) ~= vst then
    if not nc.call("village_set_state", c, vst) then
      pcall(game.party_set_slot, c, nc.S_VILLAGE_STATE, vst)
    end
    what[#what + 1] = "village state " .. vst
  end
  if stacks ~= "" and _G.wor_siege.takes(c, stacks) and stacks_key(stacks) ~= stacks_key(lord_stacks_str(c)) then
    nc.changes = nc.changes + lord_apply_stacks(c, stacks)
  end
  if #what > 0 then
    nc.changes = nc.changes + #what
    nc.logged = nc.logged + 1
    if nc.logged <= 40 then
      status("center " .. c .. ": " .. table.concat(what, ", "))
    end
  end
end

function nc.apply()
  if link.nc_in_new and nc.qi >= #nc.queue then
    link.nc_in_new = false
    local body = (link.nc_in or ""):match("^NC|%-?%d+|%-?%d+|(.*)$")
    nc.queue, nc.qi = {}, 0
    if body then
      for row in body:gmatch("[^;]+") do
        local c, fac, lord, pros, vst, stacks = row:match("^(%d+),(-?%d+),(-?%d+),(-?%d+),(-?%d+),([%d:/%-]*)$")
        if c then
          nc.queue[#nc.queue + 1] = { tonumber(c), tonumber(fac), tonumber(lord), tonumber(pros), tonumber(vst), stacks }
        end
      end
    end
    nc.pass_at = now_ms()
  elseif not npc.mine and nc.qi >= #nc.queue and #nc.queue > 0 and now_ms() - (nc.pass_at or 0) >= nc.REPLAY_MS then
    -- followers only: on the owner the queue is the start seed, and replaying
    -- it rolled the world back every 5 s (12.12.2026)
    -- The table changes rarely; this client's own game may still move a
    -- value (a script run by an owner change, a weekly trigger), so the last
    -- table is applied again now and then.
    nc.qi, nc.pass_at = 0, now_ms()
  end
  for _ = 1, nc.PER_TICK do
    if nc.qi >= #nc.queue then
      return
    end
    nc.qi = nc.qi + 1
    local r = nc.queue[nc.qi]
    nc.apply_one(r[1], r[2], r[3], r[4], r[5], r[6])
  end
end
_G.wor_nc = nc

-- ---- Lord states (NL|epoch|age|tid,faction,prisoner_of;...) ----
-- Every lord, with or without a party: his faction and the party holding
-- him (-1 free). Followers change faction with the game's own script and
-- keep center prisons as the owner has them; a lord held by a moving party
-- on the owner is only let out of any center prison here (stand-ins have
-- other party ids). The player's own prisoners are left alone.
-- Lords taken prisoner by a player (12.12.2026). The world owner holds them
-- in its own main party (by[tid] = player slot) and lists them in NL as
-- prisoner_of -100 - slot; the holding player's game keeps them as its own
-- prisoners (mine[tid]) and reports when it lets one go (PLX). Native's
-- escape chance from the player (cf_check_hero_can_escape_from_player) is 70.
lordcap = { by = {}, mine = {}, releasing = {}, ESCAPE_PCT = 70, check_at = 0 }

_G.wor_lordcap = lordcap

nl = { queue = {}, qi = 0, PER_TICK = 16, applied = 0, changes = 0, logged = 0, REPLAY_MS = 5000 }

function nl.export()
  local parts = {}
  for i = 1, #npc.lords do
    local tid = npc.lords[i]
    local fac = lhs("store_troop_faction", tid) or -1
    -- 0 is no lord's faction: a failed read (12.12.2026: a wrong op name gave
    -- 0 for every lord and the followers moved all 126 lords to faction 0)
    local jail = lhs("troop_get_slot", tid, S_TROOP_PRISONER_OF) or -1
    if lordcap.by[tid] then
      if jail == 0 then
        jail = -100 - lordcap.by[tid]
      else
        lordcap.by[tid] = nil -- let go here (escaped): free for the player too
      end
    end
    parts[#parts + 1] = string.format("%d,%d,%d", tid, fac > 0 and fac or -1, jail)
  end
  link.nl_out = "NL|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
end

function nl.is_center(p)
  return p and p >= npc.town_lo and p < npc.town_hi
end

function nl.apply_one(tid, fac, jail)
  nl.applied = nl.applied + 1
  local what = {}
  if fac > 0 and (lhs("store_troop_faction", tid) or -1) ~= fac then
    if not nc.call("change_troop_faction", tid, fac) then
      pcall(game.troop_set_faction, tid, fac)
    end
    what[#what + 1] = "faction " .. fac
  end
  local here = lhs("troop_get_slot", tid, S_TROOP_PRISONER_OF) or -1
  local done = false
  if jail <= -100 then
    local s = -100 - jail
    local function take()
      if here > 0 and cf("party_is_active", here) then
        pcall(game.party_remove_prisoners, here, tid, 1)
      end
      -- A hero is in one party only: his beaten party may still be here
      -- (its removal comes with the next lord pass).
      local lp = npc_party(tid)
      if lp and cf("party_is_active", lp) then
        pcall(game.remove_party, lp)
        pcall(game.troop_set_slot, tid, S_TROOP_PARTY, -1)
      end
      pcall(game.party_add_prisoners, 0, tid, 1)
      if (lhs("party_count_prisoners_of_type", 0, tid) or 0) == 0 and not npc.mine
        and (lhs("party_get_free_prisoners_capacity", 0) or 0) <= 0 then
        -- No room: one common prisoner is let go for the lord.
        for i = (lhs("party_get_num_prisoner_stacks", 0) or 0) - 1, 0, -1 do
          local pt = lhs("party_prisoner_stack_get_troop_id", 0, i) or -1
          if pt >= 0 and not cf("troop_is_hero", pt) then
            pcall(game.party_remove_prisoners, 0, pt, 1)
            pcall(game.party_add_prisoners, 0, tid, 1)
            pcall(game.display_message, "[WoR] No room for more prisoners: one was let go to keep the lord.", 0xFFFFAAAA)
            break
          end
        end
      end
      local ok = (lhs("party_count_prisoners_of_type", 0, tid) or 0) > 0
      -- not placed (no room yet, e.g. before this player's save is back):
      -- stay unmarked so the next pass tries again
      pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, ok and 0 or -1)
      return ok
    end
    if npc.mine then
      -- the owner's seed (restart): hold him again for that player
      if here ~= 0 then
        take()
        what[#what + 1] = "held for player " .. s
      end
      lordcap.by[tid] = s
      done = true
    elseif s == gv("g_rp_local_slot", -1) then
      local rel = lordcap.releasing[tid]
      if here ~= 0 and not (rel and now_ms() - rel < 30000) then
        if take() then
          lordcap.mine[tid] = true
          what[#what + 1] = "our prisoner"
          pcall(game.display_message, "[WoR] A defeated lord is now your prisoner (troop " .. tid .. ").", 0xFF66FFCC)
        else
          what[#what + 1] = "our prisoner, not placed yet"
        end
      elseif here == 0 and (lhs("party_count_prisoners_of_type", 0, tid) or 0) > 0 then
        lordcap.mine[tid] = true
      end
      done = true
    else
      jail = -1 -- the other player's prisoner: no prison here
    end
  elseif lordcap.mine[tid] and here == 0 and not npc.mine then
    -- the world no longer has him as ours: he escaped
    lordcap.mine[tid] = nil
    pcall(game.party_remove_prisoners, 0, tid, 1)
    pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, -1)
    here = -1
    what[#what + 1] = "escaped from us"
    pcall(game.display_message, "[WoR] Your prisoner (troop " .. tid .. ") escaped.", 0xFFFFAAAA)
  end
  local want = nl.is_center(jail) and jail or -1
  if not done and here ~= want and here ~= 0 then
    if want >= 0 and npc_party(tid) then
      -- still leading a party here: the lord pass removes it first
    elseif nl.is_center(here) or want >= 0 or here > 0 then
      if here > 0 and cf("party_is_active", here) then
        pcall(game.party_remove_prisoners, here, tid, 1)
      end
      if want >= 0 then
        pcall(game.party_add_prisoners, want, tid, 1)
        pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, want)
        what[#what + 1] = "prisoner in " .. want
      else
        if not nc.call("remove_troop_from_prison", tid) then
          pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, -1)
        end
        what[#what + 1] = "released from " .. here
      end
    end
  end
  if #what > 0 then
    nl.changes = nl.changes + #what
    nl.logged = nl.logged + 1
    if nl.logged <= 40 then
      status("lord " .. tid .. ": " .. table.concat(what, ", "))
    end
  end
end

function nl.apply()
  if link.nl_in_new and nl.qi >= #nl.queue then
    link.nl_in_new = false
    local body = (link.nl_in or ""):match("^NL|%-?%d+|%-?%d+|(.*)$")
    nl.queue, nl.qi = {}, 0
    for tid, fac, jail in (body or ""):gmatch("(%d+),(-?%d+),(-?%d+)") do
      nl.queue[#nl.queue + 1] = { tonumber(tid), tonumber(fac), tonumber(jail) }
    end
    nl.pass_at = now_ms()
  elseif not npc.mine and nl.qi >= #nl.queue and #nl.queue > 0 and now_ms() - (nl.pass_at or 0) >= nl.REPLAY_MS then
    nl.qi, nl.pass_at = 0, now_ms()
  end
  for _ = 1, nl.PER_TICK do
    if nl.qi >= #nl.queue then
      return
    end
    nl.qi = nl.qi + 1
    local r = nl.queue[nl.qi]
    nl.apply_one(r[1], r[2], r[3])
  end
end
_G.wor_nl = nl

-- Kingdom relations (12.12.2026): war, peace and the diplomacy treaties are
-- decided by the world owner only (module_rp_quiet gates those scripts);
-- followers take the result. Pair rows a*100+b,relation, then for each slot
-- base (120 treaty days, 130, 140) a's slot for b and b's slot for a; the
-- module numbers them base + other - 14 (fac_player_supporters_faction).
-- Faction rows f,slot 98.
nf = { FAC_LO = 14, FAC_HI = 20, BASES = { 120, 130, 140 }, S_WAR_AT = 98,
  queue = {}, qi = 0, applied = 0, changes = 0, logged = 0, REPLAY_MS = 5000 }

function nf.fslot(f, s)
  return lhs("faction_get_slot", f, s) or 0
end

function nf.pslot(base, other)
  return base + other - nf.FAC_LO
end

function nf.export()
  local parts = {}
  for a = nf.FAC_LO, nf.FAC_HI do
    parts[#parts + 1] = string.format("%d,%d", a, nf.fslot(a, nf.S_WAR_AT))
    for b = a + 1, nf.FAC_HI do
      local row = { a * 100 + b, lhs("store_relation", a, b) or 0 }
      for _, base in ipairs(nf.BASES) do
        row[#row + 1] = nf.fslot(a, nf.pslot(base, b))
        row[#row + 1] = nf.fslot(b, nf.pslot(base, a))
      end
      parts[#parts + 1] = table.concat(row, ",")
    end
  end
  link.nf_out = "NF|" .. tostring(npc.epoch) .. "|0|" .. table.concat(parts, ";")
end

function nf.set(f, s, v, what)
  if nf.fslot(f, s) ~= v then
    pcall(game.faction_set_slot, f, s, v)
    what[#what + 1] = string.format("faction %d slot %d = %d", f, s, v)
  end
end

function nf.apply_one(row)
  nf.applied = nf.applied + 1
  local v = {}
  for n in row:gmatch("-?%d+") do
    v[#v + 1] = tonumber(n)
  end
  local what = {}
  if #v == 2 and v[1] >= nf.FAC_LO and v[1] <= nf.FAC_HI then
    nf.set(v[1], nf.S_WAR_AT, v[2], what)
  elseif #v == 2 + 2 * #nf.BASES then
    local a, b = math.floor(v[1] / 100), v[1] % 100
    if a < nf.FAC_LO or b > nf.FAC_HI or a >= b then
      return
    end
    if (lhs("store_relation", a, b) or 0) ~= v[2] then
      pcall(game.set_relation, a, b, v[2])
      what[#what + 1] = string.format("%d-%d relation %d", a, b, v[2])
    end
    for k, base in ipairs(nf.BASES) do
      nf.set(a, nf.pslot(base, b), v[1 + 2 * k], what)
      nf.set(b, nf.pslot(base, a), v[2 + 2 * k], what)
    end
  end
  if #what > 0 then
    nf.changes = nf.changes + #what
    nf.logged = nf.logged + 1
    if nf.logged <= 40 then
      status("diplomacy: " .. table.concat(what, ", "))
    end
  end
end

-- The table is small (7 factions, 21 pairs): one pass per tick.
function nf.apply()
  if link.nf_in_new then
    link.nf_in_new = false
    local body = (link.nf_in or ""):match("^NF|%-?%d+|%-?%d+|(.*)$")
    nf.queue, nf.qi = {}, 0
    for row in (body or ""):gmatch("[^;]+") do
      nf.queue[#nf.queue + 1] = row
    end
    nf.pass_at = now_ms()
  elseif not npc.mine and #nf.queue > 0 and now_ms() - (nf.pass_at or 0) >= nf.REPLAY_MS then
    nf.qi, nf.pass_at = 0, now_ms()
  end
  while nf.qi < #nf.queue do
    nf.qi = nf.qi + 1
    nf.apply_one(nf.queue[nf.qi])
  end
end
_G.wor_nf = nf

local function npc_apply_one(tid, x, y, town, stacks)
  local p = npc_party(tid) or lord_spawn(tid, x, y, town)
  if not p then
    npc.missing = npc.missing + 1
    return
  end
  npc.applied = npc.applied + 1
  npc_place(p, x, y, town, npc)
  npc.follow[tid] = true
  -- Compared with the local army every pass (order-free): the follower's own
  -- game may change it too (a local fight, recruiting) while the owner's
  -- row stays the same.
  if stacks and stacks ~= "" and stacks_key(stacks) ~= stacks_key(lord_stacks_str(p)) then
    do
      local n = lord_apply_stacks(p, stacks)
      if n > 0 then
        npc.stack_fixes = (npc.stack_fixes or 0) + n
      end
    end
  end
end

function npc_apply()
  if link.npc_in_new and npc.qi >= #npc.queue then
    link.npc_in_new = false
    local _, age, body = (link.npc_in or ""):match("^NP|(-?%d+)|(-?%d+)|(.*)$")
    npc.queue, npc.qi = {}, 0
    npc.age0, npc.line_t = tonumber(age) or 0, link.npc_in_t or 0
    if body then
      local in_table = {}
      -- row: tid,x,y,town[,stacks]  (stacks since 12.12.2026, may be absent)
      for row in body:gmatch("[^;]+") do
        local tid, x, y, town, stacks = row:match("^(-?%d+),(-?%d+),(-?%d+),(-?%d+),?([%d:/%-]*)$")
        if tid then
          npc.queue[#npc.queue + 1] = { tonumber(tid), tonumber(x), tonumber(y), tonumber(town), stacks }
          in_table[tonumber(tid)] = true
        end
      end
      -- a half-empty table is a broken one, not a massacre
      if #npc.queue * 2 >= #npc.lords then
        lord_reap(in_table)
      end
    end
  end
  for _ = 1, NPC_PER_TICK do
    if npc.qi >= #npc.queue then
      return
    end
    npc.qi = npc.qi + 1
    local row = npc.queue[npc.qi]
    npc_apply_one(row[1], row[2], row[3], row[4], row[5])
  end
end

-- Hand the lords back to the game's own AI when this client becomes owner.
function npc_release()
  for tid in pairs(npc.follow) do
    local p = npc_party(tid)
    if p then
      pcall(game.party_set_ai_initiative, p, 100)
    end
  end
  npc.follow = {}
  sv("g_recalculate_ais", 1)
end
end
