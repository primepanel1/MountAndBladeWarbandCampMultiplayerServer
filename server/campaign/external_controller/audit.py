"""Checks what a player's game says he owns before the server keeps it.

Money, items, soldiers and experience still live in the player's own game,
which sends them every ten seconds (PSAVE). The server cannot know the reason
for every change, but it knows what one step can never be. Such a save is
refused and the player's game is put back to the last good state. Growth that
is only unusual is written down for the server's owner.
"""
from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

OK, FLAG, REJECT = "ok", "flag", "reject"
MAX_BYTES = 64 * 1024
MAX_INT = 2 ** 31 - 1

# One save (about ten seconds) may never add more than this ...
STEP = {"gold": 100_000, "soldiers": 300, "items": 400_000, "attributes": 10, "skills": 15, "proficiencies": 400,
        "experience": 500_000, "soldier_xp": 2_000_000, "stuffed": 0, "renown": 500, "honor": 60, "right_to_rule": 40,
        "relation": 100, "enterprises": 3}
# ... and more than this within WINDOW_SEC is worth a look.
WINDOW = {"gold": 25_000, "soldiers": 120, "items": 100_000, "attributes": 5, "skills": 10, "proficiencies": 200,
          "experience": 100_000, "soldier_xp": 400_000, "renown": 500, "honor": 60, "right_to_rule": 40, "relation": 150,
          "enterprises": 6}
WINDOW_SEC = 600.0
UNIT = {"gold": "gold", "soldiers": "soldiers", "items": "worth of items", "attributes": "attribute points",
        "skills": "skill points", "proficiencies": "weapon skill points", "experience": "experience",
        "soldier_xp": "experience of the soldiers", "stuffed": "item(s) holding more than fits in them",
        "renown": "renown", "honor": "honour", "right_to_rule": "right to rule", "relation": "relation with a place",
        "enterprises": "enterprise(s)"}
OLD_RENOWN = 2500             # a state from before renown was kept (0.13)

# What a new player has, as his game reports it (game/map/player.lua), without
# the place. The server says it, so nobody writes himself a better one. Sixteen
# men cost 32 a week and a week is four minutes: the gold is enough to look
# around, a bigger army has to be earned.
START_GOLD, START_RENOWN, START_MEN = 1000, 0, "46:12/47:4"      # Swadian recruits, militia
START_ITEMS = ("0:625:0:0/1:742:0:0/2:786:0:0/3:163:0:30"        # sword, shield, hunting bow, arrows
               "/4:458:0:0/5:228:0:0/6:191:0:0/8:131:0:0"        # leather cap, jerkin, boots, saddle horse
               "/10:121:0:50/11:110:0:50")                       # bread, smoked fish
_START = "%%s|%%s|%d|%s|%s|-|?|-|%%s|-|0|%d" % (START_GOLD, START_MEN, START_ITEMS, START_RENOWN)
START = _START % ("", "", "")      # he stays where his game put him, as the man he made in the launcher
START_KNOWN = _START % (0, 0, "0:0:0:0:0:4,4,4,4:0:15,15,15,15,15,15")
FULL = 4                      # a large bag holds more than a plain one, but not this many times
LOSS_WAIT_SEC = 60.0          # the game has this long to take the dead off

_NUM = r"-?\d{1,10}"
_LIST = r"(?:-|(?:%s)(?:/(?:%s))*)?"
_CHAR = r"\d+(?::\d{1,10}){4}(?::\d{1,4}(?:,\d{1,4}){0,63}){3}"
_DEED = r"w\d{1,6}|g[a-z_]{1,60},-?\d{1,10}|[ctb]\d{1,4}(?:,\d{1,3}=-?\d{1,10})+"
_ITEM = r"\d{1,3}:\d{1,6}:\d{1,4}:\d{1,6}"
_BOX = r"\d{1,4},\d{1,10},(?:-|%s(?:/%s)*)" % (_ITEM, _ITEM)
S_RELATION, S_ENTERPRISE = "26", "137"     # slots of a town


def _list(token: str) -> str:
    return _LIST % (token, token)


FIELDS = [re.compile(p, re.ASCII) for p in (
    _NUM, _NUM, r"\d{1,10}",                          # x, y, gold
    _list(r"\d{1,6}:\d{1,6}(?::\d{1,6})?"),           # soldiers: troop:n[:wounded]
    _list(_ITEM),                                     # inventory: slot:item:modifier:amount
    _list(r"\d{1,6}"),                                # companions
    r"\?|" + _list(r"\d{1,6}:-?\d{1,6}"),             # relations
    _list(r"\d{1,6}:\d{1,6}"),                        # prisoners
    r"(?:-|%s(?:~%s)*)?" % (_CHAR, _CHAR),            # characters
    _list(r"\d{1,6}:\d{1,10}"),                       # soldier experience
    r"\d{1,10}",                                      # number of the last trade (trade.py)
    r"\d{1,7}",                                       # renown
    r"(?:-|(?:%s)(?:;(?:%s))*)?" % (_DEED, _DEED),    # what he has made of himself (game/map/deeds.lua)
    r"(?:-|%s(?:;%s)*)?" % (_BOX, _BOX),              # his chest and the stores of his enterprises
)]


def load_items(item_kinds: Path) -> Tuple[Dict[int, int], Dict[int, int]]:
    """Base price per item number, and how much of it one holds (arrows,
    meals), from the module's item_kinds1.txt."""
    prices: Dict[int, int] = {}
    amounts: Dict[int, int] = {}
    try:
        lines = item_kinds.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return prices, amounts
    n = 0
    for line in lines[2:]:
        t = line.split()
        if len(t) < 8 or not t[0].startswith("itm_"):
            continue
        try:
            first = 4 + 2 * int(t[3])
            prices[n] = int(t[first + 2])
            if int(t[first + 14]) > 0:
                amounts[n] = int(t[first + 14])
        except (ValueError, IndexError):
            pass
        n += 1
    return prices, amounts


def problem(text: str) -> str:
    """Why this is not a player state at all, or ""."""
    if len(text) > MAX_BYTES:
        return "too long"
    parts = text.split("|")
    if not 4 <= len(parts) <= len(FIELDS):
        return "%d fields" % len(parts)
    for i, (part, rule) in enumerate(zip(parts, FIELDS)):
        if not rule.fullmatch(part):
            return "field %d is not valid: %s" % (i + 1, ascii(part[:300]))
    if int(parts[2]) > MAX_INT or any(int(b.split(",")[1]) > MAX_INT for b in _boxes(parts)):
        return "more gold than there is"
    return ""


def _boxes(parts: List[str]) -> List[str]:
    return [b for b in parts[13].split(";") if "," in b] if len(parts) > 13 else []


def _deeds(text: str) -> Dict[str, object]:
    """Honour, right to rule, his relation with each place, how many enterprises."""
    parts, out = text.split("|"), {"honor": 0, "right_to_rule": 0, "enterprises": 0, "relation": {}}
    for e in parts[12].split(";") if len(parts) > 12 else []:
        head, *row = e.split(",")
        if head in ("gplayer_honor", "gplayer_right_to_rule"):
            out[head[8:]] = int(row[0])
        elif head[:1] == "c":
            slots = dict(s.split("=") for s in row)
            out["relation"][head] = int(slots.get(S_RELATION, 0))
            out["enterprises"] += int(slots.get(S_ENTERPRISE, 0)) > 0
    return out


def soldiers(text: str) -> int:
    parts = text.split("|")
    return sum(int(s.split(":")[1]) for s in parts[3].split("/") if ":" in s) if len(parts) > 3 else 0


def worn(text: str) -> List[int]:
    """What he has on, for a battle: four weapons, head, body, feet, hands, horse; -1 for none."""
    out, parts = [-1] * 9, str(text).split("|")
    for item in parts[4].split("/") if len(parts) > 4 and parts[4] != "-" else ():
        slot, kind = (item.split(":") + ["-1"])[:2]
        if slot.isdigit() and int(slot) < 9:
            out[int(slot)] = int(kind)
    return out


def _renown(text: str) -> int:
    parts = text.split("|")
    return int(parts[11]) if len(parts) > 11 else OLD_RENOWN


def party_skill(text: str, skill: int) -> int:
    """The best level the player or a companion with him has in this skill."""
    parts, best = text.split("|"), 0
    for ch in (parts[8].split("~") if len(parts) > 8 else []):
        f = ch.split(":")
        levels = f[6].split(",") if len(f) > 6 else []
        if len(levels) > skill and levels[skill].isdigit():
            best = max(best, int(levels[skill]))
    return best


def _experience(parts: List[str]) -> Dict[str, int]:
    """troop -> experience of the player and his companions"""
    return {f[0]: int(f[1]) for f in (ch.split(":") for ch in (parts[8].split("~") if len(parts) > 8 else []))
            if len(f) > 1}


def _characters(parts: List[str]) -> Dict[str, Tuple[int, int, int]]:
    out = {}
    for ch in (parts[8].split("~") if len(parts) > 8 and len(parts[8]) > 1 else []):
        f = ch.split(":")
        total = [sum(int(v) for v in f[i].split(",")) for i in (5, 6, 7)]
        out[f[0]] = (total[0] + int(f[2]), total[1] + int(f[3]), total[2] + int(f[4]))
    return out


class Audit:
    """mode "block" refuses the impossible, "log" only writes it down."""

    def __init__(self, mode: str = "block", prices: Optional[Dict[int, int]] = None,
                 amounts: Optional[Dict[int, int]] = None) -> None:
        self.mode = mode if mode in ("block", "log") else "block"
        self.prices, self.amounts = prices or {}, amounts or {}
        self._growth: Dict[int, List[Tuple[float, Dict[str, int]]]] = {}
        self._told: Dict[Tuple[int, str], float] = {}
        self._losses: Dict[int, Tuple[float, int, int]] = {}
        self._allowed: Dict[int, int] = {}       # soldiers a player took out of his garrison

    def _owned(self, text: str) -> Dict[str, int]:
        parts = text.split("|")
        items = stuffed = 0
        boxes = [b.split(",") for b in _boxes(parts)]
        for it in (parts[4].split("/") if len(parts) > 4 else []) + [i for b in boxes for i in b[2].split("/")]:
            f = it.split(":")
            if len(f) == 4:
                kind, amount = int(f[1]), int(f[3])
                holds = self.amounts.get(kind, 0)
                # What is in it beyond a full one counts as more of them.
                items += int(self.prices.get(kind, 0) * (max(1.0, amount / holds) if holds else 1))
                stuffed += bool(holds and amount > holds * FULL)
        xp = parts[9].split("/") if len(parts) > 9 else []
        return {"gold": int(parts[2]) + sum(int(b[1]) for b in boxes), "soldiers": soldiers(text), "items": items, "stuffed": stuffed,
                "soldier_xp": sum(int(s.split(":")[1]) for s in xp if ":" in s)}

    def _grown(self, old: str, new: str) -> Dict[str, int]:
        now, before = self._owned(new), self._owned(old)
        out = {k: v - before[k] for k, v in now.items()}
        # Buying turns gold into items and selling items into gold.
        if out["items"] > 0 > out["gold"]:
            out["items"] = max(0, out["items"] + out["gold"])
        out["renown"] = _renown(new) - _renown(old)
        a, b = _deeds(old), _deeds(new)
        for k in ("honor", "right_to_rule", "enterprises"):
            out[k] = b[k] - a[k]
        out["relation"] = max([v - a["relation"].get(c, 0) for c, v in b["relation"].items()] or [0])
        a, b = _experience(old.split("|")), _experience(new.split("|"))
        out["experience"] = max([b[t] - a[t] for t in b if t in a] or [0])
        a, b = _characters(old.split("|")), _characters(new.split("|"))
        for i, k in enumerate(("attributes", "skills", "proficiencies")):
            out[k] = max([b[t][i] - a[t][i] for t in b if t in a] or [0])
        return out

    def expect_losses(self, slot: int, before: int, dead: int) -> None:
        """This many of the player's soldiers died in a battle on the server,
        or went into a garrison."""
        if dead > 0:
            self._losses[slot] = (time.time(), before, dead)

    def allow_soldiers(self, slot: int, n: int) -> None:
        """The next saves may show this many more: they come from his garrison."""
        self._allowed[slot] = self._allowed.get(slot, 0) + n

    def check(self, slot: int, old: str, new: str) -> Tuple[str, str]:
        """(verdict, reason) for a new state of this player."""
        bad = problem(new)
        if bad:
            return REJECT, bad
        if not old or problem(old):
            old = START_KNOWN
        grown = self._grown(old, new)
        known = min(self._allowed.get(slot, 0), max(grown["soldiers"], 0))
        if known:
            grown["soldiers"] -= known
            self._allowed[slot] -= known
        over = ["%d %s at once" % (grown[k], UNIT[k]) for k, limit in STEP.items() if grown[k] > limit]
        if over:
            return (REJECT if self.mode == "block" else FLAG), ", ".join(over)
        now = time.time()
        found = []
        log = [e for e in self._growth.get(slot, []) if now - e[0] < WINDOW_SEC]
        log.append((now, grown))
        self._growth[slot] = log
        for k, limit in WINDOW.items():
            total = sum(g[k] for _t, g in log)
            if total > limit and now - self._told.get((slot, k), 0.0) > WINDOW_SEC:
                self._told[slot, k] = now
                found.append("%d %s in %d minutes" % (total, UNIT[k], WINDOW_SEC / 60))
        loss = self._losses.get(slot)
        if loss and now - loss[0] >= LOSS_WAIT_SEC:
            del self._losses[slot]
            if loss[2] >= 5 and soldiers(new) >= loss[1]:
                found.append("%d soldiers died in battle or joined a garrison but the army is not smaller" % loss[2])
        return (FLAG, ", ".join(found)) if found else (OK, "")
