#!/usr/bin/env python3
"""Install Phase 10 location presence onto LitdumSrcA/B.

Does not rewrite Workshop, LitdumBattle, or Native A7+B7.
Mission ticks are additive lua_call location_tick only.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

LIT = Path(__file__).resolve().parent
P10 = LIT.parent / "CampaignMP_Phase10"

LOCATION_MISSION_PATCHES = (
    ("mst_town_default town_default", "mst_conversation_encounter"),
    ("mst_conversation_encounter conversation_encounter", "mst_town_center"),
    ("mst_town_center town_center", "mst_village_center"),
    ("mst_village_center village_center", "mst_bandits_at_night"),
    ("mst_visit_town_castle visit_town_castle", "mst_back_alley_kill_local_merchant"),
    ("mst_castle_visit castle_visit", "mst_training_ground_trainer_talk"),
    # Arena / training — Praven arena etc. must write presence for Location MP.
    ("mst_arena_melee_fight arena_melee_fight", "mst_arena_challenge_fight"),
    ("mst_arena_challenge_fight arena_challenge_fight", "mst_duel_with_lord"),
)


def _p10_on_path() -> None:
    root = str(P10)
    if root not in sys.path:
        sys.path.insert(0, root)


def ensure_registry() -> None:
    lua = P10 / "location_registry.lua"
    if lua.is_file():
        return
    _p10_on_path()
    from build_location_registry import main as build_reg

    build_reg()


def ensure_location_mp() -> None:
    """Make sure LocationMP dedicated module + p10 mutex exes exist."""
    _p10_on_path()
    from start_location_test import ensure_built

    ensure_built()


def install_presence_lua(lua_dir: Path, player_slot: str) -> None:
    lua_dir.mkdir(parents=True, exist_ok=True)
    ensure_registry()
    src = LIT / "lua_location_presence.lua"
    if src.is_file():
        shutil.copy2(src, lua_dir / "location_presence.lua")
    p11 = LIT.parent / "CampaignMP_Phase11" / "lua" / "lua_request_location.lua"
    if p11.is_file():
        shutil.copy2(p11, lua_dir / "location_request.lua")
    for name in ("location_registry.lua", "spawn_profiles.lua"):
        file = P10 / name
        if file.is_file():
            shutil.copy2(file, lua_dir / name)
    (lua_dir / "player_slot.txt").write_text(player_slot + "\n", encoding="ascii")
    pres = lua_dir / "location_presence.txt"
    if pres.is_file():
        pres.unlink()
    req = lua_dir / "location_request.txt"
    if req.is_file():
        req.unlink()


def patch_location_ticks(mod: Path) -> None:
    _p10_on_path()
    from patch_location_mp import patch_mission_lua_tick, patch_simple_triggers

    qs = mod / "quick_strings.txt"
    st = mod / "simple_triggers.txt"
    mt = mod / "mission_templates.txt"
    if not st.is_file() or not qs.is_file() or not mt.is_file():
        raise FileNotFoundError("missing compiled files in %s" % mod)
    qstr = patch_simple_triggers(st, qs, "location_tick")
    for marker, end_marker in LOCATION_MISSION_PATCHES:
        patch_mission_lua_tick(mt, marker, end_marker, qstr)


if __name__ == "__main__":
    rt = LIT / "runtime" / "Modules"
    for name, slot in (("LitdumSrcA", "PlayerA"), ("LitdumSrcB", "PlayerB")):
        mod = rt / name
        install_presence_lua(mod / "lua", slot)
        patch_location_ticks(mod)
        print("patched", name)
