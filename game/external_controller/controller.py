#!/usr/bin/env python3
"""Litdum A/B HTTP controller. Reuses Phase 7 protocol, does not edit Phase 7 sources.

A battle runs game/join_battle.py.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIT = HERE.parent
WARBAND = LIT.parent
P7 = WARBAND / "server/campaign"
P7_CTRL = P7 / "external_controller"

if str(P7_CTRL) not in sys.path:
    sys.path.insert(0, str(P7_CTRL))
if str(P7) not in sys.path:
    sys.path.insert(0, str(P7))

import controller as p7c  # noqa: E402

p7c.MODULE_DIRS = (LIT / "runtime" / "Modules" / "LitdumSrcA",)
p7c.BATTLE_CACHE_DIR = LIT / "runtime" / "battle_cache"


def pve_done(fight: dict) -> None:
    """After a fight against a world party: its dead go to the world host
    (PVA), which applies them to the real party; every player gets his share
    of the enemy's dead and wounded, by the soldiers he brought (PVM). The
    players' own dead are off their records already (toll.py)."""
    if fight.get("tournament"):
        p7c.tournament_over(fight)
    if not fight.get("npc"):
        return
    npc = fight["npc"]
    text, _at = p7c.fight_result(fight)
    if not text:
        p7c.log_err("PvE battle ended without a result: nothing applied to %s %s" % (npc["kind"], npc["id"]))
        return
    if p7c.LINK is None:
        return
    fmt = p7c.battle.fmt
    out = p7c.battle.pve_outcome(fight, text)
    # A captured lord goes to the player who started the battle.
    p7c.LINK.send_event(p7c.HOST_SLOT, "PVA", "%s|%s|%s|%d|%d|%s|%d" % (
        npc["kind"], npc["id"], fmt(out["dead"]), out["won"], out["left"], fmt(out["wounded"]), fight["sides"][0][0]))
    if npc["kind"] == "C":
        p7c.SIEGES.assault_over(int(npc["id"]), out["won"] if out["won"] != 1 or not out["left"] else 2,
                                *fight["sides"])
    for slot in fight.get("late", []):
        if slot not in out["shares"]:
            p7c.LINK.send_event(slot, "MSG", "[WoR] The battle was over before you arrived.")
    for slot, share in out["shares"].items():
        p7c.LINK.send_event(slot, "PVM", "%d|%s|%d|%s|%s|%s|%d|%d|%s|%s|%s" % (
            out["won"], fmt(share["dead"]), out["left"], fmt(share["wounded"]),
            npc["kind"], npc["id"], p7c.battle.count(out["dead"]), share["percent"],
            fmt(npc["stacks"]), fmt(share["army"]), fmt(share["friends"])))
        if out["won"] == 0:
            p7c.TOLLS.beat(slot, npc["kind"], npc["id"])


def schedule_battle_relaunch(fight: dict) -> None:
    threading.Thread(target=p7c.run_battle, args=(fight, LIT / "join_battle.py", pve_done), daemon=True).start()


p7c.schedule_battle_relaunch = schedule_battle_relaunch


if __name__ == "__main__":
    _root = WARBAND / "launcher"
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))
    try:
        from console_banner import print_banner

        print_banner("server")
    except Exception:
        pass
    raise SystemExit(p7c.main())
