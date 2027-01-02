"""The other players on one client's map, without the game."""
import math
import random

import pytest
from map_world import World, path


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def line(slot, xy, pres=0, n=20):
    return "O|%d|Name%d|%d|%d|%d|10|%d" % (slot, slot, xy[0], xy[1], n, pres)


def run(w, slots, ms, me=0, check=None):
    """The same reports a server would push, ten a second."""
    track = {s: [] for s in slots}
    for i in range(ms // 16):
        t = i * 16
        if i % 6 == 0:
            w.link("ME|%d|Me" % me, *[line(s, path(s, t)) for s in slots])
        w.frame()
        for s in slots:
            p = w.party(s)
            if p:
                track[s].append((round(p.x, 3), round(p.y, 3)))
    return track


def test_many_others_move_exactly_like_one(tmp_path, monkeypatch):
    many = run(World(tmp_path, monkeypatch), range(1, 32), 20000)
    for s in (1, 7, 31):
        (tmp_path / str(s)).mkdir()
        alone = run(World(tmp_path / str(s), monkeypatch), [s], 20000)
        assert many[s] == alone[s] and len(alone[s]) > 1000


def test_the_copies_stay_close_and_never_jump(world):
    track = run(world, range(1, 8), 20000)
    for s, points in track.items():
        for k in range(200, len(points)):
            x, y = points[k]
            px, py = points[k - 1]
            assert abs(x - px) + abs(y - py) < 1500, "player %d jumped" % s
            tx, ty = path(s, (k + 1) * 16)
            assert abs(x - tx) + abs(y - ty) < 4000, "player %d is far off" % s


def test_every_player_gets_a_named_party_once(world):
    run(world, [0, 1, 3], 1000, me=2)
    assert world.W.spawns == 3 and world.G.g_rp_local_slot == 2
    assert [world.party(s).name for s in (0, 1, 3)] == ["Name0", "Name1", "Name3"]
    assert world.W.parties[0].name == "Me" and world.party(2) is None


def test_nothing_is_shown_before_the_player_number_is_known(world):
    world.link(line(1, (5000, 5000)))
    for _ in range(10):
        world.frame()
    assert world.W.spawns == 0


def test_an_own_line_is_not_another_player(world):
    world.link("ME|1|Me", line(1, (5000, 5000)))
    for _ in range(10):
        world.frame()
    assert world.W.spawns == 0


def test_one_goes_offline_one_fights_the_third_is_not_touched(world):
    spot = {1: (5000, 0), 2: (9000, 0), 3: (15000, 0)}
    def push(pres):
        world.link("ME|0|Me", *[line(s, spot[s], pres.get(s, 0)) for s in spot])
        for _ in range(20):
            world.frame()
    push({})
    push({1: 2, 2: 4})
    assert not world.party(1).active and world.party(2).active and world.party(3).active
    assert [t for t in world.said() if "Name" in t] == [
        "[WoR] Name1 is not responding; party hidden.", "[WoR] Name2 is in a battle."]
    push({})
    assert world.party(1).active and world.W.spawns == 3
    assert "[WoR] Name1 is back." in world.said() and "[WoR] Name2 is back on the map." in world.said()
    assert not [t for t in world.said() if "Name3" in t]


def test_the_nearest_player_is_the_one_the_menus_mean(world):
    world.link("ME|0|Me", line(1, (30000, 0)), line(2, (6000, 0)))
    for _ in range(40):
        world.frame()
    assert world.G.g_rp_other_no == 3
    world.link("ME|0|Me", line(1, (3000, 0)), line(2, (6000, 0)))
    for _ in range(40):
        world.frame()
    assert world.G.g_rp_other_no == 2


def test_an_offline_player_nobody_saw_makes_no_party(world):
    world.link("ME|0|Me", line(1, (5000, 0), pres=2))
    for _ in range(10):
        world.frame()
    assert world.W.spawns == 0 and world.said() == []


def test_the_world_host_knows_its_number_by_itself(world):
    world.G.g_rp_local_slot = 100
    world.link("OWN|1|100|0")
    for _ in range(10):
        world.frame()
    assert world.rt.globals().wor_others() == "me 100"


def test_the_walk_command_of_the_live_test(world):
    world.link("ME|0|Me")
    world.frame()
    world.rt.globals().wor_walk(3000, 4000)
    for _ in range(200):
        world.frame()
    me = world.W.parties[0]
    assert 1700 < (me.x ** 2 + me.y ** 2) ** 0.5 < 2100
    for _ in range(600):
        world.frame()
    assert (me.x, me.y) == (3000, 4000)


def test_help_request_names_who_asks(world):
    world.link("ME|1|Me", "EV|e1|HELP|ask|7|2|12|20|Clara")
    world.frame(60)
    assert (world.G.g_rp_help_player, world.G.g_rp_help_enemies, world.G.g_rp_help_seconds) == (3, 12, 20)
    world.link("ME|1|Me", "EV|e2|HELP|wait|7|2|20|Anna, Boris")
    world.frame(60)
    assert "Anna, Boris" in world.said()[-1] and "20 seconds" in world.said()[-1]


# ---- chat, alliances, trade ----
def sent(w, kind):
    return [ln.split("|", 3)[3] for ln in w.out() if ln.startswith("EV|") and ln.split("|")[2] == kind]


def test_chat_lines_reach_the_log(world):
    world.link("ME|0|Me", line(1, (5000, 0)), "EV|e1|CHAT|all|1|Name1|hello you", "EV|e2|CHAT|pm|1|Name1|psst")
    world.frame(60)
    assert world.said()[-2:] == ["Name1: hello you", "Name1 to you: psst"]


def test_an_ally_is_marked_on_his_party_and_unmarked_again(world):
    world.link("ME|0|Me", line(1, (5000, 0)), line(2, (9000, 0)), "EV|e1|ALLY|1:3:0")
    for _ in range(10):
        world.frame()
    world.link("ME|0|Me", line(1, (5100, 0)), line(2, (9100, 0)))
    for _ in range(10):
        world.frame()
    assert world.party(1).slots[1012] == 3 and not world.party(2).slots[1012]
    world.link("ME|0|Me", line(1, (5200, 0)), "EV|e2|ALLY|1:4:24")
    for _ in range(10):
        world.frame()
    world.link("ME|0|Me", line(1, (5300, 0)))
    for _ in range(10):
        world.frame()
    assert world.party(1).slots[1012] == 4


@pytest.mark.parametrize("answer,word", [(1, "yes"), (2, "no")])
def test_offers_are_asked_one_after_the_other(world, answer, word):
    world.link("ME|0|Me", line(1, (5000, 0)), line(2, (9000, 0)), "EV|e1|TRD|ask|77|1|60|Name1", "EV|e2|ALLY|2:2:0")
    world.frame(60)
    world.frame(60)
    g = world.G
    assert (g.g_rp_offer_open, g.g_rp_offer_kind, g.g_rp_offer_player) == (1, 1, 2)
    g.g_rp_offer_open, g.g_rp_offer_answer = 0, answer       # the menu
    for _ in range(4):
        world.frame(60)
    assert sent(world, "TRD") == [word + "|77"]
    assert (g.g_rp_offer_open, g.g_rp_offer_kind, g.g_rp_offer_player) == (1, 2, 3)
    g.g_rp_offer_open, g.g_rp_offer_answer = 0, answer
    for _ in range(4):
        world.frame(60)
    assert sent(world, "ALLY") == [word + "|2"]


def test_an_offer_that_ends_closes_its_menu(world):
    world.link("ME|0|Me", line(1, (5000, 0)), "EV|e1|TRD|ask|77|1|60|Name1")
    world.frame(60)
    world.frame(60)
    world.G.g_rp_offer_open = 2
    world.link("ME|0|Me", "EV|e2|TRD|end|77|Nobody answered the trade offer.")
    world.frame(60)
    assert world.G.g_rp_offer_open == 0 and "Nobody answered" in world.said()[-1]


@pytest.mark.parametrize("action,want", [(1, ("TRD", "ask|1")), (3, ("ALLY", "ask|1")), (4, ("ALLY", "no|1")),
                                         (5, ("ALLY", "break|1")), (6, ("JOIN", "1"))])
def test_what_the_menu_says_goes_to_the_server(world, action, want):
    world.link("ME|0|Me", line(1, (5000, 0)), line(2, (9000, 0)))
    for _ in range(10):
        world.frame()
    world.G.g_rp_social_party = [i for i, p in world.W.parties.items() if i > 0 and p.slots[1010] == 2][0]
    world.G.g_rp_social_action = action
    for _ in range(10):
        world.frame()
    assert sent(world, want[0]) == [want[1]] and world.G.g_rp_social_action == 0


def ride(w, ms=30000, native=True, seed=1):
    """One other player rides at 0.6 map units a second and rests at times, over
    an uneven line. What the copy did in every frame: x, y, goal, true spot."""
    rnd = random.Random(seed)
    w.W.engine_stop = True
    if native:
        w.W.native()

    def spot(t):
        moving = (t // 8000) * 6000 + min(t % 8000, 6000)
        a = moving * 0.6 / 20000  # a wide bend, 20 units across
        return 50000 + 20000 * math.sin(a), 30000 + 20000 * math.cos(a)

    due, sent, out = 0, [], []
    for i in range(ms // 16):
        t = i * 16
        if t >= due:
            sent.append((t + rnd.uniform(40, 140), spot(t)))
            due += 100
        here = [xy for at, xy in sent if at <= t]
        if here:
            sent = [(at, xy) for at, xy in sent if at > t]
            w.link("ME|0|Me", line(1, tuple(int(v) for v in here[-1])))
        w.frame()
        p = w.party(1)
        if p and t > 3000:
            out.append((p.x, p.y, p.gx, p.gy, spot(t), spot(t - 16) != spot(t)))
    return out


def unevenness(out):
    """Frames that stand still or leap, of those in which the player rode on."""
    bad = n = 0
    for k in range(60, len(out)):
        if not all(o[5] for o in out[k - 60:k + 1]):
            continue  # near a stop or a start
        step = math.dist(out[k][:2], out[k - 1][:2]) / 16
        n += 1
        bad += step < 0.3 or step > 1.2  # really 0.6
    return bad / n


def test_the_copy_rides_evenly(world):
    out = ride(world)
    assert unevenness(out) < 0.01
    for x, y, _, _, true, _ in out:
        assert math.dist((x, y), true) < 500, "half a map unit behind at most"


def test_the_older_way_did_not(world):
    assert unevenness(ride(world, native=False)) > 0.1


def test_the_copy_never_runs_past_a_stop_or_turns_back(world):
    out = ride(world)
    for a, b, c in zip(out, out[1:], out[2:]):
        u, v = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        assert u[0] * v[0] + u[1] * v[1] >= -1


def test_the_horse_has_a_goal_ahead_while_it_moves(world):
    out = ride(world)
    for a, b in zip(out, out[1:]):
        step = (b[0] - a[0], b[1] - a[1])
        if math.hypot(*step) > 3:
            assert b[2] is not None
            ahead = (b[2] * 1000 - b[0], b[3] * 1000 - b[1])
            assert step[0] * ahead[0] + step[1] * ahead[1] > 0
    resting = [o for o in out if o[2] is None]
    assert len(resting) > 100, "it stands when the player stands"


def test_a_long_silence_does_not_make_it_jump(world):
    world.W.native()
    xs = []
    for i in range(400):
        t = i * 16
        if i % 6 == 0 and not 1500 < t < 3000:
            world.link("ME|0|Me", line(1, (int(50000 + 0.6 * t), 30000)))
        world.frame()
        if world.party(1):
            xs.append(world.party(1).x)
    assert max(b - a for a, b in zip(xs[5:], xs[6:])) < 0.6 * 16 * 4


def test_off_the_map_the_older_way_takes_over(world):
    world.W.native()
    world.W.off_map = True
    run(world, [1], 2000)
    assert (world.dir / "link_corr.log").exists() or world.party(1).tx is not None


def test_a_prisoner_has_no_party_on_the_others_maps(world):
    run(world, [1], 500)
    assert world.party(1).active
    for pres, shown in ((5, False), (0, True)):
        world.link(line(1, path(1, 500), pres=pres))
        for _ in range(10):
            world.frame()
        assert world.party(1).active == shown
    said = [m for m in world.said() if "Name1" in m]
    assert "taken prisoner" in said[-2] and "free again" in said[-1]


def test_the_server_is_told_of_captivity(world):
    world.link("ME|0|Me")
    world.frame()
    for captive, state in ((0, "0"), (1, "5"), (0, "0")):
        world.G.g_player_is_captive = captive
        for _ in range(20):
            world.frame()
        assert next(ln for ln in world.out() if ln.startswith("ST|")).split("|")[5] == state


NATIVE = """
local M = { available = true, base = 0, clicks = 0, top = 4, names = { [3] = "loading", [4] = "main_menu" } }
_G.fake_native = M
function M.screen_name(i) return M.names[i] end
function M.top_screen() return M.top end
function M.cut_options() return true end
function M.hold_options() end
function M.hook_screen_push(f) M.push = f; return { name = "screen_push" } end
function M.hook_frames(f) M.frame = f; return 1 end
function M.click_start()
  M.clicks = M.clicks + 1
  return M.works ~= false, "why not"
end
return M
"""


def test_the_game_starts_itself_from_the_main_menu(tmp_path, monkeypatch):
    (tmp_path / "wor_native.lua").write_text(NATIVE)
    world = World(tmp_path, monkeypatch)
    native, ready = world.rt.globals().fake_native, tmp_path / "menu_ready.txt"
    native.push(4)
    native.works = False
    for _ in range(10):
        native.frame(4)
    assert native.clicks == 1 and not ready.exists()
    native.push(3)                               # not by our click
    assert not ready.exists()
    native.works = True
    for _ in range(60):
        native.frame(4)
    assert native.clicks == 2                    # again after a while
    world.rt.globals().poc_connect()
    native.push(3)
    assert ready.read_text().strip() == "started"
    for _ in range(30):
        world.rt.globals().poc_connect()         # the module's own tick does not take that back
        native.frame(4)
    assert ready.read_text().strip() == "started" and native.clicks == 2


BAR = """
W.rests, W.down = 0, {}
local G = game.gvar
G.g_pause_poc_waiting, G.g_pause_poc_grace = 1, 0
function game.mouse_get_position(r) W.pos[r] = { x = 150, y = W.mouse_y } end
function game.rest_for_hours(h) W.rests = W.rests + 1; G.g_pause_poc_waiting = 0 end
function game.key_clicked(key) return W.down[key] == true end
-- One frame of the map, and the module's own trigger after it.
function W.bar(ms)
  W.t = W.t + ms
  fake_native.frame(6)
  if G.g_pause_poc_grace > 0 then
    G.g_pause_poc_grace = G.g_pause_poc_grace - 1
  else
    G.g_pause_poc_waiting = 1
  end
end
"""


def test_the_buttons_under_the_map_work_while_he_stands_still(tmp_path, monkeypatch):
    (tmp_path / "wor_native.lua").write_text(NATIVE.replace("local M = {", "local M = { stack = {},"))
    world = World(tmp_path, monkeypatch)
    lua, W, G = world.rt.globals(), world.W, world.G
    lua.fake_native.names[6] = "map"
    world.rt.execute(BAR)
    world.link("ME|0|Me")
    world.frame()

    def frames(ms):
        for _ in range(ms // 16):
            W.bar(16)

    W.mouse_y = 400                              # somewhere on the map: he waits
    frames(1000)
    assert W.rests == 0 and G.g_pause_poc_waiting == 1
    W.mouse_y = 20                               # on the buttons: the waiting is over, so a click counts
    frames(3900)
    assert W.rests == 1 and G.g_pause_poc_waiting == 0
    frames(1000)                                 # he only left the mouse there: the time goes on
    assert W.rests == 1 and G.g_pause_poc_waiting == 1
    W.down[0xe0] = True                          # he clicks after all
    frames(16)
    W.down[0xe0] = False
    frames(1000)
    assert W.rests == 2 and G.g_pause_poc_waiting == 0
    W.mouse_y = 400
    frames(600)
    assert G.g_pause_poc_waiting == 1
    W.down[0x17] = True                          # the key of the inventory
    frames(16)
    W.down[0x17] = False
    frames(900)
    assert W.rests == 3 and G.g_pause_poc_waiting == 0
    frames(700)
    assert G.g_pause_poc_waiting == 1
