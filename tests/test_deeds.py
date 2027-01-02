"""What a player has made of himself: out of one game, over the server, into the next."""
import audit
import pytest
import trade
from fake_player import wait_for
from test_map_lua import NATIVE
from test_rp_quiet import quiet  # noqa: F401
from test_towns_lua import ENGINE, Client

MORE = r"""
purse, bags, books, factions = { [0] = 1000 }, {}, {}, {}
local L = game.op
L.store_troop_gold = function(t) return purse[t] or 0 end
function game.troop_add_gold(t, n) purse[t] = (purse[t] or 0) + n end
function game.troop_remove_gold(t, n) purse[t] = (purse[t] or 0) - n end
local function bag(t) bags[t] = bags[t] or {}; return bags[t] end
function put(t, slot, item, amount) bag(t)[slot] = { item, 0, amount or 0 } end
L.troop_get_inventory_capacity = function() return 30 end
L.troop_get_inventory_slot = function(t, s) return bag(t)[s] and bag(t)[s][1] or -1 end
L.troop_get_inventory_slot_modifier = function(t, s) return bag(t)[s][2] end
L.troop_inventory_slot_get_item_amount = function(t, s) return bag(t)[s][3] end
function game.troop_set_inventory_slot(t, s, it) bag(t)[s] = it >= 0 and { it, 0, 0 } or nil end
function game.troop_set_inventory_slot_modifier(t, s, m) bag(t)[s][2] = m end
function game.troop_inventory_slot_set_item_amount(t, s, n) bag(t)[s][3] = n end
L.item_get_slot = function(i, s) return (books[i] or {})[s] or 0 end
function game.item_set_slot(i, s, v) books[i] = books[i] or {}; books[i][s] = v end
function game.troop_set_faction(t, f) factions[t] = f end
for c = 44, 201 do W.parties[c] = { x = 0, y = 0, slots = {}, name = "", active = true, bhvr = 0 } end
for c = 22, 201 do W.parties[c].slots[7] = -1 end
-- A new game has these of its own.
for _, s in ipairs({ 30, 34 }) do game.troop_set_slot(0, s, -1); game.troop_set_slot(400, s, -1) end
game.troop_set_slot(240, 74, 3)
for t = 239, 891 do game.troop_set_slot(t, 38, -1) end
net, owed = 312, 0
function W.scripts.remote_player_week_account()
  game.gvar.g_rp_week_net, game.gvar.g_player_debt_to_party_members = net, owed
  purse[0] = purse[0] + net
end
game.script.remote_player_week_account = "remote_player_week_account"
hours = 5000
L.store_current_hours = function() return hours end
"""


class Player(Client):
    ENGINE = ENGINE + MORE
    STATE = audit.START

    def say(self, kind, data):
        super().say(kind, self.STATE if kind == "PRESTORE" else data)

    def saved(self):
        for _ in range(300):
            self.frame(50)
        return self.sent("PSAVE")[-1]

    def deeds(self):
        return self.saved().split("|")[12].split(";")


@pytest.fixture
def play(tmp_path, monkeypatch):
    def go(state=audit.START):
        folder = tmp_path / str(len(list(tmp_path.iterdir())))
        folder.mkdir()
        monkeypatch.setattr(Player, "STATE", state)
        return Player(folder, monkeypatch)
    return go


def lived(p):
    """A while later: he has done all there is to do."""
    p.rt.execute(r"""
        local G, P, set = game.gvar, W.parties, game.troop_set_slot
        G.player_honor, G.player_right_to_rule, G.g_player_court, G.tragic_poem_recitations = -7, 22, 30, 1
        P[22].slots[26], P[150].slots[26] = 12, -40                  -- a town and a village
        P[25].slots[137], P[25].slots[138], P[25].slots[139] = 330, 1, 4
        P[44].slots[7], P[44].slots[47] = 0, 77                      -- his own castle, not yet paid
        P[45].slots[47] = 500                                        -- somebody else's
        set(712, 5, 1); set(400, 5, 2); set(400, 22, 60); set(300, 38, 1); set(300, 22, 9)
        set(0, 30, 400); set(400, 30, 0)
        set(240, 74, 1); set(240, 90, 2); set(240, 141, 500)
        game.item_set_slot(82, 2, 8); game.item_set_slot(81, 3, 1)
        purse[921] = 4000
        put(921, 10, 7); put(921, 12, 90, 30); put(896, 10, 331, 2); put(896, 3, 400); put(894, 10, 333)
    """)


DEEDS = ("w29;gplayer_right_to_rule,22;gplayer_honor,-7;gg_player_court,30;gtragic_poem_recitations,1;c22,26=12;"
         "c25,137=330,138=1,139=4;c44,47=77;c150,26=-40;t0,30=400;t240,74=1,90=2;t300,38=1;t400,5=2,22=60;t712,5=1;"
         "b81,3=1;b82,2=8").split(";")
BOXES = "921,4000,10:7:0:0/12:90:0:30;896,0,10:331:0:2"


def test_a_new_player_has_done_nothing(play):
    state = play().saved()
    assert state.split("|")[12:] == ["w29", "-"] and not audit.problem(state)


def test_all_of_it_is_reported(play):
    p = play()
    lived(p)
    state = p.saved()
    assert sorted(state.split("|")[12].split(";")) == sorted(DEEDS)
    assert state.split("|")[13] == BOXES and not audit.problem(state)


SCREENS = ((3, False), (6, False), (7, False), (10, True), (12, True), (18, True))


@pytest.mark.parametrize("screen, kept", SCREENS)
def test_what_he_buys_in_a_town_is_his_at_once(tmp_path, monkeypatch, screen, kept):
    """2.1.2027: a game that ended in a town gave the money back, and the companion stayed."""
    (tmp_path / "wor_native.lua").write_text(NATIVE.replace("names = {", 'names = { [7] = "inventory", [10] = "mission", [18] = "game_menu",'))
    monkeypatch.setattr(Player, "STATE", audit.START)
    p = Player(tmp_path, monkeypatch)
    before, week = p.saved().split("|"), p.rt.eval("hours")
    p.rt.execute("purse[0] = 77; hours = hours + 400; L = game.op; W.parties[0].x = W.parties[0].x + 5")
    native = p.rt.globals().fake_native
    told = len(p.sent("PSAVE"))
    for _ in range(300):
        p.W.t += 50
        native.frame(screen)
    new = p.sent("PSAVE")[told:]
    assert len(new) == kept
    if kept:
        after = new[0].split("|")
        assert after[2] == "77" and after[:2] == before[:2]      # he stands where he was
        assert after[12] == before[12]                           # the week's account waits for the map
        assert p.rt.eval("hours") == week + 400


@pytest.mark.parametrize("dead", [False, True])
def test_soldiers_on_their_way_are_not_lost_twice(tmp_path, monkeypatch, dead):
    (tmp_path / "wor_native.lua").write_text(NATIVE.replace("names = {", 'names = { [18] = "game_menu",'))
    monkeypatch.setattr(Player, "STATE", audit.START)
    p = Player(tmp_path, monkeypatch)
    p.saved()
    told = len(p.sent("PSAVE"))
    if dead:
        p.link(*p.keep, "EV|s99|TOLL|9|0|46:3||0|0||")     # a battle has cost him three men
    else:
        p.rt.execute("wor_siege.open = { c = 78 }")         # he has been at the garrison
    p.rt.execute("purse[0] = 77")
    for _ in range(300):
        p.W.t += 50
        p.rt.globals().fake_native.frame(18)
    assert len(p.sent("PSAVE")) == told


@pytest.mark.parametrize("screen, taken_over", [(18, True), (10, False)])
def test_the_servers_word_counts_in_a_menu_too(tmp_path, monkeypatch, screen, taken_over):
    (tmp_path / "wor_native.lua").write_text(NATIVE.replace("names = {", 'names = { [10] = "mission", [18] = "game_menu",'))
    monkeypatch.setattr(Player, "STATE", audit.START)
    p = Player(tmp_path, monkeypatch)
    paid = p.saved().split("|")
    paid[2] = "350"                                            # a building for 650
    p.link(*p.keep, "EV|s99|PFIX|" + "|".join(paid))
    for _ in range(40):
        p.W.t += 50
        p.rt.globals().fake_native.frame(screen)
    assert p.rt.eval("purse[0]") == (350 if taken_over else 1000)
    assert p.saved().split("|")[2] == "350"


def test_the_next_game_has_it_again(play):
    p = play()
    lived(p)
    state = p.saved()
    q = play(state)
    q.W.parties[44].slots[7] = 0                # the sieges' news comes later
    assert q.saved().split("|")[12:] == state.split("|")[12:]
    assert q.G.player_honor == -7 and q.g.purse[921] == 4000 and q.g.bags[921][12][3] == 30
    # She knows it too, and is of his kingdom.
    assert q.troop(30, 400) == 0 and q.troop(34, 400) == -1 and q.g.factions[400] == 0
    assert q.slot(26, 150) == -40 and q.slot(47, 45) == 0


def test_a_step_back_takes_away_what_was_not_there(play):
    p = play()
    before = p.saved()
    lived(p)
    p.saved()
    Client.say(p, "PFIX", before)
    for _ in range(40):
        p.frame(50)
    assert p.saved().split("|")[12] == "w29"
    assert p.troop(74) == 3 and p.troop(30, 0) == -1          # as a new game has them


def test_a_state_from_before_leaves_the_game_as_it_is(play):
    p = play("10|20|500|-|-|-|?|-|-|-|3|2600")
    assert p.troop(7, 0) == 2600 and p.troop(74) == 3 and p.deeds() == ["w29"]


# ---- the week ----
def test_a_week_that_ends_is_paid(play):
    p = play()
    assert p.g.purse[0] == 1000
    p.g.hours = 5100                            # 5040 begins a week
    assert p.deeds() == ["w30"] and p.g.purse[0] == 1312
    assert p.G.g_next_pay_time == 31 * 168 and any("+312 denars" in s for s in p.said())
    p.saved()
    assert p.g.purse[0] == 1312


def test_who_cannot_pay_is_told_what_he_owes(play):
    p = play("10|20|500|-|-|-|?|-|-|-|3|2600|w29,gg_player_debt_to_party_members,400|-")
    p.rt.execute("""
      function W.scripts.remote_player_week_account()       -- the game's own sum has the old debt in it
        local G = game.gvar
        G.g_rp_week_net, G.g_rp_week_gone = -300 - G.g_player_debt_to_party_members, 3
        G.g_player_debt_to_party_members, purse[0] = 200, 0
      end""")
    p.g.game.gvar.g_player_debt_to_party_members = 400
    p.saved()
    p.g.hours = 5100
    p.saved()
    said = " ".join(p.said())
    assert "Your account: -300 denars" in said and "You owe your people 200 denars" in said and "3 of your men" in said


def test_who_was_away_pays_once(play):
    p = play("10|20|500|-|-|-|?|-|-|-|3|2600|w12|-")
    p.g.net, p.g.owed = -200, 50
    p.saved()
    assert p.g.purse[0] in (300, 812)           # the account may come before the test sets its own sum
    assert p.deeds() == ["w29", "gg_player_debt_to_party_members,50"] or p.g.purse[0] == 812


def test_no_account_before_the_clock_is_right(play):
    p = play("10|20|500|-|-|-|?|-|-|-|3|2600|w29|-")
    p.g.hours = 9000
    p.rt.execute("link_hours = 1")
    p.keep = [*p.keep, "CLK|12000"]             # the world is far ahead of this game
    p.link(*p.keep)
    p.saved()
    assert p.g.purse[0] == 500


def test_the_account_is_the_games_own_without_the_window(quiet):  # noqa: F811
    module, op = quiet
    window = [(op.presentation_set_duration, 999999), (op.create_text_overlay, "reg1", "x", 0), op.try_begin,
              (op.eq, "$g_apply_budget_report_to_gold", 1), (op.overlay_set_color, "reg1", 5), (op.try_end,),
              (op.val_mul, ":var17", -1), (op.position_set_x, "pos1", 3), (op.assign, "$debt", ":var72")]
    book = [("other", 0, 0, []), ("budget_report", 0, 0, [(-99, window), (-98, [])])]
    assert module.week_account(book) == [
        (op.assign, "$g_apply_budget_report_to_gold", 1), op.try_begin, (op.eq, "$g_apply_budget_report_to_gold", 1),
        (op.try_end,), (op.assign, "$g_rp_week_net", ":var17"), (op.val_mul, ":var17", -1),
        (op.assign, "$debt", ":var72"), (op.assign, "$g_apply_budget_report_to_gold", 0)] + module.UNPAID
    triggers = [(168, [(op.assign, "$g_next_pay_time", 1), (op.start_presentation, "prsnt_budget_report")]), (1, [("x",)])]
    module.apply_simple_triggers(triggers)
    assert triggers == [(168, []), (1, [("x",)])]


# ---- the server ----
OLD = "10|20|500|11:5:0|-|-|?|-|-|-|0|2500"


def state(deeds="w29", boxes="-", gold=500):
    return "10|20|%d|11:5:0|-|-|?|-|-|-|0|2500|%s|%s" % (gold, deeds, boxes)


@pytest.mark.parametrize("deeds,boxes", [("w29;;", "-"), ("gos.exit,1", "-"), ("c22", "-"), ("c22,26=", "-"), ("x1,2=3", "-"),
                                         ("w29", "921"), ("w29", "921,5"), ("w29", "921,9999999999,-"), ("w29", "921,-5,-")])
def test_what_is_no_record_is_refused(deeds, boxes):
    assert audit.problem(state(deeds, boxes))


@pytest.mark.parametrize("new,why", [
    (state("gplayer_honor,500"), "honour"), (state("gplayer_right_to_rule,99"), "right to rule"),
    (state("c22,26=100;c23,26=101"), "relation"), (state(boxes="921,200000,-"), "gold"),
    (state(";".join("c%d,137=330" % c for c in range(22, 30))), "enterprise"),
    (state(boxes="921,0," + "/".join("%d:5:0:1" % s for s in range(10, 90))), "items")])
def test_nobody_is_honoured_for_nothing(new, why):
    a = audit.Audit(prices={5: 9000})
    verdict, reason = a.check(0, OLD, new)
    assert verdict == audit.REJECT and why in reason


def test_moving_things_into_the_chest_is_no_growth():
    a = audit.Audit(prices={5: 90_000})
    bag = state(gold=90_000).replace("|-|-|?", "|10:5:0:0/11:5:0:0|-|?", 1)
    chest = state(boxes="921,90000,10:5:0:0/11:5:0:0", gold=0)
    assert a._grown(bag, chest)["gold"] == a._grown(bag, chest)["items"] == 0
    assert a.check(0, bag, chest)[0] == a.check(0, chest, bag)[0] == audit.OK


def test_a_trade_leaves_the_deeds_alone():
    whole = state(";".join(DEEDS), BOXES)
    assert trade.swapped(whole, trade.Offer(100), trade.Offer(), 40, 7).split("|")[12:] == [";".join(DEEDS), BOXES]


def test_the_server_keeps_it_over_a_restart(start_server):
    s = start_server()
    a = s.join(0)
    a.event("PSAVE", OLD)                       # as he had it with 0.13
    whole = state(";".join(DEEDS), BOXES)
    a.event("PSAVE", whole)
    wait_for(lambda: s.hub.player_state.get(0) == whole, what="his deeds")
    s.hub.save_state(force=True)
    a = start_server().join(0)
    a.event("HELLO", "lua")
    assert a.wait_event("PRESTORE") == whole
