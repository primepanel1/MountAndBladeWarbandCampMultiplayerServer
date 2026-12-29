"""World tables: what the real client sidecar rebuilds must equal the original."""
import random
import sys
import threading

import pytest
from conftest import HOST, LIT, load_module
from fake_player import wait_for

import link_server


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
    monkeypatch.setattr(nl, "load_launcher_server", lambda: {
        "controller_host": "127.0.0.1", "controller_port": server.link_port - 1})
    monkeypatch.setattr(sys, "argv", ["start_net_link.py", "1"])
    t = threading.Thread(target=nl.main, daemon=True)
    t.start()

    def table(tag: str) -> str | None:
        for ln in nl.read_complete(lua / "link_in.txt") or ():
            f = ln.split("|", 3)
            if f[0] == tag:
                return f[3]
        return None

    table.lua = lua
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
    b.wait_line("O")
    assert not [s for s in b.got("O") if s.startswith("O|111|")]
    out.write_text("2\nST|111|222|5|9|0|0\nEND\n")
    b.wait_line("O", lambda s: s.startswith("O|111|222|5|"))
