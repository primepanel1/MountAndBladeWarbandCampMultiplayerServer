#!/usr/bin/env python3
"""Upload local party_stacks.txt / terrain.txt to the server battle_cache."""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P7 = WARBAND / "CampaignMP_Phase7"

if str(LIT) not in sys.path:
    sys.path.insert(0, str(LIT))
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


def controller_urls(cfg: dict) -> list[str]:
    host = str(cfg.get("controller_host") or "127.0.0.1")
    ports: list[int] = []
    try:
        ports.append(int(cfg.get("controller_port") or 27100))
    except (TypeError, ValueError):
        ports.append(27100)
    for part in str(cfg.get("controller_alt_ports") or "").split(","):
        part = part.strip()
        if part.isdigit():
            p = int(part)
            if p not in ports:
                ports.append(p)
    urls: list[str] = []
    for port in ports:
        urls.append("http://%s:%d/warband/stacks" % (host, port))
        if port == 80:
            urls.insert(0, "http://%s/warband/stacks" % host)
    return urls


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


def post_stacks(url_base: str, slot: int, body: str) -> bool:
    if not body.strip():
        return False
    url = "%s/%d" % (url_base.rstrip("/"), int(slot))
    req = urllib.request.Request(
        url,
        data=body.encode("utf-8"),
        method="POST",
        headers={"Content-Type": "text/plain"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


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
    cfg = load_launcher_server()
    urls = controller_urls(cfg)
    log("stack sync slot=%d mod=%s -> %s" % (slot, SLOT_MODULES[slot], urls[0] if urls else "?"))
    last_body = ""
    while True:
        if STOP.is_file():
            log("stop requested")
            return 0
        body = read_upload_body(slot)
        if body.strip() and body != last_body:
            ok = False
            for url in urls:
                if post_stacks(url, slot, body):
                    ok = True
                    break
            if ok:
                log("uploaded %d bytes" % len(body))
                last_body = body
        time.sleep(2.0)


if __name__ == "__main__":
    raise SystemExit(main())
