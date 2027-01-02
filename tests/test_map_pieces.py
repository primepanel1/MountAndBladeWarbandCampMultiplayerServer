"""The map's Lua lies in pieces (game/map); the game gets them as one file."""
import re

from lupa.luajit21 import LuaRuntime
from map_world import map_lua

# Every global name a compiled Lua text reads or writes (GGET and GSET of LuaJIT 2.1).
GLOBALS = r"""
local util = require("jit.util")
return function(text)
  local out = {}
  local function walk(f)
    for pc = 1, util.funcinfo(f).bytecodes - 1 do
      local ins = util.funcbc(f, pc)
      local op = bit.band(ins, 255)
      if op == 54 or op == 55 then
        out[#out + 1] = tostring((util.funck(f, -bit.rshift(ins, 16) - 1)))
      end
    end
    for k = -1, -65536, -1 do
      local c = util.funck(f, k)
      if c == nil then break end
      if type(c) == "proto" then walk(c) end
    end
  end
  walk(assert(loadstring(text)))
  return table.concat(out, " ")
end
"""


def own_names(piece: str) -> set:
    """What a piece declares for itself, outside of any function."""
    out, wrapped = set(), False
    for line in piece.split("\n"):
        wrapped = (wrapped or line.startswith("(function()")) and not line.startswith("end)()")
        m = re.match(r"local (?:function )?([\w, ]+)", line)
        if m and not wrapped:
            out |= set(re.findall(r"\w+", m[1]))
    return out


def test_no_piece_uses_what_another_keeps_for_itself():
    """Such a name would be an empty global there: it must be listed at the top of its piece."""
    read = LuaRuntime().execute(GLOBALS)
    assert read("foo = bar; local function q() return baz, 'abc' end") == "bar foo baz"      # the numbers fit this LuaJIT
    used = set(read(map_lua.text()).split())
    own = set().union(*(own_names(f.read_text(encoding="utf-8")) for f in map_lua.FILES))
    assert {"print", "pcall", "game", "link_on"} <= used | {"print"} and len(own) > 150
    assert not used & own


def test_every_piece_is_in_the_list():
    assert sorted(map_lua.FILES) == sorted(map_lua.FOLDER.glob("*.lua"))


def test_an_error_leads_to_the_piece():
    lines = map_lua.text().split("\n")
    at = next(n for n, line in enumerate(lines, 1) if line.startswith("function game.OnWorldTrigger"))
    name, line = map_lua.where(at).rsplit(":", 1)
    piece = (map_lua.FOLDER.parent / name).read_text(encoding="utf-8").split("\n")
    assert name == "map/battles.lua" and piece[int(line) - 1] == lines[at - 1]


def test_the_game_gets_one_file(tmp_path):
    target = tmp_path / "lua" / "main.lua"
    assert map_lua.write(target) and not map_lua.write(target)
    assert target.read_bytes().decode("utf-8") == map_lua.text()
