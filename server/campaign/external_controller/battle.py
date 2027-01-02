"""One battle: who fights on which side, with which army, and who gets what.

Side 0 is team 0 on the battle server ("A" in its result), side 1 is team 1.
A side has players and, against a world party, that party's army (owner -1).
The controller keeps every running battle in WORLD.fights and writes it to
battle.json, which join_battle.py, the status page and the battle end read.
"""
from __future__ import annotations

import json
import random
import secrets
import time
from pathlib import Path
from typing import Dict, List, Tuple

from protocol import BATTLE_PLAYERS, letter

FILE_NAME = "battle.json"
WHERE_NAME = "where.json"      # address and port, when the battle is not on this PC (panel_battle.py)
IDLE, CHALLENGED, GATHERING, ACCEPTED = "idle", "challenged", "gathering", "accepted"
NOW_NAME = "battle_now.txt"    # the battle server's Lua: how the battle would end now
LEFT_SEC = 75.0                # a game that was lost needs about 30 s to be back; the Lua waits 45
NOBODY_SEC = 300.0             # and this long for the first player to come at all
NPC_OWNER = -1
SKILL_SURGERY, SURGERY_PERCENT = 10, 4      # per point, as the skill's text in the game says
Stacks = List[Tuple[int, int]]


def idle() -> Dict[str, object]:
    return {"state": IDLE, "battle_id": 0, "sides": [[], []], "npc": None, "armies": {}}


def new(state: str, battle_id: int, side0: List[int], side1: List[int], npc: dict | None = None) -> Dict[str, object]:
    """npc: {"kind", "id", "stacks"} of the world party on side 1, or None."""
    return {"state": state, "battle_id": int(battle_id), "sides": [list(side0), list(side1)],
            "npc": npc, "armies": {}, "server": 0, "made": time.time()}


def players(fight: dict) -> List[int]:
    return [int(s) for side in fight["sides"] for s in side]


def room(fight: dict, slot: int) -> bool:
    """Is there a place for this player? Until the battle begins, everybody who
    was asked and has not said no has one."""
    others = set(players(fight))
    if fight["state"] == GATHERING:
        others.update(int(s) for s, answer in fight.get("invited", {}).items() if answer is not False)
    return len(others - {int(slot)}) < BATTLE_PLAYERS


def fair(friends: List[int], others: List[int]) -> Tuple[List[int], List[int]]:
    """Who of them fits into one battle beside the player who began it. Each
    side may fill half of it, and what the other side leaves free."""
    half = BATTLE_PLAYERS // 2
    ours = max(half, BATTLE_PLAYERS - len(others)) - 1
    return friends[:ours], others[:max(half, BATTLE_PLAYERS - 1 - len(friends))]


def teams(fight: dict) -> Dict[str, int]:
    return {str(s): team for team, side in enumerate(fight["sides"]) for s in side}


def give_name(fight: dict, slot: int) -> None:
    """The name this player has to join the battle server with. It is told to
    nobody else, so another participant cannot come in his place."""
    fight.setdefault("names", {})[str(slot)] = "Player%sx%s" % (letter(slot).upper(), secrets.token_hex(6))


def name(fight: dict, slot: int) -> str:
    return (fight.get("names") or {}).get(str(slot)) or "Player" + letter(slot).upper()


def parse_stacks(text: str) -> Stacks:
    """"troop:n[:wounded]/..." -> healthy soldiers per troop."""
    out: Stacks = []
    for part in str(text).split("/"):
        bits = part.split(":")
        if len(bits) < 2 or not all(b.isdigit() for b in bits[:3]):
            continue
        n = int(bits[1]) - (int(bits[2]) if len(bits) > 2 else 0)
        if int(bits[0]) > 0 and n > 0:
            out.append((int(bits[0]), n))
    return out


def count(stacks) -> int:
    return sum(int(n) for _t, n in stacks)


def save(cache: Path, fight: dict) -> None:
    tmp = cache / (FILE_NAME + ".tmp")
    tmp.write_text(json.dumps(fight), encoding="utf-8")
    tmp.replace(cache / FILE_NAME)


def gear_row(slot: int, worn: List[int]) -> str:
    return "gear=%d,%s\n" % (int(slot), ",".join(map(str, worn)))


def save_helper(cache: Path, fight: dict, slot: int, army: Stacks, worn: List[int] | None = None) -> None:
    """A player who joins team 0 of a battle that has begun. The battle daemon
    hands this over to the battle server (start_battle_daemon.py)."""
    path = cache / ("helper_%d_%d.txt" % (fight["battle_id"], slot))
    tmp = path.with_suffix(".tmp")
    tmp.write_text("human=%d,0,%s\n" % (slot, name(fight, slot)) + (gear_row(slot, worn) if worn else "")
                   + "".join("army=%d,0,%d,%d\n" % (slot, t, n) for t, n in army), encoding="ascii")
    tmp.replace(path)


def load(cache: Path) -> dict | None:
    """The battle that runs now, or the last one."""
    try:
        return json.loads((cache / FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def army_rows(fight: dict) -> List[Tuple[int, int, int, int]]:
    """(owner, team, troop, n) of every army in the battle."""
    rows = [(s, team, int(t), int(n)) for team, side in enumerate(fight["sides"]) for s in side
            for t, n in fight["armies"].get(str(s), [])]
    if fight.get("npc"):
        rows += [(NPC_OWNER, 1, int(t), int(n)) for t, n in fight["npc"]["stacks"]]
    return rows


def parse_result(text: str) -> dict:
    """The battle server's result: {"winner", "armies": {owner: {troop:
    [alive, dead, wounded]}}}; wounded are part of alive."""
    out: dict = {"winner": "draw", "armies": {}}
    for line in text.splitlines():
        key, _, val = line.strip().partition("=")
        if key == "winner":
            out["winner"] = val
        elif key == "rounds" and val.isdigit():      # a tournament: how many the players won
            out["rounds"] = int(val)
        elif key == "army":  # owner,team,troop,spawned,alive,dead,wounded
            try:
                owner, _team, troop, _spawned, alive, dead, wounded = (int(v) for v in val.split(","))
            except ValueError:
                continue
            row = out["armies"].setdefault(owner, {}).setdefault(troop, [0, 0, 0])
            for i, v in enumerate((alive, dead, wounded)):
                row[i] += v
    return out


class Watch:
    """Has everybody left the battle? An empty battle server stands still, and
    the Lua that would end the battle with it. But while somebody is there it
    writes every few seconds how the battle would end (NOW_NAME), so when that
    has not moved for a while, it is the result."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.text, self.at = clock, "", clock()

    def look(self, text: str | None) -> str | None:
        """The newest NOW_NAME -> None while the battle goes on, its result
        once it is abandoned, "" if nobody ever came."""
        text, now = (text or "").strip(), self.clock()
        if text and text != self.text:
            self.text, self.at = text, now
        if now - self.at < (LEFT_SEC if self.text else NOBODY_SEC):
            return None
        return "".join(line + "\n" for line in self.text.splitlines() if not line.startswith("tick="))


def surgery(fight: dict, text: str) -> str:
    """The result with the dead the players' surgeons saved as wounded. The
    battle server knows no skills. Several readers ask for the same result, so
    the dice are bound to the battle: each of them sees the same men saved."""
    skills = fight.get("surgery") or {}
    if not any(skills.values()):
        return text
    dice = random.Random("%s %s" % (fight["battle_id"], fight.get("password", "")))
    out = []
    for line in text.splitlines():
        try:
            key, _, val = line.strip().partition("=")
            owner, team, troop, spawned, alive, dead, wounded = (int(v) for v in val.split(",")) if key == "army" else ()
        except ValueError:
            out.append(line)
            continue
        chance = SURGERY_PERCENT * int(skills.get(str(owner), 0))
        saved = sum(dice.randrange(100) < chance for _ in range(dead))
        out.append("army=%d,%d,%d,%d,%d,%d,%d" % (owner, team, troop, spawned, alive + saved, dead - saved, wounded + saved))
    return "\n".join(out) + "\n"


def fmt(stacks: Stacks) -> str:
    return "/".join("%d:%d" % s for s in stacks if s[1] > 0)


def split(stacks: Stacks, weights: Dict[int, int]) -> Dict[int, Stacks]:
    """Hand every soldier in stacks to one player, by weight. Nothing is lost
    or doubled: each one goes to whoever is furthest below his share."""
    total = sum(weights.values())
    if total <= 0:
        weights, total = {k: 1 for k in weights}, len(weights)
    got = {k: 0 for k in weights}
    out: Dict[int, Dict[int, int]] = {k: {} for k in weights}
    given = 0
    for troop, n in stacks:
        for _ in range(n):
            given += 1
            who = max(weights, key=lambda k: (weights[k] * given / total - got[k], weights[k], -k))
            got[who] += 1
            out[who][troop] = out[who].get(troop, 0) + 1
    return {k: list(v.items()) for k, v in out.items()}


def pve_outcome(fight: dict, text: str) -> dict:
    """What a finished fight against a world party means for everyone.
    won: 1 the players won, 0 they lost, 2 undecided (time ran out)."""
    res = parse_result(text)
    npc = res["armies"].get(NPC_OWNER, {})
    dead = [(t, r[1]) for t, r in npc.items() if r[1] > 0]
    wounded = [(t, r[2]) for t, r in npc.items() if r[2] > 0]
    # Who wanted to help but came when it was over has no part in it.
    missed = [s for s in fight.get("late", []) if int(s) not in res["armies"]]
    weights = {int(s): count(fight["armies"].get(str(s), [])) for s in fight["sides"][0] if s not in missed}
    total = sum(weights.values()) or 1
    dead_of, wounded_of = split(dead, weights), split(wounded, weights)
    return {
        "won": {"A": 1, "B": 0}.get(res["winner"], 2),
        "dead": dead, "wounded": wounded,
        "left": sum(r[0] - r[2] for r in npc.values()),
        "shares": {s: {"dead": dead_of[s], "wounded": wounded_of[s], "percent": round(100 * w / total),
                       "army": fight["armies"].get(str(s), []),
                       "friends": [st for o in weights if o != s for st in fight["armies"].get(str(o), [])]}
                   for s, w in weights.items()},
    }
