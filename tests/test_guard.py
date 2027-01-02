"""What the server lets through: requests, passwords, impossible gains."""
import json
import socket
import threading
import time
import urllib.error

import pytest
from conftest import DEV, HOST, free_port, load_module
from fake_player import wait_for

import audit
import controller
import reach

STACKS = "11:20:0/12:5:2"
# Everything the server ever answered over HTTP, and what changes it.
ENDPOINTS = ("/battle", "/warband/battle/status", "/warband/link/status", "/warband/event/0/MSG/x", "/warband/event/all/MSG/x",
             "/warband/presence/0/2", "/warband/poll/0/1000001/1000001/5", "/warband/poll/1/1000001/1000001/5",
             "/warband/duel/0/1000001/1000001/0", "/warband/lord/0/1/1/1", "/warband/stacks/0", "/warband/battlestack/0",
             "/warband/location/ensure/town_6_castle", "/", "/nothing")


@pytest.mark.parametrize("headers", [{}, {"X-WoR-Key": "guess"}, {"X-WoR-Key": ""},
                                     {"X-WoR-Key": "owner-key", "Origin": "http://evil.example"},
                                     {"X-WoR-Key": "owner-key", "Host": "evil.example"}])
def test_http_needs_the_owners_key(server, tmp_path, headers):
    for path in ENDPOINTS:
        for body in (None, b"stack=11,5"):
            with pytest.raises(urllib.error.HTTPError) as err:
                server.http(path, body, headers)
            assert err.value.code == 403 and err.value.read() == b""
    assert not (tmp_path / "battle_cache" / "party_stacks_a.txt").exists()
    assert not any(server.hub._outbox.values())


def test_without_a_key_set_http_stays_closed(server, monkeypatch):
    monkeypatch.setattr(controller, "ADMIN_KEY", "")
    with pytest.raises(urllib.error.HTTPError):
        server.http("/battle", headers={"X-WoR-Key": ""})


def test_a_player_cannot_use_the_owners_requests(server):
    a = server.join(0)
    for path in ("/battle", "/warband/link/status", "/warband/event/1/PVA/x", "/warband/presence/1/2",
                 "/warband/location/stop/town_6_castle", "/warband/location/ensure/..%2f..", "/warband/location/shutdown",
                 "/warband/poll/0/x/1/1", "/warband/poll/0/99999999999/1/1"):
        assert a.ask(path) == (403, ""), path
    assert a.ask("/warband/poll/0/1000001/1000001/5")[0] == 200


def test_towns_are_asked_for_over_the_link(server, monkeypatch):
    asked = []
    monkeypatch.setattr(controller, "ask_location_manager", lambda msg: asked.append(msg) or {"ok": True})
    controller.DOORS.centers.update({22: (5.0, 5.0), 27: (90.0, 90.0)})
    a = server.join(0, x=5000, y=6000)
    a.wait_line("ME")
    wait_for(lambda: controller.place_of(0), what="the player's place")
    assert a.ask("/warband/location/ensure/town_1_tavern") == (200, '{"ok": true}')
    assert asked == [{"cmd": "ensure", "mp_scene": "town_1_tavern", "who": 0, "keep": []}]
    assert a.ask("/warband/location/ensure/town_6_castle") == (200, '{"ok": true}')      # always open
    assert asked[1]["keep"] == ["town_1_tavern"]
    del asked[:]
    for scene in ("town_6_tavern", "town_23_tavern", "castle_0_exterior", "zendar_arena", "x"):
        assert json.loads(a.ask("/warband/location/ensure/" + scene)[1])["ok"] is False, scene
    assert asked == []


def test_one_town_request_at_a_time(server, monkeypatch):
    go = threading.Event()
    monkeypatch.setattr(controller, "ask_location_manager", lambda msg: go.wait(5) and {"ok": True})
    first = []
    t = threading.Thread(target=lambda: first.append(controller.location_request(0, ["ensure", "town_6_castle"])))
    t.start()
    wait_for(lambda: controller.DOORS._asking, what="the first request")
    assert "one after the other" in controller.location_request(0, ["ensure", "town_6_castle"])
    go.set()
    t.join(5)
    assert json.loads(first[0])["ok"] and json.loads(controller.location_request(0, ["ensure", "town_6_castle"]))["ok"]


def test_unused_towns_are_closed_but_never_blindly(server, monkeypatch):
    asked = []
    monkeypatch.setattr(controller, "ask_location_manager", lambda msg: asked.append(msg) or {"ok": True})
    a = server.join(0)
    wait_for(lambda: controller.place_of(0) and server.hub.link_up(0), what="the player")
    assert controller.tidy_towns() and asked.pop() == {"cmd": "tidy", "keep": []}
    controller.DOORS.inside[0] = "town_1_tavern"
    a.live = False                                    # in there his game reports nothing
    server.world.players["a" if "a" in server.world.players else controller.slot_name(0)]["updated"] = 0.0
    assert controller.tidy_towns() and asked.pop() == {"cmd": "tidy", "keep": ["town_1_tavern"]}
    controller.DOORS.inside.clear()                   # the server was started again meanwhile
    assert not controller.tidy_towns() and asked == []


def test_a_request_must_come_the_way_the_game_makes_it(server):
    a = server.join(0)
    for path, method in (("/warband/duel/0/1000001/1000001/0", "POST"), ("/warband/stacks/0", "GET"),
                         ("/warband/poll/0/1000001/1000001/5", "DELETE"), ("/warband", "GET"), ("/", "GET")):
        assert a.ask(path, method=method) == (403, ""), path
    assert a.ask("/warband/stacks/0", b"stack=11,5", "POST") == (200, "ok")


@pytest.fixture
def manager(tmp_path, monkeypatch):
    """The real location manager and its port, with servers that only pretend."""
    monkeypatch.syspath_prepend(str(DEV / "server/towns/manager"))
    from location_manager import ipc, manager as lm

    class Backend:
        def __init__(self):
            self.up, self.pid = {}, 100

        def prepare(self, st):
            pass

        def join_password(self, mp_scene):
            return ""

        def start(self, *, mp_scene, port):
            self.pid += 1
            self.up[self.pid] = port
            return self.pid

        def stop(self, pid):
            self.up.pop(pid, None)

        def is_alive(self, pid):
            return pid in self.up

        def port_ready(self, port):
            return port in self.up.values()

    monkeypatch.setattr(ipc, "KEY_FILE", tmp_path / "location_manager.key")
    mgr = lm.LocationManager(backend=Backend())
    mgr.set_logger(lambda line: None)
    srv = ipc.ManagerIpcServer(mgr, port=free_port())
    srv.start()
    mgr.client = ipc.ManagerIpcClient(port=srv.port, timeout=5)
    yield mgr
    srv.stop()


def test_a_player_cannot_fill_the_pc_with_town_servers(manager):
    manager.config.update(max_running=5, max_starts_per_player=8)
    now = time.time() - 120
    manager.prewarm()
    opened, why = [], ""
    for n in range(1, 23):
        try:
            opened.append(manager.ensure_ready("town_%d_tavern" % n, who=3, keep=["town_1_tavern"]).mp_scene)
        except RuntimeError as exc:
            why = str(exc)
        for st in manager._running():                  # as if that was a while ago
            st.used_at = st.started_at = min(st.started_at, now)
        assert len(manager._running()) <= 5
    assert len(opened) == 8 and "try again" in why
    open_now = {st.mp_scene for st in manager._running()}
    assert {"town_6_castle", "town_1_tavern", "town_8_tavern"} <= open_now      # always open, in use, the newest
    assert manager.ensure_ready("town_1_tavern", who=3).port                    # one that runs is no new one
    assert manager.ensure_ready("town_9_tavern", who=4).port                    # another player is not held back


def test_a_town_server_that_is_still_starting_has_not_crashed(manager):
    said, start, looked = [], manager.backend.start, []
    manager.set_logger(said.append)
    manager.config["restart_delay_sec"] = 0

    def slow(**where):
        manager._watchdog_once()                       # the watchdog looks while it loads
        looked.append(1)
        return start(**where)

    manager.backend.start = slow
    st = manager.ensure_ready("town_1_tavern")
    assert looked == [1] and st.status == "READY" and st.restart_count == 0
    assert not [line for line in said if "CRASHED" in line]
    manager.backend.up.clear()                         # and one that really dies comes back
    manager._watchdog_once()
    assert [line for line in said if "CRASHED" in line] and st.status == "READY" and st.restart_count == 1


def test_unused_town_servers_are_closed(manager):
    manager.prewarm()
    a, b = (manager.ensure_ready("town_%d_tavern" % n, who=0) for n in (1, 2))
    assert manager.tidy() == []
    for st in manager._running():
        st.used_at = st.started_at = time.time() - 601
    assert manager.tidy(["town_2_tavern"]) == ["town_1_tavern:1"]
    assert a.status == "STOPPED" and b.status == "READY" and len(manager._running()) == 2


def test_the_location_managers_port_needs_its_key(manager, tmp_path, monkeypatch):
    client = manager.client
    assert client.request({"cmd": "ping"})["ok"]
    # the controller finds the same key by itself
    from location_manager import ipc
    assert ipc.P7 / "secrets" == controller.PHASE7_ROOT / "secrets"
    monkeypatch.setattr(controller, "SECRETS_DIR", tmp_path)
    monkeypatch.setattr(controller, "LOCATION_MANAGER", ("127.0.0.1", client.port))
    assert controller.ask_location_manager({"cmd": "ping"}) == {"ok": True, "pong": True}
    assert client.ensure("town_3_tavern")["location"]["port"]

    def send(text: str) -> bytes:
        with socket.create_connection(("127.0.0.1", client.port), timeout=5) as s:
            s.sendall(text.encode())
            got = b""
            try:
                while chunk := s.recv(4096):
                    got += chunk
            except ConnectionError:
                pass
            return got

    stop = '{"cmd":"stop_all"}\n'
    for text in (stop, '{"cmd":"stop_all","key":"guess"}\n', '{"cmd":"stop_all","key":["x"]}\n', "[]\n", "[" * 3000 + "\n" + stop,
                 "POST / HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 20\r\n\r\n" + stop):
        got = send(text)
        assert got.count(b"\n") <= 1 and b"keys" not in got, text[:40]
    assert manager.get_by_scene("town_3_tavern").status == "READY"
    assert client.request({"cmd": "stop_all"})["keys"] == ["town_3_tavern:1"]


def test_only_who_fights_gets_the_battles_password(server):
    host, a, b = server.join(HOST), server.join(0), server.join(1)
    host.wait_owner(HOST)
    a.event("PSAVE", "0|0|100|" + STACKS)
    wait_for(lambda: server.hub.player_state.get(0), what="the player's state")
    seen, seen_names = set(), set()
    for party in ("300", "301"):
        assert controller.start_pve_battle(0, "L", party, "21:9") == ""
        mine = json.loads(a.ask("/warband/battle/status")[1])
        other = json.loads(b.ask("/warband/battle/status")[1])
        assert len(mine["password"]) >= 12
        assert "password" not in other and mine["password"] not in json.dumps(other)
        seen.add(mine["password"])
        seen_names.add(mine["name"])
        assert mine["name"].startswith("PlayerAx") and mine["name"] not in json.dumps(other)
        with server.world._lock:
            server.world.fights.clear()
    assert len(seen) == len(seen_names) == 2           # new ones for every battle


def test_both_sides_of_a_duel_get_its_password(server):
    host, a, b = server.join(HOST), server.join(0), server.join(1)
    host.wait_owner(HOST)
    for p in (a, b):
        p.event("PSAVE", "0|0|100|" + STACKS)
    wait_for(lambda: len(server.hub.player_state) == 2, what="both players' states")
    server.duel(0, 1)
    assert not json.loads(b.ask("/warband/battle/status")[1]).get("password")
    server.duel(1, 2)
    got = [json.loads(p.ask("/warband/battle/status")[1])["password"] for p in (a, b)]
    saved = controller.battle.load(controller.battle_cache_dir())["password"]
    assert got == [saved, saved] and len(saved) >= 12
    # Each is told his own name only: with it the other could take his place.
    fight = controller.battle.load(controller.battle_cache_dir())
    names = [controller.battle.name(fight, s) for s in (0, 1)]
    (controller.battle_cache_dir() / "campaign_state.txt").write_text(
        "terrain=3\nhuman=0,0,%s\nhuman=1,1,%s\narmy=0,0,11,5\n" % tuple(names))
    for p, mine, other in ((a, *names), (b, *reversed(names))):
        text = p.ask("/warband/battle/status")[1]
        assert json.loads(text)["name"] == mine and mine in json.loads(text)["campaign_state"] and other not in text


def test_a_flood_ends_the_connection(server):
    a = server.join(0)
    conn = wait_for(lambda: server.hub._conns.get(0), what="slot 0")
    try:
        for _ in range(40):
            a.stream.sendall(b"HB|50|1\n" * 100)
    except OSError:
        pass
    wait_for(lambda: not conn._open, what="the connection to end")


# ---- impossible gains ----
def state(gold=1000, soldiers="11:20:0", items="", chars=""):
    return "|".join(["1", "2", str(gold), soldiers, items, "", "", "", chars])


@pytest.mark.parametrize("bad", ["", "x", "1|2|3", "1|2|-5|", "1|2|99999999999|", "1|2|3|11", "1|2|3|11:5;12:5",
                                 "1|2|3||||||||extra|extra", "1|2|3|" + "11:1:0/" * 20000 + "11:1:0", "1|2|\u0663|"])
def test_a_state_that_is_none_is_refused(bad):
    assert audit.Audit().check(0, "", bad)[0] == audit.REJECT


@pytest.mark.parametrize("new,why", [(state(gold=500_000), "gold"), (state(soldiers="11:999:0"), "soldiers"),
                                     (state(items="0:7:0:1"), "items")])
def test_impossible_steps(new, why):
    prices = {7: 900_000}
    verdict, reason = audit.Audit("block", prices).check(0, state(), new)
    assert verdict == audit.REJECT and why in reason
    assert audit.Audit("log", prices).check(0, state(), new)[0] == audit.FLAG
    assert audit.Audit("block", prices).check(0, new, state())[0] == audit.OK     # losing it is fine


def test_more_in_a_bag_than_fits():
    a = audit.Audit("block", {7: 100}, {7: 50})
    assert a.check(0, state(), state(items="0:7:0:50"))[0] == audit.OK
    verdict, why = a.check(0, state(items="0:7:0:50"), state(items="0:7:0:900000"))
    assert verdict == audit.REJECT and "worth of items" in why and "fits" in why
    assert a.check(0, state(items="0:7:0:50"), state(items="0:7:0:300"))[0] == audit.REJECT     # cheap, but endless food
    assert a.check(0, state(items="0:7:0:10"), state(items="0:7:0:60"))[0] == audit.OK          # a large bag
    assert a.check(0, state(), state(items="0:8:0:900"))[0] == audit.OK                         # holds nothing we know of


def test_experience_is_looked_at_too():
    def xp(hero, troops):
        return state(chars="0:%d:0:0:0:5,5:1,1:60,60" % hero) + "|11:%d" % troops

    a = audit.Audit()
    assert a.check(0, xp(100, 50), xp(9000, 5000))[0] == audit.OK
    for new, what in ((xp(3_000_000, 50), "experience"), (xp(100, 9_000_000), "experience of the soldiers")):
        verdict, why = audit.Audit().check(0, xp(100, 50), new)
        assert verdict == audit.REJECT and what in why
    assert audit.Audit().check(0, xp(100, 50), xp(150_000, 50))[0] == audit.FLAG


def test_the_modules_item_file_is_read(tmp_path):
    f = tmp_path / "item_kinds1.txt"
    f.write_text("itemsfile version 3\n2\n itm_a A A 1 mesh_a 0  65536 0 72 0 3.000000 160 0 0 0 0 0 0 0 95 29 1 0 0 0\n"
                 " itm_b B B 2 m1 0 m2 0  65536 0 900 0 3.000000 160 0 0 0 0 0 0 0 95 0 1 0 0 0\n")
    assert audit.load_items(f) == ({0: 72, 1: 900}, {0: 29}) and audit.load_items(tmp_path / "none") == ({}, {})


def test_steady_growth_is_written_down_not_refused():
    a, seen, old = audit.Audit(), [], state(gold=0)
    for n in range(1, 11):
        new = state(gold=n * 9000)
        seen.append(a.check(0, old, new)[0])
        old = new
    assert audit.REJECT not in seen and seen.count(audit.FLAG) == 1


def test_soldiers_from_his_own_garrison_are_no_growth():
    a = audit.Audit()
    a.allow_soldiers(0, 400)
    many = state(soldiers="11:400:0")
    assert a.check(0, state(soldiers="-"), many)[0] == audit.OK
    assert a.check(0, state(soldiers="-"), many)[0] == audit.REJECT      # only once


def test_a_refused_state_is_put_back(server):
    a = server.join(0)
    good = "1|2|100|" + STACKS
    a.event("PSAVE", good)
    wait_for(lambda: server.hub.player_state.get(0) == good, what="the good state")
    a.event("PSAVE", "1|2|5000000|" + STACKS)
    assert a.wait_event("PFIX") == good
    assert server.hub.player_state[0] == server.db.load_players()[0] == good
    assert server.db.notes()[0]["kind"] == audit.REJECT


# ---- the game servers' own passwords ----
def test_every_game_server_gets_its_own_passwords():
    sp = load_module("server_passwords", DEV / "server/campaign" / "server_passwords.py")
    templates = [p for g in ("game/*.txt", "server/*/*.txt") for p in DEV.glob(g) if "set_pass_admin" in p.read_text(encoding="utf-8", errors="replace")]
    assert len(templates) >= 4
    for t in templates:
        text = t.read_text(encoding="utf-8")
        assert "set_pass_admin __ADMIN_PASS__" in text, t
        one, two = sp.fill(text, "join-me"), sp.fill(text, "join-me")
        assert "__ADMIN_PASS__" not in one and one != two
        assert sum(ln.startswith("set_pass join-me") for ln in one.splitlines()) == 1, t


def test_no_program_still_uses_the_open_ports():
    """The clients only know their own net link."""
    for name in ("start_battle_bridge.py", "start_battle_stack_sync.py", "start_location_bridge.py", "start_litdum_client.py"):
        text = (DEV / "game" / name).read_text(encoding="utf-8")
        assert "27100" not in text and "8765" not in text and "ManagerIpcClient" not in text, name


def test_the_games_address_has_no_port(tmp_path, monkeypatch):
    """Warband ignores every address with a port in it."""
    import server_access as sa

    monkeypatch.setattr(sa, "DOOR_KEY", tmp_path / "local_door.key")
    urls = [sa.local_url(slot) for slot in (0, 1, HOST)]
    assert len(set(urls)) == 3 and all(u.startswith("http://127.0.0.") and u.count(":") == 1 for u in urls)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def walks(saved=(10.0, 10.0)):
    clock = Clock()
    return reach.Walks(lambda _slot: saved, clock), clock


def stands(w, clock, seconds):
    for _ in range(seconds):
        w.step(0, (10.0, 10.0))
        clock.t += 1


def test_an_honest_walk_is_followed_to_the_millimetre():
    w, clock = walks()
    x = 10.0
    for _ in range(3000):                        # five minutes at the fastest pace ever seen
        clock.t += 0.1
        x += 0.12
        assert w.step(0, (x, 10.0)) == ((x, 10.0), 0.0)
    clock.t += 30                                # the connection was gone, he rode on
    assert w.step(0, (x + 36, 10.0)) == ((x + 36, 10.0), 0.0)


def test_a_jump_across_the_map_takes_as_long_as_the_ride():
    w, clock = walks()
    stands(w, clock, 11)
    at, jump = w.step(0, (160.0, 10.0))
    assert at == (22.0, 10.0) and jump == 150.0  # no more than what he had to spare
    steps = 0
    while at != (160.0, 10.0):
        clock.t += 0.1
        before = at[0]
        at, jump = w.step(0, (160.0, 10.0))
        assert at[0] - before <= 0.26 and jump == 0.0          # and it is told only once
        steps += 1
    assert 540 < steps < 560                     # 138 units at 2.5 a second
    clock.t += 1
    assert w.step(0, (10.0, 10.0))[1] == 150.0


def test_small_hops_do_not_add_up():
    w, clock = walks()
    stands(w, clock, 11)
    x = 10.0
    for _ in range(100):
        clock.t += 0.1
        x += 5.0
        at, _jump = w.step(0, (x, 10.0))
    assert at[0] < 10 + 12 + 25.1                # ten seconds: not 500 units


def test_waiting_saves_up_no_long_jump():
    w, clock = walks()
    stands(w, clock, 600)
    assert w.step(0, (200.0, 10.0))[0] == (22.0, 10.0)
    clock.t += 3600                              # an hour without a word
    assert w.step(0, (500.0, 10.0))[0] == (97.0, 10.0)


def test_a_game_that_starts_stands_somewhere_else_for_a_moment():
    w, clock = walks()
    w.start(0)
    clock.t += 1
    assert w.step(0, (150.0, 90.0)) == ((10.0, 10.0), 0.0)     # the world's start: he is not there
    clock.t += 1
    assert w.step(0, (10.1, 10.0)) == ((10.1, 10.0), 0.0)


def test_a_new_player_is_put_on_the_map_by_his_game():
    w, clock = walks(saved=None)
    assert w.step(0, (150.0, 90.0)) == ((150.0, 90.0), 0.0)
    clock.t += 5
    assert w.step(0, (20.0, 20.0)) == ((20.0, 20.0), 0.0)
    clock.t += reach.Walks.NEW_SEC
    assert w.step(0, (150.0, 90.0))[1] > 100


def test_a_changed_game_cannot_be_where_it_likes(server):
    controller.DOORS.centers.update({22: (90.0, 90.0)})
    a = server.join(0, x=10000, y=10000)
    a.event("PSAVE", "10000|10000|500|" + STACKS + "|-|-|-|-|-|-|0")
    wait_for(lambda: server.hub.player_state.get(0), what="the save")
    a.event("HELLO", "lua")
    wait_for(lambda: server.world.walks._walks[0]["free"] == 0.0, what="the start")
    server.world.walks._walks[0]["settled"] = 0.0
    a.x, a.y = 90000, 90000
    wait_for(lambda: controller.place_of(0) != (10.0, 10.0), what="the false place")
    assert json.loads(a.ask("/warband/location/ensure/town_1_tavern")[1])["ok"] is False
    assert a.ask("/warband/poll/0/1090000/1090000/5")[0] == 200            # nor by the other way
    x, y = controller.place_of(0)
    assert x < 30 and y < 30
    a.event("PSAVE", "90000|90000|501|" + STACKS + "|-|-|-|-|-|-|0")      # nor by a new start
    wait_for(lambda: "|501|" in server.hub.player_state[0], what="the second save")
    x, y, rest = server.hub.player_state[0].split("|", 2)
    assert int(x) < 30000 and int(y) < 30000 and rest == "501|" + STACKS + "|-|-|-|-|-|-|0"
    b = server.join(1, x=10000, y=10000)
    seen = b.wait_line("O", lambda ln: ln.split("|")[1] == "0").split("|")
    assert int(seen[3]) < 30000                  # the others see him where he can be
