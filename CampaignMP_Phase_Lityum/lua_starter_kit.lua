-- Shared starter kit: gold, renown, equipment, army from character.txt
-- Called from poc_apply_character after stats. Idempotent via kit_applied.txt.

local KIT_FLAG = "kit_applied.txt"
local SLOT_RENOWN = 7

local function kit_done()
  local ok, f = pcall(io.open, KIT_FLAG, "r")
  if ok and f then
    f:close()
    return true
  end
  return false
end

local function mark_kit()
  pcall(function()
    local f = io.open(KIT_FLAG, "w")
    if f then
      f:write("1\n")
      f:close()
    end
  end)
end

local function try_op(fn)
  pcall(fn)
end

function apply_starter_kit(data)
  if not data or kit_done() then
    return
  end
  local troop = 0
  local gold = tonumber(data.gold) or 0
  if gold > 0 then
    try_op(function()
      return game.troop_add_gold(troop, gold)
    end)
  end
  local renown = tonumber(data.renown) or 0
  if renown > 0 then
    try_op(function()
      return game.troop_set_slot(troop, SLOT_RENOWN, renown)
    end)
  end
  -- equip=itemId,imod  (repeatable keys become last-wins in flat map — use equip_N)
  local i = 0
  while i < 32 do
    local key = "equip_" .. tostring(i)
    local raw = data[key]
    if not raw or raw == "" then
      break
    end
    local item_id, imod = tostring(raw):match("^(%d+),(%-?%d+)$")
    item_id = tonumber(item_id)
    imod = tonumber(imod) or 0
    if item_id and item_id > 0 then
      try_op(function()
        return game.troop_add_item(troop, item_id, imod)
      end)
    end
    i = i + 1
  end
  i = 0
  while i < 64 do
    local key = "inv_" .. tostring(i)
    local raw = data[key]
    if not raw or raw == "" then
      break
    end
    local item_id, imod, count = tostring(raw):match("^(%d+),(%-?%d+),(%d+)$")
    if not item_id then
      item_id, imod = tostring(raw):match("^(%d+),(%-?%d+)$")
      count = "1"
    end
    item_id = tonumber(item_id)
    imod = tonumber(imod) or 0
    count = tonumber(count) or 1
    if item_id and item_id > 0 then
      for _ = 1, count do
        try_op(function()
          return game.troop_add_item(troop, item_id, imod)
        end)
      end
    end
    i = i + 1
  end
  try_op(function()
    return game.troop_equip_items(troop)
  end)
  i = 0
  while i < 16 do
    local key = "party_" .. tostring(i)
    local raw = data[key]
    if not raw or raw == "" then
      break
    end
    local tid, n = tostring(raw):match("^(%d+),(%d+)$")
    tid = tonumber(tid)
    n = tonumber(n) or 0
    if tid and tid > 0 and n > 0 then
      try_op(function()
        return game.party_add_members(0, tid, n)
      end)
    end
    i = i + 1
  end
  mark_kit()
end

if type(_G) == "table" then
  _G.apply_starter_kit = apply_starter_kit
end
