"""Duel and PvE battle flow, up to where the game would be started."""
import json

import pytest
from conftest import HOST, LIT, load_module
from fake_player import wait_for

import controller
from protocol import (CMD_APPLY_REMOTE, CMD_FIGHT_INVITE, CMD_FIGHT_READY, CMD_NONE,
                      DUEL_ACCEPT, DUEL_CHALLENGE, DUEL_DECLINE)

STACKS = "11:20:0/12:5:2"


def status(server) -> dict:
    return json.loads(server.http("/warband/battle/status"))


def both_on_map(server) -> None:
    server.poll(0, 100, 200, 25)
    server.poll(1, 300, 400, 30)


def test_health(server):
    assert server.http("/health") == "ok"


def test_poll_returns_the_other_player(server):
    assert server.poll(0, 100, 200, 25)[0] == CMD_NONE
    assert server.poll(1, 300, 400, 30)[:4] == [CMD_APPLY_REMOTE, 100, 200, 25]


def test_world_host_poll_does_not_touch_players(server):
    both_on_map(server)
    assert server.poll(HOST, 9, 9, 9) == [CMD_NONE]
    assert server.poll(1, 300, 400, 30)[1:4] == [100, 200, 25]


def test_duel_accept(server, tmp_path):
    both_on_map(server)
    server.duel(0, DUEL_CHALLENGE)
    assert server.poll(1)[0] == CMD_FIGHT_INVITE
    assert server.poll(0)[0] == CMD_APPLY_REMOTE
    server.duel(0, DUEL_ACCEPT)                       # the attacker cannot accept
    assert server.relaunches == 0
    server.duel(1, DUEL_ACCEPT)
    assert server.relaunches == 1
    assert server.poll(0)[0] == server.poll(1)[0] == CMD_FIGHT_READY
    assert status(server)["participants"] == [0, 1]
    for mod in ("mod_a", "mod_b"):
        assert (tmp_path / mod / "lua" / "connect_addr.txt").read_text().strip().endswith(":7248")


def test_duel_decline_closes_both_menus(server):
    a, b = server.join(0), server.join(1)
    both_on_map(server)
    server.duel(0, DUEL_CHALLENGE)
    server.duel(1, DUEL_DECLINE)
    assert a.wait_event("DUEL") == b.wait_event("DUEL") == "closed"
    assert status(server)["fight_state"] == "idle"
    assert server.relaunches == 0


def test_stack_upload_split_over_packets(server, tmp_path):
    lines = ["stack=%d,3" % i for i in range(400)]
    server.http("/warband/stacks/1", "\n".join(lines + ["terrain=3", "junk"]).encode())
    cache = tmp_path / "battle_cache"
    assert (cache / "party_stacks_b.txt").read_text().split() == lines
    assert (cache / "terrain_b.txt").read_text().strip() == "terrain=3"


def ready_for_pve(server):
    host = server.join(HOST)
    host.wait_owner(HOST)
    a = server.join(0)
    a.event("PSAVE", "0|0|100|%s" % STACKS)
    wait_for(lambda: server.hub.player_state.get(0), what="the player's state")
    return host, a


def test_send_troops_uses_the_servers_copy_of_the_army(server):
    host, a = ready_for_pve(server)
    a.event("PVE", "2|Q|10259|99:999:0")              # claims a bigger army
    req, rest = host.wait_event("PVQ").split("|", 1)
    assert rest == "0|2|Q|10259|" + STACKS
    result = "%s|0|A|11:2|12:1|21:9||1|won" % req
    a.event("PVR", result.replace("won", "forged"))   # a player cannot decide it
    host.event("PVR", result)
    assert a.wait_event("PVR") == result


def test_pve_needs_troops_and_a_world_host(server):
    a = server.join(0)
    a.event("PVE", "2|Q|1")
    assert a.wait_event("PVR").endswith("you have no troops")
    b = server.join(1)
    b.event("PSAVE", "0|0|0|" + STACKS)
    b.event("PVE", "2|Q|1")
    assert b.wait_event("PVR").endswith("no world server")


def test_attack_starts_one_battle_at_a_time(server):
    host, a = ready_for_pve(server)
    a.event("PVE", "1|L|300")
    req = host.wait_event("PVQ").split("|")[0]
    host.event("PVS", "%s|0|L|300|21:9/22:3" % req)
    wait_for(lambda: server.relaunches == 1, what="the battle")
    assert status(server)["participants"] == [0]
    assert controller.start_pve_battle(1, "Q", "5", "21:4") == "another battle is running"


@pytest.mark.parametrize("winner,won", [("A", "1"), ("B", "0")])
def test_pve_result_reaches_the_world_host(server, monkeypatch, tmp_path, winner, won):
    host, a = ready_for_pve(server)
    assert controller.start_pve_battle(0, "L", "300", "21:9/22:3") == ""
    (tmp_path / "battle_cache" / "battle_result.txt").write_text(
        "winner=%s\na_stack=11,20,18,2,1\nb_stack=21,9,4,5,3\nb_stack=22,3,3,0,0\n" % winner)
    lit = load_module("litdum_controller", LIT / "external_controller" / "controller.py")
    # importing it points the shared module at the real folders: undo
    monkeypatch.setattr(controller, "BATTLE_CACHE_DIR", tmp_path / "battle_cache")
    lit.pve_done()
    # troop 21: 5 dead, 4 up of which 3 wounded; troop 22: 3 standing
    assert host.wait_event("PVA") == "L|300|21:5|%s|4|21:3|0" % won
    assert a.wait_event("PVM") == "%s|21:5|4|21:3" % won
