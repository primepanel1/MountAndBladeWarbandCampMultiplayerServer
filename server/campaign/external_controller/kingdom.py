"""Kingdoms the players found together.

Up to four, each with a faction of its own on the map (fac_rp_kingdom_1 ..).
The land belongs to its members one by one (siege.py keeps who owns what); a
place of a member shows the kingdom's faction. The king alone invites, sends
away, gives land, sets the tax, uses the treasury, and makes war and peace
with the kingdoms of the game and of other players. He may also win lords of
the game over, who ride for him as long as the treasury pays them. The kingdoms
of the game answer by the rules below, and the world host only takes over the
result. Between two kingdoms of players a war begins for both when one king
declares it, and peace when one offers it and the other accepts.

The places of a kingdom fly the banner its king has chosen for himself.

An hour of the world takes about one and a half seconds.
"""
from __future__ import annotations

import json
import random
import re
import time
from typing import Callable, Dict, List, Optional

import audit
import social
import trade
from protocol import HOST_SLOT, PLAYER_SLOTS

KEY = "kingdoms"             # its row in the world table of the database
STAND = "standing"           # and how the players stand with the kingdoms of the game
MOST = 4
FACTION = 38                 # fac_rp_kingdom_1
NPC_KINGDOMS = range(15, 21) # fac_kingdom_1 .. fac_kingdom_6
LANDS = 37                   # fac_rp_lands: what players without a kingdom own
COLORS = 8
TAXES = (0, 10, 20, 30, 40, 50)
DAY, WEEK = 24, 168
MIN_WAR = 20 * DAY           # nobody talks about peace before
TRUCE = 40 * DAY             # and nobody attacks for this long after it
WANTS_PEACE = 60 * DAY       # a long war: they may offer peace for nothing
OFFER = 10 * DAY
LANDLESS = 60 * DAY          # a kingdom without a castle is forgotten after this
PEACE_PRICE, PRICE_PER_PLACE = 1000, 2000
WAR_ODDS, PEACE_ODDS = 60, 10    # one in so many days
MOST_WARS = 2                # they do not attack who is at war already
KNIGHTS = range(261, 381)    # trp_knight_1_1 .. trp_knight_6_20: no kings and no pretenders
LORD_GIFT, LORD_PAY = 2000, 300                  # from the treasury: once, and every week
LORDS_PER_PLACE = 2          # for every castle and town of the kingdom
LORD_RANGE = 15.0            # map units: the king asks him himself
ASK_AGAIN = 15 * DAY
TOWN_INCOME, CASTLE_INCOME, VILLAGE_INCOME = 1000, 300, 200     # a week, for the tax
_STAND = re.compile(r"-?\d{1,3}(?:,-?\d{1,3}){5}\|\d{1,3}\|\d{1,2}\|-?\d{1,7}", re.ASCII)
_BANNER = re.compile(r"(?:^|;)t0,(?:\d+=-?\d+,)*13=(\d+)", re.ASCII)      # in a state's deeds: his banner
FIRST_BANNER, BANNERS = 252, 151     # spr_banner_a and how many there are
_NAME = re.compile(r"[^\W_](?:[^\W_]|[ '\-]){1,22}[^\W_]")


class Kingdoms:
    """KING "found|colour|name", "invite|p", "yes|k", "no|k", "leave", "kick|p",
    "heir|p", "give|center|p", "war|faction", "peace|faction", "tax|percent",
    "lord|troop", "unlord|troop",
    "pay|gold|state", "take|gold|state" and "due|state" from a player.
    KGT "version|hour|kingdoms|his invitations|what he owes|lords|banners" to everybody,
    KLORD "yes, no, left or sent|troop|kingdom" about a lord who was asked or goes."""

    def __init__(self, hub, name_of: Callable[[int], str], sieges, allies, faction_name: Callable[[int], str],
                 busy: Callable[[int], bool]) -> None:
        self.hub, self.name_of, self.sieges, self.allies = hub, name_of, sieges, allies
        self.faction_name, self.busy = faction_name, busy
        self.dice = random.Random()
        self._lock = sieges._lock            # one lock: the two call each other
        self.all: Dict[int, dict] = {}       # 0..3 -> kingdom
        self.invited: Dict[int, set] = {}    # player -> kingdoms that want him
        self.home: Dict[int, int] = {}       # lord who goes back -> faction, until he is there
        self._day = self._week = -1          # not looked at yet
        self._told: Dict[int, int] = {}
        self._banners: Dict[int, tuple] = {}     # player -> (his state then, his banner or None)
        self._flags = ""                     # as the games know them
        self._version = int(time.time() * 1000)
        world = hub.store.load_world()
        self.stand: Dict[str, str] = json.loads(world.get(STAND) or "{}")      # player -> what his game says
        text = world.get(KEY)
        if text:
            data = json.loads(text)
            self._day, self._week = data["day"], data["week"]
            self.home = {int(a): b for a, b in data.get("home", {}).items()}
            for k, v in data["all"].items():
                for part in ("wars", "truces", "offers", "due", "lords", "asked"):
                    v[part] = {int(a): b for a, b in v.get(part, {}).items()}
                self.all[int(k)] = v
        hub.on_event("KING", self._event)
        hub.on_event("STAND", self._standing)
        hub.on_hello.append(self._hello)
        hub.tickers.append(self.tick)
        sieges.on_taken = self.taken
        sieges.why_no_war = self.why_no_war
        sieges.watched = self.watched
        sieges.side = lambda player: LANDS if self.of(player) is None else FACTION + self.of(player)
        sieges.busy = busy
        allies.same_side = lambda a, b: self.of(a) is not None and self.of(a) == self.of(b)
        allies.at_war = lambda a, b: self._other_side(a, b, "wars") is not None
        allies.truce = lambda a, b: (self._other_side(a, b, "truces") or 0) - int(hub.world_hours)

    # ---- who is where ----
    def of(self, slot: int) -> Optional[int]:
        return next((k for k, v in list(self.all.items()) if int(slot) in v["members"]), None)

    def _other_side(self, slot: int, other: int, part: str) -> Optional[int]:
        """The hour in this kingdom's wars or truces that is about the other's."""
        k, j = self.of(slot), self.of(other)
        return None if k is None or j is None else self.all[k][part].get(FACTION + j)

    def name(self, faction: int) -> str:
        k = self.all.get(faction - FACTION)
        return k["name"] if k else self.faction_name(faction)

    def _row(self) -> dict:
        return {KEY: json.dumps({"day": self._day, "week": self._week, "all": self.all, "home": self.home})}

    def _changed(self, save: bool = True) -> None:
        self._version = max(self._version + 1, int(time.time() * 1000))
        if save:
            self.hub.store.save_world(self._row())

    def _sides_changed(self) -> None:
        for p in PLAYER_SLOTS:
            if self.hub.link_up(p):
                self.allies.tell(p)

    def land(self, k: int) -> Dict[int, list]:
        members = self.all[k]["members"]
        return {c: o for c, o in self.sieges.owners.items() if o[0] in members}

    def _castles(self, slot: int) -> List[int]:
        return [c for c, o in self.sieges.owners.items() if o[0] == slot and self.sieges.walled(c)]

    # ---- what the games are told ----
    def news(self, slot: int) -> str:
        """kingdom:colour:king:members:treasury:tax:wars:truces:offers:heir:name;...
        and troop.faction of every lord who has changed sides,
        and player.banner of everybody who does not fly the one of his number."""
        def hours(d: Dict[int, int]) -> str:
            return ",".join("%d.%d" % kv for kv in sorted(d.items()))
        k = self.of(slot)
        return "%d|%d|%s|%s|%d|%s|%s" % (
            self._version, int(self.hub.world_hours),
            ";".join("%d:%d:%d:%s:%d:%d:%s:%s:%s:%d:%s" % (
                n, v["color"], v["king"], ",".join(map(str, v["members"])), v["treasury"], v["tax"],
                hours(v["wars"]), hours(v["truces"]), hours(v["offers"]), v.get("heir", -1), v["name"])
                     for n, v in sorted(self.all.items())),
            ",".join(map(str, sorted(self.invited.get(slot, ())))),
            self.all[k]["due"].get(slot, 0) if k is not None else 0,
            hours({**self.home, **{t: FACTION + n for n, v in self.all.items() for t in v["lords"]}}), self._flags)

    def _banner(self, slot: int) -> int:
        """The one he has chosen in the game's own window, or one by his number."""
        state = str(self.hub.player_state.get(slot, ""))
        if self._banners.get(slot, (None,))[0] != state:
            found = _BANNER.search((state.split("|") + [""] * 13)[12])
            n = int(found[1]) - FIRST_BANNER if found else -1
            self._banners[slot] = (state, n if n in range(BANNERS) else slot)
        return self._banners[slot][1]

    def _look_at_banners(self) -> None:
        flags = []
        for p in sorted(int(s) for s, state in list(self.hub.player_state.items()) if state):
            k = self.of(p)
            head = p if k is None else self.all[k]["king"]
            if self._banner(head) != head:
                flags.append("%d.%d" % (p, self._banner(head)))
        if ",".join(flags) != self._flags:
            self._flags = ",".join(flags)
            self._changed(save=False)

    def _say(self, slot: int, text: str) -> None:
        if slot in PLAYER_SLOTS and self.hub.link_up(slot):
            self.hub.send_event(slot, "MSG", "[WoR] " + text)

    def _tell(self, k: int, text: str) -> None:
        for p in self.all[k]["members"]:
            self._say(p, text)

    def _everybody(self, text: str) -> None:
        for p in PLAYER_SLOTS:
            self._say(p, text)

    def _hello(self, slot: int) -> None:
        with self._lock:
            if slot in PLAYER_SLOTS and not self.hub.player_state.get(slot):
                self.invited.pop(slot, None)
                if self.of(slot) is not None:    # a new player on a place somebody had before
                    self._out(slot)
                if self.stand.pop(str(slot), None):
                    self.hub.store.save_world({STAND: json.dumps(self.stand)})
            self._told.pop(slot, None)
            if slot in PLAYER_SLOTS:
                self.hub.send_event(slot, "STAND", self.stand.get(str(slot), "-"))

    def _standing(self, slot: int, _kind: str, data: str) -> None:
        """His relations with the six kingdoms and whom he serves are kept for him."""
        if slot in PLAYER_SLOTS and _STAND.fullmatch(data):
            with self._lock:
                self.stand[str(slot)] = data
                self.hub.store.save_world({STAND: json.dumps(self.stand)})

    def _serves(self, slot: int) -> str:
        fields = self.stand.get(str(slot), "").split("|")
        f = int(fields[1]) if len(fields) > 1 else 0
        return "You serve %s. Leave their service first." % self.faction_name(f) if f in NPC_KINGDOMS else ""

    def tick(self) -> None:
        with self._lock:
            self._time()
            self._gone_home()
            self._look_at_banners()
            for slot in PLAYER_SLOTS + (HOST_SLOT,):
                if not self.hub.link_up(slot):
                    self._told.pop(slot, None)
                elif self._told.get(slot) != self._version:
                    self._told[slot] = self._version
                    self.hub.send_event(slot, "KGT", self.news(slot))

    # ---- rules others ask for ----
    def why_no_war(self, slot: int, faction: int) -> str:
        """May this player besiege a place of this faction?"""
        k = self.of(slot)
        if k is None or faction in self.all[k]["wars"] or not self._kingdom(faction):
            return ""
        return "%s is at peace with %s. The king must declare war first." % (self.all[k]["name"], self.name(faction))

    def _kingdom(self, faction: int) -> bool:
        return faction in NPC_KINGDOMS or faction - FACTION in self.all

    def watched(self, owner: int) -> bool:
        """Is anybody there who could defend this player's land?"""
        k = self.of(owner)
        return any(self.hub.link_up(p) for p in (self.all[k]["members"] if k is not None else [owner]))

    def taken(self, player: int, faction: int) -> None:
        """A member took a place from a kingdom."""
        k = self.of(player)
        if k is not None:
            self.all[k].pop("landless", None)
            self._at_war(k, faction)
            self._changed()

    def _at_war(self, k: int, faction: int) -> bool:
        v = self.all[k]
        if faction not in NPC_KINGDOMS or faction in v["wars"]:
            return False
        v["wars"][faction] = int(self.hub.world_hours)
        v["truces"].pop(faction, None)
        v["offers"].pop(faction, None)
        return True

    # ---- time passes ----
    def _time(self) -> None:
        hour = int(self.hub.world_hours)
        day, week = hour // DAY, hour // WEEK
        if not hour or day == self._day:
            return
        first, new_week = self._day < 0, week > self._week
        self._day, self._week = day, week
        if first or not self.all:
            return
        for k in list(self.all):
            self._new_day(k, hour)
            if new_week and k in self.all:
                self._dues(k)
        self._changed()

    def _new_day(self, k: int, hour: int) -> None:
        v = self.all[k]
        if any(self.sieges.walled(c) for c in self.land(k)):
            v.pop("landless", None)
        elif hour - v.setdefault("landless", hour) >= LANDLESS:
            self._everybody("%s has no castle left and is no more." % v["name"])
            self._dissolve(k)
            return
        for part in ("truces", "offers", "asked"):
            v[part] = {f: until for f, until in v[part].items() if until > hour}
        if not any(self.hub.link_up(p) for p in v["members"]):
            return                               # nobody could answer
        for f, since in v["wars"].items():
            if f in NPC_KINGDOMS and hour - since >= WANTS_PEACE and f not in v["offers"] and not self.dice.randrange(PEACE_ODDS):
                v["offers"][f] = hour + OFFER
                self._tell(k, "%s is tired of the war and offers peace. The king has %d days to accept." % (
                    self.faction_name(f), OFFER // DAY))
        if len(v["wars"]) < MOST_WARS and "landless" not in v and not self.dice.randrange(WAR_ODDS):
            free = [f for f in NPC_KINGDOMS if f not in v["wars"] and f not in v["truces"]]
            if free:
                f = self.dice.choice(free)
                self._at_war(k, f)
                self._everybody("%s has declared war on %s!" % (self.faction_name(f), v["name"]))

    def _dues(self, k: int) -> None:
        v = self.all[k]
        for troop in list(v["lords"]):       # who came first is paid first
            if v["treasury"] >= LORD_PAY:
                v["treasury"] -= LORD_PAY
            else:
                self._lord_leaves(k, troop, "left")
        income: Dict[int, int] = {}
        for c, o in self.land(k).items():
            income[o[0]] = income.get(o[0], 0) + (
                VILLAGE_INCOME if not self.sieges.walled(c) else TOWN_INCOME if self.sieges.is_town(c) else CASTLE_INCOME)
        for p, gold in income.items():
            week = gold * v["tax"] // 100
            if p != v["king"] and week:
                v["due"][p] = min(v["due"].get(p, 0) + week, 3 * week)

    # ---- the players ----
    def _event(self, slot: int, _kind: str, data: str) -> None:
        what, _, rest = data.partition("|")
        act = getattr(self, "_do_" + what, None) if re.fullmatch(r"[a-z]{2,6}", what) else None
        if slot not in PLAYER_SLOTS or act is None:
            return
        with self._lock:
            why = act(slot, rest)
            if why:
                self._say(slot, why)

    @staticmethod
    def _number(text: str) -> int:
        return int(text) if re.fullmatch(r"\d{1,9}", text, re.ASCII) else -1

    def _mine(self, slot: int) -> Optional[int]:
        """The kingdom this player is king of."""
        k = self.of(slot)
        return k if k is not None and self.all[k]["king"] == slot else None

    def _do_found(self, slot: int, rest: str) -> str:
        color, _, name = rest.partition("|")
        name = social.clean_text(name)
        if self._number(color) not in range(COLORS):
            return ""
        if self.of(slot) is not None:
            return "You belong to a kingdom already."
        if self._serves(slot):
            return self._serves(slot)
        if not self._castles(slot):
            return "You need a castle or a town of your own to found a kingdom."
        if not _NAME.fullmatch(name):
            return "A kingdom's name has 3 to 24 letters."
        if any(v["name"].casefold() == name.casefold() for v in self.all.values()):
            return "There is a kingdom of that name."
        k = next((n for n in range(MOST) if n not in self.all), None)
        if k is None:
            return "There are %d kingdoms of players already." % MOST
        self.all[k] = {"name": name, "color": int(color), "king": slot, "members": [slot], "treasury": 0, "tax": 10,
                       "wars": {}, "truces": {}, "offers": {}, "due": {}, "lords": {}, "asked": {}}
        self.invited.pop(slot, None)
        self._brings_wars(k, slot)
        self._everybody("%s has founded %s!" % (self.name_of(slot), name))
        self._changed()
        return ""

    def _brings_wars(self, k: int, slot: int) -> None:
        """Who took a place from a kingdom is its enemy, also as a member. And
        the kingdom's enemies are his from now on."""
        for c in self._castles(slot):
            self._at_war(k, self.sieges.owners[c][1])
        self._part(k)

    def _part(self, k: int) -> None:
        """Nobody stays the ally of a player his kingdom is at war with."""
        for f in self.all[k]["wars"]:
            for p in self.all[k]["members"] if f - FACTION in self.all else []:
                for other in self.all[f - FACTION]["members"]:
                    self.allies.part(p, other)

    def _do_invite(self, slot: int, rest: str) -> str:
        k, other = self._mine(slot), self._number(rest)
        if k is None:
            return "Only a king can invite others."
        if other not in PLAYER_SLOTS or other == slot or not self.hub.link_up(other):
            return "This player is not here."
        if self.of(other) is not None:
            return "%s belongs to a kingdom already." % self.name_of(other)
        self.invited.setdefault(other, set()).add(k)
        self._say(other, "%s invites you to join %s. Open the kingdom menu in your camp to answer." % (
            self.name_of(slot), self.all[k]["name"]))
        self._changed(save=False)
        return "You have invited %s." % self.name_of(other)

    def _do_yes(self, slot: int, rest: str) -> str:
        k = self._number(rest)
        if k not in self.invited.get(slot, ()) or k not in self.all:
            return "This invitation is no longer open."
        if self.of(slot) is not None:
            return "You belong to a kingdom already."
        if self._serves(slot):
            return self._serves(slot)
        if self.sieges.siege_of(slot):
            return "Leave the siege first."
        self.invited.pop(slot, None)
        self.all[k]["members"].append(slot)
        self._brings_wars(k, slot)
        self._everybody("%s has joined %s." % (self.name_of(slot), self.all[k]["name"]))
        self._changed()
        self._sides_changed()
        return ""

    def _do_no(self, slot: int, rest: str) -> str:
        k = self._number(rest)
        if k in self.invited.get(slot, ()):
            self.invited[slot].discard(k)
            self._changed(save=False)
            if k in self.all:
                self._say(self.all[k]["king"], "%s does not want to join you." % self.name_of(slot))
        return ""

    def _do_leave(self, slot: int, _rest: str) -> str:
        k = self.of(slot)
        if k is None:
            return ""
        if self.sieges.siege_of(slot):
            return "Leave the siege first."
        self._everybody("%s has left %s." % (self.name_of(slot), self.all[k]["name"]))
        self._out(slot)
        return ""

    def _do_kick(self, slot: int, rest: str) -> str:
        k, other = self._mine(slot), self._number(rest)
        if k is None or other == slot or other not in self.all[k]["members"]:
            return ""
        if self.sieges.siege_of(other):
            return "%s is in a siege now." % self.name_of(other)
        self._everybody("%s has been sent away from %s." % (self.name_of(other), self.all[k]["name"]))
        self._out(other)
        return ""

    def _out(self, slot: int) -> None:
        """He leaves. What the king gave him goes back, what he took is his."""
        k = self.of(slot)
        v = self.all[k]
        v["members"].remove(slot)
        v["due"].pop(slot, None)
        for p in v["members"]:                   # nobody is attacked the same moment
            row = self.hub.store.alliance(slot, p)
            if row is None or row["state"] != "allied":
                self.hub.store.set_alliance(slot, p, "ended", slot, int(self.hub.world_hours))
        if not v["members"]:
            self._dissolve(k)
        else:
            if v["king"] == slot:
                heir = v.get("heir", -1)
                v["king"] = heir if heir in v["members"] else v["members"][0]
                self._tell(k, "%s is the new king of %s." % (self.name_of(v["king"]), v["name"]))
            if v.get("heir") in (slot, v["king"]):
                del v["heir"]
            v["due"].pop(v["king"], None)
            given = [c for c, o in self.sieges.owners.items() if o[0] == slot and o[3:] == [k] and self.sieges.walled(c)]
            for c in given:
                self.sieges.hand_over(c, v["king"], None)
        self._changed()
        self._sides_changed()

    def _dissolve(self, k: int) -> None:
        for troop in list(self.all[k]["lords"]):
            self._lord_leaves(k, troop, "left")
        members = self.all.pop(k)["members"]
        for v in self.all.values():              # the next one in its place has done nothing yet
            for part in ("wars", "truces", "offers"):
                v[part].pop(FACTION + k, None)
        for invited in self.invited.values():
            invited.discard(k)
        self.sieges.forget_gifts(k)
        self._changed()
        if members:
            self._sides_changed()

    def _do_heir(self, slot: int, rest: str) -> str:
        k, other = self._mine(slot), self._number(rest)
        if k is None or other == slot or other not in self.all[k]["members"]:
            return ""
        self.all[k]["heir"] = other
        self._tell(k, "%s will be king after %s." % (self.name_of(other), self.name_of(slot)))
        self._changed()
        return ""

    def _do_give(self, slot: int, rest: str) -> str:
        center, _, to = rest.partition("|")
        k, center, to = self._mine(slot), self._number(center), self._number(to)
        if k is None or to == slot or to not in self.all[k]["members"]:
            return ""
        if center not in self._castles(slot):
            return "You can only give away what is yours."
        if center in self.sieges.sieges:
            return "It is under siege."
        self.sieges.hand_over(center, to, k)
        self._say(to, "The king gives you a new fief. Leave soldiers in it.")
        self._say(slot, "%s has it now, with its villages and its garrison." % self.name_of(to))
        self._changed()
        return ""

    # ---- lords of the game ----
    def _lords(self) -> Dict[int, tuple]:
        """troop -> (faction, who holds him or -1) in the world's table"""
        out = {}
        for row in str(self.hub.npc_tables["NL"]["table"]).split(";"):
            if re.fullmatch(r"\d+,-?\d+,-?\d+", row, re.ASCII):
                troop, faction, jail = (int(n) for n in row.split(","))
                out[troop] = (faction, jail)
        return out

    def _lord_at(self, troop: int) -> Optional[tuple]:
        for row in str(self.hub.npc_tables["NP"]["table"]).split(";"):
            f = row.split(",")
            if f[0] == str(troop) and len(f) >= 3:
                return int(f[1]) / 1000, int(f[2]) / 1000
        return None

    def lord_odds(self, k: int, troop: int) -> int:
        """Percent. A kingdom with land draws them, and who has none himself wants some."""
        places = sum(1 for c in self.land(k) if self.sieges.walled(c))
        landless = not any(r[1] == str(troop) for r in self.sieges._rows().values())
        return 10 + 10 * min(places, 4) + (30 if landless else 0)

    def _tell_lord(self, k: int, what: str, troop: int, players=None) -> None:
        for p in self.all[k]["members"] if players is None else players:
            if self.hub.link_up(p):
                self.hub.send_event(p, "KLORD", "%s|%d|%s" % (what, troop, self.all[k]["name"]))

    def _do_lord(self, slot: int, rest: str) -> str:
        k, troop = self._mine(slot), self._number(rest)
        if k is None:
            return "Only a king can ask lords to serve him."
        v, hour = self.all[k], int(self.hub.world_hours)
        faction, jail = self._lords().get(troop, (0, 0))
        if troop not in KNIGHTS or faction not in NPC_KINGDOMS or jail != -1:
            return "This lord cannot join you."
        at, here = self._lord_at(troop), self.sieges.place_of(slot)
        if not at or not here or (at[0] - here[0]) ** 2 + (at[1] - here[1]) ** 2 > LORD_RANGE ** 2:
            return "He is too far away."
        if len(v["lords"]) >= LORDS_PER_PLACE * sum(1 for c in self.land(k) if self.sieges.walled(c)):
            return "A kingdom has at most %d lords for each of its castles and towns." % LORDS_PER_PLACE
        left = v["asked"].get(troop, 0) - hour
        if left > 0:
            return "He has said no. Ask him again in %d days." % (left // DAY + 1)
        if v["treasury"] < LORD_GIFT:
            return "He wants %d denars from your treasury. There are %d." % (LORD_GIFT, v["treasury"])
        if self.dice.randrange(100) >= self.lord_odds(k, troop):
            v["asked"][troop] = hour + ASK_AGAIN
            self._tell_lord(k, "no", troop, [slot])
        else:
            v["treasury"] -= LORD_GIFT
            v["lords"][troop] = self.home.pop(troop, faction)
            self._tell_lord(k, "yes", troop)
        self._changed()
        return ""

    def _do_unlord(self, slot: int, rest: str) -> str:
        k, troop = self._mine(slot), self._number(rest)
        if k is not None and troop in self.all[k]["lords"]:
            self._lord_leaves(k, troop, "sent")
            self._changed()
        return ""

    def _lord_leaves(self, k: int, troop: int, what: str) -> None:
        self.home[troop] = self.all[k]["lords"].pop(troop)
        self._tell_lord(k, what, troop)

    def _gone_home(self) -> None:
        """The world host has taken them back into their old kingdoms."""
        if self.home:
            now = self._lords()
            there = [t for t, f in self.home.items() if now.get(t, (0, 0))[0] == f]
            for t in there:
                del self.home[t]
            if there:
                self._changed()

    def _do_war(self, slot: int, rest: str) -> str:
        k, f = self._mine(slot), self._number(rest)
        if k is None or f == FACTION + k or not self._kingdom(f) or f in self.all[k]["wars"]:
            return ""
        left = self.all[k]["truces"].get(f, 0) - int(self.hub.world_hours)
        if left > 0:
            return "You have sworn peace for %d more days." % (left // DAY + 1)
        if f in NPC_KINGDOMS:
            self._at_war(k, f)
        else:
            self._between(k, f - FACTION, "wars", int(self.hub.world_hours))
            self._part(k)
        self._everybody("%s has declared war on %s!" % (self.all[k]["name"], self.name(f)))
        self._changed()
        return ""

    def _between(self, k: int, j: int, part: str, hour: int) -> None:
        """Two kingdoms of players: it is the same for both."""
        for a, b in ((k, j), (j, k)):
            for old in ("wars", "truces", "offers"):
                self.all[a][old].pop(FACTION + b, None)
            self.all[a][part][FACTION + b] = hour

    def _peace_between(self, k: int, j: int) -> str:
        v, them, hour = self.all[k], self.all[j], int(self.hub.world_hours)
        if FACTION + j not in v["offers"]:
            if FACTION + k in them["offers"]:
                return "%s has not answered your offer yet." % them["name"]
            them["offers"][FACTION + k] = hour + OFFER
            self._tell(j, "%s offers peace. The king has %d days to accept." % (v["name"], OFFER // DAY))
            self._changed()
            return "You have offered peace to %s. The war goes on until they accept." % them["name"]
        self._between(k, j, "truces", hour + TRUCE)
        self.sieges.call_off(v["members"], FACTION + j)
        self.sieges.call_off(them["members"], FACTION + k)
        self._everybody("%s and %s have made peace." % (v["name"], them["name"]))
        self._changed()
        return ""

    def price(self, k: int, faction: int) -> int:
        """What peace costs: they want something for the places they lost."""
        if faction in self.all[k]["offers"]:
            return 0
        lost = sum(1 for c, o in self.land(k).items() if o[1] == faction and self.sieges.walled(c))
        return PEACE_PRICE + PRICE_PER_PLACE * lost

    def _do_peace(self, slot: int, rest: str) -> str:
        k, f = self._mine(slot), self._number(rest)
        if k is None or f not in self.all[k]["wars"]:
            return ""
        if f not in NPC_KINGDOMS:
            return self._peace_between(k, f - FACTION)
        v, hour, them = self.all[k], int(self.hub.world_hours), self.faction_name(f)
        left = v["wars"][f] + MIN_WAR - hour
        if left > 0 and f not in v["offers"]:
            return "%s does not want to talk yet. Ask again in %d days." % (them, left // DAY + 1)
        price = self.price(k, f)
        if v["treasury"] < price:
            return "%s wants %d denars for peace. There are %d in the treasury." % (them, price, v["treasury"])
        v["treasury"] -= price
        del v["wars"][f]
        v["offers"].pop(f, None)
        v["truces"][f] = hour + TRUCE
        self.sieges.recognise([c for c, o in self.land(k).items() if o[1] == f])
        self.sieges.call_off(v["members"], f)
        self._everybody("%s and %s have made peace." % (v["name"], them))
        self._changed()
        return ""

    def _do_tax(self, slot: int, rest: str) -> str:
        k, tax = self._mine(slot), self._number(rest)
        if k is None or tax not in TAXES or tax == self.all[k]["tax"]:
            return ""
        self.all[k]["tax"] = tax
        self._tell(k, "The members of %s now pay %d%% of the income of their land." % (self.all[k]["name"], tax))
        self._changed()
        return ""

    # ---- the treasury ----
    def _do_pay(self, slot: int, rest: str) -> str:
        return self._money(slot, rest, "pay")

    def _do_take(self, slot: int, rest: str) -> str:
        return self._money(slot, rest, "take") if self._mine(slot) is not None else "Only the king opens the treasury."

    def _do_due(self, slot: int, rest: str) -> str:
        return self._money(slot, "0|" + rest, "due")

    def _money(self, slot: int, rest: str, what: str) -> str:
        """Gold lives in the player's game, so this works like a trade: his
        state and the treasury change in one step, and his game takes it over."""
        gold, _, state = rest.partition("|")
        k, gold, hub = self.of(slot), self._number(gold), self.hub
        if k is None:
            return ""
        v = self.all[k]
        if self.busy(slot):
            return "" if what == "due" else "Not now."
        with hub.state_lock:
            if not state or not hub.player_save(slot, state):
                return "" if what == "due" else "The server did not accept what your game reports. Try again."
            if what == "due":
                gold = min(v["due"].get(slot, 0), int(state.split("|")[2]))
            if gold <= 0:
                return ""
            if what == "take" and gold > v["treasury"]:
                return "There are only %d denars in the treasury." % v["treasury"]
            if what != "take" and v["treasury"] + gold > audit.MAX_INT:
                return "The treasury is full."
            old = v["treasury"], dict(v["due"])
            paid = trade.Offer(gold)

            def after(number: int) -> Dict[int, str]:
                give, get = (trade.Offer(), paid) if what == "take" else (paid, trade.Offer())
                return {slot: trade.swapped(hub.player_state[slot], give, get, 0, number)}
            v["treasury"] += -gold if what == "take" else gold
            if what == "due":
                v["due"][slot] -= gold
                if not v["due"][slot]:
                    del v["due"][slot]
            try:
                number, new = hub.store.swap(slot, HOST_SLOT, "treasury %s %d" % (what, gold), "-", after, self._row())
            except Exception as exc:  # noqa: BLE001  nothing was changed
                v["treasury"], v["due"] = old
                if isinstance(exc, trade.Refused):
                    return "" if what == "due" else "You do not have that much gold."
                hub.log_err("TREASURY of %s could not be saved: %r" % (v["name"], exc))
                return "It could not be saved. Nothing was paid."
            hub.player_state.update(new)
        hub.log_ok("TREASURY %d: slot %d %s %d, now %d" % (number, slot, what, gold, v["treasury"]))
        hub.put_back(slot, now=True)
        self._changed(save=False)
        return {"pay": "You paid %d denars into the treasury.", "take": "You took %d denars out of the treasury.",
                "due": "You paid %d denars of tax to your kingdom."}[what] % gold
