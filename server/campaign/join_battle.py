#!/usr/bin/env python3
"""Accept: hide campaign, run Phase 8 Native Battle, apply troop losses.

Does not launch WSE2PoCConnect / UDP 7240. Campaign processes stay alive.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

P7 = Path(__file__).resolve().parent
WARBAND = P7.parents[1]
P8 = WARBAND / "server/battle"
RT7 = P7 / "runtime"
LUA_A = RT7 / "Modules" / "RemotePlayerPhase7A" / "lua"
LUA_B = RT7 / "Modules" / "RemotePlayerPhase7B" / "lua"

from phase7_clients import show_campaign_hide_battle, show_battle_hide_campaign

TEMPLATE = """# Built from campaign party stacks at Accept.
terrain={terrain}
map={map_name}
a_team=0
a_troop_mp=871
a_head=348
a_body=270
a_gloves=161
a_foot=177
a_item0=437
a_item1=522
a_item2=-1
a_item3=-1
a_horse=149
{a_stacks}
b_team=1
b_troop_mp=874
b_head=353
b_body=276
b_gloves=163
b_foot=177
b_item0=387
b_item1=517
b_item2=-1
b_item3=-1
b_horse=149
{b_stacks}
"""

DEFAULT_A = [(44, 10), (39, 20), (38, 30)]
DEFAULT_B = [(58, 10), (56, 20), (55, 30)]

# Dedicated set_map names. SP random_scene_* cannot be used on dedicated.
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


def pick_terrain(a: int | None, b: int | None) -> int:
    water = {0, 8}
    for t in (a, b):
        if t is not None and t not in water:
            return t
    for t in (a, b):
        if t is not None:
            return t
    return 3


def map_for_terrain(terrain: int) -> str:
    return TERRAIN_TO_MAP.get(int(terrain), DEFAULT_MAP)


def read_stacks(path: Path) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip().replace(" ", "")
        if not line.startswith("stack="):
            continue
        body = line.split("=", 1)[1]
        parts = body.split(",")
        if len(parts) < 2:
            continue
        try:
            tid = int(parts[0])
            n = int(parts[1])
        except ValueError:
            continue
        if tid > 0 and n > 0:
            out.append((tid, n))
    return out


def fmt_stacks(stacks: list[tuple[int, int]], prefix: str) -> str:
    if not stacks:
        return ""
    return "\n".join("%s_stack=%d,%d" % (prefix, tid, n) for tid, n in stacks)


def write_campaign_state(
    stacks_a: list[tuple[int, int]],
    stacks_b: list[tuple[int, int]],
    terrain: int,
    map_name: str,
) -> None:
    if not stacks_a:
        stacks_a = list(DEFAULT_A)
    if not stacks_b:
        stacks_b = list(DEFAULT_B)
    text = TEMPLATE.format(
        terrain=int(terrain),
        map_name=map_name,
        a_stacks=fmt_stacks(stacks_a, "a"),
        b_stacks=fmt_stacks(stacks_b, "b"),
    )
    dst = P8 / "campaign_state.txt"
    dst.write_text(text, encoding="utf-8")
    print("wrote", dst, "A", stacks_a, "B", stacks_b)
    print(
        "terrain",
        terrain,
        TERRAIN_NAME.get(terrain, "?"),
        "->",
        map_name,
    )


def parse_result(text: str) -> dict:
    data: dict = {"winner": "draw", "a_dead_stacks": [], "b_dead_stacks": []}
    for line in text.splitlines():
        line = line.strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        if key in ("winner",):
            data[key] = val
        elif key in ("a_spawned", "a_alive", "a_dead", "b_spawned", "b_alive", "b_dead", "score_a", "score_b"):
            try:
                data[key] = int(val)
            except ValueError:
                data[key] = 0
        elif key == "a_stack":
            parts = val.split(",")
            if len(parts) >= 4:
                try:
                    data["a_dead_stacks"].append((int(parts[0]), int(parts[3])))
                except ValueError:
                    pass
        elif key == "b_stack":
            parts = val.split(",")
            if len(parts) >= 4:
                try:
                    data["b_dead_stacks"].append((int(parts[0]), int(parts[3])))
                except ValueError:
                    pass
    return data


def write_apply(lua_dir: Path, dead_stacks: list[tuple[int, int]]) -> None:
    lua_dir.mkdir(parents=True, exist_ok=True)
    lines = ["remove=%d,%d" % (tid, n) for tid, n in dead_stacks if n > 0]
    (lua_dir / "apply_casualties.txt").write_text(
        ("\n".join(lines) + "\n") if lines else "",
        encoding="ascii",
    )
    print("apply", lua_dir.name, lines)


def main() -> int:
    if not (P8 / "start_phase8.py").is_file():
        print("Phase 8 missing at", P8)
        return 1

    stacks_a = read_stacks(LUA_A / "party_stacks.txt")
    stacks_b = read_stacks(LUA_B / "party_stacks.txt")
    terrain_a = read_terrain(LUA_A / "terrain.txt")
    if terrain_a is None:
        terrain_a = read_terrain(LUA_A / "party_stacks.txt")
    terrain_b = read_terrain(LUA_B / "terrain.txt")
    if terrain_b is None:
        terrain_b = read_terrain(LUA_B / "party_stacks.txt")
    terrain = pick_terrain(terrain_a, terrain_b)
    map_name = map_for_terrain(terrain)
    print("campaign stacks A", stacks_a, "B", stacks_b)
    print("campaign terrain A", terrain_a, "B", terrain_b, "picked", terrain)
    write_campaign_state(stacks_a, stacks_b, terrain, map_name)

    print("Hiding campaign, starting Phase 8 Native Battle...")
    show_battle_hide_campaign()

    rc = subprocess.call(
        [sys.executable, str(P8 / "start_phase8.py")],
        cwd=str(P8),
    )
    print("Phase 8 exited", rc)

    result_path = P8 / "battle_result.txt"
    text = ""
    if result_path.is_file():
        text = result_path.read_text(encoding="utf-8", errors="replace")
        print(text.rstrip())
        parsed = parse_result(text)
        write_apply(LUA_A, parsed.get("a_dead_stacks") or [])
        write_apply(LUA_B, parsed.get("b_dead_stacks") or [])
        print("winner", parsed.get("winner"))
    else:
        print("no battle_result.txt")

    time.sleep(1.5)
    show_campaign_hide_battle()
    print("Campaign windows restored. Losses applied on next map tick.")
    return 0 if rc == 0 else rc


if __name__ == "__main__":
    raise SystemExit(main())
