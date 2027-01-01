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
    for name, has in (("header_common", {"reg0": "reg0"}), ("header_rp_slots", {"slot_center_rp_owner": 1}),
                      ("module_remote_player", {"rp_siege_options": None, "rp_siege_outside_ops": None}),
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
