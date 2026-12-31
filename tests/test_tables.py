"""World tables: what the real client sidecar rebuilds must equal the original."""
import random
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest
from conftest import HOST, LIT, free_port, load_module
from fake_player import wait_for

import link_server
import wor_tls


@pytest.fixture
def sidecar(server, tmp_path, monkeypatch):
    """start_net_link.py itself, bridging to files in a temporary folder."""
    nl = load_module("start_net_link", LIT / "start_net_link.py")
    lua = tmp_path / "lua"
    lua.mkdir()
    monkeypatch.setattr(nl, "STOP", tmp_path / "stop.txt")
    monkeypatch.setattr(nl, "LOG", tmp_path / "net_link.log")
    monkeypatch.setattr(nl, "lua_dirs", lambda slot: [lua])
    monkeypatch.setattr(nl, "read_pids", lambda: {})
    sa = nl.server_access
    monkeypatch.setattr(sa, "server_address", lambda: ("127.0.0.1", server.link_port))
    monkeypatch.setattr(sa, "KNOWN_SERVERS", tmp_path / "known_servers.json")
    monkeypatch.setattr(sa, "DOOR_KEY", tmp_path / "local_door.key")
    sa.trust_server("127.0.0.1", server.link_port, wor_tls.certificate_fingerprint(server.secrets))
    door = ("127.0.0.1", free_port())
    monkeypatch.setattr(sa, "local_address", lambda slot: door)
    monkeypatch.setenv(sa.ENV_TOKEN, server.tokens[1])
    monkeypatch.setattr(sa, "player_number", lambda: 1)
    monkeypatch.setattr(sys, "argv", ["start_net_link.py"])
    t = threading.Thread(target=nl.main, daemon=True)
    t.start()

    def table(tag: str) -> str | None:
        for ln in nl.read_complete(lua / "link_in.txt") or ():
            f = ln.split("|", 3)
            if f[0] == tag:
                return f[3]
        return None

    table.lua, table.access = lua, sa
    yield table
    (tmp_path / "stop.txt").write_text("")
    t.join(5)


def rows(table: str | None) -> set[str]:
    return set((table or "").split(";"))


def test_deltas_rebuild_the_same_table(server, sidecar, monkeypatch):
    # Only deltas after the first table; no periodic full one may hide an error.
    monkeypatch.setattr(link_server, "NPC_FULL_SEC", 1e9)
    monkeypatch.setitem(link_server.NPC_PUSH_INTERVAL, "NP", 0.0)
    host = server.join(HOST)
    epoch = host.wait_owner(HOST)
    rng = random.Random(7)
    world = {k: [rng.randrange(9999), rng.randrange(9999), 0, "11:%d/12:5" % k] for k in range(300, 360)}

    def text() -> str:
        return ";".join("%d,%s" % (k, ",".join(map(str, v))) for k, v in world.items())

    for step in range(12):
        for k in rng.sample(sorted(world), 8):
            world[k][0] += rng.randrange(1, 50)               # moved
        world[rng.choice(sorted(world))][3] = "11:%d" % step   # army changed
        del world[rng.choice(sorted(world))]                   # gone
        world[400 + step] = [step, step, 1, "13:1"]            # new
        host.table("NP", epoch, text())
        wait_for(lambda: rows(sidecar("NP")) == rows(text()), what="table %d on the client" % step)
    tx = server.hub._conns[1].tx
    assert tx["full"] == 1 and tx["delta"] >= 11 and tx["resync"] == 0


def test_resync_brings_a_full_table(server, monkeypatch):
    monkeypatch.setattr(link_server, "NPC_FULL_SEC", 1e9)
    host = server.join(HOST)
    epoch = host.wait_owner(HOST)
    table = ";".join("%d,1,1,0" % k for k in range(300, 340))
    host.table("NP", epoch, table)
    a = server.join(0)
    a.wait_line("NP")
    a.send("RESYNC|NP")
    wait_for(lambda: server.hub._conns[0].tx["resync"] == 1, what="the resync")
    a.lines.clear()
    host.table("NP", epoch, table.replace("300,1,1,0", "300,2,1,0"))
    assert a.wait_line("NP").split("|", 3)[3].startswith("300,2,1,0")


def test_new_owner_is_seeded_with_the_servers_table(server):
    a = server.join(0)
    epoch = a.wait_owner(0)
    a.table("NP", epoch, "300,5,6,0")
    wait_for(lambda: server.hub.npc_tables["NP"]["table"], what="the table")
    host = server.join(HOST)
    tag, ep, _age, rows = host.wait_line("NP").split("|", 3)
    assert (tag, ep, rows) == ("NP", str(epoch), "300,5,6,0")


def test_sidecar_ignores_a_half_written_file(server, sidecar):
    out = sidecar.lua / "link_out.txt"
    out.write_text("1\nST|111|222|5|9|0|0\n")          # no END
    wait_for(lambda: 1 in server.hub._conns, what="the sidecar")
    b = server.join(0)
    b.wait_line("ME")
    assert not [s for s in b.got("O") if "|111|" in s]
    out.write_text("2\nST|111|222|5|9|0|0\nEND\n")
    b.wait_line("O", lambda s: s.startswith("O|1|Boris|111|222|5|"))


def test_the_local_door_passes_the_games_requests_on(server, sidecar):
    sa = sidecar.access
    assert wait_for(lambda: sa.ask(1, "/warband/battle/status"), what="the net link's local door")
    a = server.join(0, x=700, y=800, n=9)
    a.wait_line("ME")
    # The number in the path does not matter: the login decided who this is.
    got = wait_for(lambda: (t := sa.ask(1, "/warband/poll/0/1000001/1000001/5")) != "0" and t, what="player A's place")
    assert got.split("|")[1:4] == ["700", "800", "9"]
    assert sa.ask(1, "/warband/link/status") is None and sa.ask(1, "/warband/event/0/MSG/x") is None


def test_no_web_page_gets_through_the_local_door(server, sidecar):
    sa = sidecar.access
    wait_for(lambda: sa.ask(1, "/warband/battle/status"), what="the net link's local door")
    url = sa.local_url(1) + "/warband/battle/status"
    # what a browser sends with a picture, a form or a script of another page
    for headers in ({"Origin": "http://evil.example"}, {"Host": "evil.example"}, {"Sec-Fetch-Site": "cross-site"},
                    {"Sec-Fetch-Mode": "no-cors"}, {"Referer": "http://evil.example/"}):
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=5)
        assert err.value.code == 403
    # and without any of them it still does not know the key
    door = "http://%s:%d" % sa.local_address(1)
    for path in ("/warband/battle/status", "/warband/duel/0/1000001/1000001/0", "/", "/%s/warband/battle/status" % ("0" * 16)):
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(door + path, timeout=5)
        assert err.value.code == 403


def test_the_local_doors_key_stays_the_same(tmp_path, monkeypatch):
    import server_access as sa

    monkeypatch.setattr(sa, "DOOR_KEY", tmp_path / "local_door.key")
    got = []
    threads = [threading.Thread(target=lambda: got.append(sa.door_key())) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(got) == 8 and set(got) == {sa.door_key()} and len(got[0]) == 16
    assert [p.name for p in tmp_path.iterdir()] == ["local_door.key"]
    sa.DOOR_KEY.write_text("broken")
    assert sa.door_key() == sa.door_key() != "broken"


def test_the_sidecar_stops_when_another_login_takes_over(server, sidecar):
    first = wait_for(lambda: server.hub._conns.get(1), what="the sidecar")
    b = server.join(1)
    wait_for(lambda: not first._open, what="the sidecar to be closed")
    b.wait_line("OWN")
    time.sleep(3)                                      # longer than its reconnect pause
    assert server.hub._conns[1].stream is not first.stream and b.got("BYE") == []
