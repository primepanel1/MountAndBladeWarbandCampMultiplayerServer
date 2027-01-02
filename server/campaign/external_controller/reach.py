"""Is a player really where he says he does something?

The games show what is close by and only offer that. A changed game could ask
for anything, so the server looks at its own tables: an attack needs a party
the player has just met, a town server needs a town he stands in front of.
Where a player is, his own game reports. The server follows him there, but no
faster than a party can ride (Walks): a game that says he is suddenly somewhere
else gains nothing by it.
"""
from __future__ import annotations

import math
import re
import threading
import time
from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

import siege
from protocol import PLAYER_SLOTS, fixed_to_map

MEET_RANGE = 10.0            # map units
MEET_SEC = 180.0             # the talk before a fight takes a while, and the world goes on
LOOK_SEC = 1.0
TOWN_RANGE = 10.0
SCENE = re.compile(r"(town|castle|village)_(\d{1,3})(?:_\w+)?", re.ASCII)
FIRST = {"town": siege.TOWNS, "castle": siege.CASTLES, "village": siege.VILLAGES}
Place = Tuple[float, float]


def near(a, b, distance: float) -> bool:
    return a is not None and b is not None and (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 <= distance ** 2


class Walks:
    """Where each player is, as far as the server believes his game."""

    SPEED = 2.5          # map units a second; the fastest party ever seen made 1.2
    SPARE = 12.0         # so much at once: a push to the shore, a report that came late
    SILENT_SEC = 30.0    # without a report he may have gone on for that long, not more
    SETTLE_SEC = 10.0    # a game that starts stands at the world's start for a moment
    NEW_SEC = 120.0      # a new player is put on the map by his game

    def __init__(self, saved: Callable[[int], Optional[Place]], clock: Callable[[], float] = time.monotonic) -> None:
        self.saved, self.clock = saved, clock
        self._walks: Dict[int, dict] = {}

    def start(self, slot: int) -> None:
        """His game has (re)started and is given the place of his last save."""
        now, at = self.clock(), self.saved(slot)
        self._walks[slot] = {"at": at, "when": now, "spare": self.SPARE, "told": False,
                             "settled": now + self.SETTLE_SEC, "free": 0.0 if at else now + self.NEW_SEC}

    def step(self, slot: int, said: Place) -> Tuple[Place, float]:
        """(where he is, how far off his game is: once for each jump, else 0)"""
        if slot not in self._walks:          # the server has just started
            self.start(slot)
        w, now = self._walks[slot], self.clock()
        gone = self.SPEED * min(now - w["when"], self.SILENT_SEC)
        w["when"], w["spare"] = now, min(w["spare"] + gone, max(self.SPARE, gone))
        if w["at"] is None or now < w["free"]:
            w["at"] = said
            return said, 0.0
        x, y = w["at"]
        far = math.hypot(said[0] - x, said[1] - y)
        if far <= w["spare"]:
            w["at"], w["told"] = said, False
            w["spare"] -= far
            return said, 0.0
        if now < w["settled"]:
            return w["at"], 0.0
        share, w["spare"] = w["spare"] / far, 0.0
        w["at"] = (x + (said[0] - x) * share, y + (said[1] - y) * share)
        news, w["told"] = 0.0 if w["told"] else far, True
        return w["at"], news


class Encounters:
    """Which world parties each player has met. One meeting is good for one
    attack; as long as the party stays close, the next look renews it."""

    def __init__(self, hub, place_of: Callable[[int], tuple]) -> None:
        self.hub, self.place_of = hub, place_of
        self._lock = threading.Lock()
        self._met: Dict[Tuple[int, str, int], float] = {}
        self._parsed: Dict[str, tuple] = {}
        self._looked = 0.0
        hub.tickers.append(self.tick)
        hub.pve_rules["L"] = lambda slot, party, _send=False: self.why_not(slot, "L", party)
        hub.pve_rules["Q"] = lambda slot, party, _send=False: self.why_not(slot, "Q", party)

    def _places(self, kind: str) -> Dict[int, Place]:
        """Where the lords (L) or the other parties (Q) are."""
        tag, at = ("NP", 1) if kind == "L" else ("NQ", 4)
        table = str(self.hub.npc_tables[tag]["table"])
        if self._parsed.get(kind, (None,))[0] != table:
            out = {}
            for row in table.split(";"):
                f = row.split(",", at + 2)
                try:
                    out[int(f[0])] = fixed_to_map(int(f[at]), int(f[at + 1]))
                except (ValueError, IndexError):
                    continue
            self._parsed[kind] = (table, out)
        return self._parsed[kind][1]

    def tick(self) -> None:
        now = time.time()
        with self._lock:
            if now - self._looked < LOOK_SEC:
                return
            self._looked = now
            self._met = {k: t for k, t in self._met.items() if now - t < MEET_SEC}
            players = [(s, self.place_of(s)) for s in PLAYER_SLOTS if self.hub.link_up(s)]
            for kind in "LQ" if players else "":
                for party, at in self._places(kind).items():
                    for slot, mine in players:
                        if near(mine, at, MEET_RANGE):
                            self._met[slot, kind, party] = now

    def why_not(self, slot: int, kind: str, party: int) -> str:
        with self._lock:
            at = self._places(kind).get(party)
            if at is None:
                self._met.pop((slot, kind, party), None)
                return "they are gone"
            met = self._met.pop((slot, kind, party), 0.0)
            if time.time() - met < MEET_SEC or near(self.place_of(slot), at, MEET_RANGE):
                return ""
            return "they are too far away"


def load_centers(parties: Path) -> Dict[int, Place]:
    """Party number -> place on the map, from the module's parties.txt."""
    out: Dict[int, Place] = {}
    try:
        lines = parties.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for line in lines:
        f = line.split()
        if len(f) > 17 and f[0] == "1" and re.match(r"p_(town|castle|village)_\d", f[3]):
            try:
                out[int(f[1])] = (float(f[14]), float(f[15]))
            except ValueError:
                continue
    return out


class Doors:
    """Who may have which town server opened."""

    def __init__(self, place_of: Callable[[int], tuple], centers: Dict[int, Place], always=()) -> None:
        self.place_of, self.centers, self.always = place_of, centers, set(always)
        self._lock = threading.Lock()
        self.inside: Dict[int, str] = {}     # player -> the scene he asked for last
        self._asking: set = set()

    def why_not(self, slot: int, scene: str) -> str:
        if scene in self.always:             # open all the time anyway
            return ""
        m = SCENE.fullmatch(scene)
        center = FIRST[m[1]].start + int(m[2]) - 1 if m else -1
        if not m or center not in FIRST[m[1]]:
            return "there is no such place"
        if self.centers and not near(self.place_of(slot), self.centers.get(center), TOWN_RANGE):
            return "you are not there"
        return ""

    def begin(self, slot: int) -> bool:
        """One request of a player at a time: it may take a minute."""
        with self._lock:
            if slot in self._asking:
                return False
            self._asking.add(slot)
            return True

    def end(self, slot: int, scene: str = "") -> None:
        with self._lock:
            self._asking.discard(slot)
            if scene:
                self.inside[slot] = scene

    def in_use(self, here: Callable[[int], bool]) -> list:
        with self._lock:
            return sorted({scene for slot, scene in self.inside.items() if here(slot)})
