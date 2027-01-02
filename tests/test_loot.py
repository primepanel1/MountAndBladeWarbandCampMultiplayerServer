"""What a beaten enemy leaves: the game's own loot window instead of full bags."""
from pathlib import Path

from test_deeds import play  # noqa: F401

DEV = Path(__file__).resolve().parents[1]
LOOT = r"""
-- The game's own script: what it finds goes into the temp troop's bags.
function W.scripts.party_calculate_loot()
  for i, item in ipairs(FOUND) do put(3, 9 + i, item, i) end
end
function W.scripts.party_give_xp_and_gold() purse[0] = purse[0] + 55 end
for _, name in ipairs({ "party_calculate_loot", "party_give_xp_and_gold" }) do game.script[name] = name end
function game.troop_clear_inventory(t) bags[t] = {} end
game.op.party_get_free_prisoners_capacity = function() return 0 end
"""


def won(p, *found):
    p.rt.globals().FOUND = p.rt.table(*found)
    p.say("PVM", "1|21:3|0|-|Q|77|3|100")


def test_the_loot_waits_until_he_looks(play):  # noqa: F811
    p = play()
    p.rt.execute(LOOT)
    bag = sorted(p.g.bags[0].keys())
    won(p, 400, 401)
    assert p.G.g_rp_loot_things == 2 and sorted(p.g.bags[0].keys()) == bag       # nothing goes into his bags by itself
    assert any("Loot: 55 gold, 2 items" in t for t in p.said())
    won(p, 402)                                                         # the next one before he looked
    assert p.G.g_rp_loot_things == 3
    p.g.bags[3] = p.rt.table()
    p.g.wor_loot()
    assert [(s, v[1], v[3]) for s, v in sorted(p.g.bags[3].items())] == [(10, 400, 1), (11, 401, 2), (12, 402, 1)]
    assert p.G.g_rp_loot_things == 0
    p.g.wor_loot()
    assert not list(p.g.bags[3].keys())


def test_more_than_the_window_holds(play):  # noqa: F811
    p = play()
    p.rt.execute(LOOT)
    won(p, *range(400, 420))
    won(p, *range(500, 520))
    p.g.wor_loot()
    assert p.G.g_rp_loot_things == 0 and sorted(p.g.bags[3].keys()) == list(range(10, 30))


def test_the_menu_is_the_games_own_window():
    src = (DEV / "game/litdum_src/module_remote_player.py").read_text(encoding="utf-8")
    menu = src[src.index('("rp_loot", '):]
    look = menu[:menu.index('"rp_loot_leave"')]
    assert look.index("@wor_loot") < look.index("mnu_rp_loot_end") < look.index('change_screen_loot, "trp_temp_troop"')
