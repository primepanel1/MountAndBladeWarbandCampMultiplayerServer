"""The other players on one client's map, without the game."""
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


def test_seven_others_move_exactly_like_one(tmp_path, monkeypatch):
    many = run(World(tmp_path, monkeypatch), range(1, 8), 20000)
    for s in (1, 4, 7):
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
