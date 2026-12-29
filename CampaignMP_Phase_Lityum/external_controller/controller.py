#!/usr/bin/env python3
"""Litdum A/B HTTP controller. Reuses Phase 7 protocol, does not edit Phase 7 sources.

Accept runs CampaignMP_Phase_Lityum/join_battle.py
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
    """After a fight against a world party: its dead go to the world host
    (PVA), which applies them to the real party; every player gets his share
    of the enemy's dead and wounded, by the soldiers he brought (PVM). The
    players' own dead are applied by their battle bridges as after a duel."""
    cache = p7c.battle_cache_dir()
    fight = p7c.battle.load(cache)
    if not fight or not fight.get("npc"):
        return
    npc = fight["npc"]
    try:
        text = (cache / "battle_result.txt").read_text(encoding="utf-8", errors="replace")
        if (cache / "battle_result.txt").stat().st_mtime < (cache / p7c.battle.FILE_NAME).stat().st_mtime:
            text = ""  # an earlier battle's
    except OSError:
        text = ""
    if not text:
        p7c.log_err("PvE battle ended without a result: nothing applied to %s %s" % (npc["kind"], npc["id"]))
        return
    if p7c.LINK is None:
        return
    fmt = p7c.battle.fmt
    out = p7c.battle.pve_outcome(fight, text)
    # A captured lord goes to the player who started the battle.
    p7c.LINK.send_event(2, "PVA", "%s|%s|%s|%d|%d|%s|%d" % (
        npc["kind"], npc["id"], fmt(out["dead"]), out["won"], out["left"], fmt(out["wounded"]), fight["sides"][0][0]))
    for slot, share in out["shares"].items():
        p7c.LINK.send_event(slot, "PVM", "%d|%s|%d|%s|%s|%s|%d|%d" % (
            out["won"], fmt(share["dead"]), out["left"], fmt(share["wounded"]),
            npc["kind"], npc["id"], p7c.battle.count(out["dead"]), share["percent"]))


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
        try:
            p7c.note_battle_losses()
            pve_done()
        except Exception as exc:  # the next battle must still be able to start
            p7c.log_err("PvE result failed: %r" % exc)
        schedule_battle_relaunch._started = False  # type: ignore[attr-defined]
        p7c.end_battle()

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
