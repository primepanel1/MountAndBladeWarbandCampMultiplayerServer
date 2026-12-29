#!/usr/bin/env python3
"""Upload local party_stacks.txt / terrain.txt to the server battle_cache."""
from __future__ import annotations

import sys
import time
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P7 = WARBAND / "CampaignMP_Phase7"

if str(LIT) not in sys.path:
    sys.path.insert(0, str(LIT))
import server_access  # noqa: E402
from launcher_server import load_launcher_server  # noqa: E402
from wor_layout import newest_lua_file  # noqa: E402

# 12.12.2026: slot 0 read LitdumSrc (the single-player module, a stale file
# with the new-game army), so battles used A's starting 60 every time.
SLOT_MODULES = {0: "LitdumSrcA", 1: "LitdumSrcB"}
SLOT_FALLBACK = {0: "LitdumSrc"}


def newest_for_slot(slot: int, filename: str):
    best = None
    for mod in (SLOT_MODULES.get(int(slot), SLOT_MODULES[0]), SLOT_FALLBACK.get(int(slot))):
        p = newest_lua_file(mod, filename) if mod else None
        if p and p.is_file() and (best is None or p.stat().st_mtime > best.stat().st_mtime):
            best = p
    return best
LOG = LIT / "battle_stack_sync.log"
STOP = LIT / "battle_stack_sync_stop.txt"


def log(msg: str) -> None:
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def read_upload_body(slot: int) -> str:
    stacks_path = newest_for_slot(slot, "party_stacks.txt")
    terrain_path = newest_for_slot(slot, "terrain.txt")
    lines: list[str] = []
    if stacks_path and stacks_path.is_file():
        lines.extend(
            ln.strip()
            for ln in stacks_path.read_text(encoding="utf-8", errors="replace").splitlines()
            if ln.strip().startswith("stack=")
        )
    if terrain_path and terrain_path.is_file():
        for ln in terrain_path.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = ln.strip()
            if ln.startswith("terrain="):
                lines.append(ln)
                break
    return "\n".join(lines) + ("\n" if lines else "")


def resolve_slot() -> int:
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        return 1 if int(sys.argv[1]) == 1 else 0
    cfg = load_launcher_server()
    try:
        return 1 if int(cfg.get("player_slot", 0)) == 1 else 0
    except (TypeError, ValueError):
        return 0


def main() -> int:
    if STOP.is_file():
        STOP.unlink()
    slot = resolve_slot()
    log("stack sync slot=%d mod=%s" % (slot, SLOT_MODULES[slot]))
    last_body = ""
    while True:
        if STOP.is_file():
            log("stop requested")
            return 0
        body = read_upload_body(slot)
        if body.strip() and body != last_body:
            if server_access.ask(slot, "/warband/stacks", body.encode("utf-8")) is not None:
                log("uploaded %d bytes" % len(body))
                last_body = body
        time.sleep(2.0)


if __name__ == "__main__":
    raise SystemExit(main())
