#!/usr/bin/env python3
"""Guard LocationMP multiplayer scripts against Invalid Player ID: -1.

Native game_receive_network_message / multiplayer_clear_player_selected_items
assume a valid player_id. During LocationMP connect the client can send
team/troop events before the server has a real player → red SCRIPT ERROR spam.

Only patches CampaignMP_Phase10/runtime/Modules/LocationMP/scripts.txt.
Does not touch LitdumSrc / LitdumBattle / Workshop.
"""
from __future__ import annotations

from pathlib import Path

P10 = Path(__file__).resolve().parents[1] / "CampaignMP_Phase10"
# Allow running from Phase11
if not P10.is_dir():
    P10 = Path(__file__).resolve().parent.parent / "CampaignMP_Phase10"

SCRIPTS = P10 / "runtime" / "Modules" / "LocationMP" / "scripts.txt"

LOCAL0 = 1224979098644774912
# ops
STORE_SCRIPT_PARAM = 23
GE = 30
PLAYER_IS_ACTIVE = 401


def _patch_clear(body: str) -> str | None:
    """Insert ge + player_is_active after store_script_param_1."""
    # Expected start: N 23 2 LOCAL0 1 6 3 ...
    toks = body.split()
    if len(toks) < 5:
        return None
    n = int(toks[0])
    # already patched?
    flat = " ".join(toks[1:])
    if f"{GE} 2 {LOCAL0} 0 {PLAYER_IS_ACTIVE} 1 {LOCAL0}" in flat:
        return None
    if toks[1:5] != [str(STORE_SCRIPT_PARAM), "2", str(LOCAL0), "1"]:
        return None
    # Insert after store_script_param
    insert = [str(GE), "2", str(LOCAL0), "0", str(PLAYER_IS_ACTIVE), "1", str(LOCAL0)]
    new_toks = [str(n + 2)] + toks[1:5] + insert + toks[5:]
    return " ".join(new_toks)


def _patch_receive(body: str) -> str | None:
    """After storing player+event params, require valid active player."""
    toks = body.split()
    if len(toks) < 9:
        return None
    n = int(toks[0])
    flat = " ".join(toks[1:])
    if f"{GE} 2 {LOCAL0} 0 {PLAYER_IS_ACTIVE} 1 {LOCAL0}" in flat:
        return None
    # 23 2 L0 1  23 2 L1 2
    expect = [
        str(STORE_SCRIPT_PARAM),
        "2",
        str(LOCAL0),
        "1",
        str(STORE_SCRIPT_PARAM),
        "2",
        str(LOCAL0 + 1),
        "2",
    ]
    if toks[1:9] != expect:
        return None
    insert = [str(GE), "2", str(LOCAL0), "0", str(PLAYER_IS_ACTIVE), "1", str(LOCAL0)]
    new_toks = [str(n + 2)] + toks[1:9] + insert + toks[9:]
    return " ".join(new_toks)


def patch_script(text: str, name: str, patcher) -> tuple[str, bool]:
    marker = name + " -1\n"
    i = text.find(marker)
    if i < 0:
        marker = name + " -1\r\n"
        i = text.find(marker)
    if i < 0:
        print("missing", name)
        return text, False
    start = i + len(marker)
    # body is one line starting with spaces then N ops...
    end = text.find("\n", start)
    if end < 0:
        end = len(text)
    line = text[start:end]
    # strip leading newline space
    body = line.strip()
    new_body = patcher(body)
    if not new_body:
        print("already patched or unexpected format:", name)
        return text, False
    # preserve leading whitespace of original body line
    lead = line[: len(line) - len(line.lstrip(" \t"))]
    text = text[:start] + lead + new_body + text[end:]
    print("patched", name)
    return text, True


def main() -> int:
    if not SCRIPTS.is_file():
        print("scripts not found", SCRIPTS)
        return 1
    text = SCRIPTS.read_text(encoding="utf-8", errors="replace")
    text, a = patch_script(text, "multiplayer_clear_player_selected_items", _patch_clear)
    text, b = patch_script(text, "game_receive_network_message", _patch_receive)
    if a or b:
        SCRIPTS.write_text(text, encoding="utf-8")
        print("wrote", SCRIPTS)
    else:
        print("no changes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
