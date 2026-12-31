"""Trade: whatever is cut off at whatever moment, nothing is lost or doubled."""
import itertools
import random

import pytest
from fake_player import wait_for

import controller
import trade

TAIL = "|-|?|-|-|-|"
A = "1|2|500|11:20:3/12:5:0|0:7:0:0/10:100:0:0/11:101:2:0/12:102:0:50" + TAIL + "0"
B = "3|4|900|12:4:1/13:9:0|10:200:1:0" + TAIL + "0"
GIVE_A = "300|10:100:0:0/12:102:0:50|11:15"      # 300 gold, two items, fifteen soldiers
GIVE_B = "50|10:200:1:0|13:9"


STARTS = itertools.count(1)


class Game:
    """What the player's game does with the events, as lua_dual.lua does it."""

    def __init__(self, server, slot, state=None):
        self.server, self.slot = server, slot
        self.p = server.join(slot)
        self.p._next = next(STARTS) * 1000               # event numbers of every start are new ones
        self.state = state
        self.p.event("HELLO", "lua")
        saved = self.p.wait_event("PRESTORE")
        if saved != "none":
            self.state = saved
        else:
            self.save()

    def save(self):
        eid = self.p.event("PSAVE", self.state)
        self.p.wait_line("ACK", lambda s: s == "ACK|" + eid)

    def trd(self, *fields):
        self.p.event("TRD", "|".join(str(f) for f in fields))

    def events(self, what):
        return [e[2].split("|", 1)[1] for e in list(self.p.events) if e[1] == "TRD" and e[2].split("|")[0] == what]

    def wait(self, what, match=lambda d: True):
        return wait_for(lambda: next((d for d in reversed(self.events(what)) if match(d)), None),
                        what="TRD %s on slot %d" % (what, self.slot))

    def view(self, **want):
        """The newest view, once it looks like this: rev, mine, his."""
        def newest():
            f = (self.events("view") or ["||||"])[-1].split("|")
            got = {"rev": f[1], "mine": f[2], "his": f[3]}
            return f if all(got[k] == str(v) for k, v in want.items()) else None
        return wait_for(newest, what="view %s on slot %d" % (want, self.slot))

    def ok(self, tid, rev, state=None, cap=40):
        self.trd("ok", tid, rev, cap, state or self.state)

    def take_over(self):
        """The map runs again: a finished trade is taken over."""
        for ev in self.p.events:
            if ev[1] == "TRD" and ev[2].startswith("done|"):
                _, no, state = ev[2].split("|", 2)
                if int(no) > trade.trade_no(self.state):
                    self.state = state
            elif ev[1] == "PFIX":
                self.state = ev[2]


def owned(server):
    return trade.totals([server.hub.player_state[0], server.hub.player_state[1]])


def two(server):
    a, b = Game(server, 0, A), Game(server, 1, B)
    for g in (a, b):
        g.p.x, g.p.y = 100000, 100000
    wait_for(lambda: all(controller.WORLD.players[controller.slot_name(s)]["x"] == 100 for s in (0, 1)),
             what="both on the map")
    return a, b


def opened(server):
    a, b = two(server)
    a.trd("ask", 1)
    tid = b.wait("ask").split("|")[0]
    b.trd("yes", tid)
    a.wait("open"), b.wait("open")
    return a, b, tid


def offered(server):
    a, b, tid = opened(server)
    a.trd("offer", tid, GIVE_A)
    a.view(rev=1)
    b.trd("offer", tid, GIVE_B)
    a.view(rev=2), b.view(rev=2)
    return a, b, tid


def test_the_swap(server):
    a, b, tid = offered(server)
    before = trade.totals([A, B])
    assert "|".join(a.view(rev=2)[4:]) == GIVE_A + "|" + GIVE_B
    a.ok(tid, 2)
    b.view(his=1)
    assert server.hub.player_state[0] == A
    b.ok(tid, 2)
    done = a.wait("done").split("|", 1)
    b.wait("done")
    a.take_over(), b.take_over()
    no = done[0]
    assert a.state == "1|2|250|11:5:3/12:5:0/13:9:0|0:7:0:0/10:200:1:0/11:101:2:0" + TAIL + no
    assert b.state == "3|4|1150|12:4:1/11:15:0|10:100:0:0/11:102:0:50" + TAIL + no
    assert owned(server) == before == trade.totals([a.state, b.state])
    assert server.db.load_players() == {0: a.state, 1: b.state}
    a.save(), b.save()                                # both go on from there
    assert server.hub.player_state == {0: a.state, 1: b.state}
    assert not controller.TRADES.busy(0)


def test_a_changed_offer_takes_both_agreements_back(server):
    a, b, tid = offered(server)
    a.ok(tid, 2)
    b.view(his=1)
    b.trd("offer", tid, "0|-|-")                      # he agreed to something else
    a.view(rev=3, mine=0)
    b.ok(tid, 3)
    a.view(rev=3, his=1, mine=0)
    a.ok(tid, 2)                                      # too late: for the old offer
    a.view(rev=3, mine=0)
    assert not a.events("done") and owned(server) == trade.totals([A, B])


def test_an_agreement_can_be_taken_back(server):
    a, b, tid = offered(server)
    a.ok(tid, 2)
    b.view(his=1)
    a.trd("back", tid)
    b.view(his=0)
    b.ok(tid, 2)
    a.view(his=1, mine=0)
    assert not a.events("done")


@pytest.mark.parametrize("offer", ["1|-", "x|-|-", "-5|-|-", "99999999999|-|-", "0|5:7:0:0|-", "0|10:1:0:0/10:1:0:0|-",
                                   "0|-|11:0", "0|-|11:3/11:3", "0|-|11:-3", "0|10:1:0|-"])
def test_not_an_offer(server, offer):
    a, b, tid = opened(server)
    a.trd("offer", tid, offer)
    a.trd("offer", tid, "7|-|-")
    assert a.view(rev=1)[4:7] == ["7", "-", "-"]


@pytest.mark.parametrize("offer,why", [("501|-|-", "Anna does not have that much gold."),
                                       ("0|10:999:0:0|-", "Anna no longer has an item of the offer."),
                                       ("0|-|11:18", "Anna no longer has the soldiers of the offer."),   # 3 are wounded
                                       ("0|-|77:1", "Anna no longer has the soldiers of the offer.")])
def test_nobody_gives_what_he_does_not_have(server, offer, why):
    a, b, tid = opened(server)
    a.trd("offer", tid, offer)
    b.view(rev=1)
    a.ok(tid, 1), b.ok(tid, 1)
    assert b.p.wait_event("MSG") == "[WoR] " + why
    a.view(rev=1, mine=0, his=0)
    assert server.hub.player_state == {0: A, 1: B}


def test_a_full_bag(server):
    a, b, tid = offered(server)
    a.ok(tid, 2)
    b.ok(tid, 2, cap=11)
    assert a.p.wait_event("MSG") == "[WoR] Boris has no room for 2 items."
    assert server.hub.player_state == {0: A, 1: B}


def test_the_agreement_counts_what_he_has_now(server):
    a, b, tid = offered(server)
    b.ok(tid, 2)
    a.view(his=1)
    a.ok(tid, 2, A.replace("|500|", "|200|"))         # spent since his last report
    assert b.p.wait_event("MSG") == "[WoR] Anna does not have that much gold."


def test_impossible_goods_do_not_get_into_a_trade(server):
    a, b, tid = offered(server)
    a.ok(tid, 2, A.replace("|500|", "|900000|"))
    assert "did not accept" in b.wait("end")
    assert server.hub.player_state[0] == A


def test_a_report_from_before_the_swap_does_not_undo_it(server, monkeypatch):
    a, b, tid = offered(server)
    a.ok(tid, 2), b.ok(tid, 2)
    a.wait("done")
    after = dict(server.hub.player_state)
    a.save()                                          # not taken over yet: the old goods
    assert server.hub.player_state == after
    assert len(a.events("done")) == 1                 # it is already on its way
    monkeypatch.setattr("link_server.PUT_BACK_SEC", 0.0)
    a.save()
    wait_for(lambda: len(a.events("done")) == 2, what="the state again")
    a.take_over()
    a.save()
    assert server.hub.player_state == after


def test_a_state_from_a_newer_database_is_put_back(server):
    a, _b = two(server)
    a.state = a.state[:-1] + "99"
    a.save()
    assert a.p.wait_event("PFIX") == A and server.hub.player_state[0] == A


# ---- the connection or the game ends at every step ----
STEPS = ("asked", "open", "offered", "one agreed", "both agreed", "taken over")


def go_to(server, step):
    if step == "asked":
        a, b = two(server)
        a.trd("ask", 1)
        b.wait("ask")
        return a, b
    if step == "open":
        return opened(server)[:2]
    a, b, tid = offered(server)
    if step != "offered":
        a.ok(tid, 2)
        b.view(his=1)
    if step in ("both agreed", "taken over"):
        b.ok(tid, 2)
        a.wait("done"), b.wait("done")
    if step == "taken over":
        a.take_over(), b.take_over()
        a.save(), b.save()
    return a, b


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("step", STEPS)
def test_a_game_ends(server, step, who):
    before = trade.totals([A, B])
    pair = go_to(server, step)
    pair[who].p.close()
    again = Game(server, who)                          # crashed before it took anything over
    other = pair[1 - who]
    other.take_over()
    other.save(), again.save()
    assert owned(server) == before == trade.totals([again.state, other.state])
    swapped = step in ("both agreed", "taken over")
    assert (server.hub.player_state[0] != A) == swapped
    if not swapped:
        other.wait("end")
        assert not controller.TRADES.busy(0) and not controller.TRADES.busy(1)


@pytest.mark.parametrize("who", [0, 1])
@pytest.mark.parametrize("step", STEPS)
def test_a_line_drops_and_comes_back(server, step, who):
    """The game goes on; what it sent or missed is sent again."""
    before = trade.totals([A, B])
    pair = go_to(server, step)
    old = pair[who].p
    old.close()
    wait_for(lambda: who not in server.hub._conns, what="the drop")
    pair[who].p = server.join(who)
    pair[who].p._next = old._next + 100
    if step == "both agreed":
        pair[who].state = [A, B][who]
        pair[who].p.events += old.events
    pair[who].take_over(), pair[1 - who].take_over()
    pair[0].save(), pair[1].save()
    assert owned(server) == before == trade.totals([pair[0].state, pair[1].state])


@pytest.mark.parametrize("step", STEPS)
def test_the_server_restarts(start_server, step):
    server = start_server()
    before = trade.totals([A, B])
    a, b = go_to(server, step)
    states = a.state, b.state
    server = start_server()
    assert owned(server) == before
    # The games are still running and know nothing of a swap they did not take over.
    a, b = [type("G", (Game,), {"__init__": lambda self, *x: None})() for _ in range(2)]
    for g, slot in ((a, 0), (b, 1)):
        g.server, g.slot, g.state, g.p = server, slot, states[slot], server.join(slot)
        g.p._next = next(STARTS) * 1000
        g.save()
        if server.hub.player_state[slot] != g.state:
            g.wait("done")
            g.take_over()
            g.save()
    assert owned(server) == before == trade.totals([a.state, b.state])


@pytest.mark.parametrize("fail_at", [1, 2])
def test_the_database_fails_in_the_middle(server, monkeypatch, fail_at):
    a, b, tid = offered(server)
    a.ok(tid, 2)
    b.view(his=1)
    real, calls = server.db.save_player, []

    def broken(slot, state):
        if state.split("|")[10] != "0":
            calls.append(slot)
            if len(calls) == fail_at:
                raise OSError("disk full")
        real(slot, state)

    monkeypatch.setattr(server.db, "save_player", broken)
    b.ok(tid, 2)
    assert "Nothing was exchanged" in a.p.wait_event("MSG")
    assert server.db.load_players() == server.hub.player_state == {0: A, 1: B}
    monkeypatch.undo()
    a.view(mine=0, his=0)
    a.ok(tid, 2), b.ok(tid, 2)                        # and then it works
    a.wait("done")
    assert owned(server) == trade.totals([A, B])


def test_both_agree_at_the_same_moment(server):
    a, b, tid = offered(server)
    a.ok(tid, 2), b.ok(tid, 2), a.ok(tid, 2), b.ok(tid, 2)
    a.wait("done"), b.wait("done")
    assert len(a.events("done")) == len(b.events("done")) == 1
    assert server.db._one("SELECT COUNT(*) AS n FROM trades")["n"] == 1


# ---- who may trade ----
def test_too_far_away(server):
    a, b = two(server)
    b.p.x = 200000
    wait_for(lambda: controller.WORLD.players[controller.slot_name(1)]["x"] == 200, what="the ride")
    a.trd("ask", 1)
    assert a.p.wait_event("MSG") == "[WoR] Boris is too far away to trade."


def test_no_trade_during_a_battle_and_no_battle_during_a_trade(server):
    a, b, tid = opened(server)
    server.duel(0, controller.DUEL_CHALLENGE)
    assert a.p.wait_event("MSG") == "[WoR] Boris is trading." and not controller.WORLD.fights
    assert controller.start_pve_battle(0, "Q", "5", "21:4") == "you are trading"
    b.trd("end", tid)
    assert "Boris ended the trade" in a.wait("end")
    assert controller.start_pve_battle(0, "Q", "5", "21:4") == ""
    a.trd("ask", 1)
    wait_for(lambda: any("busy with a battle" in e[2] for e in a.p.events), what="the refusal")


def test_the_third_player_waits(server):
    a, b, tid = opened(server)
    c = Game(server, 2, B)
    c.trd("ask", 0)
    assert c.p.wait_event("MSG") == "[WoR] Anna is trading with someone else."
    c.trd("ok", tid, 0, 40, B)
    c.wait("end")


def test_an_unanswered_question_ends(server, monkeypatch):
    monkeypatch.setattr(trade, "ASK_SEC", 0.5)
    a, b = two(server)
    a.trd("ask", 1)
    assert "Nobody answered" in a.wait("end") and b.wait("end")


def test_many_random_swaps_keep_the_sum():
    rng = random.Random(6)
    states = [A, B]
    want = trade.totals(states)
    done = 0
    for number in range(1, 400):
        offers = []
        for s in states:
            f = s.split("|")
            bag = [tuple(int(v) for v in p.split(":")) for p in f[4].split("/") if ":" in p]
            men = [tuple(int(v) for v in p.split(":")) for p in f[3].split("/") if ":" in p]
            offers.append(trade.Offer(rng.randint(0, int(int(f[2]) * 1.1)),
                                      {b[0]: b[1:] for b in bag if b[0] >= 10 and rng.random() < 0.4},
                                      {t: rng.randint(1, n) for t, n, _w in men if rng.random() < 0.4}))
            assert str(trade.Offer.parse(*str(offers[-1]).split("|"))) == str(offers[-1])
        try:
            states = [trade.swapped(states[i], offers[i], offers[1 - i], 14, number) for i in (0, 1)]
            done += 1
        except trade.Refused:
            pass
        assert trade.totals(states) == want
    assert done > 50
