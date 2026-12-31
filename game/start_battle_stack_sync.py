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
from wor_layout import newest_lua_file  # noqa: E402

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


def read_upload_body() -> str:
    stacks_path = newest_lua_file(server_access.MODULE, "party_stacks.txt")
    terrain_path = newest_lua_file(server_access.MODULE, "terrain.txt")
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


def main() -> int:
    if STOP.is_file():
        STOP.unlink()
    log("stack sync mod=%s" % server_access.MODULE)
    last_body = ""
    while True:
        if STOP.is_file():
            log("stop requested")
            return 0
        body = read_upload_body()
        if body.strip() and body != last_body:
            if server_access.ask(server_access.client_copy(), "/warband/stacks", body.encode("utf-8")) is not None:
                log("uploaded %d bytes" % len(body))
                last_body = body
        time.sleep(2.0)


if __name__ == "__main__":
    raise SystemExit(main())
