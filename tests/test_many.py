"""More than two players: who sees whom, who fights whom, and eight at once."""
import json
import time

import pytest
from conftest import HOST, LIT
from fake_player import wait_for

import controller
import server_access as sa
import store
from protocol import (CMD_APPLY_REMOTE, CMD_FIGHT_INVITE, CMD_FIGHT_READY, DUEL_ACCEPT, DUEL_CHALLENGE,
                      PLAYER_SLOTS)

BIAS = controller.COORD_BIAS


def place(server, slot, x, army="11:20:0"):
    """A player on the map at x (map units), with an army."""
    p = server.join(slot, x=x * 1000, y=0, n=20)
    p.event("PSAVE", "0|0|100|" + army)
    wait_for(lambda: server.hub.player_state.get(slot) and server.world.players[
        controller.slot_name(slot)]["x"] is not None, what="player %d on the map" % slot)
    return p


def challenge(server, slot, target):
    server.http("/warband/duel/%d/%d/%d/%d" % (slot, DUEL_CHALLENGE + BIAS, 20 + BIAS, 1 + target + BIAS))


def status(player):
    return json.loads(player.ask("/warband/battle/status")[1])


def test_everyone_sees_everyone_by_name(server):
    ps = [place(server, s, s * 100) for s in range(4)]
    for me, p in enumerate(ps):
        name = p.wait_line("ME").split("|")
        assert name[1] == str(me) and name[2] == json.loads(p.welcome.split("|", 1)[1])["name"]
        for s in range(4):
            if s != me:
                f = p.wait_line("O", lambda ln, s=s: ln.startswith("O|%d|" % s)).split("|")
                assert f[2] == server.world.name_of(s) and f[3] == str(s * 100000)
        assert not [ln for ln in p.got("O") if ln.startswith("O|%d|" % me)]


def test_a_place_is_only_shown_once_it_was_used(server, monkeypatch):
    monkeypatch.setattr(controller, "PRESENCE_OFFLINE_SEC", 1.0)
    a, b = place(server, 0, 0), place(server, 1, 5)
    a.wait_line("O")
    assert {ln.split("|")[1] for ln in a.got("O")} == {"1"}
    b.close()
    # Gone players stay listed as offline, so the games can hide them.
    a.wait_line("O", lambda ln: ln.split("|")[7] == str(controller.PRESENCE_OFFLINE), timeout=15)


def test_a_challenge_reaches_the_player_it_names(server):
    ps = [place(server, s, s) for s in range(3)]
    challenge(server, 0, 2)                            # 1 stands closer
    assert server.poll(1)[0] == CMD_APPLY_REMOTE and server.poll(2)[0] == CMD_FIGHT_INVITE
    server.duel(1, DUEL_ACCEPT)                        # not his fight
    assert server.relaunches == 0
    server.duel(2, DUEL_ACCEPT)
    assert server.relaunches == 1
    assert status(ps[2])["participants"] == [0, 2]
    assert server.poll(1)[0] == CMD_APPLY_REMOTE and server.poll(0)[0] == CMD_FIGHT_READY


def test_a_busy_player_cannot_be_challenged(server):
    ps = [place(server, s, s) for s in range(3)]
    challenge(server, 0, 1)
    challenge(server, 2, 1)
    assert "busy" in ps[2].wait_event("MSG")
    assert server.world.fight_of(1)["sides"] == [[0], [1]] and server.world.fight_of(2) is None


def test_a_new_challenge_replaces_the_own_old_one(server):
    ps = [place(server, s, s) for s in range(3)]
    challenge(server, 0, 1)
    challenge(server, 0, 2)
    assert ps[1].wait_event("DUEL") == "closed"
    assert [f["sides"] for f in server.world.fights.values()] == [[[0], [2]]]


def test_an_unanswered_challenge_ends(server, monkeypatch):
    monkeypatch.setattr(controller, "CHALLENGE_SEC", 0.2)
    for s in range(3):
        place(server, s, s)
    challenge(server, 0, 1)
    time.sleep(0.3)
    challenge(server, 2, 1)
    assert [f["sides"] for f in server.world.fights.values()] == [[[2], [1]]]


def test_two_battles_at_the_same_time(server, tmp_path):
    ps = [place(server, s, s * 100) for s in range(4)]
    challenge(server, 0, 1)
    challenge(server, 2, 3)
    server.duel(1, DUEL_ACCEPT)
    server.duel(3, DUEL_ACCEPT)
    assert server.relaunches == 2
    st = [status(p) for p in ps]
    assert [s["participants"] for s in st] == [[0, 1], [0, 1], [2, 3], [2, 3]]
    assert st[0]["port"] == st[1]["port"] != st[2]["port"] == st[3]["port"]
    assert st[0]["password"] == st[1]["password"] != st[2]["password"] == st[3]["password"]
    # The second one ends first; the first is not touched.
    second = server.world.fight_of(2)
    cache = controller.battle_cache_dir(second["server"])
    assert cache != controller.battle_cache_dir(0) and controller.battle.load(cache)["battle_id"] == second["battle_id"]
    (cache / "state.txt").write_text("done")
    (cache / "battle_result.txt").write_text("winner=A\narmy=2,0,11,20,15,5,0\narmy=3,1,11,20,0,20,0\n")
    assert status(ps[2])["state"] == "done" and "army=2" in status(ps[3])["result"]
    controller.end_battle(second)
    after = status(ps[2])
    assert after["state"] == "idle" and "army=2" in after["last_result"] and after["participants"] == [2, 3]
    assert status(ps[0])["fight_state"] == "accepted" and status(ps[0])["last_result"] == ""
    assert len(json.loads(server.http("/warband/battle/status"))["battles"]) == 1


def test_no_more_battles_than_battle_servers(server, monkeypatch):
    monkeypatch.setattr(controller, "battle_servers", lambda: 1)
    for s in range(3):
        place(server, s, s * 100)
    assert controller.start_pve_battle(0, "Q", "1", "21:4") == ""
    assert "busy" in controller.start_pve_battle(1, "Q", "2", "21:4")
    fight = server.world.fight_of(0)
    controller.end_battle(fight)
    assert "busy" in controller.start_pve_battle(1, "Q", "2", "21:4")      # still tidying up
    controller.free_battle_server(fight)
    assert controller.start_pve_battle(1, "Q", "2", "21:4") == ""


def test_several_friends_join_one_battle(server):
    ps = [place(server, s, s * 5) for s in range(3)] + [place(server, 3, 500)]
    assert controller.start_pve_battle(0, "Q", "7", "21:30") == ""
    bid = server.world.fight_of(0)["battle_id"]
    assert ps[0].wait_event("HELP").startswith("wait|%d|2|" % bid)
    ps[1].wait_event("HELP")
    ps[1].event("HLPA", "%d|1" % bid)
    ps[2].wait_event("HELP")
    assert server.relaunches == 0                      # one has not answered yet
    ps[2].event("HLPA", "%d|1" % bid)
    wait_for(lambda: server.relaunches == 1, what="the battle")
    assert status(ps[0])["participants"] == [0, 1, 2]
    assert not [e for e in ps[3].events if e[1] == "HELP"]


def test_a_new_player_starts_without_a_saved_character(server):
    c = server.join(2)
    c.event("HELLO", "lua")
    assert c.wait_event("PRESTORE") == "none"


def test_battle_and_town_servers_have_room_for_all(server):
    for name in ("CampaignMP_Phase_Lityum/LitdumBattle.txt", "CampaignMP_Phase10/LocationMP.txt"):
        text = (LIT.parent / name).read_text(encoding="utf-8")
        assert int(text.split("set_max_players ")[1].split()[0]) >= len(PLAYER_SLOTS)
    names = [sa.profile_names(kind) for kind in ("Player", "Battle", "Location")]
    assert all(len(set(n)) == len(PLAYER_SLOTS) for n in names)
    assert {controller.battle_port(k) for k in range(8)} == set(range(7241, 7249))


def test_eight_players_at_once(server):
    """Everyone moves for a while; nobody falls behind or is dropped."""
    host = server.join(HOST)
    epoch = host.wait_owner(HOST)
    ps = [place(server, s, s * 10) for s in PLAYER_SLOTS]
    with pytest.raises(store.Denied, match="no free place"):
        server.db.register("Ninth", "correct horse", server.db.new_invite())
    rows = [[300 + i, i * 100, i * 50, 0] for i in range(350)]
    start, bytes0 = time.time(), {s: sum(map(len, p.lines)) for s, p in enumerate(ps)}
    step = 0
    while time.time() - start < 6.0:
        step += 1
        for r in rows[step % 7::7]:
            r[1] += 13
        host.table("NP", epoch, ";".join(",".join(map(str, r)) for r in rows))
        for p in ps:
            p.x += 100
        time.sleep(0.25)
    took = time.time() - start
    for me, p in enumerate(ps):
        assert p.stream is not None and server.hub.link_up(me)
        rate = (sum(map(len, p.lines)) - bytes0[me]) / took
        assert rate < 100_000, "player %d gets %d bytes a second" % (me, rate)
        for s in PLAYER_SLOTS:
            if s != me:
                xs = [int(ln.split("|")[3]) for ln in p.got("O") if ln.startswith("O|%d|" % s)]
                assert len(xs) / took > 5, "only %d updates of player %d" % (len(xs), s)
                p.wait_line("O", lambda ln, s=s: ln.startswith("O|%d|" % s) and int(ln.split("|")[3]) == ps[s].x)
        print("player %d: %.1f KB/s" % (me, rate / 1000))


def test_every_battle_server_can_start_on_its_own():
    """join_battle.py is run as a program: what it starts must find its own modules."""
    import os
    import subprocess
    import sys

    for k in (0, 3):
        code = ("import runpy, sys; sys.argv = ['start_battle_daemon.py']; "
                "m = runpy.run_path(r'%s', run_name='x'); print(m['PORT'], m['MODULE_NAME'], m['RT'].name)"
                % (LIT / "start_battle_daemon.py"))
        out = subprocess.run([sys.executable, "-c", code], cwd=LIT, capture_output=True, text=True, timeout=60,
                             env=dict(os.environ, WOR_BATTLE_SERVER=str(k)))
        assert out.stdout.split()[-3:] == [str(7248 - k), "LitdumBattle", "runtime" + (str(k) if k else "")], out.stderr
