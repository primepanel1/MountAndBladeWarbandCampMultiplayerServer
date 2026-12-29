#!/usr/bin/env python3
"""Litdum A/B HTTP controller. Reuses Phase 7 protocol, does not edit Phase 7 sources.

Patches LitdumSrcA/B poll URLs. Accept runs CampaignMP_Phase_Lityum/join_battle.py
then LitdumBattle (A7+B7 Native Phase 8 stays).
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIT = HERE.parent
WARBAND = LIT.parent
P7 = WARBAND / "CampaignMP_Phase7"
P7_CTRL = P7 / "external_controller"

if str(P7_CTRL) not in sys.path:
    sys.path.insert(0, str(P7_CTRL))
if str(P7) not in sys.path:
    sys.path.insert(0, str(P7))

import controller as p7c  # noqa: E402

p7c.MODULE_DIRS = (
    LIT / "runtime" / "Modules" / "LitdumSrcA",
    LIT / "runtime" / "Modules" / "LitdumSrcB",
)
p7c.BATTLE_CACHE_DIR = LIT / "runtime" / "battle_cache"


def pve_done() -> None:
    """After a PvE battle: the world party's dead go to the world host (PVA),
    which applies them to the real party; the player's own are applied by his
    battle bridge as after a duel."""
    cache = p7c.battle_cache_dir()
    pve_path = cache / p7c.PVE_FILE_NAME
    if not pve_path.is_file():
        return
    meta = {}
    for ln in pve_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in ln and not ln.startswith("stack="):
            k, v = ln.split("=", 1)
            meta[k.strip()] = v.strip()
    result_path = cache / "battle_result.txt"
    text = ""
    try:
        if result_path.is_file() and result_path.stat().st_mtime >= pve_path.stat().st_mtime:
            text = result_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    slot = int(meta.get("slot", "0"))
    npc_side = "b" if slot == p7c.SLOT_A else "a"
    dead, wounded, alive = [], [], 0
    winner = ""
    for ln in text.splitlines():
        ln = ln.strip()
        if ln.startswith("winner="):
            winner = ln[7:]
        elif ln.startswith(npc_side + "_stack="):
            parts = ln.split("=", 1)[1].split(",")
            if len(parts) >= 4:
                # field 5 (wounded, 12.12.2026): down but not dead; they are
                # not "left standing" and go prisoner to a winning player.
                wnd = int(parts[4]) if len(parts) >= 5 else 0
                alive += int(parts[2]) - wnd
                if int(parts[3]) > 0:
                    dead.append("%s:%s" % (parts[0], parts[3]))
                if wnd > 0:
                    wounded.append("%s:%d" % (parts[0], wnd))
    player_won = 1 if winner == ("A" if slot == p7c.SLOT_A else "B") else 0
    if not text:
        p7c.log_err("PvE battle ended without a result: nothing applied to %s %s" % (meta.get("kind"), meta.get("id")))
    elif p7c.LINK is not None:
        p7c.LINK.send_event(2, "PVA", "%s|%s|%s|%d|%d|%s|%d" % (
            meta.get("kind", "?"), meta.get("id", "0"), "/".join(dead), player_won, alive, "/".join(wounded), slot))
        p7c.LINK.send_event(slot, "PVM", "%d|%s|%d|%s" % (player_won, "/".join(dead), alive, "/".join(wounded)))
    try:
        pve_path.unlink()
    except OSError:
        pass


def schedule_battle_relaunch() -> None:
    global _started
    if getattr(schedule_battle_relaunch, "_started", False):
        p7c.log("battle relaunch already started")
        return
    schedule_battle_relaunch._started = True  # type: ignore[attr-defined]

    def run() -> None:
        time.sleep(2.5)
        script = LIT / "join_battle.py"
        p7c.log("Accept: hide Litdum campaign, start LitdumBattle")
        rc = __import__("subprocess").call([sys.executable, str(script)], cwd=str(LIT))
        if rc:
            p7c.log_err("join_battle.py exited %s" % rc)
        else:
            p7c.log_ok("LitdumBattle finished, campaign restored")
        pve_done()
        with p7c.WORLD._lock:
            p7c.WORLD.fight = {"state": "idle", "attacker": -1, "defender": -1, "battle_id": 0}
            p7c.WORLD.active_battle_id = 0
        schedule_battle_relaunch._started = False  # type: ignore[attr-defined]
        # Battle over: a still-open invite/wait menu is dead now (Lua closes it).
        p7c.send_duel_events([(p7c.SLOT_A, "closed"), (p7c.SLOT_B, "closed")])

    threading.Thread(target=run, daemon=True).start()


p7c.schedule_battle_relaunch = schedule_battle_relaunch


if __name__ == "__main__":
    _root = WARBAND / "LAUNCHER_PRIME"
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))
    try:
        from console_banner import print_banner

        print_banner("server")
    except Exception:
        pass
    raise SystemExit(p7c.main())
