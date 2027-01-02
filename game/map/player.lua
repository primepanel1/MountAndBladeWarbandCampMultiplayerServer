-- ---- Player state on the server (section 2 step 6) ----
-- The server keeps each player's position, gold and army. When this game
-- starts it answers our HELLO with PRESTORE (that state, or "none"); it is
-- applied once the starter kit is in, and only then do we start sending our
-- own state (PSAVE), so a fresh game never overwrites the saved one.
-- trade: the number of the last swap this game has taken over (trade.py). A
-- report with an older number than the server's is not kept there.

-- for the files after this one:
local pstate

pstate = { pending = nil, done = false, trade = 0, started_at = nil, save_at = 0, last = nil, SAVE_MS = 10000, POS = 9, S_REL = 22, S_RENOWN = 7,
  NEW_RENOWN = 2500 }      -- what a new player has (START_RENOWN in audit.py)
link_on("PRESTORE", function(data)
  if not pstate.done then
    pstate.pending = data
  end
end)

-- The server refused what this game last reported (audit.py): go back to the
-- last state it accepted. Applied on the next map tick.
link_on("PFIX", function(data)
  pstate.fix, pstate.fix_text = data, nil
end)

function pstate.exists(name)
  local ok, f = pcall(io.open, name, "r")
  if ok and f then
    f:close()
    return true
  end
  return false
end

-- Inventory of the player troop (slots 0-9 are the equipment):
-- slot:item:modifier:amount/... ("-" empty)
function pstate.inv_str()
  local parts = {}
  for i = 0, (lhs("troop_get_inventory_capacity", 0) or 0) - 1 do
    local it = lhs("troop_get_inventory_slot", 0, i) or -1
    if it >= 0 then
      parts[#parts + 1] = string.format("%d:%d:%d:%d", i, it, lhs("troop_get_inventory_slot_modifier", 0, i) or 0,
        -- food of a fresh character can read below zero after the jump to world time
        math.max(0, lhs("troop_inventory_slot_get_item_amount", 0, i) or 0))
    end
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

-- Companions (hero stacks of the main party except the player himself).
function pstate.heroes()
  local list = {}
  for i = 0, (lhs("party_get_num_companion_stacks", 0) or 0) - 1 do
    local tid = lhs("party_stack_get_troop_id", 0, i)
    if tid and tid > 0 and cf("troop_is_hero", tid) then
      list[#list + 1] = tid
    end
  end
  return list
end

-- The player's relation with each lord (troop slot 22, this client's own
-- player): tid:value/... for the non-zero ones.
function pstate.rel_str()
  local parts = {}
  for i = 1, #npc.lords do
    local v = lhs("troop_get_slot", npc.lords[i], pstate.S_REL) or 0
    if v ~= 0 then
      parts[#parts + 1] = npc.lords[i] .. ":" .. v
    end
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

-- Prisoners (12.12.2026): "tid:n/..." or "-".
function pstate.pris_str()
  local parts = {}
  for i = 0, (lhs("party_get_num_prisoner_stacks", 0) or 0) - 1 do
    local tid = lhs("party_prisoner_stack_get_troop_id", 0, i) or -1
    local n = lhs("party_prisoner_stack_get_size", 0, i) or 0
    -- captured lords come back from the world (NL), not from this save
    if tid >= 0 and n > 0 and not cf("troop_is_hero", tid) then
      parts[#parts + 1] = tid .. ":" .. n
    end
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

function pstate.apply_pris(pris)
  for i = (lhs("party_get_num_prisoner_stacks", 0) or 0) - 1, 0, -1 do
    local tid = lhs("party_prisoner_stack_get_troop_id", 0, i) or -1
    local n = lhs("party_prisoner_stack_get_size", 0, i) or 0
    if tid >= 0 and n > 0 and not cf("troop_is_hero", tid) then
      pcall(game.party_remove_prisoners, 0, tid, n)
    end
  end
  local k = 0
  for tid, n in tostring(pris):gmatch("(%d+):(%d+)") do
    pcall(game.party_add_prisoners, 0, tonumber(tid), tonumber(n))
    k = k + tonumber(n)
  end
  return "prisoners " .. k
end

-- Characters (12.12.2026): the player and companions keep their experience,
-- attributes, skills, weapon skills and unspent points across restarts:
-- "tid:xp:attr pts:skill pts:wpn pts:a,a,a,a:s,...(42):p,...(7)" joined by "~".
pstate.N_ATTR, pstate.N_SKILL, pstate.N_PROF = 4, 42, 7
function pstate.chars_str()
  local out = {}
  local list = { 0 }
  for _, tid in ipairs(pstate.heroes()) do
    list[#list + 1] = tid
  end
  for _, tid in ipairs(list) do
    local a, s, w = {}, {}, {}
    for i = 0, pstate.N_ATTR - 1 do
      a[#a + 1] = lhs("store_attribute_level", tid, i) or 0
    end
    for i = 0, pstate.N_SKILL - 1 do
      s[#s + 1] = lhs("store_skill_level", i, tid) or 0
    end
    for i = 0, pstate.N_PROF - 1 do
      w[#w + 1] = lhs("store_proficiency_level", tid, i) or 0
    end
    out[#out + 1] = string.format("%d:%d:%d:%d:%d:%s:%s:%s", tid, lhs("troop_get_xp", tid) or 0,
      lhs("troop_get_attribute_points", tid) or 0, lhs("troop_get_skill_points", tid) or 0,
      lhs("troop_get_proficiency_points", tid) or 0,
      table.concat(a, ","), table.concat(s, ","), table.concat(w, ","))
  end
  return table.concat(out, "~")
end

function pstate.apply_chars(chars)
  local n = 0
  for tid, xp, ap, sp, pp, a, s, w in tostring(chars):gmatch("(%d+):(%d+):(%d+):(%d+):(%d+):([%d,]+):([%d,]+):([%d,]+)") do
    tid, xp = tonumber(tid), tonumber(xp)
    local have = lhs("troop_get_xp", tid) or 0
    if xp > have then
      pcall(game.add_xp_to_troop, xp - have, tid)
    end
    local i = 0
    for v in a:gmatch("%d+") do
      pcall(game.troop_set_attribute, tid, i, tonumber(v))
      i = i + 1
    end
    i = 0
    for v in s:gmatch("%d+") do
      pcall(game.troop_set_skill, tid, i, tonumber(v))
      i = i + 1
    end
    i = 0
    for v in w:gmatch("%d+") do
      pcall(game.troop_set_proficiency, tid, i, tonumber(v))
      i = i + 1
    end
    pcall(game.troop_set_attribute_points, tid, tonumber(ap))
    pcall(game.troop_set_skill_points, tid, tonumber(sp))
    pcall(game.troop_set_proficiency_points, tid, tonumber(pp))
    n = n + 1
  end
  return "characters " .. n
end

-- Soldier experience per stack (toward upgrades): "tid:xp/...".
function pstate.sxp_str()
  local parts = {}
  for i = 0, (lhs("party_get_num_companion_stacks", 0) or 0) - 1 do
    local tid = lhs("party_stack_get_troop_id", 0, i) or -1
    if tid > 0 and not cf("troop_is_hero", tid) then
      parts[#parts + 1] = tid .. ":" .. (lhs("party_stack_get_experience", 0, i) or 0)
    end
  end
  return #parts > 0 and table.concat(parts, "/") or "-"
end

function pstate.apply_sxp(sxp)
  local want = {}
  for tid, xp in tostring(sxp):gmatch("(%d+):(%d+)") do
    want[tonumber(tid)] = tonumber(xp)
  end
  local n = 0
  for i = 0, (lhs("party_get_num_companion_stacks", 0) or 0) - 1 do
    local tid = lhs("party_stack_get_troop_id", 0, i) or -1
    local have = lhs("party_stack_get_experience", 0, i) or 0
    if want[tid] and want[tid] > have then
      pcall(game.party_add_xp_to_stack, 0, i, want[tid] - have)
      n = n + 1
    end
  end
  return "soldier xp " .. n
end

function pstate.set_renown(n)
  pcall(game.troop_set_slot, 0, pstate.S_RENOWN, tonumber(n or "") or pstate.NEW_RENOWN)
end

-- The game's own rule: each week a 200th of his renown is forgotten. By the
-- world's calendar, and only for a week he sees end.
function pstate.fade()
  local week = math.floor((lhs("store_current_hours") or 0) / 168)
  if pstate.week and week == pstate.week + 1 then
    local n = lhs("troop_get_slot", 0, pstate.S_RENOWN) or 0
    pstate.set_renown(n - math.floor(n / 200))
  end
  pstate.week = week
end

function pstate.read()
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.party_get_position, pstate.POS, 0)
  local x, y = lhs("position_get_x", pstate.POS), lhs("position_get_y", pstate.POS)
  local h = pstate.heroes()
  return string.format("%d|%d|%d|%s|%s|%s|%s|%s|%s|%s|%d|%d", x or 0, y or 0, lhs("store_troop_gold", 0) or 0, lord_stacks_str(0),
    pstate.inv_str(), #h > 0 and table.concat(h, "/") or "-", npc.ready and pstate.rel_str() or "?", pstate.pris_str(),
    pstate.chars_str(), pstate.sxp_str(), pstate.trade, math.max(0, lhs("troop_get_slot", 0, pstate.S_RENOWN) or 0))
end

function pstate.apply_more(inv, heroes, rel)
  local out = {}
  if inv and inv ~= "" then
    for i = 0, (lhs("troop_get_inventory_capacity", 0) or 0) - 1 do
      pcall(game.troop_set_inventory_slot, 0, i, -1)
    end
    local n = 0
    for i, it, imod, amt in inv:gmatch("(%d+):(%d+):(%d+):(%d+)") do
      i, it, imod, amt = tonumber(i), tonumber(it), tonumber(imod), tonumber(amt)
      pcall(game.troop_set_inventory_slot, 0, i, it)
      pcall(game.troop_set_inventory_slot_modifier, 0, i, imod)
      if amt > 0 then
        pcall(game.troop_inventory_slot_set_item_amount, 0, i, amt)
      end
      n = n + 1
    end
    out[#out + 1] = "items " .. n
  end
  if heroes and heroes ~= "" then
    local want, have = {}, {}
    for tid in heroes:gmatch("%d+") do
      want[tonumber(tid)] = true
    end
    for _, tid in ipairs(pstate.heroes()) do
      have[tid] = true
      if not want[tid] then
        pcall(game.party_remove_members, 0, tid, 1)
        _G.wor_nt.leave(tid)
      end
    end
    local added = 0
    for tid in pairs(want) do
      if not have[tid] then
        pcall(game.party_add_members, 0, tid, 1)
        added = added + 1
      end
      _G.wor_nt.join(tid)
    end
    out[#out + 1] = "companions +" .. added
  end
  if rel and rel ~= "" and rel ~= "?" and npc.ready then
    local want = {}
    for tid, v in rel:gmatch("(%d+):(-?%d+)") do
      want[tonumber(tid)] = tonumber(v)
    end
    local n = 0
    for i = 1, #npc.lords do
      local tid = npc.lords[i]
      local v = want[tid] or 0
      if (lhs("troop_get_slot", tid, pstate.S_REL) or 0) ~= v then
        pcall(game.troop_set_slot, tid, pstate.S_REL, v)
        n = n + 1
      end
    end
    out[#out + 1] = "relations " .. n
  end
  return table.concat(out, ", ")
end

function pstate.apply(data)
  -- x|y|gold|stacks[|inventory|companions|relations] (the last three since 12.12.2026 evening)
  local x, y, gold, stacks, more = data:match("^(-?%d+)|(-?%d+)|(-?%d+)|([%d:/%-]*)(.*)$")
  if not x then
    return "bad data " .. data:sub(1, 60)
  end
  x, y, gold = tonumber(x), tonumber(y), tonumber(gold)
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.position_set_x, pstate.POS, x)
  pcall(game.position_set_y, pstate.POS, y)
  pcall(game.party_set_position, 0, pstate.POS)
  local have = lhs("store_troop_gold", 0) or 0
  if gold > have then
    pcall(game.troop_add_gold, 0, gold - have)
  elseif gold < have then
    pcall(game.troop_remove_gold, 0, have - gold)
  end
  local n = lord_apply_stacks(0, stacks)
  local inv, heroes, rel, tail = (more or ""):match("^|([^|]*)|([^|]*)|([^|]*)(.*)$")
  local extra = inv and pstate.apply_more(inv, heroes, rel) or "no inventory data"
  -- Restored before the prisoners: the prisoner limit depends on a skill.
  local pris, chars, sxp, trade, renown = (tail or ""):match("^|([^|]*)|?([^|]*)|?([^|]*)|?(%d*)|?(%d*)$")
  pstate.set_renown(renown)      -- a state from before 0.13 has none
  pstate.trade = tonumber(trade or "") or 0
  if chars and chars ~= "" then
    extra = extra .. ", " .. pstate.apply_chars(chars)
  end
  if sxp and sxp ~= "" then
    extra = extra .. ", " .. pstate.apply_sxp(sxp)
  end
  if pris then
    extra = extra .. ", " .. pstate.apply_pris(pris)
  end
  return string.format("pos %d,%d gold %d->%d army %d changes, %s", x, y, have, gold, n, extra)
end

function pstate.tick()
  local t = now_ms()
  pstate.started_at = pstate.started_at or t
  if not pstate.done then
    if not pstate.pending or t - pstate.started_at < 3000 then
      return
    end
    -- the starter kit (gold, army) goes in first, or it would add on top
    if pstate.exists(CHAR_FILE) and not pstate.exists("kit_applied.txt") and t - pstate.started_at < 15000 then
      return
    end
    -- relations are per lord: wait for the lord list (a few seconds at most)
    if not npc.ready and t - pstate.started_at < 20000 then
      return
    end
    if pstate.pending ~= "none" then
      status("player state restored from the server: " .. pstate.apply(pstate.pending))
      pcall(game.display_message, "[WoR] Your position, gold and army were restored from the server.")
    else
      pstate.set_renown()
      status("player state: none on the server (new player)")
    end
    pstate.done, pstate.pending, pstate.save_at = true, nil, t
    return
  end
  if pstate.fix then
    status("player state put back by the server: " .. pstate.apply(pstate.fix))
    if pstate.fix_text then
      pcall(game.display_message, pstate.fix_text, 0xFF66FFCC)
    else
      pcall(game.display_message, "[WoR] The server refused your last change and put your state back.", 0xFFFF6666)
    end
    pstate.fix, pstate.fix_text, pstate.last = nil, nil, nil
    pstate.save_at = t - pstate.SAVE_MS      -- report it at once
    return
  end
  pstate.save(t)
end

function pstate.save(t)
  if t - pstate.save_at < pstate.SAVE_MS then
    return
  end
  pstate.save_at = t
  pstate.fade()
  local s = npc.ready and pstate.read() or nil
  if s and s ~= pstate.last then
    pstate.last = s
    link_send_event("PSAVE", s)
  end
end

-- The map stands still behind the Esc menu. A battle that ends now must still
-- cost its soldiers, and the server must know: he may quit from here.
function pstate.esc_tick()
  local t = now_ms()
  if not pstate.done or pstate.fix or t < (pstate.esc_at or 0) then
    return
  end
  pstate.esc_at = t + 500
  if apply_casualties() then
    pstate.save_at = t - pstate.SAVE_MS      -- report it at once
  end
  pstate.save(t)
end
