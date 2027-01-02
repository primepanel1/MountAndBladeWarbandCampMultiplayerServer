"""Duel and PvE battle flow, up to where the game would be started."""
import json

import pytest
from conftest import HOST, LIT, load_module
from fake_player import wait_for

import battle
import controller
import link_server
from protocol import (CMD_APPLY_REMOTE, CMD_FIGHT_INVITE, CMD_FIGHT_READY, CMD_NONE,
                      DUEL_ACCEPT, DUEL_CHALLENGE, DUEL_DECLINE)

STACKS = "11:20:0/12:5:2"


def status(server) -> dict:
    return json.loads(server.http("/warband/battle/status"))


def both_on_map(server) -> None:
    server.poll(0, 100, 200, 25)
    server.poll(1, 300, 400, 30)


def with_armies(server):
    """Both players are linked and have an army stored on the server."""
    a, b = server.join(0), server.join(1)
    a.event("PSAVE", "0|0|100|" + STACKS)
    b.event("PSAVE", "0|0|100|13:10:0")
    wait_for(lambda: len(server.hub.player_state) == 2, what="the players' states")
    return a, b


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
    with_armies(server)
    server.duel(0, DUEL_CHALLENGE)
    assert server.poll(1)[0] == CMD_FIGHT_INVITE
    assert server.poll(0)[0] == CMD_APPLY_REMOTE
    server.duel(0, DUEL_ACCEPT)                       # the attacker cannot accept
    assert server.relaunches == 0
    server.duel(1, DUEL_ACCEPT)
    assert server.relaunches == 1
    assert server.poll(0)[0] == server.poll(1)[0] == CMD_FIGHT_READY
    st = status(server)
    assert st["participants"] == [0, 1] and st["teams"] == {"0": 0, "1": 1}
    server.duel(1, DUEL_CHALLENGE)                    # nobody can replace a running battle
    server.duel(0, DUEL_DECLINE)
    assert status(server)["battle_id"] == st["battle_id"]
    for mod in ("mod_a", "mod_b"):
        assert (tmp_path / mod / "lua" / "connect_addr.txt").read_text().strip().endswith(":7248")


def test_duel_needs_an_army_on_both_sides(server):
    both_on_map(server)
    a = server.join(0)
    a.event("PSAVE", "0|0|100|" + STACKS)
    wait_for(lambda: server.hub.player_state.get(0), what="the player's state")
    server.duel(0, DUEL_CHALLENGE)
    server.duel(1, DUEL_ACCEPT)
    assert a.wait_event("DUEL") == "closed"
    assert server.relaunches == 0 and status(server)["fight_state"] == "idle"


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
    meet(server, host)
    return host, a


def meet(server, host, lord=(2000, 1000), party=(-3000, 4000)):
    """Lord 300 and party 10259 stand here, the players at 0, 0."""
    epoch = server.hub.npc_epoch
    host.table("NP", epoch, "300,%d,%d,0,21:9;301,90000,90000,0,21:9" % lord)
    host.table("NQ", epoch, "10259,17,2,1,%d,%d,0,0;broken;5,x,y" % party)
    wait_for(lambda: all(server.hub.npc_tables[t]["table"] for t in ("NP", "NQ")), what="the tables")


def test_nobody_attacks_what_he_has_not_met(server, monkeypatch):
    host, a = ready_for_pve(server)
    seen = []

    def attack(what):
        a.event("PVE", what)
        n = len(seen) + 1
        seen.append(wait_for(lambda: [e[2] for e in a.events if e[1] == "PVR"][n - 1:], what="the answer")[0])
        return seen[-1].rsplit("|", 1)[1]

    assert attack("1|L|301") == "they are too far away"
    assert attack("1|L|999") == attack("2|Q|77") == "they are gone"
    assert not [e for e in host.events if e[1] == "PVQ"]
    # He met lord 300 a moment ago; the talk took a while and the lord rode on.
    wait_for(lambda: (0, "L", 300) in met(server), what="the server to see them meet")
    meet(server, host, lord=(60000, 60000))
    wait_for(lambda: "300,60000" in server.hub.npc_tables["NP"]["table"], what="the lord to be gone")
    a.event("PVE", "1|L|300")
    req = host.wait_event("PVQ").split("|")[0]
    assert attack("1|Q|10259") == "your last attack is still being decided"
    host.event("PVR", req + "|0|X|||0|0|0|the party is gone")
    wait_for(lambda: not server.hub.pve_pending, what="the answer")
    seen.append("")
    assert attack("1|L|300") == "they are too far away"           # one meeting, one attack


def met(server):
    rule = server.hub.pve_rules["L"]
    return next(c.cell_contents for c in rule.__closure__ if hasattr(c.cell_contents, "_met"))._met


def test_an_attack_the_world_host_never_answers_is_forgotten(server, monkeypatch):
    monkeypatch.setattr(link_server, "PVE_FORGET_SEC", 0.3)
    host, a = ready_for_pve(server)
    a.event("PVE", "1|L|300")
    host.wait_event("PVQ")
    wait_for(lambda: not server.hub.pve_pending and not controller.in_battle(0), what="the player to be free")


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


def test_a_player_fights_one_battle_at_a_time(server):
    host, a = ready_for_pve(server)
    a.event("PVE", "1|L|300")
    req = host.wait_event("PVQ").split("|")[0]
    host.event("PVS", "%s|0|L|300|21:9/22:3" % req)
    wait_for(lambda: server.relaunches == 1, what="the battle")
    assert status(server)["participants"] == [0]
    assert controller.start_pve_battle(0, "Q", "5", "21:4") == "you are already in a battle"
    b = server.join(1)
    b.event("PSAVE", "0|0|0|" + STACKS)
    wait_for(lambda: server.hub.player_state.get(1), what="the second player's state")
    assert controller.start_pve_battle(1, "L", "300", "21:4") == "another player is fighting them"


def finish(monkeypatch, tmp_path, text, slot=0):
    """The battle server's result is in: hand out what it means."""
    fight = controller.WORLD.fight_of(slot)
    cache = tmp_path / "battle_cache"
    if fight["server"]:
        cache = cache / ("server%d" % fight["server"])
    (cache / "battle_result.txt").write_text(text)
    lit = load_module("litdum_controller", LIT / "external_controller" / "controller.py")
    # importing it points the shared module at the real folders: undo
    monkeypatch.setattr(controller, "BATTLE_CACHE_DIR", tmp_path / "battle_cache")
    lit.pve_done(fight)
    controller.end_battle(fight)


@pytest.mark.parametrize("winner,won", [("A", "1"), ("B", "0"), ("draw", "2")])
def test_pve_result_reaches_the_world_host(server, monkeypatch, tmp_path, winner, won):
    host, a = ready_for_pve(server)
    assert controller.start_pve_battle(0, "L", "300", "21:9/22:3") == ""
    finish(monkeypatch, tmp_path,
           "winner=%s\narmy=0,0,11,20,18,2,1\narmy=-1,1,21,9,4,5,3\narmy=-1,1,22,3,3,0,0\n" % winner)
    # troop 21: 5 dead, 4 up of which 3 wounded; troop 22: 3 standing
    assert host.wait_event("PVA") == "L|300|21:5|%s|4|21:3|0" % won
    assert a.wait_event("PVM") == "%s|21:5|4|21:3|L|300|5|100|21:9/22:3|%s|" % (
        won, battle.fmt(battle.parse_stacks(STACKS)))


def joint(server, near=True):
    """Player 0 attacks a bandit party with player 1 next to him (or not)."""
    host = server.join(HOST)
    host.wait_owner(HOST)
    a, b = with_armies(server)
    server.poll(0, 100000, 100000, 25)
    server.poll(1, 105000 if near else 150000, 100000, 10)
    assert controller.start_pve_battle(0, "Q", "77", "21:8/22:4") == ""
    return host, a, b


def test_a_player_close_by_joins_the_battle(server, monkeypatch, tmp_path):
    host, a, b = joint(server)
    bid = status(server)["battle_id"]
    assert b.wait_event("HELP") == "ask|%d|0|12|20|Anna" % bid
    assert a.wait_event("HELP") == "wait|%d|1|20|Boris" % bid
    assert server.relaunches == 0 and status(server)["fight_state"] == "gathering"
    a.event("HLPA", "%d|1" % bid)                     # only the invited one can answer
    b.event("HLPA", "%d|1" % bid)
    wait_for(lambda: server.relaunches == 1, what="the battle")
    st = status(server)
    assert st["participants"] == [0, 1] and st["teams"] == {"0": 0, "1": 0}
    assert server.poll(0)[0] == server.poll(1)[0] == CMD_FIGHT_READY

    # A brought 25-2=23 soldiers, B 10: the 12 dead and wounded split 8 and 4.
    finish(monkeypatch, tmp_path, "winner=A\narmy=0,0,11,20,17,3,0\narmy=0,0,12,3,3,0,0\n"
           "army=1,0,13,10,9,1,1\narmy=-1,1,21,8,2,6,2\narmy=-1,1,22,4,1,3,1\n")
    assert host.wait_event("PVA") == "Q|77|21:6/22:3|1|0|21:2/22:1|0"
    got = {0: a.wait_event("PVM").split("|"), 1: b.wait_event("PVM").split("|")}
    assert [got[s][7] for s in (0, 1)] == ["70", "30"]
    for field, want in ((1, {21: 6, 22: 3}), (3, {21: 2, 22: 1})):
        total = {}
        for s in got:
            for troop, n in battle.parse_stacks(got[s][field]):
                total[troop] = total.get(troop, 0) + n
        assert total == want                          # nothing lost, nothing doubled
    bridge = load_module("lit_join_battle", LIT / "join_battle.py")
    text = (tmp_path / "battle_cache" / "battle_result.txt").read_text()
    assert bridge.dead_stacks(text, 0) == [(11, 3)] and bridge.dead_stacks(text, 1) == [(13, 1)]


def test_a_friend_who_stays_out(server):
    _host, a, b = joint(server)
    b.event("HLPA", "%d|0" % status(server)["battle_id"])
    wait_for(lambda: server.relaunches == 1, what="the battle")
    assert status(server)["participants"] == [0]
    assert server.poll(1)[0] == CMD_APPLY_REMOTE      # his own map goes on


def test_a_friend_who_does_not_answer(server, monkeypatch):
    monkeypatch.setattr(controller, "HELP_SECONDS", 0.3)
    _host, a, b = joint(server)
    bid = status(server)["battle_id"]
    wait_for(lambda: server.relaunches == 1, what="the battle")
    b.event("HLPA", "%d|1" % bid)                     # too late
    wait_for(lambda: ("HELP", "closed|%d" % bid) in [e[1:] for e in b.events], what="the closed notice")
    assert status(server)["participants"] == [0] and server.relaunches == 1


def test_a_friend_far_away_is_not_asked(server):
    _host, a, b = joint(server, near=False)
    assert server.relaunches == 1
    assert not [e for e in b.events if e[1] == "HELP"]


@pytest.mark.parametrize("weights", [{0: 23, 1: 10}, {0: 1, 1: 99}, {0: 5, 1: 5}, {0: 0, 1: 0}, {0: 7, 1: 2, 2: 40}])
def test_split_hands_out_every_soldier_once(weights):
    stacks = [(21, 17), (22, 1), (23, 6)]
    parts = battle.split(stacks, weights)
    for troop, n in stacks:
        assert sum(dict(p).get(troop, 0) for p in parts.values()) == n
    total = sum(weights.values())
    for who, w in weights.items():
        if total:
            assert abs(battle.count(parts[who]) - 24 * w / total) <= 1


def test_only_one_server_opens_for_a_battle(tmp_path, monkeypatch):
    """The daemon closes its server as soon as it reads "starting". That must
    not look as if there were no daemon."""
    jb = load_module("lit_join_battle_race", LIT / "join_battle.py")
    monkeypatch.setattr(jb, "BATTLE_CACHE", tmp_path)
    monkeypatch.setattr(jb.battle_server, "BASE_CACHE", tmp_path)
    monkeypatch.setattr(jb.battle_server, "CAMPAIGN_STATE", tmp_path / "campaign_state.txt")
    monkeypatch.setattr(jb.time, "sleep", lambda s: None)
    fight = battle.new(battle.ACCEPTED, 0, [0], [1])
    fight["armies"] = {"0": [(11, 5)], "1": [(12, 5)]}
    monkeypatch.setattr(jb.battle, "load", lambda cache: fight)
    monkeypatch.setattr(jb, "daemon_battle_up", lambda: jb.read_battle_state() != "starting")
    monkeypatch.setattr(jb, "wait_daemon_round", lambda: 0)
    monkeypatch.setattr(jb.subprocess, "call", lambda *a, **k: pytest.fail("a second battle server"))
    assert jb.main() == 0 and jb.read_battle_state() == "starting"


def doctor(points, who=0):
    return "%d:0:0:0:0:1:%s:1" % (who, ",".join(["0"] * 10 + [str(points)] + ["0"] * 31))


def test_the_best_surgeon_of_the_party_counts():
    import audit

    state = "0|0|0|%s|-|-|?|-|%s|-|0" % (STACKS, doctor(2) + "~" + doctor(7, 300))
    assert not audit.problem(state) and audit.party_skill(state, battle.SKILL_SURGERY) == 7
    assert audit.party_skill("0|0|0|-", battle.SKILL_SURGERY) == audit.party_skill("", battle.SKILL_SURGERY) == 0


def test_surgery_saves_four_in_a_hundred_per_point():
    text = "winner=A\narmy=0,0,11,5000,0,5000,0\narmy=1,0,11,5000,10,4990,10\narmy=-1,1,21,5000,0,5000,0\n"
    fight = {"battle_id": 3, "password": "x", "surgery": {"0": 10, "1": 0}}
    out = battle.surgery(fight, text)
    assert out == battle.surgery(fight, text)                   # everybody reads the same
    got = battle.parse_result(out)
    alive, dead, wounded = got["armies"][0][11]
    assert got["winner"] == "A" and alive == wounded and alive + dead == 5000 and 1800 < wounded < 2200
    assert got["armies"][1][11] == [10, 4990, 10] and got["armies"][-1][21] == [0, 5000, 0]
    assert battle.surgery({"battle_id": 3}, text) == text


def test_surgery_reaches_everyone_who_reads_the_result(server, tmp_path):
    host, a = ready_for_pve(server)
    state = "0|0|0|11:200:0|-|-|?|-|%s|-|0" % doctor(10)
    a.event("PSAVE", state)
    wait_for(lambda: server.hub.player_state.get(0) == state, what="the surgeon")
    assert controller.start_pve_battle(0, "L", "300", "21:9") == ""
    fight = controller.WORLD.fight_of(0)
    (controller.battle_cache_dir(fight["server"]) / "battle_result.txt").write_text(
        "winner=A\narmy=0,0,11,200,0,200,0\narmy=-1,1,21,9,0,9,0\n")
    text = controller.fight_result(fight)[0]
    _alive, dead, wounded = battle.parse_result(text)["armies"][0][11]
    assert dead + wounded == 200 and 40 < wounded < 120
    controller.end_battle(fight)
    assert status(server)["last_result"] == text
    bridge = load_module("lit_join_battle", LIT / "join_battle.py")
    bridge.write_apply(tmp_path, bridge.dead_stacks(text, 0), bridge.wounded_stacks(text, 0))
    assert (tmp_path / "apply_casualties.txt").read_text() == "remove=11,%d\nwound=11,%d\n" % (dead, wounded)


def test_the_dead_are_written_once_where_the_game_runs(tmp_path, monkeypatch):
    """A second copy of the module kept the file for good."""
    bridge = load_module("bridge_apply", LIT / "start_battle_bridge.py")
    spare, runs = tmp_path / "game/lua", tmp_path / "campaign/lua"
    monkeypatch.setattr(bridge, "campaign_lua_dirs", lambda _name: [spare, runs])
    bridge.apply_casualties(0, "winner=B\narmy=0,0,11,20,15,3,2\n")
    assert not spare.exists()
    assert (runs / "apply_casualties.txt").read_text() == "remove=11,3\nwound=11,2\n"


def test_a_battle_everybody_left_ends(tmp_path):
    """The battle server stands still once it is empty; nobody waits 20 minutes for it."""
    at = [0.0]
    watch = battle.Watch(lambda: at[0])
    for second in range(0, 200, 5):                   # somebody is there: it moves
        at[0] = second
        assert watch.look("winner=B\ntick=%d\n" % second) is None
    at[0] += battle.LEFT_SEC - 1                      # he may still come back
    assert watch.look("winner=B\ntick=195\n") is None
    at[0] += 1
    assert watch.look("winner=B\ntick=195\n") == "winner=B\n"


def test_a_battle_nobody_came_to_ends():
    at = [0.0]
    watch = battle.Watch(lambda: at[0])
    at[0] = battle.NOBODY_SEC - 1
    assert watch.look(None) is None
    at[0] += 1
    assert watch.look("") == ""
