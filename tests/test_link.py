"""The persistent link: connecting, events, who simulates the world."""
import threading
import time

import pytest
from conftest import HOST, free_port
from fake_player import wait_for

import link_server


def test_players_see_each_other(server):
    a = server.join(0, x=1500, y=-2500, n=42)
    b = server.join(1, x=-7000, y=8000, n=7)
    assert b.wait_line("O", lambda s: s.startswith("O|0|Anna|1500|-2500|42|"))
    assert a.wait_line("O", lambda s: s.startswith("O|1|Boris|-7000|8000|7|"))


def test_bad_lines_do_not_drop_the_connection(server):
    a = server.join(0)
    for junk in ("ST|x|y|1|2|3|4", "HB|", "NOPE|1", "EV", "|||"):
        a.send(junk)
    eid = a.event("PSAVE", "1|2|3|")
    a.wait_line("ACK", lambda s: s == "ACK|" + eid)


def test_event_is_resent_until_acknowledged(server):
    a = server.join(0, ack=False)
    wait_for(lambda: 0 in server.hub._conns, what="slot 0")
    eid = server.hub.send_event(0, "MSG", "hello|with|pipes")
    wait_for(lambda: len([e for e in a.events if e[0] == eid]) >= 2, what="a second delivery")
    assert [e[2] for e in list(a.events) if e[0] == eid][0] == "hello|with|pipes"
    a.send("EA|" + eid)
    wait_for(lambda: eid not in server.hub._outbox[0], what="the delivery to end")


def test_event_waits_for_a_reconnect(server):
    server.hub.send_event(1, "MSG", "while you were away")
    b = server.join(1)
    assert b.wait_event("MSG") == "while you were away"


def test_repeated_client_event_is_handled_once(server):
    seen = []
    server.hub.on_event("TEST", lambda slot, kind, data: seen.append((slot, data)))
    a = server.join(0)
    for _ in range(3):
        a.event("TEST", "x", eid="same")
    wait_for(lambda: len(a.got("ACK")) == 3, what="three ACKs")
    assert seen == [(0, "x")]


def test_a_second_connection_replaces_the_first(server):
    server.join(0)
    first = wait_for(lambda: server.hub._conns.get(0), what="slot 0")
    server.join(0)
    wait_for(lambda: server.hub._conns.get(0) not in (None, first), what="the new connection")
    wait_for(lambda: not first._open, what="the old connection to close")
    server.players[0].wait_line("BYE", lambda s: s == "BYE|replaced")


def test_world_host_takes_the_world_over(server):
    a = server.join(0)
    first = a.wait_owner(0)
    host = server.join(HOST)
    assert host.wait_owner(HOST) > first


def test_player_takes_over_when_the_owner_leaves(server, monkeypatch):
    monkeypatch.setattr(link_server, "NPC_OWNER_SILENT_SEC", 1.0)
    host = server.join(HOST)
    host.wait_owner(HOST)
    a = server.join(0)
    a.wait_owner(HOST)
    host.close()
    a.wait_owner(0)


def test_loading_client_never_owns_the_world(server):
    a = server.join(0, live=False)
    a.wait_line("OWN")
    assert server.hub.npc_owner == -1
    b = server.join(1)
    b.wait_owner(1)


def test_only_the_owner_can_write_the_world(server):
    host = server.join(HOST)
    epoch = host.wait_owner(HOST)
    a = server.join(0)
    a.wait_owner(HOST)
    host.table("NP", epoch, "300,1,1,0")
    wait_for(lambda: server.hub.npc_tables["NP"]["table"], what="the table")
    a.table("NP", epoch, "300,9,9,9")
    host.table("NP", epoch - 1, "300,8,8,8")   # stale epoch
    a.wait_line("ACK", lambda s, e=a.event("PSAVE", "0|0|0|"): s == "ACK|" + e)
    host.wait_line("ACK", lambda s, e=host.event("X"): s == "ACK|" + e)
    assert server.hub.npc_tables["NP"]["table"] == "300,1,1,0"


def test_with_a_world_host_installed_no_player_ever_owns_the_world(server):
    server.hub.players_simulate = False
    a = server.join(0)
    a.wait_line("OWN")
    host = server.join(HOST)
    a.wait_owner(HOST)
    host.close()
    wait_for(lambda: HOST not in server.hub._conns, what="the world host to be gone")
    server.hub.last_st[HOST] = 0
    wait_for(lambda: server.hub.npc_owner == -1, what="a world without owner")
    server.join(HOST).wait_owner(HOST)
    assert {ln.split("|")[2] for ln in a.got("OWN")} == {str(HOST)}


def test_players_cannot_push_the_clock_while_the_world_host_starts(server):
    server.hub.players_simulate = False
    server.hub.world_hours = 100
    a = server.join(0, hours=2_000_000)
    a.wait_line("CLK", lambda s: s == "CLK|100")
    time.sleep(0.5)
    host = server.join(HOST, hours=101)
    a.wait_line("CLK", lambda s: s == "CLK|101")
    assert set(a.got("CLK")) == {"CLK|100", "CLK|101"} and host


def test_a_table_must_look_like_one(server):
    host = server.join(HOST)
    epoch = host.wait_owner(HOST)
    host.table("NP", epoch, "300,1,1,0")
    for bad in ("300,1,1,0<script>", "300,1,1,\u0663", "300,1,1,0\x07"):
        host.table("NP", epoch, bad)
    host.wait_line("ACK", lambda s, e=host.event("X"): s == "ACK|" + e)
    assert server.hub.npc_tables["NP"]["table"] == "300,1,1,0"


def test_world_host_alone_drives_the_clock(server):
    host = server.join(HOST, hours=100)
    a = server.join(0, hours=100)
    a.wait_line("CLK", lambda s: s == "CLK|100")
    a.hours = 150                    # resting on the player's side
    host.hours = 101
    a.wait_line("CLK", lambda s: s == "CLK|101")
    assert "CLK|150" not in a.got("CLK")


def test_a_port_still_held_for_a_moment_is_tried_again():
    port = free_port()
    old = link_server.listen("127.0.0.1", port, 1)
    with pytest.raises(OSError):
        link_server.listen("127.0.0.1", port, 1, patience=0.2)
    threading.Timer(0.5, old.close).start()
    link_server.listen("127.0.0.1", port, 1).close()
