"""The server's database: a restart must bring the same world back."""
import json

from conftest import HOST
from fake_player import wait_for

import link_server

STATE = "10|20|500|11:5:0"


def play(server):
    host = server.join(HOST, hours=77)
    epoch = host.wait_owner(HOST)
    for tag in link_server.NPC_TAGS:
        host.table(tag, epoch, "1,%s" % tag)
    a = server.join(0)
    a.event("PSAVE", STATE)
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
    assert a.wait_event("PRESTORE") == STATE


def test_new_player_gets_none(server):
    b = server.join(1)
    b.event("HELLO", "lua")
    assert b.wait_event("PRESTORE") == "none"


def test_world_host_is_not_saved_as_a_player(server):
    host = server.join(HOST)
    e = host.event("PSAVE", "1|2|3|")
    host.wait_line("ACK", lambda s: s == "ACK|" + e)
    assert server.hub.player_state == {}


def test_the_old_save_file_is_taken_over_once(start_server):
    old = json.dumps({"world_hours": 5, "npc_epoch": 3, "players": {"0": STATE, "1": "1|2|3|"},
                      "tables": {"NP": "300,1,1,0"}})
    link_server.STATE_FILE.write_text(old, encoding="utf-8")
    s = start_server()
    assert s.hub.player_state == {0: STATE, 1: "1|2|3|"} and s.hub.world_hours == 5
    assert s.hub.npc_tables["NP"]["table"] == "300,1,1,0"
    # The accounts get the characters that were there before.
    a = s.join(0, hours=5)
    a.event("HELLO", "lua")
    assert a.wait_event("PRESTORE") == STATE
    s.hub.save_state(force=True)
    assert link_server.STATE_FILE.read_text(encoding="utf-8") == old       # left alone
    link_server.STATE_FILE.write_text(old.replace("5", "6"), encoding="utf-8")
    assert start_server().hub.world_hours == 5


def test_an_old_save_is_whole_at_once(start_server):
    """31.12.2026: a server closed before its first own save had kept the players and lost the world."""
    link_server.STATE_FILE.write_text(json.dumps({"world_hours": 5, "npc_epoch": 3, "tables": {"NP": "lords"},
                                                  "players": {"0": STATE}}), encoding="utf-8")
    start_server()
    hub = start_server().hub
    assert (hub.world_hours, hub.npc_epoch, hub.npc_tables["NP"]["table"]) == (5, 3, "lords")
    assert hub.player_state == {0: STATE}


def test_an_old_save_has_nothing_for_the_third_player(start_server):
    """Player number 2 used to be the world host; it never saved a character."""
    link_server.STATE_FILE.write_text(json.dumps({"world_hours": 5, "npc_epoch": 3, "tables": {},
                                                  "players": {"0": STATE, "1": STATE}}), encoding="utf-8")
    c = start_server().join(2, hours=5)
    c.event("HELLO", "lua")
    assert c.wait_event("PRESTORE") == "none"


def test_broken_old_save_starts_a_new_world(start_server):
    link_server.STATE_FILE.write_text("{ not json", encoding="utf-8")
    s = start_server()
    assert s.hub.world_hours == 0 and s.hub.player_state == {}


def test_empty_server_does_not_overwrite_the_save(server):
    server.db.save_world({"world_hours": 5})
    server.hub.save_state(force=True)
    assert server.db.load_world() == {"world_hours": "5"}


FULL = "10|20|500|11:5:0|-|-|?|-|-|-|0|"


def test_renown_is_kept_and_cannot_jump(start_server):
    s = start_server()
    a = s.join(0)
    a.event("PSAVE", FULL + "2540")
    wait_for(lambda: s.hub.player_state.get(0) == FULL + "2540", what="his renown")
    a.event("PSAVE", FULL + "90000")
    assert a.wait_event("PFIX") == FULL + "2540"
    a.event("PSAVE", FULL + "2100")                 # it may fall, and stays so
    wait_for(lambda: s.hub.player_state[0] == FULL + "2100", what="the loss")
    s.hub.save_state(force=True)
    a = start_server().join(0)
    a.event("HELLO", "lua")
    assert a.wait_event("PRESTORE") == FULL + "2100"


def test_renown_before_it_was_kept():
    import audit

    check = audit.Audit().check
    assert check(0, "", FULL + "2500")[0] == check(0, FULL[:-1], FULL + "2600")[0] == audit.OK
    assert check(0, "", FULL + "9000")[0] == check(0, FULL[:-1], FULL + "9000")[0] == audit.REJECT


def test_a_trade_leaves_renown_alone():
    import trade

    after = trade.swapped(FULL + "2600", trade.Offer(100), trade.Offer(), 40, 7)
    assert after.split("|")[2] == "400" and after.split("|")[10:] == ["7", "2600"]
