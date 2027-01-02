"""Chat and alliances between players."""
from __future__ import annotations

import re
import threading
import time
import unicodedata
from typing import Callable, Dict, List

from protocol import PLAYER_SLOTS

CHAT_MAX = 200               # characters
CHAT_BURST, CHAT_WINDOW_SEC = 5, 10.0
TRUCE_HOURS = 24             # campaign hours between breaking an alliance and an attack
NONE, I_ASKED, HE_ASKED, ALLIED, ENDED = range(5)

# The game reads ^ as a new line and {...} as a code; | separates fields.
_FOR_THE_GAME = str.maketrans({"^": "'", "{": "(", "}": ")", "|": "/"})


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", str(text)).translate(_FOR_THE_GAME)
    text = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in text)
    return re.sub(" +", " ", text).strip()[:CHAT_MAX].strip()


class Chat:
    """CHAT "*|text" to everybody, "<player>|text" to one player."""

    def __init__(self, hub, name_of: Callable[[int], str]) -> None:
        self.hub, self.name_of = hub, name_of
        self._lock = threading.Lock()
        self._sent: Dict[int, List[float]] = {}
        hub.on_event("CHAT", self._event)

    def _too_fast(self, slot: int) -> bool:
        now = time.time()
        with self._lock:
            sent = self._sent[slot] = [t for t in self._sent.get(slot, []) if now - t < CHAT_WINDOW_SEC]
            if len(sent) >= CHAT_BURST:
                return True
            sent.append(now)
        return False

    def _event(self, slot: int, _kind: str, data: str) -> None:
        if slot not in PLAYER_SLOTS:
            return
        to, _, text = data.partition("|")
        text = clean_text(text)
        if not text:
            return
        if self._too_fast(slot):
            self.hub.send_event(slot, "CHAT", "err|%d||You write too fast. Wait a few seconds." % slot)
            return
        me = self.name_of(slot)            # from the account, never from the client
        if to == "*":
            for s in PLAYER_SLOTS:
                if self.hub.link_up(s):
                    self.hub.send_event(s, "CHAT", "all|%d|%s|%s" % (slot, me, text))
        elif to.isdigit() and int(to) in PLAYER_SLOTS and int(to) != slot:
            other = int(to)
            if not self.hub.link_up(other):
                self.hub.send_event(slot, "CHAT", "err|%d||%s is not here." % (slot, self.name_of(other)))
                return
            self.hub.send_event(other, "CHAT", "pm|%d|%s|%s" % (slot, me, text))
            self.hub.send_event(slot, "CHAT", "sent|%d|%s|%s" % (other, self.name_of(other), text))


class Alliances:
    """ALLY "ask|yes|no|break" + "|<player>". Every player is told how he
    stands with the others: "player:code:hours left/..."."""

    def __init__(self, hub, name_of: Callable[[int], str]) -> None:
        self.hub, self.name_of = hub, name_of
        self._lock = threading.RLock()
        # kingdom.py puts its rules here: one kingdom, kingdoms at war, hours of sworn peace left
        self.same_side: Callable[[int, int], bool] = lambda a, b: False
        self.at_war: Callable[[int, int], bool] = lambda a, b: False
        self.truce: Callable[[int, int], int] = lambda a, b: 0
        hub.on_event("ALLY", self._event)
        hub.on_hello.append(self.tell)

    def stand(self, slot: int, other: int) -> tuple:
        """(code, campaign hours until an attack is allowed)."""
        if self.same_side(slot, other):
            return ALLIED, 0
        row = self.hub.store.alliance(slot, other)
        if row is None:
            return NONE, 0
        if row["state"] == "asked":
            return (I_ASKED if row["who"] == int(slot) else HE_ASKED), 0
        if row["state"] == "allied":
            return ALLIED, 0
        left = int(row["hour"]) + TRUCE_HOURS - int(self.hub.world_hours)
        return (ENDED, left) if left > 0 else (NONE, 0)

    def allied(self, slot: int, other: int) -> bool:
        return self.stand(slot, other)[0] == ALLIED

    def why_no_attack(self, slot: int, other: int) -> str:
        code, left = self.stand(slot, other)
        if code == ALLIED:
            return "%s is your ally. Break the alliance first." % self.name_of(other)
        if code == ENDED:
            return "Your alliance with %s has just ended. You can attack in %d hours of game time." % (
                self.name_of(other), left)
        left = self.truce(slot, other)
        return "Your kingdom and the one of %s have sworn peace for %d more hours of game time." % (
            self.name_of(other), left) if left > 0 else ""

    def part(self, one: int, other: int) -> None:
        """War between their kingdoms ends what the two had agreed."""
        row = self.hub.store.alliance(one, other)
        if row is None or row["state"] not in ("asked", "allied"):
            return
        if row["state"] == "allied":             # nobody is attacked the same moment
            self.hub.store.set_alliance(one, other, "ended", one, int(self.hub.world_hours))
        else:
            self.hub.store.end_alliance(one, other)
        for p in (one, other):
            if self.hub.link_up(p):
                self.tell(p)

    def tell(self, slot: int) -> None:
        rows = []
        for other in PLAYER_SLOTS:
            if other != int(slot):
                code, left = self.stand(slot, other)
                if code:
                    rows.append("%d:%d:%d" % (other, code, left))
        self.hub.send_event(slot, "ALLY", "/".join(rows) or "-")

    def _event(self, slot: int, _kind: str, data: str) -> None:
        what, _, who = data.partition("|")
        if slot not in PLAYER_SLOTS or not who.isdigit() or int(who) not in PLAYER_SLOTS or int(who) == slot:
            return
        other = int(who)
        me, him = self.name_of(slot), self.name_of(other)
        store = self.hub.store
        with self._lock:
            code, _left = self.stand(slot, other)
            if not store.has_player(other):
                return
            if what == "break" and self.same_side(slot, other):
                self._say(slot, "You belong to the same kingdom as %s." % him)
                return
            if what in ("ask", "yes") and self.at_war(slot, other):
                self._say(slot, "Your kingdoms are at war.")
                return
            if what == "ask" and code in (NONE, ENDED):
                # Kept while an ended alliance still protects both of them.
                if code == ENDED:
                    self._say(slot, "Your alliance with %s has just ended. Wait until the game day is over." % him)
                    return
                store.set_alliance(slot, other, "asked", slot, 0)
                self._say(slot, "You offered %s an alliance." % him)
            elif what in ("ask", "yes") and code == HE_ASKED:
                store.set_alliance(slot, other, "allied", slot, int(self.hub.world_hours))
                self._say(slot, "You and %s are allies now." % him)
                self._say(other, "%s accepted: you are allies now." % me)
            elif what == "no" and code in (I_ASKED, HE_ASKED):
                store.end_alliance(slot, other)
                self._say(other, "%s %s." % (me, "declined your alliance" if code == HE_ASKED else "took the alliance offer back"))
            elif what == "break" and code == ALLIED:
                store.set_alliance(slot, other, "ended", slot, int(self.hub.world_hours))
                self._say(slot, "Your alliance with %s is over. Neither of you can attack for one game day." % him)
                self._say(other, "%s broke the alliance. Neither of you can attack for one game day." % me)
        self.tell(slot)
        self.tell(other)

    def _say(self, slot: int, text: str) -> None:
        self.hub.send_event(slot, "MSG", "[WoR] " + text)
