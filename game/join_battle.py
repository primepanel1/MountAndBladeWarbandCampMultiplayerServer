#!/usr/bin/env python3
"""One battle on the server: write its state file, run it, keep its result.

The controller starts this when a battle begins; the players' battle bridges
bring their games in and apply the losses.

Does not edit Phase 7/8 sources. Stacks stay Litdum troop IDs. Human kit
item kinds are mapped from Native template names to Litdum IDs.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P7 = WARBAND / "server/campaign"
RT = LIT / "runtime"
LIT_ITEMS = LIT / "litdum_src" / "ID_items.py"
NAT_ITEMS = P7 / "Module_system 1.171" / "ID_items.py"

import battle_server  # noqa: E402

BATTLE_CACHE = battle_server.CACHE

for _p in (P7 / "external_controller", P7):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import battle
import panel_api
from protocol import letter

# Litdum MP classes: swadian_man_at_arms_multiplayer / vaegir_horseman_multiplayer
A_TROOP_MP = 968
B_TROOP_MP = 971
# Native template kit IDs; mapped to Litdum by item name at write time.
NAT_KIT_A = dict(head=348, body=270, gloves=161, foot=177, item0=437, item1=522, horse=149)
NAT_KIT_B = dict(head=353, body=276, gloves=163, foot=177, item0=387, item1=517, horse=149)
# Pre-mapped Litdum item IDs. Used when litdum_src/ID_items.py is absent from a
# packaged server (kit_litdum would otherwise write -1 for every slot).
FALLBACK_LIT_KIT_A = dict(head=551, body=391, gloves=179, foot=205, item0=628, item1=757, horse=148)
FALLBACK_LIT_KIT_B = dict(head=564, body=398, gloves=179, foot=205, item0=610, item1=752, horse=148)

TEMPLATE = """# Built from Litdum campaign party stacks at Accept.
terrain={terrain}
map={map_name}
a_team=0
a_troop_mp={a_troop_mp}
a_head={a_head}
a_body={a_body}
a_gloves={a_gloves}
a_foot={a_foot}
a_item0={a_item0}
a_item1={a_item1}
a_item2=-1
a_item3=-1
a_horse={a_horse}
b_team=1
b_troop_mp={b_troop_mp}
b_head={b_head}
b_body={b_body}
b_gloves={b_gloves}
b_foot={b_foot}
b_item0={b_item0}
b_item1={b_item1}
b_item2=-1
b_item3=-1
b_horse={b_horse}
"""

# A siege (fight["scene"]: the walls of a castle or town): where the campaign's
# own castle_attack_walls missions put the attackers, the defenders and the
# archers on the walls, and how many of a side stand there at the same time.
SIEGE = """siege=1
entries0=4
entries1=11,15,10
walls=40,41,42,43
most0=70
most1=50
"""

# Walls no ladder reaches: the attackers have come through the gate, the
# defenders stand on the walls and in front of the keep.
BREACH = """entries0=15
entries1=11,10
"""

# A tournament (fight["tournament"]): the arena's own places, arms and colours.
# The players are the red team; whoever fights beside or against them takes the
# next set of arms in turn. Nobody is killed by these. Item numbers of Litdum.
SWORD, GREAT_SWORD, DAGGER, AXE, BOW, ARROWS, BOOTS = 17, 18, 19, 20, 28, 34, 40
ARENA = "".join("%s_head=%d\n%s_body=%d\n%s_gloves=-1\n%s_foot=%d\n%s_item0=%d\n%s_item1=%d\n%s_item2=%d\n%s_horse=-1\n" % (
    t, helm, t, armor, t, t, BOOTS, t, SWORD, t, shield, t, GREAT_SWORD, t)
    for t, helm, armor, shield in (("a", 73, 54, 49), ("b", 74, 55, 50))) + "".join(
    "fighter=%d,%s\n" % (team, ",".join(map(str, kit)))
    for team, shield in ((0, 49), (1, 50))
    for kit in ((SWORD, shield), (GREAT_SWORD,), (AXE, shield), (BOW, ARROWS, DAGGER)))
# Four groups of eight places: the second or the third is far from the first.
FAR_THIRD = (10, 18, 19, 21, 22)

DEFAULT_A = [(55, 10), (50, 20), (48, 30)]
DEFAULT_B = [(69, 10), (67, 20), (61, 30)]

TERRAIN_TO_MAP = {
    0: "random_multi_plain_medium",
    1: "random_multi_steppe_medium",
    2: "random_multi_steppe_medium",
    3: "random_multi_plain_medium",
    4: "cmp_field_snow",
    5: "cmp_field_desert",
    7: "random_multi_plain_medium",
    8: "random_multi_plain_medium",
    9: "random_multi_steppe_medium",
    10: "random_multi_steppe_medium",
    11: "random_multi_plain_medium",
    12: "cmp_field_snow",
    13: "cmp_field_desert",
}
TERRAIN_NAME = {
    0: "water",
    1: "mountain",
    2: "steppe",
    3: "plain",
    4: "snow",
    5: "desert",
    7: "bridge",
    8: "river",
    9: "mountain_forest",
    10: "steppe_forest",
    11: "forest",
    12: "snow_forest",
    13: "desert_forest",
}
DEFAULT_MAP = "random_multi_plain_medium"



def battle_cache_dir() -> Path:
    BATTLE_CACHE.mkdir(parents=True, exist_ok=True)
    return BATTLE_CACHE


def write_battle_state(state: str) -> None:
    battle_cache_dir()
    (BATTLE_CACHE / "state.txt").write_text(state.strip() + "\n", encoding="ascii")


def read_cached_terrain(slot_key: str) -> int | None:
    base = battle_server.BASE_CACHE          # the players report to one place
    path = base / ("terrain_%s.txt" % slot_key)
    t = read_terrain(path)
    if t is not None:
        return t
    return read_terrain(base / ("party_stacks_%s.txt" % slot_key))


def read_battle_state() -> str:
    p = battle_cache_dir() / "state.txt"
    if not p.is_file():
        return "idle"
    return p.read_text(encoding="ascii", errors="replace").strip() or "idle"


def wait_daemon_round(timeout: float = 20 * 60) -> int:
    """Wait for always-on battle daemon to finish a round (starting -> done/idle)."""
    deadline = time.time() + timeout
    saw_running = False
    while time.time() < deadline:
        st = read_battle_state()
        if st == "running":
            saw_running = True
        if st == "done":
            time.sleep(1.0)
            return 0
        if saw_running and st == "idle":
            return 0
        time.sleep(0.5)
    print("daemon round timeout")
    write_battle_state("idle")
    return 2


def daemon_battle_up() -> bool:
    try:
        from start_litdum_battle import PORT, port_listening

        return port_listening(PORT)
    except Exception:
        return False


def wait_daemon_up(timeout: float = 5.0) -> bool:
    """A daemon that has just lost its server opens it again within a second."""
    end = time.time() + timeout
    while not daemon_battle_up():
        if time.time() > end:
            return False
        time.sleep(0.25)
    return True


def load_ids(path: Path, prefix: str) -> dict[str, int]:
    out: dict[str, int] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="ascii", errors="replace").splitlines():
        line = line.strip()
        if not line.startswith(prefix) or "=" not in line:
            continue
        name, val = line.split("=", 1)
        try:
            out[name.strip()] = int(val.strip())
        except ValueError:
            pass
    return out


def map_native_item(nid: int, nat: dict[str, int], lit: dict[str, int]) -> int:
    if nid < 0:
        return -1
    names = [k for k, v in nat.items() if v == nid]
    if not names:
        return -1
    return lit.get(names[0], -1)


def kit_litdum(nat_kit: dict[str, int]) -> dict[str, int]:
    fallback = FALLBACK_LIT_KIT_A if nat_kit is NAT_KIT_A else FALLBACK_LIT_KIT_B
    nat = load_ids(NAT_ITEMS, "itm_")
    lit = load_ids(LIT_ITEMS, "itm_")
    if not nat or not lit:
        print("WARN kit map files missing; using baked Litdum kit IDs")
        return dict(fallback)
    out = {k: map_native_item(v, nat, lit) for k, v in nat_kit.items()}
    if out.get("foot", -1) < 0:
        out["foot"] = lit.get("itm_mail_boots", fallback.get("foot", -1))
    if out.get("gloves", -1) < 0:
        out["gloves"] = lit.get("itm_mail_mittens", fallback.get("gloves", -1))
    if all(out.get(k, -1) < 0 for k in ("head", "body", "item0", "horse")):
        print("WARN kit map returned empty; using baked Litdum kit IDs")
        return dict(fallback)
    return out


def read_terrain(path: Path) -> int | None:
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip().replace(" ", "")
        if not line.startswith("terrain="):
            continue
        raw = line.split("=", 1)[1]
        if raw == "":
            return None
        try:
            return int(float(raw))
        except ValueError:
            return None
    return None


def pick_terrain(reports: list) -> int:
    """The first player's ground, unless that is water."""
    known = [t for t in reports if t is not None]
    dry = [t for t in known if t not in (0, 8)]
    return (dry + known + [3])[0]


def map_for_terrain(terrain: int) -> str:
    return TERRAIN_TO_MAP.get(int(terrain), DEFAULT_MAP)


def write_campaign_state(
    stacks_a: list[tuple[int, int]],
    stacks_b: list[tuple[int, int]],
    terrain: int,
    map_name: str,
) -> None:
    """Player 0 against player 1: what an idle server shows."""
    fight = battle.new(battle.ACCEPTED, 0, [0], [1])
    fight["armies"] = {"0": stacks_a or list(DEFAULT_A), "1": stacks_b or list(DEFAULT_B)}
    write_battle_file(fight, terrain, map_name)


def write_battle_file(fight: dict, terrain: int, map_name: str) -> None:
    """campaign_state.txt for lua_battle.lua: a kit per team (a_ = team 0,
    b_ = team 1), human=slot,team,name and army=owner slot,team,troop,n
    (owner -1: a world party)."""
    ka = kit_litdum(NAT_KIT_A)
    kb = kit_litdum(NAT_KIT_B)
    text = TEMPLATE.format(
        terrain=int(terrain),
        map_name=map_name,
        a_troop_mp=A_TROOP_MP,
        b_troop_mp=B_TROOP_MP,
        a_head=ka.get("head", -1),
        a_body=ka.get("body", -1),
        a_gloves=ka.get("gloves", -1),
        a_foot=ka.get("foot", -1),
        a_item0=ka.get("item0", -1),
        a_item1=ka.get("item1", -1),
        a_horse=ka.get("horse", -1),
        b_head=kb.get("head", -1),
        b_body=kb.get("body", -1),
        b_gloves=kb.get("gloves", -1),
        b_foot=kb.get("foot", -1),
        b_item0=kb.get("item0", -1),
        b_item1=kb.get("item1", -1),
        b_horse=kb.get("horse", -1),
    )
    for slot, team in battle.teams(fight).items():
        text += "human=%s,%d,%s\n" % (slot, team, battle.name(fight, int(slot)))
    for row in battle.army_rows(fight):
        text += "army=%d,%d,%d,%d\n" % row
    if fight.get("tournament"):
        far = 16 if fight["tournament"]["town"] in FAR_THIRD else 8
        text += ARENA + "entries0=%s\nentries1=%s\n" % tuple(
            ",".join(str(first + i) for i in range(8)) for first in (0, far))
        for n, rows in enumerate(fight["tournament"]["rounds"], 1):
            text += "".join("round=%d,%d,%d,%d\n" % (n, *row) for row in rows)
    elif fight.get("scene"):
        text += SIEGE
        if fight.get("breach"):
            text += BREACH
        elif fight.get("tower"):
            text += "belfry=%d\n" % fight["tower"]
    battle_cache_dir()
    dst = battle_server.CAMPAIGN_STATE
    dst.write_text(text, encoding="utf-8")
    (BATTLE_CACHE / "campaign_state.txt").write_text(text, encoding="utf-8")
    print("wrote", dst, "sides", fight["sides"], "armies", battle.army_rows(fight))
    print(
        "terrain",
        terrain,
        TERRAIN_NAME.get(terrain, "?"),
        "->",
        map_name,
    )


def dead_stacks(result_text: str, slot: int) -> list[tuple[int, int]]:
    """The dead of one player's army."""
    army = battle.parse_result(result_text)["armies"].get(int(slot), {})
    return [(troop, row[1]) for troop, row in army.items() if row[1] > 0]


def wounded_stacks(result_text: str, slot: int) -> list[tuple[int, int]]:
    army = battle.parse_result(result_text)["armies"].get(int(slot), {})
    return [(troop, row[2]) for troop, row in army.items() if row[2] > 0]


def write_apply(lua_dir: Path, dead_stacks: list[tuple[int, int]], wounded: list[tuple[int, int]] = ()) -> None:
    lua_dir.mkdir(parents=True, exist_ok=True)
    lines = ["remove=%d,%d" % (tid, n) for tid, n in dead_stacks if n > 0]
    lines += ["wound=%d,%d" % (tid, n) for tid, n in wounded if n > 0]
    (lua_dir / "apply_casualties.txt").write_text(
        ("\n".join(lines) + "\n") if lines else "",
        encoding="ascii",
    )
    print("apply", lua_dir.parent.name, lines)


def main() -> int:
    battle_cache_dir()
    for stale in ("battle_result.txt", "state.txt", battle.WHERE_NAME):
        p = BATTLE_CACHE / stale
        if p.is_file():
            try:
                p.unlink()
            except OSError:
                pass
    write_battle_state("accepted")
    # Give client stack-sync sidecars time to upload the terrain.
    time.sleep(3.0)
    # Sides and armies are the server's own record of this battle.
    fight = battle.load(BATTLE_CACHE)
    if not fight:
        print("no battle.json - nothing to fight")
        write_battle_state("idle")
        return 1
    terrain = pick_terrain([read_cached_terrain(letter(s)) for s in battle.players(fight)])
    write_battle_file(fight, terrain, fight.get("scene") or map_for_terrain(terrain))
    if panel_api.enabled():
        import panel_battle

        write_battle_state("starting")
        return panel_battle.run()
    # Asked before the daemon is told: it closes its server at once to start a
    # new one, and a second server for this battle would get in its way.
    daemon = not battle_server.INDEX and wait_daemon_up()
    write_battle_state("starting")
    if daemon:
        print("Battle round signaled - see the Battle Server console")
        return wait_daemon_round()
    print("Battle server %d opens for this battle" % battle_server.INDEX, flush=True)
    return subprocess.call([sys.executable, str(LIT / "start_battle_daemon.py"), "--once"], cwd=str(LIT))


if __name__ == "__main__":
    raise SystemExit(main())
