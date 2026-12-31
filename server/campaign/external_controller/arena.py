"""A tournament that players fight together.

Who enters it in the town's menu waits a moment for others in the same town.
Then they fight on one team on a battle server, with the arena's blunt arms,
round after round against the other fighters. Nobody loses soldiers. The
prize is the game's own, for each of them.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Callable, Dict, List

from protocol import PLAYER_SLOTS

TOWNS = range(22, 44)
WAIT_SEC = 60.0
NEAR = 3.0                   # map units: in the same town
ROUNDS = (8, 5, 3)           # fighters in each team
MOST = ROUNDS[0]             # players: an arena has eight places for a team
# trp_regular_fighter, veteran, champion, sword sister, hired blade, mercenary swordsman
FIGHTERS = ((11, 12, 33), (12, 33, 142), (13, 34, 142))


def scene(town: int) -> str:
    return "town_%d_arena" % (town - TOWNS.start + 1)


def rounds(players: int) -> List[list]:
    """[[team, troop, number], ...] of every round, beside the players."""
    out = []
    for size, troops in zip(ROUNDS, FIGHTERS):
        size = max(size, players)
        rows = []
        for team, n in ((0, size - players), (1, size)):
            for i, troop in enumerate(troops):
                k = n // len(troops) + (i < n % len(troops))
                if k:
                    rows.append([team, troop, k])
        out.append(rows)
    return out


class Arena:
    """ARENA "enter|<town>" or "leave" from a player.
    To the players: "open|town|name|seconds" (somebody waits there),
    "in|town|name|name|...|seconds", "alone|town" (nobody came),
    "over|town|1 won, 0 lost|rounds won"."""

    def __init__(self, hub, towns, name_of: Callable[[int], str], place_of: Callable[[int], tuple],
                 busy: Callable[[int], bool], begin: Callable[[int, list], str]) -> None:
        self.hub, self.towns, self.name_of, self.place_of = hub, towns, name_of, place_of
        self.busy, self.begin = busy, begin
        self._lock = threading.RLock()
        self.waiting: Dict[int, dict] = {}       # town -> {"slots", "until", "at": where the first one stood}
        hub.on_event("ARENA", self._event)
        hub.tickers.append(self.tick)

    def _say(self, slot: int, text: str) -> None:
        self.hub.send_event(slot, "MSG", "[WoR] " + text)

    def _event(self, slot: int, _kind: str, data: str) -> None:
        m = re.fullmatch(r"enter\|(\d{1,3})|leave", data, re.ASCII)
        if slot not in PLAYER_SLOTS or not m:
            return
        with self._lock:
            self._leave(slot)
            if not m[1]:
                return
            town = int(m[1])
            why = self._why_not(slot, town)
            if why:
                self._say(slot, why)
                return
            w = self.waiting.get(town)
            if w is None:
                w = self.waiting[town] = {"slots": [], "until": time.time() + WAIT_SEC, "at": self.place_of(slot)}
                for p in PLAYER_SLOTS:
                    if p != slot and self.hub.link_up(p) and not self.towns.has_played(p, town):
                        self.hub.send_event(p, "ARENA", "open|%d|%s|%d" % (town, self.name_of(slot), WAIT_SEC))
            w["slots"].append(slot)
            left = max(1, round(w["until"] - time.time()))
            for p in w["slots"]:
                self.hub.send_event(p, "ARENA", "in|%d|%s|%d" % (
                    town, ", ".join(self.name_of(s) for s in w["slots"]), left))

    def _leave(self, slot: int) -> None:
        for town, w in list(self.waiting.items()):
            if slot in w["slots"]:
                w["slots"].remove(slot)
                if not w["slots"]:
                    del self.waiting[town]

    def _why_not(self, slot: int, town: int) -> str:
        if town not in TOWNS or not self.towns.tournament(town):
            return "There is no tournament here."
        if self.towns.has_played(slot, town):
            return "You have already been in this tournament."
        if self.busy(slot):
            return "You are busy."
        if self.place_of(slot) is None:
            return "The server does not know where you are yet. Try again in a moment."
        w = self.waiting.get(town)
        if w and not self._near(slot, w):
            return "You are too far away."
        if w and len(w["slots"]) >= MOST:
            return "This tournament is full."
        return ""

    def _near(self, slot: int, w: dict) -> bool:
        a, b = self.place_of(slot), w["at"]
        return bool(a and b and (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 <= NEAR ** 2)

    def tick(self) -> None:
        with self._lock:
            for town, w in list(self.waiting.items()):
                for slot in list(w["slots"]):
                    if (not self.hub.link_up(slot) or self.busy(slot) or self.towns.has_played(slot, town)
                            or not self._near(slot, w)):
                        self._leave(slot)
                        self._say(slot, "You no longer wait for the tournament.")
                if town not in self.waiting:
                    continue
                others = [p for p in PLAYER_SLOTS if p not in w["slots"] and self.hub.link_up(p) and not self.busy(p)
                          and not self.towns.has_played(p, town) and self._near(p, w)]
                if time.time() < w["until"] and len(w["slots"]) < MOST and (others or len(w["slots"]) < 2):
                    continue                     # somebody may still come
                del self.waiting[town]
                if len(w["slots"]) < 2:
                    self.hub.send_event(w["slots"][0], "ARENA", "alone|%d" % town)
                    continue
                why = self.begin(town, w["slots"])
                for slot in w["slots"]:
                    if why:
                        self._say(slot, why)
                    else:
                        self.towns.play(slot, town)

    def over(self, town: int, slots: List[int], result: dict | None) -> None:
        """result: battle.parse_result, None when the fight broke down."""
        for slot in slots:
            if result is None:
                self.towns.play(slot, town, False)
                self._say(slot, "The tournament was broken off. You can enter it again.")
            else:
                self.hub.send_event(slot, "ARENA", "over|%d|%d|%d" % (
                    town, result["winner"] == "A", result.get("rounds", 0)))
