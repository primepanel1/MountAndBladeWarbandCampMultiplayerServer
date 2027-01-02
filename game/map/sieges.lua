-- ---- Sieges the players lead, and the land they own (server: siege.py) ----
-- "SGT" names every siege and every owned place. The world host makes its own
-- kingdoms notice (they hurry to the place, the food runs out), hands the
-- garrison to the battle server and gives a taken place to the players' lands
-- (fac_rp_lands); every game shows whose it is.
_G.wor_siege = {};
(function()
local sg = _G.wor_siege
local LANDS, KING_LO, KING_HI = 37, 15, 20
local C_LO, C_HI, V_HI = 22, 91, 201
local S_LORD, S_BY, S_HOUR, S_BOUND = 7, 54, 64, 120
local S_OWNER, S_SIEGE, S_READY, S_WHOSE = 1016, 1017, 1018, 1019     -- header_rp_slots.py
local S_ALLY, ALLIED = 1012, 3
local PLAYERS = 0            -- on the world host its own party stands for the besieging players
local UNDER_SIEGE, RELIEF_NEAR = 5, 4.0
local HATED = -40
local B_LO, B_HI, MILL, S_BUILDING, S_FINISHED = 130, 135, 131, 124, 125      -- slot_center_has_manor ..
local BUILDING = { "manor", "mill", "watch tower", "school", "messenger post", "prison tower" }
local HOLD_MS, BUILT_MS = 15000, 10000
sg.version, sg.prepare, sg.sieges, sg.owners, sg.at, sg.host_at = 0, 8, {}, {}, 0, 0
sg.ours = {}                                 -- host: centers it marked as besieged by a player
sg.hold = {}                                 -- owner: garrisons the world has not taken over yet
sg.built, sg.built_at = {}, 0                -- buildings, the same in every game
sg.ACTIONS = { "start", "join", "defend", "leave" }

local function pslot(p, s)
  return lhs("party_get_slot", p, s) or 0
end

local function set(p, s, v)
  if pslot(p, s) ~= v then
    pcall(game.party_set_slot, p, s, v)
  end
end

local function me()
  return link.me or gv("g_rp_local_slot", -1)
end

function sg.walled(c)
  return c ~= nil and c >= C_LO and c <= C_HI
end

function sg.place(c)
  pcall(game.str_store_party_name, 1, c)
  local name = tostring(game.sreg[1] or "")
  return name ~= "" and name or ("place " .. c)
end

local function has(list, slot)
  for _, s in ipairs(list) do
    if s == slot then
      return true
    end
  end
  return false
end

local function numbers(text)
  local out = {}
  for n in tostring(text):gmatch("%d+") do
    out[#out + 1] = tonumber(n)
  end
  return out
end

local function who(slot)
  return slot == me() and "You" or oth.name(slot)
end

function sg.mine(c)
  return sg.owners[c] ~= nil and sg.owners[c].slot == me()
end

-- The lord a center has here: the world host keeps players' land as its own
-- (so that nobody else recruits for it), a player only what is his.
function sg.lord(c)
  return (npc.mine or sg.mine(c)) and 0 or -1
end

link_on("SGT", function(data)
  local version, prepare, sieges, owners, built =
    tostring(data or ""):match("^(%d+)|(%d+)|([^|]*)|([^|]*)|?([^|]*)$")
  version = tonumber(version or "")
  if not version or version < sg.version then
    return
  end
  local before, known = sg.sieges, sg.version > 0
  sg.version, sg.prepare, sg.sieges, sg.owners = version, tonumber(prepare), {}, {}
  for c, ready, x, y, camp, inside in sieges:gmatch("(%d+):(%d+):(%-?%d+):(%-?%d+):([%d,]*):([%d,]*)") do
    sg.sieges[tonumber(c)] = { ready = tonumber(ready), camp = numbers(camp), inside = numbers(inside) }
  end
  for c, slot, was in owners:gmatch("(%d+):(%d+):(%d+)") do
    sg.owners[tonumber(c)] = { slot = tonumber(slot), was = tonumber(was) }
  end
  sg.built = {}
  for c, done, kind, ready in built:gmatch("(%d+):([%d%.]*):(%d+):(%-?%d+)") do
    local b = { done = {}, kind = tonumber(kind), ready = tonumber(ready) }
    for _, s in ipairs(numbers(done)) do
      b.done[s] = true
    end
    sg.built[tonumber(c)] = b
  end
  sg.at, sg.host_at, sg.built_at = -1e9, -1e9, -1e9
  if npc.mine then
    return
  end
  for c, s in pairs(sg.sieges) do
    if not before[c] and known and not has(s.camp, me()) then
      pcall(game.display_message, "[WoR] " .. who(s.camp[1]) .. " is laying siege to " .. sg.place(c) .. ".", 0xFFFFCC66)
    end
  end
end)

-- "taken|center|name|1 it is mine", "lost|center", "siege|center|name", "garrison|center",
-- "recruits|center|how many", "built|center|building"
link_on("SGE", function(data)
  local what, c, name, mine = tostring(data or ""):match("^(%a+)|(%d+)|?([^|]*)|?(%d*)$")
  c = tonumber(c or "")
  if not c then
    return
  end
  local text, bad
  if what == "taken" then
    text = mine == "1" and (sg.place(c) .. " is yours! Leave soldiers in it, or somebody will take it.")
      or (name .. " has taken " .. sg.place(c) .. ".")
  elseif what == "lost" then
    text, bad = "You have lost " .. sg.place(c) .. ".", true
  elseif what == "siege" then
    text, bad = name .. " is laying siege to your " .. sg.place(c) .. "! Ride there to defend it.", true
  elseif what == "garrison" then
    text, bad = "The garrison of " .. sg.place(c) .. " could not be changed.", true
    sg.hold[c] = nil
  elseif what == "recruits" then
    text = name .. " recruits have joined the garrison of " .. sg.place(c) .. "."
  elseif what == "built" then
    text = "The " .. (BUILDING[tonumber(name) - B_LO + 1] or "building") .. " of " .. sg.place(c) .. " is finished."
  end
  if text then
    pcall(game.display_message, "[WoR] " .. text, bad and 0xFFFF6666 or 0xFF66FFCC)
    status("siege: " .. text)
  end
end)

-- Slots for the menus: whose place it is (1 mine, 2 an ally's, 3 another
-- player's) and its siege (1 a stranger's, 2 an ally's, 3 I besiege it, 4 I
-- defend it).
function sg.show()
  for c = C_LO, V_HI do
    local o, code, party = sg.owners[c], 0, -1
    if o then
      party = oth.party_of(o.slot)
      code = o.slot == me() and 1 or (party > 0 and pslot(party, S_ALLY) == ALLIED and 2 or 3)
      if _G.wor_king.is_ours(lhs("store_faction_of_party", c)) then
        set(c, S_LORD, sg.lord(c))
        if sg.walled(c) then
          nc.call("remote_player_land_flag", c, _G.wor_king.banner(o.slot))
        end
      end
    end
    set(c, S_OWNER, code)
    set(c, S_WHOSE, party)
    if sg.walled(c) then
      local s, state = sg.sieges[c], 0
      if s then
        state = has(s.camp, me()) and 3 or (has(s.inside, me()) and 4 or 1)
        local lead = oth.party_of(s.camp[1])
        if state == 1 and lead > 0 and pslot(lead, S_ALLY) == ALLIED then
          state = 2
        end
        set(c, S_READY, s.ready)
      end
      if state == 3 and pslot(c, S_SIEGE) ~= 3 then
        local fac = lhs("store_faction_of_party", c) or -1
        if fac >= KING_LO and fac <= KING_HI then    -- his kingdom will not forget it
          nc.call("set_player_relation_with_faction", fac,
            math.min(HATED, lhs("store_relation", fac, 13) or 0))
        end
      end
      set(c, S_SIEGE, state)
    end
  end
  if now_ms() - sg.built_at >= BUILT_MS then
    sg.built_at = now_ms()
    sg.show_buildings()
  end
  -- A kingdom wants back what was taken from it.
  local lost = {}
  for _, o in pairs(sg.owners) do
    if not _G.wor_king.of[o.slot] then       -- a kingdom's wars are its own
      lost[o.was] = true
    end
  end
  for k = KING_LO, KING_HI do
    local want = lost[k] and HATED or 0
    if (lhs("store_relation", LANDS, k) or 0) ~= want then
      pcall(game.set_relation, LANDS, k, want)
    end
  end
end

-- What is built where. This game's own clock says when it will be finished.
function sg.show_buildings()
  for c = C_LO, V_HI do
    local b = sg.built[c]
    for s = B_LO, B_HI do
      set(c, s, b and b.done[s] and 1 or 0)
    end
    set(c, S_BUILDING, b and b.kind or 0)
    if b and b.kind > 0 then
      set(c, S_FINISHED, (lhs("store_current_hours") or 0) + b.ready - link.hour())
    end
  end
end

-- The hour the server counts by. This game's own clock is not it: it runs on
-- while the player rests, and every evening it skips the night at a moment of
-- its own, so it can be half a day ahead.
function link.hour()
  local h = link.world_hours or 0
  return h > 0 and h or lhs("store_current_hours") or 0
end

-- What the camp menu says (module: menu rp_siege_camp).
_G.wor_siege_text = function(c)
  c = tonumber(c)
  local s = sg.sieges[c]
  if not s then
    return "The siege is over."
  end
  local names, left = {}, s.ready - link.hour()
  -- The menu opens the assault by this game's clock: the same hours from there.
  set(c, S_READY, (lhs("store_current_hours") or 0) + left)
  for _, p in ipairs(s.camp) do
    names[#names + 1] = who(p)
  end
  local text = has(s.inside, me()) and ("You are among the defenders of " .. sg.place(c) .. ".")
    or ("You are laying siege to " .. sg.place(c) .. ".")
  text = text .. (left > 0 and ("^The ladders will be ready in " .. left .. " hours.") or "^The ladders are ready.")
  text = text .. "^^In the camp: " .. table.concat(names, ", ") .. "."
  if #s.inside > 0 then
    names = {}
    for _, p in ipairs(s.inside) do
      names[#names + 1] = who(p)
    end
    text = text .. "^Behind the walls: " .. table.concat(names, ", ") .. "."
  end
  return text .. "^Garrison: about " .. (lhs("party_get_num_companions", c) or 0) .. " soldiers, and the lords who are there."
    .. "^^Time passes on the map. Stay close to the place."
end

-- ---- the owner's garrison ----
local function counts(c)
  local out = {}
  for _, s in ipairs(lord_stack_list(c)) do
    out[s[1]] = (out[s[1]] or 0) + s[2]
  end
  return out
end

-- Called by the module before the screen that moves soldiers opens.
_G.wor_garrison = function(c)
  c = tonumber(c)
  if sg.open then
    sg.close()
  end
  if not sg.mine(c) then
    return
  end
  local state = npc.ready and pstate.read() or nil
  if state then                              -- the server must know the army as it is now
    pstate.last = state
    link_send_event("PSAVE", state)
  end
  sg.open = { c = c, had = counts(c), stacks = lord_stacks_str(c) }
end

-- The window for it has been closed again: the castle may be under siege, and
-- the soldiers defend it from now on, not from when he is back on the map.
function sg.screen(name)
  if sg.open then
    if name == "party" then
      sg.open.seen = true
    elseif sg.open.seen then
      sg.close()
    end
  end
end

-- Back on the map: tell the world what changed. Companions and prisoners are
-- not kept in a garrison, they come along again.
function sg.close()
  local o = sg.open
  sg.open = nil
  local back = 0
  for i = (lhs("party_get_num_companion_stacks", o.c) or 0) - 1, 0, -1 do
    local t = lhs("party_stack_get_troop_id", o.c, i) or -1
    if t > 0 and cf("troop_is_hero", t) then
      pcall(game.party_remove_members, o.c, t, 1)
      army_add(t, 1)
      back = back + 1
    end
  end
  for i = (lhs("party_get_num_prisoner_stacks", o.c) or 0) - 1, 0, -1 do
    local t = lhs("party_prisoner_stack_get_troop_id", o.c, i) or -1
    local n = lhs("party_prisoner_stack_get_size", o.c, i) or 0
    if t > 0 and n > 0 then
      pcall(game.party_remove_prisoners, o.c, t, n)
      pcall(game.party_add_prisoners, 0, t, n)
      back = back + n
    end
  end
  if back > 0 then
    pcall(game.display_message, "[WoR] Companions and prisoners cannot stay in a garrison. They ride with you.", 0xFFFFCC66)
  end
  local now, moved = counts(o.c), {}
  for t, n in pairs(now) do
    if n ~= (o.had[t] or 0) then
      moved[#moved + 1] = t .. ":" .. (n - (o.had[t] or 0))
    end
  end
  for t, n in pairs(o.had) do
    if not now[t] then
      moved[#moved + 1] = t .. ":" .. -n
    end
  end
  if #moved > 0 then
    table.sort(moved)
    sg.hold[o.c] = { stacks = o.stacks, till = now_ms() + HOLD_MS }
    link_send_event("GARR", o.c .. "|" .. table.concat(moved, "/"))
    status("garrison of " .. o.c .. ": " .. table.concat(moved, "/"))
  end
end

-- ---- what he orders for his places (module_rp_quiet) ----
-- The server takes the price out of his purse and remembers the order.
local function order(kind, ...)
  if not pstate.done or pstate.fix or not npc.ready then
    pcall(game.display_message, "[WoR] Not now. Try again in a moment.", 0xFFFF6666)
    sg.built_at = -1e9
    return
  end
  if sg.open then                            -- the soldiers he has just moved, before his army without them
    sg.close()
  end
  local state = pstate.read()
  pstate.last = state
  _G.wor_king.paying = now_ms()              -- the new state is not from a trade
  link_send_event(kind, table.concat({ ... }, "|") .. "|" .. state)
  status("ordered " .. kind .. " " .. table.concat({ ... }, " "))
end

_G.wor_recruit = function(c, kingdom, n)
  order("RECR", c, kingdom, n)
end

_G.wor_build = function(c, kind, price)
  sg.built_at = now_ms()                     -- it is shown as begun until the server answers
  order("BUILD", c, kind, price)
end

_G.wor_train = function(c, troop, better, n)
  link_send_event("TRAIN", table.concat({ c, troop, better, n }, "|"))
end

-- May the world's garrison of this center be shown? Not while it is still the
-- one from before the owner changed it.
function sg.takes(c, stacks)
  if sg.open and sg.open.c == c then
    return false
  end
  local h = sg.hold[c]
  if h and now_ms() < h.till and stacks_key(stacks) == stacks_key(h.stacks) then
    return false
  end
  sg.hold[c] = nil
  return true
end

-- ---- the world host ----
-- Who fights for a center: its garrison, the lords in it and those close by.
function sg.defenders(c)
  local out, fac = { c }, lhs("store_faction_of_party", c) or -1
  for _, tid in ipairs(npc.lords) do
    local p = npc_party(tid)
    if p and p > 0 and cf("party_is_active", p) and (lhs("store_faction_of_party", p) or -2) == fac then
      if (lhs("party_get_attached_to", p) or -1) == c then
        out[#out + 1] = p
      elseif (lhs("party_get_attached_to", p) or -1) < 0
        and (lhs("store_distance_to_party_from_party", p, c) or 1e9) <= RELIEF_NEAR then
        out[#out + 1] = p
        out.relief = (out.relief or 0) + sg.fit({ p })
      end
    end
  end
  return out
end

function sg.fit(parties)
  local n = 0
  for _, p in ipairs(parties) do
    for _, s in ipairs(lord_stack_list(p)) do
      n = n + s[2] - s[3]
    end
  end
  return n
end

-- {{troop, number, wounded}, ...} of all who defend it
function sg.stacks(c)
  local by, out = {}, {}
  for _, p in ipairs(sg.defenders(c)) do
    for _, s in ipairs(lord_stack_list(p)) do
      if not by[s[1]] then
        by[s[1]] = { s[1], 0, 0 }
        out[#out + 1] = by[s[1]]
      end
      by[s[1]][2], by[s[1]][3] = by[s[1]][2] + s[2], by[s[1]][3] + s[3]
    end
  end
  return out
end

-- n soldiers of a troop die (or are wounded), the garrison's first.
function sg.lose(c, tid, n, wound)
  for _, p in ipairs(sg.defenders(c)) do
    for _, s in ipairs(lord_stack_list(p)) do
      local k = s[1] == tid and math.min(n, s[2] - s[3]) or 0
      if k > 0 then
        pcall(wound and game.party_wound_members or game.party_remove_members, p, tid, k)
        n = n - k
      end
    end
  end
end

-- The walls are taken: the lords flee or are caught, the place changes hands.
function sg.take(c, slot)
  local was = lhs("store_faction_of_party", c) or 0
  local caught
  for i, p in ipairs(sg.defenders(c)) do
    if i > 1 then
      local tid = lhs("party_stack_get_troop_id", p, 0) or -1
      pcall(game.party_detach, p)
      pcall(game.remove_party, p)
      pcall(game.troop_set_slot, tid, S_TROOP_PARTY, -1)
      caught = lordcap.decide(tid, slot)
    end
  end
  lord_apply_stacks(c, "-")
  nc.call("give_center_to_faction", c, LANDS)
  if (lhs("store_faction_of_party", c) or -1) ~= LANDS then
    pcall(game.party_set_faction, c, LANDS)
  end
  local villages = {}
  for v = C_HI + 1, V_HI do
    if pslot(v, S_BOUND) == c then
      pcall(game.party_set_faction, v, LANDS)
      set(v, S_LORD, 0)
      villages[#villages + 1] = v
    end
  end
  set(c, S_LORD, 0)
  nc.call("lift_siege", c, 0)
  sg.ours[c] = nil
  link_send_event("TOOK", table.concat({ c, slot, math.max(was, 0), table.concat(villages, "/") }, "|"))
  status("center " .. c .. " taken by player " .. slot .. " from faction " .. was)
  return caught
end

-- After the battle: "dead tid:n/..", won, soldiers left, wounded
function sg.assault(c, dead, won, left, wounded, slot)
  if not sg.walled(c) then
    return
  end
  for tid, n in tostring(dead):gmatch("(%d+):(%d+)") do
    sg.lose(c, tonumber(tid), tonumber(n))
  end
  for tid, n in tostring(wounded):gmatch("(%d+):(%d+)") do
    sg.lose(c, tonumber(tid), tonumber(n), won ~= "1")
  end
  status("assault on " .. c .. ": won " .. tostring(won) .. ", left " .. tostring(left))
  if won == "1" and tonumber(left) == 0 then
    sg.take(c, slot)
  end
end

link_on("GARR", function(data)
  local c, moved = tostring(data or ""):match("^(%d+)|(.*)$")
  c = tonumber(c or "")
  if not npc.mine or not sg.walled(c) then
    return
  end
  for tid, n in moved:gmatch("(%d+):(%-?%d+)") do
    tid, n = tonumber(tid), tonumber(n)
    pcall(n > 0 and game.party_add_members or game.party_remove_members, c, tid, math.abs(n))
  end
  status("garrison of " .. c .. " changed by its owner: " .. moved)
end)

link_on("BUILT", function(data)
  local c, kind = tostring(data or ""):match("^(%d+)|(%d+)$")
  if npc.mine and tonumber(kind) == MILL then
    nc.call("change_center_prosperity", tonumber(c), 5)
  end
end)

function sg.host_tick()
  for c = C_LO, C_HI do      -- a lord's siege from before the world was started again
    if not npc.release_at and pslot(c, nc.S_VILLAGE_STATE) == UNDER_SIEGE and pslot(c, S_BY) < 0 then
      nc.call("lift_siege", c, 0)
    end
  end
  for c in pairs(sg.ours) do
    if not sg.sieges[c] then
      sg.ours[c] = nil
      nc.call("lift_siege", c, 0)
    end
  end
  for c, s in pairs(sg.sieges) do
    local by, fac = pslot(c, S_BY), lhs("store_faction_of_party", c) or -1
    local mark = sg.ours[c]
    if mark and mark.fac ~= fac then
      link_send_event("SGX", c .. "|" .. sg.place(c) .. " has fallen to somebody else.")
      sg.sieges[c] = nil                     -- until the server's next list
    elseif not mark and by > 0 and cf("party_is_active", by) then
      link_send_event("SGX", c .. "|A lord's army is already besieging " .. sg.place(c) .. ".")
      sg.sieges[c] = nil
    else
      if not mark then
        mark = { fac = fac, relief = 0 }
        sg.ours[c] = mark
        nc.call("village_set_state", c, UNDER_SIEGE)
        status("center " .. c .. " is under siege by player " .. s.camp[1])
      end
      if by ~= PLAYERS then                  -- also when the kingdoms' own rules lifted it
        set(c, S_BY, PLAYERS)
        set(c, S_HOUR, s.ready - sg.prepare)
      end
      if pslot(c, nc.S_VILLAGE_STATE) ~= UNDER_SIEGE then
        nc.call("village_set_state", c, UNDER_SIEGE)
      end
      local relief = sg.defenders(c).relief or 0
      if relief ~= mark.relief then
        mark.relief = relief
        link_send_event("SGR", c .. "|" .. relief)
      end
    end
  end
end

-- Tests: "c faction lord owner siege ready soldiers defenders distance state"
function sg.command(a, b)
  if a == "name" then
    return sg.place(tonumber(b))
  elseif a == "men" then
    local c, troop, n = tostring(b):match("(%d+),(%d+),(%-?%d+)")
    c, troop, n = tonumber(c), tonumber(troop), tonumber(n)
    _G.wor_garrison(c)
    pcall(n > 0 and game.party_remove_members or game.party_add_members, 0, troop, math.abs(n))
    pcall(n > 0 and game.party_add_members or game.party_remove_members, c, troop, math.abs(n))
    return "garrison open " .. tostring(sg.open ~= nil)
  elseif tonumber(a or "") then
    sv("g_rp_siege_center", tonumber(b))
    sv("g_rp_siege_act", tonumber(a))
    return "siege wish " .. a .. " for " .. b
  end
  local out = { "hour " .. tostring(lhs("store_current_hours")) }
  for c = C_LO, C_HI do
    out[#out + 1] = string.format("C %d %d %d %d %d %d %d %d %d %d", c, lhs("store_faction_of_party", c) or -1,
      pslot(c, S_LORD), pslot(c, S_OWNER), pslot(c, S_SIEGE), pslot(c, S_READY), sg.fit({ c }), sg.fit(sg.defenders(c)),
      lhs("store_distance_to_party_from_party", c, 0) or 0, pslot(c, nc.S_VILLAGE_STATE))
  end
  return table.concat(out, "\n")
end

function sg.run()
  local ok, err = pcall(sg.map_tick)
  if not ok and not sg.err_logged then
    sg.err_logged = true
    status("siege ERROR " .. tostring(err))
  end
end

function sg.map_tick()
  local t = now_ms()
  if npc.mine then
    if t - sg.host_at >= 1000 then
      sg.host_at = t
      sg.host_tick()
      sg.show()
    end
    return
  end
  if sg.open then
    sg.close()
  end
  local act, c = gv("g_rp_siege_act", 0), gv("g_rp_siege_center", -1)
  if act > 0 then
    sv("g_rp_siege_act", 0)
    if sg.ACTIONS[act] and sg.walled(c) then
      link_send_event("SIEGE", sg.ACTIONS[act] .. "|" .. c)
    end
  end
  if t - sg.at >= 1000 then
    sg.at = t
    sg.show()
  end
end
end)()
