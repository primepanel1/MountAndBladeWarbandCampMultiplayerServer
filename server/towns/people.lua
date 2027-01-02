-- Who is to be seen in a town, castle or village that players walk around in
-- together: as in the game's own scenes, where the map's menus place them
-- (town_center, town_castle, village_center) or the troop itself says where it
-- stands. The entry points are the scene's own.
--
-- people(id, kind) -> a list of { troop, entry [, walks = true] }

-- One digit for each place: whose clothes its people wear (1 Swadia, 2 Vaegirs,
-- 3 Khergits, 4 Nords, 5 Rhodoks, 6 Sarranids). A village has its nearest town's
-- or castle's. It stays when the place changes hands.
local CULTURE = {
  town = "4451511223242351336666",
  castle = "532241325444155532215311111523145414232366666666",
  village = "11114114543512122222225535534441112431553333355122431114125142151225451152334554414522233566666666666666666666",
}
local TOWNSMAN = { 151, 157, 153, 159, 161, 155 }        -- the next one is the townswoman
local VILLAGER = { 163, 165, 167, 169, 171, 173 }
local GUARD = { 59, 73, 83, 96, 109, 123 }               -- of the castle; the one before guards the prison
local SOLDIERS = { { 49, 51 }, { 66, 62 }, { 954, 77 }, { 89, 91 }, { 101, 102 }, { 113, 115 } }
local WEAPONSMITH, ARMORER, KEEPER, MERCHANT, HORSES, MAYOR, MASTER = 622, 600, 644, 666, 689, 711, 578
local CASTLE_ELDER, VILLAGE_ELDER = 733, 781
local VETERAN, BLADE = 12, 34

function people(id, kind)
  local what, no = tostring(id):match("^(%a+)_(%d+)$")
  no = tonumber(no)
  local c = CULTURE[what] and tonumber(CULTURE[what]:sub(no, no))
  local list = {}
  if not c then
    return list
  end
  local function add(troop, entry, walks)
    list[#list + 1] = { troop = troop, entry = entry, walks = walks }
  end
  local function walkers(troop, each)
    for entry = 32, 39 do
      for n = 1, each do
        add(troop + (entry + n) % 2, entry, true)
      end
    end
  end
  local function soldiers(...)
    for n, entry in ipairs({ ... }) do
      add(SOLDIERS[c][n % 2 + 1], entry)
    end
  end
  if kind == "town_center" then
    add(ARMORER + no, 9)
    add(WEAPONSMITH + no, 10)
    add(MAYOR + no, 11)
    add(HORSES + no, 12)
    add(GUARD[c], 23)
    add(GUARD[c] - 1, 24)
    soldiers(25, 26, 27, 28)
    walkers(TOWNSMAN[c], 2)
  elseif kind == "castle_exterior" then
    add(CASTLE_ELDER + no, 30)
    add(GUARD[c], 23)
    add(GUARD[c] - 1, 24)
    soldiers(40, 41, 42, 43, 44, 45, 46)
    walkers(VILLAGER[c], 1)
  elseif kind == "village" then
    add(VILLAGE_ELDER + no, 11)
    walkers(VILLAGER[c], 2)
  elseif kind == "tavern" then
    add(KEEPER + no, 9)
    for entry = 17, 21 do
      add(TOWNSMAN[c] + entry % 2, entry)
    end
  elseif kind == "store" then
    add(MERCHANT + no, 9)
  elseif kind:match("^arena") then
    add(VETERAN, 43)
    add(BLADE, 44)
    add(MASTER + no, 52)
  elseif kind:match("^keep") or kind:match("^castle_interior") then
    add(GUARD[c], 6)
    add(GUARD[c], 7)
  end
  return list
end

return people
