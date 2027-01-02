-- PvE against world parties (12.12.2026). With a world owner every lord,
-- caravan and bandit a player meets is a stand-in, so a battle fought on the
-- player's own client only changed the stand-in and the next table put it
-- back. Now the encounter menu ("send troops") sets $g_rp_pve_mode and goes
-- back to the map; the player's Lua names the world party to the server
-- (PVE), the server adds the army it stored for the player and asks the
-- world owner (PVQ). The owner fights it out with the real party and real
-- troop levels, applies the enemy's losses there and returns the player's
-- (PVR): only killed soldiers leave the army, wounded ones stay wounded. The
-- server takes them off his record and tells his game to do so (TOLL).

do
local pve = { KILL_PCT = 35, ROUNDS = 40, waiting = nil, seeded = false,
  loot = {} }                    -- won and not yet looked through: item, modifier, amount

function pve.is_lord(tid)
  for i = 1, #npc.lords do
    if npc.lords[i] == tid then
      return true
    end
  end
  return false
end

-- Player side: the menu asked for a fight against $g_rp_pve_party.
function pve.tick()
  local mode = gv("g_rp_pve_mode", 0)
  if mode <= 0 then
    return
  end
  sv("g_rp_pve_mode", 0)
  local p = gv("g_rp_pve_party", -1)
  local kind, id
  if p > 0 and cf("party_is_active", p) then
    local lead = lhs("party_stack_get_troop_id", p, 0) or -1
    if _G.wor_siege.walled(p) then
      kind, id = "C", p
    elseif lead > 0 and pve.is_lord(lead) and npc_party(lead) == p then
      kind, id = "L", lead
    elseif nq.nid_of[p] then
      kind, id = "Q", nq.nid_of[p]
    end
  end
  if not kind then
    pcall(game.display_message, "[WoR] That party is not part of the shared world; nothing happened.", 0xFFFFAAAA)
    status("pve: party " .. tostring(p) .. " is not a world party")
    return
  end
  if pve.waiting and now_ms() - pve.waiting < (mode == 1 and 60000 or 15000) then
    pcall(game.display_message, "[WoR] Your last battle is still being decided.", 0xFFFFAAAA)
    return
  end
  pve.waiting = now_ms()
  pve.target = p
  pstate.save_now()            -- the server fights with the army it knows
  link_send_event("PVE", mode .. "|" .. kind .. "|" .. id)
  status("pve: request mode " .. mode .. " against " .. kind .. " " .. id .. " (party " .. p .. ")")
  pcall(game.display_message, mode == 1 and "[WoR] Preparing the battle..."
    or "[WoR] Your troops attack. The world server decides the battle...", 0xFF66FFCC)
end

function pve.parse(s)
  local list = {}
  for tid, n, w in tostring(s or ""):gmatch("(%d+):(%d+):?(%d*)") do
    tid, n, w = tonumber(tid), tonumber(n), tonumber(w) or 0
    if n - w > 0 then
      list[#list + 1] = { tid = tid, n = n - w, lvl = lhs("store_character_level", tid) or 1, k = 0, w = 0 }
    end
  end
  return list
end

function pve.alive(list)
  local n, pw = 0, 0
  for _, s in ipairs(list) do
    n = n + s.n
    pw = pw + s.n * (s.lvl + 10)
  end
  return n, pw
end

-- One casualty on a random healthy soldier of the list.
function pve.hit(list, n_alive)
  local r = math.random(1, n_alive)
  for _, s in ipairs(list) do
    if r <= s.n then
      s.n = s.n - 1
      if math.random(1, 100) <= pve.KILL_PCT then
        s.k = s.k + 1
      else
        s.w = s.w + 1
      end
      return
    end
    r = r - s.n
  end
end

function pve.str(list, field)
  local parts = {}
  for _, s in ipairs(list) do
    if s[field] > 0 then
      parts[#parts + 1] = s.tid .. ":" .. s[field]
    end
  end
  return table.concat(parts, "/")
end

function pve.sum(list, field)
  local n = 0
  for _, s in ipairs(list) do
    n = n + s[field]
  end
  return n
end

-- World owner: "req|slot|mode|kind|id|player stacks".
link_on("PVQ", function(data)
  local req, slot, mode, kind, id, stacks = tostring(data):match("^([^|]*)|(%d+)|(%d+)|(%a)|(%d+)|(.*)$")
  local function reply(winner, pl, en, defeated, note)
    link_send_event("PVR", table.concat({ req or "?", slot or "-1", winner,
      pl and pve.str(pl, "k") or "", pl and pve.str(pl, "w") or "",
      en and pve.sum(en, "k") or 0, en and pve.sum(en, "w") or 0, defeated and 1 or 0, note or "",
      en and pve.str(en, "k") or "", en and pve.str(en, "w") or "", pve.capt_note or "" }, "|"))
    pve.capt_note = nil
  end
  if not npc.mine then
    reply("X", nil, nil, false, "this instance does not own the world")
    return
  end
  id = tonumber(id)
  local p = kind == "L" and npc_party(id) or (kind == "C" and id or nq.pid_of[id])
  if not p or not cf("party_is_active", p) then
    reply("X", nil, nil, false, "the party is gone")
    return
  end
  if mode == "1" then
    -- Attack: the fight runs on the battle server; it needs the real army.
    local parts = {}
    for _, s in ipairs(kind == "C" and _G.wor_siege.stacks(p) or lord_stack_list(p)) do
      if s[2] - s[3] > 0 then
        parts[#parts + 1] = s[1] .. ":" .. (s[2] - s[3])
      end
    end
    link_send_event("PVS", table.concat({ req, slot, kind, id, table.concat(parts, "/") }, "|"))
    status("pve " .. tostring(req) .. ": army of " .. kind .. " " .. id .. " (party " .. p .. ") sent for a battle-server fight")
    return
  end
  if not pve.seeded then
    pve.seeded = true
    math.randomseed(os.time())
  end
  local pl = pve.parse(stacks)
  local en = {}
  local walls = kind == "C" and 1.5 or 1          -- behind walls each counts for more
  for _, s in ipairs(kind == "C" and _G.wor_siege.stacks(p) or lord_stack_list(p)) do
    if s[2] - s[3] > 0 then
      en[#en + 1] = { tid = s[1], n = s[2] - s[3], lvl = lhs("store_character_level", s[1]) or 1, k = 0, w = 0 }
    end
  end
  local rounds = 0
  while rounds < pve.ROUNDS do
    local na, pa = pve.alive(pl)
    local ne, pe = pve.alive(en)
    pe = pe * walls
    if na == 0 or ne == 0 then
      break
    end
    rounds = rounds + 1
    -- Each side takes casualties in proportion to the other side's strength.
    local on_en = math.min(ne, math.floor(ne * 0.15 * pa / pe * (0.6 + math.random() * 0.8) + math.random()))
    local on_pl = math.min(na, math.floor(na * 0.15 * pe / pa * (0.6 + math.random() * 0.8) + math.random()))
    for _ = 1, on_en do
      pve.hit(en, pve.alive(en))
    end
    for _ = 1, on_pl do
      pve.hit(pl, pve.alive(pl))
    end
  end
  local na, pa = pve.alive(pl)
  local ne, pe = pve.alive(en)
  local winner = (ne == 0 and na > 0) and "P" or ((na == 0 and ne > 0) and "E" or (pa >= pe and "P" or "E"))
  for _, s in ipairs(en) do
    -- The winner takes the enemy's wounded as prisoners: they leave the party.
    local gone = s.k + ((winner == "P") and s.w or 0)
    if kind == "C" then
      _G.wor_siege.lose(p, s.tid, gone)
      _G.wor_siege.lose(p, s.tid, winner ~= "P" and s.w or 0, true)
    else
      if gone > 0 then
        pcall(game.party_remove_members, p, s.tid, gone)
      end
      if s.w > 0 and winner ~= "P" then
        pcall(game.party_wound_members, p, s.tid, s.w)
      end
    end
  end
  local defeated = winner == "P" and ne == 0
  if defeated and kind == "C" then
    pve.capt_note = _G.wor_siege.take(p, tonumber(slot))
  elseif defeated then
    -- Routed: the party leaves the map (a lord's own AI raises a new one).
    pcall(game.remove_party, p)
    if kind == "L" then
      pcall(game.troop_set_slot, id, S_TROOP_PARTY, -1)
      pve.capt_note = lordcap.decide(id, tonumber(slot))
    end
  end
  status(string.format("pve %s: slot %s vs %s %d (party %d) rounds %d winner %s, player killed %d wounded %d, enemy killed %d wounded %d%s",
    tostring(req), tostring(slot), kind, id, p, rounds, winner, pve.sum(pl, "k"), pve.sum(pl, "w"),
    pve.sum(en, "k"), pve.sum(en, "w"), defeated and ", party routed" or ""))
  reply(winner, pl, en, defeated, "")
end)

-- World owner: a routed lord escapes or is taken by the player.
function lordcap.decide(tid, slot)
  if not pve.seeded then
    pve.seeded = true
    math.randomseed(os.time())
  end
  if math.random(100) <= lordcap.ESCAPE_PCT then
    status("lord " .. tid .. " escaped after the defeat")
    return "E" .. tid
  end
  pcall(game.party_add_prisoners, 0, tid, 1)
  pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, 0)
  lordcap.by[tid] = slot
  status("lord " .. tid .. " taken prisoner by player slot " .. tostring(slot))
  return "C" .. tid
end

-- World owner: "slot|tid" -- that player let his prisoner go.
link_on("PLX", function(data)
  local slot, tid = tostring(data):match("^(%d+)|(%d+)$")
  slot, tid = tonumber(slot), tonumber(tid)
  if not tid or not npc.mine or lordcap.by[tid] ~= slot then
    status("lord release from slot " .. tostring(slot) .. " for " .. tostring(tid) .. " ignored")
    return
  end
  lordcap.by[tid] = nil
  pcall(game.party_remove_prisoners, 0, tid, 1)
  if not nc.call("remove_troop_from_prison", tid) then
    pcall(game.troop_set_slot, tid, S_TROOP_PRISONER_OF, -1)
  end
  status("lord " .. tid .. " released by player slot " .. slot)
end)

-- Player: a captured lord that left our prisoners (ransom, release, our
-- own defeat) is reported so the world lets him go.
function lordcap.check()
  local t = now_ms()
  if t - lordcap.check_at < 2000 then
    return
  end
  lordcap.check_at = t
  for tid in pairs(lordcap.mine) do
    if (lhs("troop_get_slot", tid, S_TROOP_PRISONER_OF) or -1) ~= 0
      or (lhs("party_count_prisoners_of_type", 0, tid) or 0) == 0 then
      lordcap.mine[tid] = nil
      lordcap.releasing[tid] = t
      link_send_event("PLX", tostring(tid))
      status("our prisoner lord " .. tid .. " is gone: told the world")
    end
  end
end

-- The world party a battle was against.
function pve.party_of(kind, id)
  return kind == "L" and npc_party(id) or (kind == "C" and id or nq.pid_of[id])
end

-- Player beaten on the battle server (12.12.2026): Native's own defeat, then
-- captivity in the wilderness with the winning party (menus total_defeat 47
-- -> captivity_start_wilderness 153; the ids follow module_game_menus). Beaten
-- by a player (kind P) he keeps the men who still live: the server has taken
-- what it costs already.
local MNU_TOTAL_DEFEAT, MNU_CAPTIVITY_WILDERNESS, MNU_CAPTIVITY_CASTLE, P_TEMP_PARTY_2 = 47, 153, 157, 3
function pve.captured(kind, id)
  local enemy
  if kind == "P" then
    enemy = oth.by[id] and oth.get(oth.by[id], "g_rp_other_party")
  else
    enemy = pve.party_of(kind, id)
  end
  if not enemy or not cf("party_is_active", enemy) then
    pcall(game.party_clear, P_TEMP_PARTY_2)
    enemy = P_TEMP_PARTY_2
  end
  sv("g_enemy_party", enemy)
  sv("g_encountered_party", enemy)
  sv("g_ally_party", -1)
  sv("g_player_surrenders", 0)
  sv("g_next_menu", _G.wor_siege.walled(enemy) and MNU_CAPTIVITY_CASTLE or MNU_CAPTIVITY_WILDERNESS)
  local ok, err = pcall(game.jump_to_menu, kind == "P" and MNU_CAPTIVITY_WILDERNESS or MNU_TOTAL_DEFEAT)
  status("pve: defeated, taken prisoner by party " .. enemy .. " menu ok=" .. tostring(ok) .. " " .. tostring(err or ""))
end
_G.wor_captured = pve.captured

-- World owner, after a battle-server fight: "kind|id|dead tid:n/...|player
-- won|enemy soldiers left" -> the real party loses its dead; beaten with no
-- one left standing, it leaves the map.
link_on("PVA", function(data)
  local kind, id, dead, won, left, wnd, pslot = tostring(data):match("^(%a)|(%d+)|([^|]*)|(%d)|(%d+)|?([^|]*)|?(%d*)")
  pve.pva_slot = pslot
  if not kind or not npc.mine then
    return
  end
  id = tonumber(id)
  if kind == "C" then
    _G.wor_siege.assault(id, dead, won, left, wnd, tonumber(pslot) or 0)
    return
  end
  local p = kind == "L" and npc_party(id) or nq.pid_of[id]
  if not p or not cf("party_is_active", p) then
    status("pve battle result for " .. kind .. " " .. id .. ": the party is gone")
    return
  end
  local n = 0
  for tid, k in tostring(dead):gmatch("(%d+):(%d+)") do
    pcall(game.party_remove_members, p, tonumber(tid), tonumber(k))
    n = n + tonumber(k)
  end
  -- Wounded: taken prisoner by a winning player, else they stay wounded.
  local w = 0
  for tid, k in tostring(wnd or ""):gmatch("(%d+):(%d+)") do
    if won == "1" then
      pcall(game.party_remove_members, p, tonumber(tid), tonumber(k))
    else
      pcall(game.party_wound_members, p, tonumber(tid), tonumber(k))
    end
    w = w + tonumber(k)
  end
  local routed = won == "1" and tonumber(left) == 0
  local capt = ""
  if routed then
    pcall(game.remove_party, p)
    if kind == "L" then
      pcall(game.troop_set_slot, id, S_TROOP_PARTY, -1)
      local s = tonumber((pve.pva_slot or "0"))
      capt = ", lord " .. lordcap.decide(id, s)
    end
  end
  status(string.format("pve battle result for %s %d (party %d): %d killed, %d wounded%s%s", kind, id, p, n, w,
    routed and ", routed" or (won == "1" and ", wounded taken prisoner" or ""), capt))
end)

-- Player, after winning against a world party (12.12.2026): Native's own
-- scripts give experience, gold and loot from the enemy casualties the world
-- server decided; the enemy's wounded become prisoners. Returns a summary.
local P_TEMP_PARTY, P_CASUALTIES, TRP_TEMP = 1, 18, 3 -- TRP_TEMP is a troop id
function pve.reward(killed, wounded)
  pcall(game.party_clear, P_CASUALTIES)
  local any = false
  for _, list in ipairs({ killed, wounded }) do
    for tid, n in tostring(list or ""):gmatch("(%d+):(%d+)") do
      pcall(game.party_add_members, P_CASUALTIES, tonumber(tid), tonumber(n))
      any = true
    end
  end
  if not any then
    return ""
  end
  local enemy = pve.target
  if not enemy or not cf("party_is_active", enemy) then
    pcall(game.party_clear, P_TEMP_PARTY)
    enemy = P_TEMP_PARTY
  end
  local old_enemy, old_contrib = gv("g_enemy_party", 0), gv("g_strength_contribution_of_player", 100)
  sv("g_enemy_party", enemy)
  sv("g_strength_contribution_of_player", 100)
  local gold0 = lhs("store_troop_gold", 0) or 0
  nc.call("party_give_xp_and_gold", P_CASUALTIES)
  local gold = (lhs("store_troop_gold", 0) or 0) - gold0
  -- Loot: Native fills the temp troop. He looks through it in the game's own
  -- window (menu rp_loot, opened by the module while $g_rp_loot_things is set).
  pcall(game.troop_clear_inventory, TRP_TEMP)
  -- Native divides by the enemy's goods prices (party slots 250..283, items
  -- itm_spice 91 .. itm_siege_supply 125). This copy of a world party has
  -- none (the owner keeps them): use a neutral price for the calculation.
  local zeroed = {}
  for s = 250, 283 do
    if (lhs("party_get_slot", enemy, s) or 0) <= 0 then
      pcall(game.party_set_slot, enemy, s, 1000)
      zeroed[#zeroed + 1] = s
    end
  end
  nc.call("party_calculate_loot", P_CASUALTIES)
  for _, s in ipairs(zeroed) do
    pcall(game.party_set_slot, enemy, s, 0)
  end
  local items = 0
  for i = 0, (lhs("troop_get_inventory_capacity", TRP_TEMP) or 0) - 1 do
    local it = lhs("troop_get_inventory_slot", TRP_TEMP, i) or -1
    if it >= 0 then
      pve.loot[#pve.loot + 1] = { it, lhs("troop_get_inventory_slot_modifier", TRP_TEMP, i) or 0,
        lhs("troop_inventory_slot_get_item_amount", TRP_TEMP, i) or 0 }
      items = items + 1
    end
  end
  sv("g_rp_loot_things", #pve.loot)
  pcall(game.troop_clear_inventory, TRP_TEMP)
  pcall(game.party_clear, P_CASUALTIES)
  sv("g_enemy_party", old_enemy)
  sv("g_strength_contribution_of_player", old_contrib)
  -- Prisoners, up to the party's prisoner limit.
  local pris = 0
  for tid, n in tostring(wounded or ""):gmatch("(%d+):(%d+)") do
    local room = lhs("party_get_free_prisoners_capacity", 0) or 0
    local k = math.min(tonumber(n), room)
    if k > 0 then
      pcall(game.party_add_prisoners, 0, tonumber(tid), k)
      pris = pris + k
    end
  end
  return string.format(" Loot: %d gold, %d items, %d prisoners.", gold, items, pris)
end

-- The menu, when he looks: everything into the temp troop, whose bags the
-- window shows.
function _G.wor_loot()
  local slots = lhs("troop_get_inventory_capacity", TRP_TEMP) or 0
  pcall(game.troop_clear_inventory, TRP_TEMP)
  for i, thing in ipairs(pve.loot) do
    if 9 + i < slots then
      pstate.put_item(TRP_TEMP, 9 + i, thing[1], thing[2], thing[3])
    end
  end
  status("loot: " .. #pve.loot .. " things laid out")
  pve.loot = {}
  sv("g_rp_loot_things", 0)
end

-- Renown for a won battle, as the game counts it (calculate_renown_value): by
-- the enemy's strength when the battle began, against the friends' and his own.
function pve.strength(stacks)
  local sum = 0
  for tid, n in tostring(stacks or ""):gmatch("(%d+):(%d+)") do
    local level = (lhs("store_character_level", tonumber(tid)) or 1) + 4
    sum = sum + math.max(1, math.floor(level * level * 2 / 100)) * tonumber(n)
  end
  return sum
end

function pve.renown(enemy, army, friends)
  local foe = pve.strength(enemy)
  local own = pve.strength(army) + pve.strength("0:1/" .. table.concat(pstate.heroes(), ":1/") .. ":1")
  local all = own + pve.strength(friends) + 1
  local v = math.floor(foe * math.floor(foe * 100 / all) / 100)
  v = math.floor(math.floor(v * own / all) / 5)
  local gain = math.floor(math.sqrt(math.min(v, 2500)))
  if gain <= 0 then
    return ""
  end
  local before = lhs("troop_get_slot", 0, pstate.S_RENOWN) or 0
  nc.call("change_troop_renown", 0, gain)      -- gives less to who is well known
  return " Renown: +" .. ((lhs("troop_get_slot", 0, pstate.S_RENOWN) or 0) - before) .. "."
end

-- The game never forgets the last party met, and the cleanup of parties the
-- world no longer has spares that one: a beaten party would stay on this map
-- until the player met another. Called when it was routed.
function pve.forget_target()
  if pve.target and gv("g_encountered_party", -1) == pve.target then
    sv("g_encountered_party", -1)
  end
end

-- Player, after a battle-server fight against a world party: "won (1 yes, 0
-- no, 2 undecided)|his share of the dead tid:n/...|enemy left standing|his
-- share of the wounded|kind|id|all enemy dead|his share in percent|the enemy,
-- his soldiers and his friends' when the battle began".
link_on("PVM", function(data)
  local won, dead, left, wnd, kind, id, total, percent =
    tostring(data):match("^(%d)|([^|]*)|(%d+)|([^|]*)|(%a)|(%d+)|(%d+)|(%d+)")
  local enemy, army, friends = tostring(data):match("|(%d+:[%d:/]+)|([%d:/]*)|([%d:/]*)$")
  pve.waiting = nil
  if not won then
    status("pve battle: unreadable result " .. tostring(data))
    return
  end
  -- A player who only came to help has not named the enemy himself.
  pve.target = pve.party_of(kind, tonumber(id))
  local text = string.format("[WoR] Battle %s. Enemy killed: %s%s.", won == "1" and "won" or (won == "0" and "lost" or "undecided"),
    total, (won == "1" and left == "0") and ", the enemy was routed" or "")
  if won == "1" then
    if percent ~= "100" then
      text = text .. " Your share: " .. percent .. "%."
    end
    local ok, more = pcall(pve.reward, dead, wnd)
    text = text .. (ok and more or (" (reward failed: " .. tostring(more) .. ")"))
    if enemy then
      ok, more = pcall(pve.renown, enemy, army, friends)
      text = text .. (ok and more or (" (renown failed: " .. tostring(more) .. ")"))
    end
  end
  if won == "1" then
    _G.wor_quest.won(pve.target)
  end
  if won == "1" and left == "0" then
    pve.forget_target()
  end
  pcall(game.display_message, text, won == "1" and 0xFF66FFCC or 0xFFFFAAAA)
  status("pve battle: " .. text)
end)

-- Player, after a battle against another one: "won|the others' soldiers when it
-- began|his own|his friends'|gold|how many items|who it was against".
link_on("PVP", function(data)
  local won, enemy, army, friends, gold, items, names =
    tostring(data):match("^(%d)|([^|]*)|([^|]*)|([^|]*)|(%d+)|(%d+)|(.*)$")
  if not won then
    return
  end
  local text = string.format(won == "1" and "[WoR] You defeated %s and took %s denars and %s items."
    or "[WoR] %s defeated you and took %s denars and %s items.", names, gold, items)
  if won == "1" then
    local ok, more = pcall(pve.renown, enemy, army, friends)
    text = text .. (ok and more or (" (renown failed: " .. tostring(more) .. ")"))
  end
  pcall(game.display_message, text, won == "1" and 0xFF66FFCC or 0xFFFFAAAA)
  status("battle between players: " .. text)
end)

-- Joint battles: before a fight against a world party starts, the server asks
-- a player close by to join it (menu remote_player_help_invite, opened by the
-- module while $g_rp_help_open is 1; 2 = on screen).
local help = { bid = nil }
_G.wor_help_tick = function() help.tick() end

function help.close()
  local ui = gv("g_rp_help_open", 0)
  sv("g_rp_help_open", 0)
  help.bid = nil
  if ui == 2 then
    pcall(game.change_screen_return)
  end
end

function help.tick()
  local answer = gv("g_rp_help_answer", 0)   -- set by the menu: 1 join, 2 stay out
  if answer == 0 then
    return
  end
  sv("g_rp_help_answer", 0)
  if help.bid then
    link_send_event("HLPA", help.bid .. "|" .. (answer == 1 and 1 or 0))
    status("help: battle " .. help.bid .. " answer " .. answer)
    help.bid = nil
  end
end

link_on("HELP", function(data)
  local f = {}
  for v in (tostring(data) .. "|"):gmatch("([^|]*)|") do
    f[#f + 1] = v
  end
  local what = f[1]
  status("HELP " .. tostring(data))
  if what == "ask" then                       -- ask|battle|who|enemies|seconds|name
    help.bid = f[2]
    sv("g_rp_help_player", (tonumber(f[3]) or -1) + 1)
    sv("g_rp_help_enemies", tonumber(f[4]) or 0)
    sv("g_rp_help_seconds", tonumber(f[5]) or 0)
    sv("g_rp_help_answer", 0)
    sv("g_rp_help_open", 1)
  elseif what == "wait" then                  -- wait|battle|how many|seconds|names
    pcall(game.display_message, "[WoR] Close to you: " .. tostring(f[5]) .. ". Asked to join your battle, waiting up to " .. tostring(f[4]) .. " seconds.", 0xFF66FFCC)
  elseif what == "joined" then
    help.close()
    pcall(game.display_message, "[WoR] You fight this battle together. It is starting...", 0xFF66FFCC)
  elseif what == "alone" then
    pcall(game.display_message, "[WoR] Nobody joined. Your battle is starting...", 0xFFFFFFAA)
  elseif what == "closed" and help.bid == f[2] then
    help.close()
    pcall(game.display_message, "[WoR] The battle started without you.", 0xFFFFFFAA)
  end
end)

-- Player: "req|slot|winner|killed|wounded|enemy killed|enemy wounded|defeated|note".
link_on("PVR", function(data)
  local f = {}
  for v in (tostring(data) .. "|"):gmatch("([^|]*)|") do
    f[#f + 1] = v
  end
  pve.waiting = nil
  local winner = f[3]
  if winner == "X" then
    pcall(game.display_message, "[WoR] The battle could not be fought: " .. tostring(f[9]), 0xFFFFAAAA)
    status("pve result " .. tostring(f[1]) .. ": none (" .. tostring(f[9]) .. ")")
    return
  end
  local killed, wounded = 0, 0                 -- off his army already (TOLL)
  for n in tostring(f[4]):gmatch("%d+:(%d+)") do
    killed = killed + tonumber(n)
  end
  for n in tostring(f[5]):gmatch("%d+:(%d+)") do
    wounded = wounded + tonumber(n)
  end
  local text = string.format("[WoR] Battle %s. Your losses: %d killed, %d wounded. Enemy: %s killed, %s wounded%s.",
    winner == "P" and "won" or "lost", killed, wounded, tostring(f[6]), tostring(f[7]),
    f[8] == "1" and ", the enemy was routed" or "")
  if f[12] and f[12] ~= "" then
    text = text .. (f[12]:sub(1, 1) == "C" and " The enemy lord was taken prisoner." or " The enemy lord escaped.")
  end
  if winner == "P" then
    local ok, more = pcall(pve.reward, f[10], f[11])
    text = text .. (ok and more or (" (reward failed: " .. tostring(more) .. ")"))
  end
  if winner == "P" then
    _G.wor_quest.won(pve.target)
  end
  if winner == "P" and f[8] == "1" then
    pve.forget_target()
  end
  pcall(game.display_message, text, winner == "P" and 0xFF66FFCC or 0xFFFFAAAA)
  status("pve result " .. tostring(f[1]) .. ": " .. text)
end)

_G.wor_pve_near = function()
  pcall(game.set_fixed_point_multiplier, 1000)
  pcall(game.party_get_position, 6, 0)
  local px, py = lhs("position_get_x", 6) or 0, lhs("position_get_y", 6) or 0
  local list = {}
  local function add(p, what)
    if p and cf("party_is_active", p) then
      pcall(game.party_get_position, 7, p)
      local x, y = lhs("position_get_x", 7) or 0, lhs("position_get_y", 7) or 0
      list[#list + 1] = { d = math.sqrt((x - px) ^ 2 + (y - py) ^ 2), p = p, what = what }
    end
  end
  for i = 1, #npc.lords do
    add(npc_party(npc.lords[i]), "L" .. npc.lords[i])
  end
  for p, nid in pairs(nq.nid_of) do
    add(p, "Q" .. nid)
  end
  table.sort(list, function(u, v) return u.d < v.d end)
  local out = {}
  for i = 1, math.min(6, #list) do
    local e = list[i]
    out[#out + 1] = string.format("%s party %d dist %.1f size %d", e.what, e.p, e.d / 1000, lhs("party_get_num_companions", e.p) or 0)
  end
  return table.concat(out, "\n")
end

function game.OnWorldTrigger(date)
  if is_dedicated() then
    return
  end
  local members = lhs("party_get_num_companions", 0)
  if not members or members < 1 then
    return
  end
  if not world_started then
    world_started = true
    if _G.wor_report_screen then
      pcall(_G.wor_report_screen) -- pushes before this were not reported
    end
  end
  if _G.wor_panel_key_tick then
    pcall(_G.wor_panel_key_tick)
  end
  local t0 = os.clock()
  local link_ok, link_err = pcall(link_tick)
  if not link_ok and not link_err_logged then
    link_err_logged = true
    status("link_tick ERROR " .. tostring(link_err))
  end
  pcall(clock_sync)
  if is_host() then
    local ok, err = pcall(host_tick)
    if not ok and not host.err_logged then
      host.err_logged = true
      status("world host ERROR " .. tostring(err))
    end
    _G.wor_siege.run()
    _G.wor_king.run()
    return -- no battles, casualties or stack dumps: the host has no player
  end
  local pv_ok, pv_err = pcall(pve.tick)
  pcall(_G.wor_help_tick)
  pcall(lordcap.check)
  if not pv_ok and not pve.err_logged then
    pve.err_logged = true
    status("pve ERROR " .. tostring(pv_err))
  end
  _G.wor_siege.run()
  _G.wor_king.run()
  local so_ok, so_err = pcall(_G.wor_social.map_tick)
  if not so_ok and not _G.wor_social.err_logged then
    _G.wor_social.err_logged = true
    status("social ERROR " .. tostring(so_err))
  end
  local ps_ok, ps_err = pcall(pstate.tick)
  if not ps_ok and not pstate.err_logged then
    pstate.err_logged = true
    status("player state ERROR " .. tostring(ps_err))
  end
  dump_n = dump_n + 1
  if dump_n == 1 or dump_n % 8 == 0 then
    dump_stacks()
  end
  tick_n_native = tick_n_native + 1
  tick_ms_sum = tick_ms_sum + (os.clock() - t0) * 1000
  if tick_n_native % 4096 == 0 then
    status(string.format("tick avg %.2f ms over 4096 (jit=%s)", tick_ms_sum / 4096,
      tostring(jit and jit.status and jit.status())))
    tick_ms_sum = 0
  end
end
end
