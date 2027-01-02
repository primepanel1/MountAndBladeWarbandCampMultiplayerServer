"""What module_rp_quiet.py adds to the map's own scripts, run by a small interpreter."""
import builtins
import re
import sys
import types

import pytest
from conftest import DEV, load_module

SOURCE = DEV / "game" / "litdum_src" / "module_rp_quiet.py"
MARKER = "pt_rp_battle_marker"


@pytest.fixture
def quiet(monkeypatch):
    """The module with its own number for every operation: the real header is not in the repository."""
    words = sorted(set(re.findall(r"\b[a-z_]\w+", SOURCE.read_text(encoding="utf-8"))) - set(dir(builtins)))
    ops = types.ModuleType("header_operations")
    ops.__dict__.update({w: n for n, w in enumerate(words, 1000)}, neg=0x80000000, this_or_next=0x40000000)
    for name, has in (("header_common", {"reg0": "reg0", "reg5": "reg5"}),
                      ("header_rp_slots", {"slot_center_rp_owner": 1, "slot_center_rp_siege": 2}),
                      ("header_triggers", {"ti_on_presentation_load": -99}),
                      ("module_remote_player", dict.fromkeys(("rp_siege_options", "rp_siege_outside_ops", "rp_town_together",
                                                              "rp_village_together"))),
                      ("module_rp_slot", {"rp_enabled": 1})):
        mod = types.ModuleType(name)
        mod.__dict__.update(has)
        monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setitem(sys.modules, "header_operations", ops)
    return load_module("rp_quiet_under_test", SOURCE), ops


def simulate(quiet, parties, a, b):
    """The patched game_event_simulate_battle: its result, "theirs" where the game's own part ran."""
    module, op = quiet
    scripts = [("game_event_simulate_battle", [("param", ":var0", a), ("param", ":var1", b), ("theirs",)])]
    assert module.apply_scripts(scripts) == 1
    var, out = {}, []
    stack = [[True, True]]              # of each try block: runs now, no part of it has run through yet
    for line in scripts[0][-1]:
        line = line if isinstance(line, tuple) else (line,)
        code, args = line[0], [var.get(x, x) for x in line[1:]]
        if code == op.try_begin:
            stack.append([stack[-1][0], True])
        elif code == op.try_end:
            stack.pop()
        elif code == op.else_try:
            stack[-1][1] = stack[-1][1] and not stack[-1][0]
            stack[-1][0] = stack[-2][0] and stack[-1][1]
        elif not stack[-1][0]:
            continue
        elif code in ("param", op.assign):
            var[line[1]] = args[1]
        elif code == "theirs":
            out.append("theirs")
        elif code == op.set_trigger_result:
            out.append(args[0])
        elif code == op.party_get_template_id:
            assert args[1] in parties, "SCRIPT ERROR: Invalid Party ID: %s" % args[1]
            var[line[1]] = parties[args[1]]
        else:
            stack[-1][0] = {op.ge: lambda x, y: x >= y, op.eq: lambda x, y: x == y,
                            op.party_is_active: lambda x: x in parties}[code](*args)
    return out


@pytest.mark.parametrize("a, b, result", [
    (1, 2, ["theirs"]),         # two lords
    (3, 2, [0]), (1, 3, [0]),   # a players' battle: shown on the map, never fought there
    (9, 2, ["theirs"]), (1, 9, ["theirs"]), (9, 9, ["theirs"]), (-1, 2, ["theirs"]),       # one has just left the map
    (3, 9, [0]), (9, 3, [0]),
])
def test_a_fight_with_a_party_that_is_gone(quiet, a, b, result):
    assert simulate(quiet, {1: "pt_lord", 2: "pt_bandits", 3: MARKER}, a, b) == result


# ---- what the owner of a place orders goes to the server ----
def lua(op, name):
    """What is pushed for the call of this function."""
    def find(block):
        at = [i for i, o in enumerate(block) if o[0] == op.lua_call and o[1] == "@" + name]
        assert len(at) == 1
        n = block[at[0]][2]
        return [o[1] for o in block[at[0] - n:at[0]]]
    return find


def test_a_building_is_ordered_and_paid_by_the_server(quiet):
    module, op = quiet
    withdraw = (op.call_script, "script_dplmc_withdraw_from_treasury", "reg5")
    begin = [(op.party_set_slot, "$g_encountered_party", 124, "$g_improvement_type"),
             (op.party_set_slot, "$g_encountered_party", 125, ":var1"), (op.jump_to_menu, "mnu_center_manage")]
    menu = ("center_improve", 0, "text", "none", [], [
        ("dplmc_improve_cont", ["if"], "Go on.", [withdraw] + begin),
        ("improve_cont", ["if"], "Go on.", [(op.troop_remove_gold, "trp_player", "reg5")] + begin),
        ("forget_it", [], "Forget it.", [(op.jump_to_menu, "mnu_center_manage")])])
    chest, purse, forget = module._improve(menu)[5]
    for option in (chest, purse):
        assert lua(op, "wor_build")(option[3]) == ["$g_encountered_party", "$g_improvement_type", ":rp_price"]
        assert option[3][-1] == (op.jump_to_menu, "mnu_center_manage")
        assert not [o for o in option[3] if o[0] == op.troop_remove_gold]
    assert (op.troop_add_gold, "trp_player", ":rp_price") in chest[3]
    assert not [o for o in purse[3] if o[0] == op.troop_add_gold]
    assert forget == menu[5][2]


def test_the_chamberlain_builds_the_same_way(quiet):
    module, op = quiet
    yes = ["plyr", "dplmc_chamberlain_manage_fiefs_confirm", [], "Yes.", "x", [
        (op.call_script, "script_dplmc_withdraw_from_treasury", "reg5"),
        (op.party_set_slot, "$diplomacy_var", 124, "$g_improvement_type"),
        (op.party_set_slot, "$diplomacy_var", 125, ":var1")]]
    no = ["plyr", "dplmc_chamberlain_manage_fiefs_confirm", [], "No.", "x", []]
    dialogs = [list(no), list(yes), list(no)]
    assert module.apply_dialogs(dialogs) == 1
    assert dialogs[0] == dialogs[2] == no
    assert lua(op, "wor_build")(dialogs[1][5]) == ["$diplomacy_var", "$g_improvement_type", ":rp_price"]


def test_recruiters_are_the_servers(quiet):
    module, op = quiet
    scripts = [("dplmc_send_recruiter", [("spawn_around_party", "$current_town", "pt_dplmc_recruiter")])]
    assert module.apply_scripts(scripts) == 1
    block = scripts[0][-1]
    assert lua(op, "wor_recruit")(block) == ["$current_town", ":kingdom", ":n"]
    assert "spawn_around_party" not in [o[0] for o in block]


def test_triggers_that_changed_only_the_owners_game(quiet):
    module, op = quiet
    train = [(op.try_begin,), (op.party_remove_members, ":var2", ":var6", ":var1"),
             (op.party_add_members, ":var2", ":var7", ":var1"), (op.try_end,)]
    ready = [(op.party_set_slot, ":var0", ":var1", 1), (op.party_set_slot, ":var0", 124, 0)]
    riot = [(op.store_random_in_range, ":var11", -100, 0), ("gt", ":var11", ":var8"),
            (op.party_set_slot, ":var0", 39, "trp_peasant_woman")]
    triggers = [(24, train), (12, ready), (168, riot)]
    module.apply_simple_triggers(triggers)
    assert lua(op, "wor_train")(triggers[0][1]) == [":var2", ":var6", ":var7", ":var1"]
    assert op.party_add_members not in [o[0] for o in triggers[0][1]]
    assert triggers[1][1] == []                              # siege.py finishes it
    assert triggers[2][1][0] == (op.eq, 0, 1)                # never


def test_bandits_are_enemies_when_he_meets_them(quiet):
    """2.1.2027: on the map there is peace, so the talk offered no attack."""
    module, op = quiet
    scripts = [("game_event_party_encounter", [("store_script_param_1", "$g_encountered_party"), ("store_relation",)])]
    module.apply_scripts(scripts)
    block = scripts[0][-1]
    assert block[0] == (op.call_script, "script_remote_player_bandits_are_foes")
    assert block[-2:] == [("store_script_param_1", "$g_encountered_party"), ("store_relation",)]
