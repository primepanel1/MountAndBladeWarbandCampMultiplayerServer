"""Trade between two players: money, items and soldiers.

Everything a player owns is in his own game, which reports it to the server
(PSAVE). A swap is therefore made here, on the two reported states, in one
database transaction, and each game then takes over its new state as a whole.
Every state carries the number of the player's last swap. A game that reports
an older number has not taken the swap over yet: its report is not kept and it
gets the new state again. So a connection, a game or the server may stop at any
moment: the swap has happened for both players or for neither.
"""
from __future__ import annotations

import re
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

import audit
from protocol import HOST_SLOT

FIRST_BAG_SLOT = 10          # 0 to 9 are what the player wears
MAX_CAPACITY = 106           # inventory slots with the best skill
ASK_SEC = 60.0
IDLE_SEC = 600.0
STATE_FIELDS = 11
EMPTY = ["0", "0", "0", "-", "-", "-", "?", "-", "-", "-", "0"]
ASKED, OPEN = "asked", "open"
_ITEMS = re.compile(r"(?:-|\d{1,3}:\d{1,6}:\d{1,4}:\d{1,6}(?:/\d{1,3}:\d{1,6}:\d{1,4}:\d{1,6}){0,95})", re.ASCII)
_SOLDIERS = re.compile(r"(?:-|\d{1,6}:\d{1,4}(?:/\d{1,6}:\d{1,4}){0,39})", re.ASCII)


class Refused(Exception):
    """Why a swap cannot be made, for the players to read."""


def trade_no(state: str) -> int:
    """The number of the last swap this state includes."""
    parts = state.split("|")
    return int(parts[10]) if len(parts) > 10 and parts[10].isdigit() else 0


def army_of(stacks: str) -> Dict[int, List[int]]:
    """{troop: [soldiers, of them wounded]} of a state's fourth field."""
    army: Dict[int, List[int]] = {}
    for part in stacks.split("/"):
        if ":" in part:
            troop, n, *hurt = (int(v) for v in part.split(":"))
            row = army.setdefault(troop, [0, 0])
            row[0] += n
            row[1] += hurt[0] if hurt else 0
    return army


def army_text(army: Dict[int, List[int]]) -> str:
    return "/".join("%d:%d:%d" % (t, n, w) for t, (n, w) in army.items() if n) or "-"


def bag_of(items: str) -> Dict[int, tuple]:
    """{inventory slot: (item, modifier, amount)} of a state's fifth field."""
    rows = [tuple(int(v) for v in part.split(":")) for part in items.split("/") if ":" in part]
    return {r[0]: r[1:] for r in rows}


def bag_text(bag: Dict[int, tuple]) -> str:
    return "/".join("%d:%d:%d:%d" % ((s,) + v) for s, v in sorted(bag.items())) or "-"


class Offer:
    """What one player gives: gold, {inventory slot: (item, modifier, amount)}
    and {troop: soldiers}."""

    def __init__(self, gold: int = 0, items: Optional[dict] = None, soldiers: Optional[dict] = None) -> None:
        self.gold, self.items, self.soldiers = gold, items or {}, soldiers or {}

    @classmethod
    def parse(cls, gold: str, items: str, soldiers: str) -> "Offer":
        if not re.fullmatch(r"\d{1,10}", gold, re.ASCII) or not _ITEMS.fullmatch(items) or not _SOLDIERS.fullmatch(soldiers):
            raise ValueError("not an offer")
        rows = [tuple(int(v) for v in s.split(":")) for s in items.split("/") if s != "-"]
        men = [tuple(int(v) for v in s.split(":")) for s in soldiers.split("/") if s != "-"]
        out = cls(int(gold), {r[0]: r[1:] for r in rows}, dict(men))
        if (len(out.items) != len(rows) or len(out.soldiers) != len(men) or out.gold > audit.MAX_INT
                or any(s < FIRST_BAG_SLOT for s in out.items) or not all(out.soldiers.values())):
            raise ValueError("not an offer")
        return out

    def __str__(self) -> str:
        return "%d|%s|%s" % (self.gold, bag_text(self.items),
                             "/".join("%d:%d" % v for v in self.soldiers.items()) or "-")

    def __bool__(self) -> bool:
        return bool(self.gold or self.items or self.soldiers)


def swapped(state: str, give: Offer, get: Offer, capacity: int, number: int) -> str:
    """This player's state after the swap."""
    f = state.split("|")
    f += EMPTY[len(f):]
    gold = int(f[2]) - give.gold
    if gold < 0:
        raise Refused("does not have that much gold")
    if gold + get.gold > audit.MAX_INT:
        raise Refused("cannot carry that much gold")
    bag = bag_of(f[4])
    for slot, what in give.items.items():
        if bag.get(slot) != what:
            raise Refused("no longer has an item of the offer")
        del bag[slot]
    free = [s for s in range(FIRST_BAG_SLOT, min(int(capacity), MAX_CAPACITY)) if s not in bag]
    if len(get.items) > len(free):
        raise Refused("has no room for %d items" % len(get.items))
    for slot, (_from, what) in zip(free, sorted(get.items.items())):
        bag[slot] = what
    army = army_of(f[3])
    for troop, n in give.soldiers.items():
        row = army.get(troop, [0, 0])
        if row[0] - row[1] < n:                       # the wounded stay
            raise Refused("no longer has the soldiers of the offer")
        row[0] -= n
    for troop, n in get.soldiers.items():
        army.setdefault(troop, [0, 0])[0] += n
    f[2] = str(gold + get.gold)
    f[3], f[4] = army_text(army), bag_text(bag)
    f[10] = str(number)
    return "|".join(f)


def pay(hub, slot: int, state: str, gold: int, what: str, world: Dict[str, str]) -> str:
    """He pays the world for something: "" or why not. His game has reported
    its state for this and takes over the new one; world: the rows of the world
    table that hold what he bought."""
    with hub.state_lock:
        if not state or not hub.player_save(slot, state):
            return "The server did not accept what your game reports. Try again."
        try:
            number, new = hub.store.swap(slot, HOST_SLOT, "%s %d" % (what, gold), "-", lambda number: {
                slot: swapped(hub.player_state[slot], Offer(gold), Offer(), 0, number)}, world)
        except Refused:
            return "You do not have that much gold."
        except Exception as exc:  # noqa: BLE001  nothing was changed
            hub.log_err("PAY %s by slot %d could not be saved: %r" % (what, slot, exc))
            return "It could not be saved. Nothing was paid."
        hub.player_state.update(new)
    hub.log_ok("PAY %d: slot %d, %s, %d" % (number, slot, what, gold))
    hub.put_back(slot, now=True)
    return ""


class Trade:
    def __init__(self, number: str, a: int, b: int) -> None:
        self.id, self.players, self.state = number, (a, b), ASKED
        self.offer = {a: Offer(), b: Offer()}
        self.rev = 0                             # counts the changes of the two offers
        self.ok: Dict[int, int] = {}             # who agreed to them -> his inventory size
        self.touched = time.time()

    def other(self, slot: int) -> int:
        return self.players[1] if slot == self.players[0] else self.players[0]


class Trades:
    """may_trade(a, b) -> "" or why they cannot trade now."""

    def __init__(self, hub, name_of: Callable[[int], str], may_trade: Callable[[int, int], str]) -> None:
        self.hub, self.name_of, self.may_trade = hub, name_of, may_trade
        self._lock = threading.RLock()
        self._of: Dict[int, Trade] = {}          # player -> the trade he is in
        self._next = int(time.time())            # a number from before a restart must not fit
        self._ticked = 0.0
        hub.on_event("TRD", self._event)
        hub.tickers.append(self.tick)
        hub.on_hello.append(lambda slot: self.stop(slot, "%s left." % self.name_of(slot)))

    def busy(self, slot: int) -> bool:
        with self._lock:
            return int(slot) in self._of

    def _send(self, slot: int, *fields) -> None:
        self.hub.send_event(slot, "TRD", "|".join(str(f) for f in fields))

    def _event(self, slot: int, _kind: str, data: str) -> None:
        what, _, rest = data.partition("|")
        with self._lock:
            if what == "ask":
                if rest.isdigit():
                    self._ask(slot, int(rest))
                return
            number, _, rest = rest.partition("|")
            trade = self._of.get(slot)
            if trade is None or trade.id != number:
                if what in ("offer", "ok", "yes"):
                    self._send(slot, "end", number, "The trade has ended.")
                return
            trade.touched = time.time()
            if what == "yes" and trade.state == ASKED and slot == trade.players[1]:
                self._open(trade)
            elif what in ("no", "end"):
                self._end(trade, "%s ended the trade." % self.name_of(slot))
            elif trade.state != OPEN:
                return
            elif what == "offer":
                self._change(trade, slot, rest)
            elif what == "back":
                if trade.ok.pop(slot, None) is not None:
                    self._show(trade)
            elif what == "ok":
                self._agree(trade, slot, rest)

    def _ask(self, slot: int, other: int) -> None:
        old = self._of.get(slot)
        theirs = self._of.get(other)
        if old and old is theirs and old.state == ASKED and old.players[1] == slot:
            self._open(old)                      # both asked each other
            return
        why = ("You are already trading." if old else "%s is trading with someone else." % self.name_of(other) if theirs
               else self.may_trade(slot, other))
        if why:
            self.hub.send_event(slot, "MSG", "[WoR] " + why)
            return
        self._next += 1
        trade = Trade(str(self._next), slot, other)
        self._of[slot] = self._of[other] = trade
        self._send(other, "ask", trade.id, slot, int(ASK_SEC), self.name_of(slot))
        self._send(slot, "wait", trade.id, other, int(ASK_SEC), self.name_of(other))

    def _open(self, trade: Trade) -> None:
        why = self.may_trade(*trade.players)
        if why:
            self._end(trade, why)
            return
        trade.state = OPEN
        for s in trade.players:
            self._send(s, "open", trade.id, trade.other(s), self.name_of(trade.other(s)))
        self._show(trade)

    def _show(self, trade: Trade) -> None:
        """Both players see the same two offers, and who agreed to them."""
        for s in trade.players:
            o = trade.other(s)
            self._send(s, "view", trade.id, trade.rev, int(s in trade.ok), int(o in trade.ok), trade.offer[s], trade.offer[o])

    def _change(self, trade: Trade, slot: int, text: str) -> None:
        try:
            offer = Offer.parse(*text.split("|"))
        except (ValueError, TypeError):
            return
        trade.offer[slot] = offer
        trade.rev += 1
        trade.ok.clear()                         # nobody agreed to this offer yet
        self._show(trade)

    def _agree(self, trade: Trade, slot: int, text: str) -> None:
        rev, capacity, state = (text.split("|", 2) + ["", ""])[:3]
        if rev != str(trade.rev) or not capacity.isdigit():
            self._show(trade)                    # he agreed to what was there before
            return
        if not any(trade.offer.values()):
            return
        if not self.hub.player_save(slot, state):
            self._end(trade, "The server did not accept what %s's game reports." % self.name_of(slot))
            return
        trade.ok[slot] = int(capacity)
        if len(trade.ok) < 2:
            self._show(trade)
            return
        why = self._swap(trade)
        if why:
            trade.ok.clear()
            for s in trade.players:
                self.hub.send_event(s, "MSG", "[WoR] " + why)
            self._show(trade)

    def _swap(self, trade: Trade) -> str:
        a, b = trade.players
        names = {s: self.name_of(s) for s in trade.players}
        hub = self.hub
        with hub.state_lock:                     # no report may come in between
            def states(number: int) -> Dict[int, str]:
                out = {}
                for s in trade.players:
                    try:
                        out[s] = swapped(hub.player_state.get(s, ""), trade.offer[s], trade.offer[trade.other(s)],
                                         trade.ok[s], number)
                    except Refused as exc:
                        raise Refused("%s %s." % (names[s], exc)) from None
                return out

            try:
                number, new = hub.store.swap(a, b, str(trade.offer[a]), str(trade.offer[b]), states)
            except Refused as exc:
                return str(exc)
            except Exception as exc:  # noqa: BLE001  nothing was changed
                hub.log_err("TRADE %s could not be saved: %r" % (trade.id, exc))
                return "The trade could not be saved. Nothing was exchanged."
            hub.player_state.update(new)
        self._forget(trade)
        hub.log_ok("TRADE %d: %s gave %s, %s gave %s" % (number, names[a], trade.offer[a], names[b], trade.offer[b]))
        for s in trade.players:
            hub.put_back(s, now=True)
        return ""

    def _forget(self, trade: Trade) -> None:
        for s in trade.players:
            if self._of.get(s) is trade:
                del self._of[s]

    def _end(self, trade: Trade, why: str) -> None:
        self._forget(trade)
        for s in trade.players:
            self._send(s, "end", trade.id, why)

    def stop(self, slot: int, why: str) -> None:
        with self._lock:
            trade = self._of.get(int(slot))
            if trade:
                self._end(trade, why)

    def tick(self) -> None:
        now = time.time()
        with self._lock:
            if now - self._ticked < 1.0:
                return
            self._ticked = now
            for trade in set(self._of.values()):
                gone = [s for s in trade.players if not self.hub.link_up(s)]
                if gone:
                    self._end(trade, "%s lost the connection." % self.name_of(gone[0]))
                elif now - trade.touched > (ASK_SEC if trade.state == ASKED else IDLE_SEC):
                    self._end(trade, "Nobody answered the trade offer." if trade.state == ASKED else "The trade took too long.")


def totals(states) -> Tuple[int, Dict[tuple, int], Dict[int, int]]:
    """All gold, items and soldiers in these states, to see that none is lost."""
    gold, items, men = 0, {}, {}
    for state in states:
        f = state.split("|")
        gold += int(f[2])
        for part in f[4].split("/"):
            if ":" in part:
                what = tuple(int(v) for v in part.split(":")[1:])
                items[what] = items.get(what, 0) + 1
        for part in f[3].split("/"):
            if ":" in part:
                troop, n = (int(v) for v in part.split(":")[:2])
                men[troop] = men.get(troop, 0) + n
    return gold, items, men
