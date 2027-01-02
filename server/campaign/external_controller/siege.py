"""Sieges the players lead, and the castles and towns they own.

A siege is a camp of players in front of a walled center. It needs some hours
of preparation, then anyone of the camp can order the assault (PVE "mode|C|
center"); the garrison comes from the world host, which also takes its dead
off and hands the place over when nobody is left (event TOOK). Other players
may go into the castle and defend it.

What belongs to a place is kept here too, so that it is the same in every game:
its buildings and the recruits who are on their way to its garrison. The owner
orders them in his game's own menus; the server takes the price.

The world host simulates the kingdoms, so it is told about every siege: its
lords come to help, the food runs out, and it reports what ends a siege there.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Tuple

import battle
import trade
from protocol import HOST_SLOT, PLAYER_SLOTS

KEY = "sieges"               # its row in the world table of the database
TOWNS = range(22, 44)        # party numbers: p_town_1 .. p_town_22
CASTLES = range(44, 92)      # p_castle_1 .. p_castle_48
VILLAGES = range(92, 202)
LANDS_FACTIONS = range(37, 42)   # fac_rp_lands and fac_rp_kingdom_1 .. 4: what players own
# An hour of the world takes about one and a half seconds.
PREPARE_HOURS = 48           # ladders
AGAIN_HOURS = 24             # after an assault that did not take the place
CAMP_RANGE = 6.0             # map units from where the siege began
GONE_SEC = 20.0              # away from the camp this long: he has left it
OFFLINE_SEC = 300.0
MIN_ARMY = 6
RELIEF_HOURS = 36            # a stronger army of the defenders breaks the camp after this
GARRISON_SEC = 20.0          # until the world's table shows a changed garrison
RECRUIT_HOURS = 72           # until the recruiter is back
RECRUITS = {15: 46, 16: 60, 17: 74, 18: 84, 19: 97, 20: 110}      # kingdom -> trp_swadian_recruit and so on
RECRUIT_NUMBERS = (5, 10, 20, 30, 40, 50)
RECRUIT_PRICE, RECRUITER_PRICE = 20, 10
RECRUITERS = (2, 4)          # of a castle and of a town at the same time
TRAINED, TRAIN_HOURS = 9, 20     # the constable: so many soldiers, and not again before
# Price without an engineer, by the slot of the building (script get_improvement_details).
MANOR, MILL, WATCH_TOWER, SCHOOL, MESSENGER_POST, PRISON_TOWER = range(130, 136)
BUILDINGS = {MANOR: 8000, MILL: 6000, WATCH_TOWER: 5000, SCHOOL: 9000, MESSENGER_POST: 4000, PRISON_TOWER: 7000}
NO_LADDERS = (30, 53, 54, 78, 79)    # town 9, castles 10, 11, 35 and 36: no ladder leads up their walls


# Where the campaign has a siege tower, by the kind of its scene prop
# (spr_belfry_a, spr_belfry_b). Not where the attackers begin inside.
TOWERS = {699: (34, 37, 44, 47, 49, 50, 51, 56, 59, 67, 72, 73, 77, 81, 85, 86),
          700: (24, 40, 45, 52, 61, 64, 65, 68, 70, 74, 75, 83, 84, 89)}


def tower(center: int) -> int:
    """The siege tower of this place, 0 for none."""
    return next((prop for prop, places in TOWERS.items() if center in places), 0)


def walled(center: int) -> bool:
    return center in TOWNS or center in CASTLES


def can_have(center: int) -> Tuple[int, ...]:
    """The buildings the game's own menu offers for this place."""
    if center in VILLAGES:
        return MANOR, MILL, WATCH_TOWER, SCHOOL, MESSENGER_POST
    return (MESSENGER_POST, PRISON_TOWER) if center in TOWNS else (MILL, SCHOOL, MESSENGER_POST, PRISON_TOWER)


def load_upgrades(troops: Path) -> Dict[int, Tuple[int, ...]]:
    """troop -> what he can become, from the module's troops.txt."""
    try:
        lines = troops.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    heads = [line.split() for line in lines if line.startswith("trp_")]
    return {i: tuple(int(t) for t in f[8:10] if t != "0") for i, f in enumerate(heads)}


def scene(center: int) -> str:
    """The walls of a center, as the campaign uses them."""
    if center in TOWNS:
        return "town_%d_walls" % (center - TOWNS.start + 1)
    return "castle_%d_exterior" % (center - CASTLES.start + 1)


class Sieges:
    """SIEGE "start|join|defend|leave" + "|<center>" from a player.
    SGX "center|reason", SGR "center|soldiers of a relief army close by" and
    TOOK "center|player|faction it had|village/village" from the world host.
    From the owner of a center: GARR "center|troop:+n/troop:-n", TRAIN
    "center|troop|what he becomes|how many", RECR "center|kingdom|how many|his
    state" and BUILD "center|building|price|his state".
    Everybody gets SGT "version|hour|sieges|owners|buildings" when something changes."""

    def __init__(self, hub, name_of: Callable[[int], str], allied: Callable[[int, int], bool],
                 place_of: Callable[[int], tuple], fighting: Callable[[int], bool]) -> None:
        self.hub, self.name_of, self.allied = hub, name_of, allied
        self.place_of = place_of             # slot -> (x, y) on the map, or None
        self.fighting = fighting             # slot -> in a battle now
        self._lock = threading.RLock()
        self.sieges: Dict[int, dict] = {}    # center -> {"camp", "inside", "x", "y", "ready"}
        # center or village -> [player, faction it was taken from (0: peace was made), castle,
        #                       kingdom whose king gave it to him]
        self.owners: Dict[int, list] = {}
        self.built: Dict[int, dict] = {}     # center -> {"done": [..], "kind", "ready"}: the last two while it is built
        self.hired: Dict[int, list] = {}     # center -> [[hour they are here, troop, how many]]
        self.upgrades: Dict[int, Tuple[int, ...]] = {}       # load_upgrades
        self._trained: Dict[int, int] = {}   # player -> hour of his constable's last training
        # kingdom.py puts its rules here
        self.side: Callable[[int], int] = lambda player: LANDS_FACTIONS.start
        self.busy: Callable[[int], bool] = fighting
        self.on_taken: Callable[[int, int], None] = lambda player, faction: None
        self.why_no_war: Callable[[int, int], str] = lambda slot, faction: ""
        self.watched: Callable[[int], bool] = hub.link_up
        self._ours: set = set()              # seen in the world's table as a player's
        self._gone: Dict[Tuple[int, int], float] = {}
        self._taker: Dict[int, int] = {}     # center -> who gets it: he began the siege
        self._moved: Dict[int, tuple] = {}   # center -> (time, garrison in the table then, troop -> change)
        self._table = None
        self._kept: Dict[int, str] = {}      # a player's place -> its garrison when the world was last saved for it
        self._told: Dict[int, int] = {}
        self._version = int(time.time() * 1000)
        self._load()
        for kind, what in (("SIEGE", self._event), ("SGX", self._ended), ("TOOK", self._took), ("GARR", self._garrison),
                           ("SGR", self._relief), ("TRAIN", self._train), ("RECR", self._order), ("BUILD", self._order)):
            hub.on_event(kind, what)
        hub.on_hello.append(self._hello)
        hub.tickers.append(self.tick)
        hub.pve_rules["C"] = self.why_no_assault

    # ---- kept in the database ----
    def _load(self) -> None:
        text = self.hub.store.load_world().get(KEY)
        if text:
            data = json.loads(text)
            self.sieges = {int(k): v for k, v in data["sieges"].items()}
            self.owners = {int(k): v for k, v in data["owners"].items()}
            self.built = {int(k): v for k, v in data.get("built", {}).items()}
            self.hired = {int(k): v for k, v in data.get("hired", {}).items()}

    def _row(self) -> Dict[str, str]:
        return {KEY: json.dumps({"sieges": self.sieges, "owners": self.owners, "built": self.built, "hired": self.hired})}

    def _changed(self) -> None:
        self._version = max(self._version + 1, int(time.time() * 1000))
        self.hub.store.save_world(self._row())

    # ---- the world's table of centers ----
    def _rows(self) -> Dict[int, list]:
        """center -> [faction, lord, prosperity, village state, garrison]"""
        out = {}
        for row in str(self.hub.npc_tables["NC"]["table"]).split(";"):
            f = row.split(",")
            if len(f) == 6 and f[0].isdigit():
                out[int(f[0])] = f[1:]
        return out

    def _look(self) -> None:
        """A kingdom took a player's castle back: it is no longer his."""
        table = str(self.hub.npc_tables["NC"]["table"])
        if table == self._table:
            return
        self._table = table
        rows, lost = self._rows(), []
        for center in list(self.owners):
            if center not in rows:
                continue
            if int(rows[center][0]) in LANDS_FACTIONS:
                self._ours.add(center)
            elif center in self._ours:       # not before the world host has handed it over
                self._ours.discard(center)
                lost.append((center, self.owners.pop(center)[0]))
                self.hired.pop(center, None)     # the recruits go home
        for center, slot in lost:
            if walled(center):
                self.hub.send_event(slot, "SGE", "lost|%d" % center)
        if lost:
            self._changed()
        # The soldiers have left his army for good: a server that dies now must
        # not forget them until the next regular save.
        kept = {c: rows[c][4] for c in self.owners if c in rows}
        if kept != self._kept:
            self._kept = kept
            self.hub.save_state(force=True)

    # ---- what the games are told ----
    def news(self) -> str:
        """center:hour it is ready:x:y:camp:inside/..., center:player:faction/...
        and center:building.building:what is being built:hour it is ready/..."""
        return "%d|%d|%s|%s|%s" % (
            self._version, PREPARE_HOURS,
            "/".join("%d:%d:%d:%d:%s:%s" % (
                c, s["ready"], round(s["x"] * 1000), round(s["y"] * 1000),
                ",".join(map(str, s["camp"])), ",".join(map(str, s["inside"])))
                     for c, s in sorted(self.sieges.items())),
            "/".join("%d:%d:%d" % (c, o[0], o[1]) for c, o in sorted(self.owners.items())),
            "/".join("%d:%s:%d:%d" % (c, ".".join(map(str, b["done"])), b.get("kind", 0), b.get("ready", 0))
                     for c, b in sorted(self.built.items())))

    def _hello(self, slot: int) -> None:
        with self._lock:
            if not self.hub.player_state.get(slot):      # a new player on a place somebody had before
                old = [c for c, o in self.owners.items() if o[0] == slot]
                for c in old:
                    del self.owners[c]
                    self.hired.pop(c, None)
                self._leave(slot)
                if old:
                    self._changed()
            self._told.pop(slot, None)

    def tick(self) -> None:
        with self._lock:
            self._look()
            self._watch_camps()
            self._watch_relief()
            if self.hub.link_up(HOST_SLOT):
                self._recruits_come()
                self._buildings_ready()
            for slot in PLAYER_SLOTS + (HOST_SLOT,):
                if self._told.get(slot) != self._version and self.hub.link_up(slot):
                    self._told[slot] = self._version
                    self.hub.send_event(slot, "SGT", self.news())
                elif not self.hub.link_up(slot):
                    self._told.pop(slot, None)          # also the world host after its restart

    # ---- camps ----
    def siege_of(self, slot: int) -> int:
        """The center this player besieges or defends, or 0."""
        return next((c for c, s in self.sieges.items() if slot in s["camp"] or slot in s["inside"]), 0)

    def _near(self, slot: int, s: dict) -> bool:
        at = self.place_of(slot)
        return at is not None and (at[0] - s["x"]) ** 2 + (at[1] - s["y"]) ** 2 <= CAMP_RANGE ** 2

    def _watch_camps(self) -> None:
        now, seen = time.time(), set()
        for center, s in list(self.sieges.items()):
            for slot in s["camp"] + s["inside"]:
                key = (center, slot)
                up = self.hub.link_up(slot)
                if self.fighting(slot) or (up and self._near(slot, s)):
                    continue
                seen.add(key)
                since = self._gone.setdefault(key, now)
                if now - since > (GONE_SEC if up and self.place_of(slot) else OFFLINE_SEC):
                    self._leave(slot)
        self._gone = {k: t for k, t in self._gone.items() if k in seen}

    def _leave(self, slot: int) -> None:
        center = self.siege_of(slot)
        if not center:
            return
        s = self.sieges[center]
        for side in ("camp", "inside"):
            if slot in s[side]:
                s[side].remove(slot)
        self._say(slot, "You have left the siege.")
        if not s["camp"]:
            self._end(center, "The siege is over.")
        else:
            self._changed()

    def _relief(self, slot: int, _kind: str, data: str) -> None:
        center, _, n = data.partition("|")
        if slot == HOST_SLOT and center.isdigit() and n.isdigit():
            with self._lock:
                s = self.sieges.get(int(center))
                if s:
                    s["relief"] = int(n)

    def _watch_relief(self) -> None:
        """Lords who come to help fight on the walls with the garrison. Are they
        more than the whole camp, the besiegers must act or run."""
        hour = int(self.hub.world_hours)
        for center, s in list(self.sieges.items()):
            n = s.get("relief", 0)
            if n <= sum(battle.count(self._army(p)) for p in s["camp"]):
                s.pop("broken", None)
            elif "broken" not in s:
                s["broken"] = hour + RELIEF_HOURS
                for p in s["camp"]:
                    self._say(p, "An army of %d has come to break the siege! Attack within %d hours, or your camp is lost."
                              % (n, RELIEF_HOURS))
            elif hour >= s["broken"] and not any(self.fighting(p) for p in s["camp"]):
                self._end(center, "The enemy's army has broken the siege.")

    def _end(self, center: int, why: str) -> None:
        s = self.sieges.pop(center, None)
        if s:
            for slot in s["camp"] + s["inside"]:
                self._say(slot, why)
            self._changed()

    def _say(self, slot: int, text: str) -> None:
        if slot in PLAYER_SLOTS:
            self.hub.send_event(slot, "MSG", "[WoR] " + text)

    def _event(self, slot: int, _kind: str, data: str) -> None:
        m = re.fullmatch(r"(start|join|defend|leave)\|(\d{1,3})", data, re.ASCII)
        if slot not in PLAYER_SLOTS or not m or not walled(int(m[2])):
            return
        what, center = m[1], int(m[2])
        with self._lock:
            if what == "leave":
                if not self.fighting(slot):
                    self._leave(slot)
                return
            why = self._why_not(slot, what, center)
            if why:
                self._say(slot, why)
                return
            self._leave(slot)
            if what == "start":
                x, y = self.place_of(slot)
                self.sieges[center] = {"camp": [slot], "inside": [], "x": x, "y": y,
                                       "ready": int(self.hub.world_hours) + PREPARE_HOURS}
                self._say(slot, "The siege has begun. The ladders will be ready in %d hours. Stay close." % PREPARE_HOURS)
                owner = self.owners.get(center)
                if owner:
                    self.hub.send_event(owner[0], "SGE", "siege|%d|%s" % (center, self.name_of(slot)))
            else:
                s = self.sieges[center]
                s["camp" if what == "join" else "inside"].append(slot)
                for other in s["camp"] + s["inside"]:
                    self._say(other, "%s %s." % (
                        self.name_of(slot), "has joined the siege" if what == "join" else "defends the walls"))
            self._changed()

    def _why_not(self, slot: int, what: str, center: int) -> str:
        s = self.sieges.get(center)
        owner = self.owners.get(center, [-1])[0]
        if self.fighting(slot):
            return "You are in a battle."
        if self.place_of(slot) is None:
            return "The server does not know where you are yet. Try again in a moment."
        if battle.count(self._army(slot)) < MIN_ARMY:
            return "You need at least %d soldiers who can fight." % MIN_ARMY
        if s and slot in s["camp"] + s["inside"]:
            return "You are already here."
        if what == "start":
            if s:
                return "It is already under siege."
            return self._why_no_attack(slot, owner) or self.why_no_war(slot, self._faction(center))
        if not s:
            return "There is no siege here any more."
        if not self._near(slot, s):
            return "You are too far away."
        if any(self.fighting(p) for p in s["camp"]):
            return "The assault has already begun."
        if what == "join":
            if not self.allied(slot, s["camp"][0]):
                return "Only allies of %s can join this siege." % self.name_of(s["camp"][0])
            return self._why_no_attack(slot, owner) or self.why_no_war(slot, self._faction(center))
        friend = next((p for p in s["camp"] if self.allied(slot, p)), None)
        return "%s is your ally." % self.name_of(friend) if friend is not None else ""

    def _why_no_attack(self, slot: int, owner: int) -> str:
        if owner == slot:
            return "This place is yours."
        if owner >= 0 and self.allied(slot, owner):
            return "This place belongs to your ally %s." % self.name_of(owner)
        if owner >= 0 and not self.watched(owner):
            return "%s is not in the game. Nobody can besiege his land now." % self.name_of(owner)
        return ""

    def _faction(self, center: int) -> int:
        owner = self.owners.get(center)
        if owner:                            # the world's table shows it a little later
            return self.side(owner[0])
        row = self._rows().get(center)
        return int(row[0]) if row else 0

    walled = staticmethod(walled)

    @staticmethod
    def is_town(center: int) -> bool:
        return center in TOWNS

    # ---- for the kingdoms ----
    def hand_over(self, center: int, player: int, kingdom) -> None:
        """A king gives a castle with its villages, or takes back what he gave."""
        for o in self.owners.values():
            if o[2] == center:
                o[0] = player
                o[3:] = [] if kingdom is None else [kingdom]
        self._changed()

    def forget_gifts(self, kingdom: int) -> None:
        for o in self.owners.values():
            if o[3:] == [kingdom]:
                del o[3:]
        self._changed()

    def recognise(self, places: List[int]) -> None:
        """Peace: the kingdom no longer claims what it lost."""
        for c in places:
            self.owners[c][1] = 0
        self._changed()

    def call_off(self, players: List[int], faction: int) -> None:
        for center, s in list(self.sieges.items()):
            if s["camp"] and s["camp"][0] in players and self._faction(center) == faction:
                self._end(center, "There is peace. The siege is over.")

    def _army(self, slot: int) -> battle.Stacks:
        fields = str(self.hub.player_state.get(slot, "")).split("|")
        return battle.parse_stacks(fields[3]) if len(fields) > 3 else []

    # ---- the assault ----
    def why_no_assault(self, slot: int, center: int, send: bool = False) -> str:
        """The rule for PVE "mode|C|center"."""
        with self._lock:
            s = self.sieges.get(center)
            if not s or slot not in s["camp"]:
                return "you are not besieging this place"
            if not self._near(slot, s):
                return "you are too far away from your camp"
            if send and self.sides(slot, center)[1]:
                return "another player defends the walls, you must lead the assault yourself"
            left = s["ready"] - int(self.hub.world_hours)
            return "the ladders need %d more hours" % left if left > 0 else ""

    def sides(self, slot: int, center: int) -> Tuple[List[int], List[int]]:
        """(who else attacks, who defends) when this player orders the assault."""
        with self._lock:
            s = self.sieges.get(center) or {"camp": [], "inside": []}

            def here(p: int) -> bool:
                return bool(p != slot and self.hub.link_up(p) and self._near(p, s)
                            and self._army(p) and not self.fighting(p))
            return [p for p in s["camp"] if here(p)], [p for p in s["inside"] if here(p)]

    def assault_over(self, center: int, won: int, attackers: List[int], defenders: List[int]) -> None:
        """won: 1 the walls are taken, 0 the attackers are beaten, 2 undecided."""
        with self._lock:
            for slot in defenders:
                self._say(slot, {1: "The walls have fallen.", 0: "You have held the walls."}.get(
                    won, "The attackers have pulled back."))
            s = self.sieges.get(center)
            if not s:
                return
            if won == 1:
                self._taker[center] = s["camp"][0]
                self._end(center, "The siege is over.")
                return
            if won == 0:                     # the beaten are prisoners now
                s["camp"] = [p for p in s["camp"] if p not in attackers]
            s["ready"] = int(self.hub.world_hours) + AGAIN_HOURS
            if s["camp"]:
                self._changed()
            else:
                self._end(center, "The siege is over.")

    # ---- the world host ----
    def _ended(self, slot: int, _kind: str, data: str) -> None:
        center, _, why = data.partition("|")
        if slot == HOST_SLOT and center.isdigit():
            with self._lock:
                if not any(self.fighting(p) for p in self.sieges.get(int(center), {"camp": []})["camp"]):
                    self._end(int(center), why[:200] or "The siege is over.")

    def _took(self, slot: int, _kind: str, data: str) -> None:
        m = re.fullmatch(r"(\d{1,3})\|(\d{1,2})\|(\d{1,3})\|((?:\d{1,3}(?:/\d{1,3})*)?)", data, re.ASCII)
        if slot != HOST_SLOT or not m or int(m[2]) not in PLAYER_SLOTS or not walled(int(m[1])):
            return
        center, player, was = int(m[1]), int(m[2]), int(m[3])
        with self._lock:
            s = self.sieges.get(center)
            player = s["camp"][0] if s else self._taker.pop(center, player)
            before = self.owners.get(center)
            if before:
                was = before[1]              # taken from another player: the kingdom still wants it
                if before[0] != player:
                    self.hub.send_event(before[0], "SGE", "lost|%d" % center)
            for c in [center] + [int(v) for v in m[4].split("/") if v and int(v) in VILLAGES]:
                self.owners[c] = [player, was, center]
                self.hired.pop(c, None)
                self._ours.discard(c)
            self._end(center, "The siege is over.")
            self._changed()
            self.on_taken(player, was)
            for p in PLAYER_SLOTS:
                if self.hub.link_up(p):
                    self.hub.send_event(p, "SGE", "taken|%d|%s|%d" % (center, self.name_of(player), int(p == player)))

    # ---- garrisons of the players ----
    def _garrison(self, slot: int, _kind: str, data: str) -> None:
        """The owner moved soldiers between his army and his garrison. His game
        has done it already; the world's garrison follows if it can be true."""
        m = re.fullmatch(r"(\d{1,3})\|(\d{1,5}:-?\d{1,4}(?:/\d{1,5}:-?\d{1,4}){0,63})", data, re.ASCII)
        if slot not in PLAYER_SLOTS or not m:
            return
        center = int(m[1])
        moved: Dict[int, int] = {}
        for part in m[2].split("/"):
            troop, n = part.split(":")
            moved[int(troop)] = moved.get(int(troop), 0) + int(n)
        with self._lock:
            row = self._rows().get(center)
            if self.owners.get(center, [-1])[0] != slot or not walled(center) or not row:
                return
            state = str(self.hub.player_state.get(slot, ""))
            fields = state.split("|")
            has = {int(t): int(n) for t, n, *_ in (
                p.split(":") for p in (fields[3].split("/") if len(fields) > 3 else []) if ":" in p)}
            there = self._soldiers_in(center, row[4])
            if any(-n > there.get(t, 0) for t, n in moved.items()) or not self._has(has, moved):
                self.hub.log_err("GARRISON slot %d center %d refused: %s" % (slot, center, data[:200]))
                self.hub.store.note(slot, "reject", "garrison of %d: %s" % (center, data[:200]))
                self.hub.send_event(slot, "SGE", "garrison|%d" % center)
                self.hub.put_back_state(slot)
                return
            added = sum(n for n in moved.values() if n > 0)
            if added:                        # and they must be gone from his army now
                self.hub.audit.expect_losses(slot, sum(has.values()), added)
            taken = -sum(n for n in moved.values() if n < 0)
            if taken:
                self.hub.audit.allow_soldiers(slot, taken)
            self._move(center, row[4], moved)

    def _has(self, has: Dict[int, int], moved: Dict[int, int]) -> bool:
        """Are they his to leave there? In the same window he can make soldiers
        better, also those he has just taken out: they may have become others."""
        left = {t: has.get(t, 0) - moved.get(t, 0) for t in {**has, **moved}}
        for troop in [t for t, n in left.items() if n < 0]:
            for lower in [t for t, n in left.items() if n > 0 and self._becomes(t, troop)]:
                n = min(left[lower], -left[troop])
                left[lower] -= n
                left[troop] += n
        return min(left.values()) >= 0

    def _becomes(self, troop: int, better: int) -> bool:
        ways, seen = list(self.upgrades.get(troop, ())), set()
        while ways:
            t = ways.pop()
            if t == better:
                return True
            if t not in seen:
                seen.add(t)
                ways += self.upgrades.get(t, ())
        return False

    def _before(self, center: int, table: str) -> Dict[int, int]:
        """troop -> what changed since this garrison was in the world's table."""
        at, old, before = self._moved.get(center, (0.0, "", {}))
        return before if old == table and time.time() - at <= GARRISON_SEC else {}

    def _soldiers_in(self, center: int, table: str) -> Dict[int, int]:
        there = {int(t): int(n) for t, n, *_ in (p.split(":") for p in table.split("/") if ":" in p)}
        for t, n in self._before(center, table).items():
            there[t] = there.get(t, 0) + n
        return there

    def _move(self, center: int, table: str, moved: Dict[int, int]) -> None:
        before = self._before(center, table)
        self._moved[center] = (time.time(), table, {t: before.get(t, 0) + moved.get(t, 0) for t in {**before, **moved}})
        self.hub.send_event(HOST_SLOT, "GARR", "%d|%s" % (center, "/".join("%d:%d" % kv for kv in moved.items())))

    def _train(self, slot: int, _kind: str, data: str) -> None:
        """His constable has trained some of a garrison; the price is the game's own affair."""
        m = re.fullmatch(r"(\d{1,3})\|(\d{1,5})\|(\d{1,5})\|(\d{1,2})", data, re.ASCII)
        if slot not in PLAYER_SLOTS or not m:
            return
        center, troop, better, n = (int(v) for v in m.groups())
        with self._lock:
            row, hour = self._rows().get(center), int(self.hub.world_hours)
            if (self.owners.get(center, [-1])[0] != slot or not walled(center) or not row
                    or better not in self.upgrades.get(troop, ()) or not 0 < n <= TRAINED
                    or self._soldiers_in(center, row[4]).get(troop, 0) < n
                    or 0 <= hour - self._trained.get(slot, -TRAIN_HOURS) < TRAIN_HOURS):
                return
            self._trained[slot] = hour
            self._move(center, row[4], {troop: -n, better: n})

    # ---- what the owner orders ----
    def _order(self, slot: int, kind: str, data: str) -> None:
        m = re.match(r"(\d{1,3})\|(\d{1,3})\|(\d{1,5})\|", data, re.ASCII)
        if slot not in PLAYER_SLOTS or not m:
            return
        center, what, n = (int(v) for v in m.groups())
        with self._lock:
            if self.owners.get(center, [-1])[0] != slot:
                why = "This place is not yours."
            elif center in self.sieges:
                why = "It is under siege."
            elif self.busy(slot):
                why = "Not now."
            else:
                why = (self._hire if kind == "RECR" else self._build)(slot, center, what, n, data[m.end():])
            if why:
                self._say(slot, why)
                self._told.pop(slot, None)       # his game shows it as begun

    def _hire(self, slot: int, center: int, kingdom: int, n: int, state: str) -> str:
        if kingdom not in RECRUITS or n not in RECRUIT_NUMBERS or not walled(center):
            return "This cannot be ordered."
        orders = self.hired.get(center, [])
        if len(orders) >= RECRUITERS[center in TOWNS]:
            return "All the recruiters of this place are on their way. Wait until one is back."
        self.hired[center] = orders + [[int(self.hub.world_hours) + RECRUIT_HOURS, RECRUITS[kingdom], n]]
        why = trade.pay(self.hub, slot, state, RECRUIT_PRICE * n + RECRUITER_PRICE, "recruits for %d" % center, self._row())
        if why:
            self.hired[center] = orders
            self._tidy()
            return why
        self._changed()
        self._say(slot, "A recruiter is on his way. He will be back with %d men in %d days." % (n, RECRUIT_HOURS // 24))
        return ""

    def _recruits_come(self) -> None:
        hour, came = int(self.hub.world_hours), False
        for center, orders in list(self.hired.items()):
            due = [o for o in orders if o[0] <= hour]
            row = self._rows().get(center) if due and center not in self.sieges else None
            if not row:                      # they wait until the siege is over
                continue
            self.hired[center] = [o for o in orders if o[0] > hour]
            came = True
            for _, troop, n in due:
                self._move(center, row[4], {troop: n})
                if center in self.owners:
                    self.hub.send_event(self.owners[center][0], "SGE", "recruits|%d|%d" % (center, n))
        if came:
            self._tidy()
            self._changed()

    def _tidy(self) -> None:
        self.hired = {c: o for c, o in self.hired.items() if o}
        self.built = {c: b for c, b in self.built.items() if b["done"] or "kind" in b}

    def _build(self, slot: int, center: int, kind: int, price: int, state: str) -> str:
        b = self.built.get(center, {"done": []})
        if kind not in can_have(center) or kind in b["done"]:
            return "This cannot be built here."
        if "kind" in b:
            return "Something is being built here already."
        if not BUILDINGS[kind] * 3 // 10 <= price <= BUILDINGS[kind] * 21 // 20:      # a good engineer makes it cheaper
            return "This cannot be the price."
        self.built[center] = {**b, "kind": kind, "ready": int(self.hub.world_hours) + 24 * (price // 100 + 3)}
        why = trade.pay(self.hub, slot, state, price, "building %d in %d" % (kind, center), self._row())
        if why:
            self.built[center] = b
            self._tidy()
            return why
        self._changed()
        return ""

    def _buildings_ready(self) -> None:
        hour, ready = int(self.hub.world_hours), False
        for center, b in self.built.items():
            if "kind" in b and b["ready"] <= hour:
                kind, ready = b.pop("kind"), True
                del b["ready"]
                b["done"].append(kind)
                self.hub.send_event(HOST_SLOT, "BUILT", "%d|%d" % (center, kind))
                if center in self.owners:
                    self.hub.send_event(self.owners[center][0], "SGE", "built|%d|%d" % (center, kind))
        if ready:
            self._changed()
