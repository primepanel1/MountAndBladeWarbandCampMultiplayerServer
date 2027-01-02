"""What a battle costs a player. The server itself takes it off his record.

If his game had to do that, a player who closes it in time would lose nothing.
The record gets a new number here, as after a trade (trade.py), and the game is
told what to take off as well (event TOLL). A report from before that is not
kept, so a game that never heard of it gets the new record instead.

Who was beaten is a prisoner for a while. That runs in his own game (event
BEATEN); the server remembers it until the game says that he is one, also over
a new start.

Between players there is something to win: a part of the beaten one's purse and
some of what he carries.
"""
from __future__ import annotations

import json
import random
import threading
from typing import Callable, Dict, List, Optional

import audit
import battle
import trade
from protocol import HOST_SLOT

KEY = "beaten"               # its row in the world table of the database
PURSE_PERCENT = 20           # of the gold he has with him
THINGS = 3                   # so many things out of his bags, never what he wears
ROOM = 30                    # slots of a bag that everybody has, whatever his skill


class Toll:
    """all_men: he lost everybody, also the prisoners he led along."""

    def __init__(self, dead: Optional[Dict[int, int]] = None, wounded: Optional[Dict[int, int]] = None) -> None:
        self.dead, self.wounded, self.all_men = dead or {}, wounded or {}, False
        self.gold = 0                        # what he wins, or loses when below 0
        self.lost: Dict[int, tuple] = {}     # slot -> (item, modifier, amount)
        self.won: List[tuple] = []

    def __bool__(self) -> bool:
        return bool(self.all_men or self.gold or self.lost or self.won
                    or any(self.dead.values()) or any(self.wounded.values()))

    def __str__(self) -> str:
        return "%s|%s|%d|%d|%s|%s" % (_men(self.dead), _men(self.wounded), self.all_men, self.gold,
                                      trade.bag_text(self.lost), "/".join("%d:%d:%d" % w for w in self.won) or "-")


def _men(men: Dict[int, int]) -> str:
    return "/".join("%d:%d" % kv for kv in sorted(men.items()) if kv[1] > 0) or "-"


def bag_of(state: str) -> Dict[int, tuple]:
    """What he carries, without what he wears."""
    f = state.split("|")
    return {s: w for s, w in trade.bag_of(f[4]).items() if s >= trade.FIRST_BAG_SLOT} if len(f) > 4 else {}


def paid(state: str, toll: Toll, number: int) -> str:
    """The record after it. Nobody can lose more than he has."""
    f = state.split("|")
    f += trade.EMPTY[len(f):]
    army = {} if toll.all_men else trade.army_of(f[3])
    for troop, n in toll.dead.items():
        if troop in army:                        # the wounded of before were not in the battle
            army[troop][0] -= min(n, army[troop][0] - army[troop][1])
    for troop, n in toll.wounded.items():
        if troop in army:
            army[troop][1] = min(army[troop][0], army[troop][1] + n)
    bag = {s: w for s, w in trade.bag_of(f[4]).items() if toll.lost.get(s) != w}
    bag.update(zip((s for s in range(trade.FIRST_BAG_SLOT, trade.FIRST_BAG_SLOT + ROOM) if s not in bag), toll.won))
    f[2] = str(min(max(0, int(f[2]) + toll.gold), audit.MAX_INT))
    f[3], f[4] = trade.army_text(army), trade.bag_text(bag)
    if toll.all_men:
        f[7] = "-"
    f[10] = str(number)
    return "|".join(f)


class Tolls:
    """captive(slot): his game says that he is a prisoner now."""

    def __init__(self, hub, name_of: Callable[[int], str], captive: Callable[[int], bool]) -> None:
        self.hub, self.name_of, self.captive = hub, name_of, captive
        self.dice = random.Random()
        self._lock = threading.RLock()
        # player -> "kind|id" of who beat him: as in PVE, or P and a player
        self.beaten: Dict[int, str] = {
            int(k): str(v) for k, v in json.loads(hub.store.load_world().get(KEY) or "{}").items()}
        hub.on_hello.append(self._hello)
        hub.tickers.append(self._tick)

    # ---- what it costs ----
    def take(self, tolls: Dict[int, Toll], what: str) -> None:
        """All of it or nothing."""
        hub = self.hub
        with hub.state_lock:                     # no report may come in between
            old = {s: hub.player_state[s] for s, t in tolls.items() if t and hub.player_state.get(s)}
            if not old:
                return
            try:
                number, new = hub.store.swap(
                    min(old), max(old) if len(old) > 1 else HOST_SLOT, what, "-",
                    lambda number: {s: paid(state, tolls[s], number) for s, state in old.items()})
            except Exception as exc:  # noqa: BLE001  nothing was changed
                hub.log_err("TOLL of %s could not be saved: %r" % (what, exc))
                return
            hub.player_state.update(new)
            for s, state in new.items():
                men = audit.soldiers(old[s])
                hub.audit.expect_losses(s, men, men - audit.soldiers(state))
                hub.expect_number(s)
                hub.send_event(s, "TOLL", "%d|%d|%s" % (number, trade.trade_no(old[s]), tolls[s]))
        for s in new:
            hub.log_ok("TOLL %d: slot %d, %s: %s" % (number, s, what, tolls[s]))

    def sent(self, slot: int, dead: str, wounded: str, what: str) -> None:
        """He sent his troops and the world host has decided the battle."""
        toll = Toll()
        for text, men in ((dead, toll.dead), (wounded, toll.wounded)):
            for troop, n in battle.parse_stacks(text):
                men[troop] = men.get(troop, 0) + n
        self.take({slot: toll}, what)

    def battle(self, fight: dict, result: dict) -> None:
        """A battle is over: the dead, and between players the spoils."""
        armies = result["armies"]
        # Who came when it was over has lost nobody.
        sides = [[s for s in side if s in armies] for side in fight["sides"]]
        tolls = {s: Toll({t: r[1] for t, r in armies[s].items()}, {t: r[2] for t, r in armies[s].items()})
                 for s in sides[0] + sides[1]}
        beaten = {"A": 1, "B": 0}.get(result["winner"])
        if fight.get("npc") and beaten == 0:
            for s in sides[0]:                   # who still lives is their prisoner
                tolls[s].all_men = True
        # Who is beaten on the walls he defended was beaten by players too.
        between = beaten is not None and all(sides) and (not fight.get("npc") or beaten == 1)
        if between:
            winners, losers = sides[1 - beaten], sides[beaten]
            self._spoils(tolls, {s: battle.count(fight["armies"].get(str(s), [])) or 1 for s in winners}, losers)
        self.take(tolls, "battle %s" % fight["battle_id"])
        if not between:
            return

        def army(slots) -> str:
            return battle.fmt([tuple(st) for s in slots for st in fight["armies"].get(str(s), [])])
        for s in winners:
            self.hub.send_event(s, "PVP", "1|%s|%s|%s|%d|%d|%s" % (
                army(losers), army([s]), army(o for o in winners if o != s), tolls[s].gold, len(tolls[s].won),
                ", ".join(self.name_of(o) for o in losers)))
        for s in losers:
            self.hub.send_event(s, "PVP", "0||||%d|%d|%s" % (
                -tolls[s].gold, len(tolls[s].lost), ", ".join(self.name_of(o) for o in winners)))
            self.beat(s, "P", winners[0])

    def _spoils(self, tolls: Dict[int, Toll], winners: Dict[int, int], losers: List[int]) -> None:
        """winners: player -> the soldiers he brought, by which they share."""
        purse, things = 0, []
        for s in losers:
            state = str(self.hub.player_state.get(s, ""))
            gold = int((state.split("|") + ["0"] * 3)[2]) * PURSE_PERCENT // 100
            bag = sorted(bag_of(state).items())
            tolls[s].gold, tolls[s].lost = -gold, dict(self.dice.sample(bag, min(THINGS, len(bag))))
            purse += gold
            things += tolls[s].lost.values()
        for s, n in winners.items():
            tolls[s].gold = purse * n // sum(winners.values())
        tolls[min(winners)].gold += purse - sum(tolls[s].gold for s in winners)
        room = {s: ROOM - sum(k < trade.FIRST_BAG_SLOT + ROOM for k in bag_of(str(self.hub.player_state.get(s, ""))))
                for s in winners}
        for thing in things:                     # to whoever has the smallest part yet; else it is lost
            free = [s for s in winners if len(tolls[s].won) < room[s]]
            if free:
                tolls[min(free, key=lambda s: (len(tolls[s].won) + 1) / winners[s])].won.append(thing)

    # ---- who is a prisoner now ----
    def beat(self, slot: int, kind: str, who: object) -> None:
        with self._lock:
            self.beaten[slot] = "%s|%s" % (kind, who)
            self._save()
            self.hub.send_event(slot, "BEATEN", self.beaten[slot])

    def _save(self) -> None:
        self.hub.store.save_world({KEY: json.dumps(self.beaten)})

    def _hello(self, slot: int) -> None:
        with self._lock:
            if slot not in self.beaten:
                return
            if self.hub.player_state.get(slot):
                self.hub.send_event(slot, "BEATEN", self.beaten[slot])
            else:                                # a new character
                del self.beaten[slot]
                self._save()

    def _tick(self) -> None:
        with self._lock:
            there = [s for s in self.beaten if self.captive(s)]
            for s in there:
                del self.beaten[s]
            if there:
                self._save()
