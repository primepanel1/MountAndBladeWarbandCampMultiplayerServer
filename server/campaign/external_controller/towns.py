"""Taverns and tournaments that all players share, and each player's quests.

The world owner decides who sits in which town (table NT, see game/map/taverns.lua).
What the players did with it is kept here and told to every game (event TAV):
how many mercenaries of a town are gone, whose companion somebody is, and
which tournaments a player has already been in.
"""
from __future__ import annotations

import json
import re
import threading
import time
from typing import Dict, Optional

from protocol import HOST_SLOT, PLAYER_SLOTS

KEY = "towns"                # its row in the world table of the database
QUESTS_MAX = 32 * 1024


class Towns:
    """HIRE "town,roll,number" -> HIRED "town,troop,number" (0: too late).
    COMP "troop/troop": all companions of this player.
    TOUR "town": he takes part in the tournament there."""

    def __init__(self, hub) -> None:
        self.hub = hub
        self._lock = threading.RLock()
        self.taken: Dict[int, list] = {}         # town -> [roll, number]
        self.companions: Dict[int, int] = {}     # troop -> player
        self.played: Dict[int, list] = {}        # town -> players
        self._days: Dict[int, int] = {}
        self._table: Optional[str] = None
        self._told: Dict[int, int] = {}
        self._version = int(time.time() * 1000)  # grows also over a restart: the games drop older news
        self._load()
        hub.on_event("HIRE", self._hire)
        hub.on_event("COMP", self._companions)
        hub.on_event("TOUR", self._tournament)
        hub.on_event("QST", self._quests)
        hub.on_event("FREE", self._freed)
        hub.on_hello.append(self._hello)
        hub.tickers.append(self.tick)
        hub.save_rules.append(self.why_not_saved)

    # ---- kept in the database ----
    def _load(self) -> None:
        text = self.hub.store.load_world().get(KEY)
        if text:
            data = json.loads(text)
            self.taken = {int(k): list(v) for k, v in data["taken"].items()}
            self.companions = {int(k): int(v) for k, v in data["companions"].items()}
            self.played = {int(k): list(v) for k, v in data["played"].items()}

    def _changed(self) -> None:
        self._version = max(self._version + 1, int(time.time() * 1000))
        self.hub.store.save_world({KEY: json.dumps(
            {"taken": self.taken, "companions": self.companions, "played": self.played})})

    # ---- the world's table ----
    def _rows(self) -> Dict[int, list]:
        """town -> [roll, mercenary troop, number, ..., tournament days]"""
        out = {}
        for row in str(self.hub.npc_tables["NT"]["table"]).split(";"):
            if re.fullmatch(r"\d+(,-?\d+){10}", row):
                f = [int(v) for v in row.split(",")]
                out[f[0]] = f[1:]
        return out

    def _look(self) -> None:
        """A new roll brings new mercenaries, a new tournament is open to all."""
        table = str(self.hub.npc_tables["NT"]["table"])
        if table == self._table:
            return
        self._table = table
        changed = False
        for town, f in self._rows().items():
            if town in self.taken and self.taken[town][0] != f[0]:
                del self.taken[town]
                changed = True
            days, before = f[-1], self._days.get(town)
            self._days[town] = days
            if town in self.played and (days <= 0 or (before is not None and days > before)):
                del self.played[town]
                changed = True
        if changed:
            self._changed()

    # ---- what the games are told ----
    def news(self, slot: int) -> str:
        return "%d|%s|%s|%s" % (
            self._version,
            "/".join("%d:%d:%d" % (t, r, n) for t, (r, n) in sorted(self.taken.items())),
            "/".join("%d:%d" % kv for kv in sorted(self.companions.items())),
            "/".join(str(t) for t, who in sorted(self.played.items()) if slot in who))

    def tick(self) -> None:
        with self._lock:
            self._look()
            for slot in PLAYER_SLOTS:
                if self._told.get(slot) != self._version and self.hub.link_up(slot):
                    self._told[slot] = self._version
                    self.hub.send_event(slot, "TAV", self.news(slot))

    def _hello(self, slot: int) -> None:
        with self._lock:
            if not self.hub.player_state.get(slot):      # a new player on a place somebody had before
                mine = [t for t, s in self.companions.items() if s == slot]
                games = [t for t, who in self.played.items() if slot in who]
                for t in mine:
                    del self.companions[t]
                for t in games:
                    self.played[t].remove(slot)
                if mine or games:
                    self._changed()
            self._told.pop(slot, None)
        # A quest without the character it belongs to is worth nothing.
        quests = self.hub.store.load_quests(slot) if self.hub.player_state.get(slot) else ""
        self.hub.send_event(slot, "QRESTORE", quests or "-")

    # ---- what the players do ----
    def _hire(self, slot: int, _kind: str, data: str) -> None:
        m = re.fullmatch(r"(\d{1,5}),(\d{1,9}),(\d{1,4})", data)
        if slot not in PLAYER_SLOTS or not m:
            return
        town, roll, want = (int(v) for v in m.groups())
        with self._lock:
            self._look()
            row = self._rows().get(town)
            gone = self.taken[town][1] if town in self.taken else 0
            troop = row[1] if row else 0
            if not row or row[0] != roll or want < 1 or gone + want > row[2]:
                self.hub.send_event(slot, "HIRED", "%d,%d,0" % (town, troop))
                self._told.pop(slot, None)
                return
            self.taken[town] = [roll, gone + want]
            self._changed()
            self.hub.send_event(slot, "HIRED", "%d,%d,%d" % (town, troop, want))

    def _companions(self, slot: int, _kind: str, data: str) -> None:
        if slot not in PLAYER_SLOTS or not re.fullmatch(r"(\d{1,5}(/\d{1,5}){0,63})?", data):
            return
        want = {int(v) for v in data.split("/") if v}
        with self._lock:
            new = {t: s for t, s in self.companions.items() if s != slot or t in want}
            for t in want:
                new.setdefault(t, slot)
            if new != self.companions:
                self.companions = new
                self._changed()
            elif any(new[t] != slot for t in want):
                self._told.pop(slot, None)               # not his: his game is told again

    def _tournament(self, slot: int, _kind: str, data: str) -> None:
        if slot not in PLAYER_SLOTS or not re.fullmatch(r"\d{1,5}", data):
            return
        if self.tournament(int(data)):
            self.play(slot, int(data))

    def tournament(self, town: int) -> bool:
        """Is one held there now?"""
        with self._lock:
            self._look()
            row = self._rows().get(town)
            return bool(row and row[-1] > 0)

    def has_played(self, slot: int, town: int) -> bool:
        return slot in self.played.get(town, [])

    def play(self, slot: int, town: int, yes: bool = True) -> None:
        """He has been in this one, or not after all (it was broken off)."""
        with self._lock:
            if self.has_played(slot, town) != yes:
                who = self.played.setdefault(town, [])
                (who.append if yes else who.remove)(slot)
                self._changed()

    def _quests(self, slot: int, _kind: str, data: str) -> None:
        """Written by his own game and read by nobody else: kept as it is."""
        if slot in PLAYER_SLOTS and len(data) <= QUESTS_MAX and re.fullmatch(r"[\w %.,;=+:/'!?-]+", data, re.ASCII):
            self.hub.store.save_quests(slot, data)

    def _freed(self, slot: int, _kind: str, data: str) -> None:
        """"lord,center": he let this lord out of the prison there. Only from
        close by, and only if the world has him in that prison."""
        m = re.fullmatch(r"(\d{1,5}),(\d{1,5})", data)
        if slot not in PLAYER_SLOTS or not m:
            return
        lords = dict(r.split(",", 1) for r in str(self.hub.npc_tables["NL"]["table"]).split(";") if "," in r)
        if lords.get(m[1], "").rsplit(",", 1)[-1] == m[2]:
            self.hub.send_event(HOST_SLOT, "FREE", data)

    def why_not_saved(self, slot: int, state: str) -> str:
        """A companion can only be in one army."""
        parts = state.split("|")
        with self._lock:
            for t in (parts[5].split("/") if len(parts) > 5 else []):
                if t.isdigit() and self.companions.get(int(t), slot) != slot:
                    return "companion %s belongs to player %d" % (t, self.companions[int(t)])
        return ""
