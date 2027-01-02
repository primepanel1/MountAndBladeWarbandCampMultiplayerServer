#!/usr/bin/env python3
"""What a campaign module needs to ask for the places the players walk around
in together (server/towns). Who goes into the game's own scene asks for nothing."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

P10 = Path(__file__).resolve().parents[1] / "server/towns"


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


def install_request_lua(lua_dir: Path, player_slot: str) -> None:
    lua_dir.mkdir(parents=True, exist_ok=True)
    ensure_registry()
    for file, name in ((P10 / "manager/lua/lua_request_location.lua", "location_request.lua"),
                       (P10 / "location_registry.lua", "location_registry.lua"),
                       (P10 / "spawn_profiles.lua", "spawn_profiles.lua")):
        if file.is_file():
            shutil.copy2(file, lua_dir / name)
    (lua_dir / "player_slot.txt").write_text(player_slot + "\n", encoding="ascii")
    # location_presence: until 0.13 whoever left a scene of his own game came into the shared one
    for old in ("location_presence.txt", "location_presence.lua", "location_request.txt"):
        (lua_dir / old).unlink(missing_ok=True)
