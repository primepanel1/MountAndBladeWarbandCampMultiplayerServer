"""The server's save: a restart must bring the same world back."""
import json

from conftest import HOST
from fake_player import wait_for

import link_server


def play(server):
    host = server.join(HOST, hours=77)
    epoch = host.wait_owner(HOST)
    for tag in link_server.NPC_TAGS:
        host.table(tag, epoch, "1,%s" % tag)
    a = server.join(0)
    a.event("PSAVE", "10|20|500|11:5:0|rest")
    wait_for(lambda: server.hub.player_state.get(0), what="the player's state")
    wait_for(lambda: all(t["table"] for t in server.hub.npc_tables.values()), what="all tables")
    wait_for(lambda: server.hub.world_hours == 77, what="the clock")
    server.hub.save_state(force=True)
    return epoch


def test_restart_restores_world_and_players(start_server):
    epoch = play(start_server())
    s = start_server()
    assert s.hub.world_hours == 77
    assert s.hub.npc_epoch == epoch
    assert {k: t["table"] for k, t in s.hub.npc_tables.items()} == {k: "1," + k for k in link_server.NPC_TAGS}
    a = s.join(0)
    a.event("HELLO", "lua")
    assert a.wait_event("PRESTORE") == "10|20|500|11:5:0|rest"


def test_new_player_gets_none(server):
    b = server.join(1)
    b.event("HELLO", "lua")
    assert b.wait_event("PRESTORE") == "none"


def test_world_host_is_not_saved_as_a_player(server):
    host = server.join(HOST)
    e = host.event("PSAVE", "1|2|3|")
    host.wait_line("ACK", lambda s: s == "ACK|" + e)
    assert server.hub.player_state == {}


def test_broken_save_starts_a_new_world(start_server):
    link_server.STATE_FILE.write_text("{ not json", encoding="utf-8")
    s = start_server()
    assert s.hub.world_hours == 0 and s.hub.player_state == {}


def test_empty_server_does_not_overwrite_the_save(start_server):
    old = json.dumps({"world_hours": 5, "players": {"0": "x"}})
    s = start_server()
    link_server.STATE_FILE.write_text(old, encoding="utf-8")
    s.hub.save_state(force=True)
    assert link_server.STATE_FILE.read_text(encoding="utf-8") == old
