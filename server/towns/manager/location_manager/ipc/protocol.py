"""JSON-lines TCP protocol for Location Manager."""
from __future__ import annotations

import json
from typing import Any


def encode(msg: dict[str, Any]) -> bytes:
    return (json.dumps(msg, separators=(",", ":")) + "\n").encode("utf-8")


def decode_line(line: str) -> dict[str, Any]:
    return json.loads(line)


# Client -> server commands, each with "key" (secrets/location_manager.key):
#   {"cmd":"ping"}
#   {"cmd":"snapshot"}
#   {"cmd":"start","key":"town_6_castle:1"}
#   {"cmd":"stop","key":"..."}
#   {"cmd":"restart","key":"..."}
#   {"cmd":"ensure","mp_scene":"town_6_castle"}   from a player also "who" and
#                                                 "keep": the scenes players are in
#   {"cmd":"tidy","keep":["town_6_castle"]}       close what nobody uses
#   {"cmd":"start_category","category":"CASTLES"}
#   {"cmd":"stop_category","category":"CASTLES"}
#   {"cmd":"start_all"}
#   {"cmd":"stop_all"}
#   {"cmd":"prewarm"}
#   {"cmd":"shutdown"}
