#!/usr/bin/env python3
"""Accept: hide Litdum campaign, run LitdumBattle, apply troop losses.

Does not edit Phase 7/8 sources. Stacks stay Litdum troop IDs. Human kit
item kinds are mapped from Native template names to Litdum IDs.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P7 = WARBAND / "CampaignMP_Phase7"
RT = LIT / "runtime"
BATTLE_CACHE = RT / "battle_cache"
LIT_ITEMS = LIT / "litdum_src" / "ID_items.py"
NAT_ITEMS = P7 / "Module_system 1.171" / "ID_items.py"

from wor_layout import campaign_lua_dirs, newest_lua_file  # noqa: E402

if str(P7) not in sys.path:
    sys.path.insert(0, str(P7))
from phase7_clients import pid_alive, read_pids, show_battle_hide_campaign, show_campaign_hide_battle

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
{a_stacks}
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
{b_stacks}
"""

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

SLOT_KEYS = {0: "a", 1: "b"}
MOD_A_NAMES = ("LitdumSrcA", "LitdumSrc")
MOD_B_NAMES = ("LitdumSrcB",)


def battle_cache_dir() -> Path:
    BATTLE_CACHE.mkdir(parents=True, exist_ok=True)
    return BATTLE_CACHE


def write_battle_state(state: str) -> None:
    battle_cache_dir()
    (BATTLE_CACHE / "state.txt").write_text(state.strip() + "\n", encoding="ascii")


def is_server_mode() -> bool:
    if "--server" in sys.argv:
        return True
    pids = read_pids()
    a = pid_alive(int(pids.get("campaign_a") or 0))
    b = pid_alive(int(pids.get("campaign_b") or 0))
    return not (a or b)


def read_cached_stacks(slot_key: str) -> list[tuple[int, int]]:
    path = BATTLE_CACHE / ("party_stacks_%s.txt" % slot_key)
    return read_stacks(path)


def read_cached_terrain(slot_key: str) -> int | None:
    path = BATTLE_CACHE / ("terrain_%s.txt" % slot_key)
    t = read_terrain(path)
    if t is not None:
        return t
    return read_terrain(BATTLE_CACHE / ("party_stacks_%s.txt" % slot_key))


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
        from start_litdum_battle import port_listening

        return port_listening(7248)
    except Exception:
        return False


def read_stacks_from_mods(names: tuple[str, ...]) -> list[tuple[int, int]]:
    for mod in names:
        found = newest_lua_file(mod, "party_stacks.txt")
        if found:
            stacks = read_stacks(found)
            if stacks:
                return stacks
    return []


def read_terrain_from_mods(names: tuple[str, ...]) -> int | None:
    for mod in names:
        for fname in ("terrain.txt", "party_stacks.txt"):
            found = newest_lua_file(mod, fname)
            if found:
                t = read_terrain(found)
                if t is not None:
                    return t
    return None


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


PVE_EXTRA = [""]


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
        a_stacks=fmt_stacks(stacks_a, "a"),
        b_stacks=fmt_stacks(stacks_b, "b"),
    )
    text = text.rstrip("\n") + "\n" + PVE_EXTRA[0]
    dst = LIT / "campaign_state.txt"
    dst.write_text(text, encoding="utf-8")
    battle_cache_dir()
    (BATTLE_CACHE / "campaign_state.txt").write_text(text, encoding="utf-8")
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
    print("apply", lua_dir.parent.name, lines)


def main() -> int:
    start = LIT / "start_litdum_battle.py"
    if not start.is_file():
        print("start_litdum_battle.py missing")
        return 1

    server_mode = is_server_mode()
    if server_mode:
        print("join_battle: server mode (remote campaign clients)")
        battle_cache_dir()
        for stale in ("battle_result.txt", "state.txt"):
            p = BATTLE_CACHE / stale
            if p.is_file():
                try:
                    p.unlink()
                except OSError:
                    pass
        write_battle_state("accepted")
        # Give client stack-sync sidecars time to upload before Accept finishes.
        time.sleep(3.0)
        stacks_a = read_cached_stacks("a")
        stacks_b = read_cached_stacks("b")
        terrain_a = read_cached_terrain("a")
        terrain_b = read_cached_terrain("b")
        # PvE (12.12.2026): the other side is a world party; its army comes
        # from the world host (pve.txt), not from the other player's upload.
        pve_path = BATTLE_CACHE / "pve.txt"
        if pve_path.is_file():
            npc = read_stacks(pve_path)
            pve_slot = 0
            for ln in pve_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if ln.startswith("slot="):
                    pve_slot = int(ln[5:] or 0)
            if pve_slot == 0:
                stacks_b, terrain_b = npc, terrain_a
            else:
                stacks_a, terrain_a = npc, terrain_b
            PVE_EXTRA[0] = "pve=1\npve_slot=%d\n" % pve_slot
            print("PvE battle: player slot", pve_slot, "world party army", npc)
    else:

        def campaign_file(mod: str, filename: str) -> Path:
            found = newest_lua_file(mod, filename)
            return found if found else RT / "Modules" / mod / "lua" / filename

        stacks_a = read_stacks(campaign_file("LitdumSrcA", "party_stacks.txt"))
        stacks_b = read_stacks(campaign_file("LitdumSrcB", "party_stacks.txt"))
        if not stacks_a:
            stacks_a = read_stacks_from_mods(MOD_A_NAMES)
        if not stacks_b:
            stacks_b = read_stacks_from_mods(MOD_B_NAMES)
        terrain_a = read_terrain(campaign_file("LitdumSrcA", "terrain.txt"))
        if terrain_a is None:
            terrain_a = read_terrain(campaign_file("LitdumSrcA", "party_stacks.txt"))
        if terrain_a is None:
            terrain_a = read_terrain_from_mods(MOD_A_NAMES)
        terrain_b = read_terrain(campaign_file("LitdumSrcB", "terrain.txt"))
        if terrain_b is None:
            terrain_b = read_terrain(campaign_file("LitdumSrcB", "party_stacks.txt"))
        if terrain_b is None:
            terrain_b = read_terrain_from_mods(MOD_B_NAMES)

    terrain = pick_terrain(terrain_a, terrain_b)
    map_name = map_for_terrain(terrain)
    print("campaign stacks A", stacks_a, "B", stacks_b)
    print("campaign terrain A", terrain_a, "B", terrain_b, "picked", terrain)
    write_campaign_state(stacks_a, stacks_b, terrain, map_name)

    if server_mode:
        write_battle_state("starting")
        daemon_handled = False
        if daemon_battle_up():
            print("Battle round signaled — see Battle Server console for logs")
            rc = wait_daemon_round()
            daemon_handled = True
        else:
            print("Starting LitdumBattle dedicated (one-shot, no daemon)...")
            launcher = WARBAND / "LAUNCHER_PRIME" / "launch_with_banner.py"
            battle_script_args = [str(start), "--dedicated-only"]
            if launcher.is_file():
                battle_argv = [
                    sys.executable,
                    str(launcher),
                    "--banner",
                    "battle",
                    "--title",
                    "LitdumBattle Monitor",
                    "--",
                    sys.executable,
                ] + battle_script_args
                flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
            else:
                battle_argv = [sys.executable] + battle_script_args
                flags = 0
            rc = subprocess.call(battle_argv, cwd=str(LIT), creationflags=flags)
            print(
                "LitdumBattle finished (exit %d) — see LitdumBattle Monitor / litdum_battle.log"
                % rc
            )
        if daemon_handled:
            print("Round complete — clients apply casualties via battle bridge.")
            return 0 if rc == 0 else rc
    else:
        print("Hiding campaign, starting LitdumBattle...")
        show_battle_hide_campaign()
        launcher = WARBAND / "LAUNCHER_PRIME" / "launch_with_banner.py"
        battle_script_args = [str(start)]
        if launcher.is_file():
            battle_argv = [
                sys.executable,
                str(launcher),
                "--banner",
                "battle",
                "--title",
                "LitdumBattle Monitor",
                "--",
                sys.executable,
            ] + battle_script_args
            flags = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
        else:
            battle_argv = [sys.executable] + battle_script_args
            flags = 0
        rc = subprocess.call(battle_argv, cwd=str(LIT), creationflags=flags)
        print(
            "LitdumBattle finished (exit %d) — see LitdumBattle Monitor / litdum_battle.log"
            % rc
        )

    result_path = LIT / "battle_result.txt"
    text = ""
    if result_path.is_file():
        text = result_path.read_text(encoding="utf-8", errors="replace")
        print(text.rstrip())
        if server_mode:
            battle_cache_dir()
            (BATTLE_CACHE / "battle_result.txt").write_text(text, encoding="utf-8")
            write_battle_state("done")
        else:
            parsed = parse_result(text)
            for mod in MOD_A_NAMES:
                for lua in campaign_lua_dirs(mod):
                    write_apply(lua, parsed.get("a_dead_stacks") or [])
            for mod in MOD_B_NAMES:
                for lua in campaign_lua_dirs(mod):
                    write_apply(lua, parsed.get("b_dead_stacks") or [])
            print("winner", parsed.get("winner"))
    else:
        print("no battle_result.txt")
        if server_mode:
            write_battle_state("idle")

    if not server_mode:
        time.sleep(1.5)
        show_campaign_hide_battle()
        print("Campaign windows restored. Losses applied on next map tick.")
    else:
        print("Server battle complete — clients apply casualties via battle bridge.")
    return 0 if rc == 0 else rc


if __name__ == "__main__":
    raise SystemExit(main())
