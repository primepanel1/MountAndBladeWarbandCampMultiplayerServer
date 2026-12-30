"""What the server lets through: requests, passwords, impossible gains."""
import json
import urllib.error

import pytest
from conftest import DEV, HOST, load_module
from fake_player import wait_for

import audit
import controller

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
    a = server.join(0)
    assert a.ask("/warband/location/ensure/town_6_castle") == (200, '{"ok": true}')
    assert asked == [{"cmd": "ensure", "mp_scene": "town_6_castle"}]


def test_only_who_fights_gets_the_battles_password(server):
    host, a, b = server.join(HOST), server.join(0), server.join(1)
    host.wait_owner(HOST)
    a.event("PSAVE", "0|0|100|" + STACKS)
    wait_for(lambda: server.hub.player_state.get(0), what="the player's state")
    seen = set()
    for party in ("300", "301"):
        assert controller.start_pve_battle(0, "L", party, "21:9") == ""
        mine = json.loads(a.ask("/warband/battle/status")[1])
        other = json.loads(b.ask("/warband/battle/status")[1])
        assert len(mine["password"]) >= 12
        assert "password" not in other and mine["password"] not in json.dumps(other)
        seen.add(mine["password"])
        with server.world._lock:
            server.world.fights.clear()
    assert len(seen) == 2                              # a new one for every battle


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
    sp = load_module("server_passwords", DEV / "CampaignMP_Phase7" / "server_passwords.py")
    templates = [p for p in DEV.glob("CampaignMP_*/*.txt") if "set_pass_admin" in p.read_text(encoding="utf-8", errors="replace")]
    assert len(templates) >= 5
    for t in templates:
        text = t.read_text(encoding="utf-8")
        assert "set_pass_admin __ADMIN_PASS__" in text, t
        one, two = sp.fill(text, "join-me"), sp.fill(text, "join-me")
        assert "__ADMIN_PASS__" not in one and one != two
        assert sum(ln.startswith("set_pass join-me") for ln in one.splitlines()) == 1, t


def test_no_program_still_uses_the_open_ports():
    """The clients only know their own net link."""
    for name in ("start_battle_bridge.py", "start_battle_stack_sync.py", "start_location_bridge.py", "start_litdum_client.py"):
        text = (DEV / "CampaignMP_Phase_Lityum" / name).read_text(encoding="utf-8")
        assert "27100" not in text and "8765" not in text and "ManagerIpcClient" not in text, name


def test_the_games_address_has_no_port():
    """Warband ignores every address with a port in it."""
    import server_access as sa

    urls = [sa.local_url(slot) for slot in (0, 1, HOST)]
    assert len(set(urls)) == 3 and all(u.startswith("http://127.0.0.") and u.count(":") == 1 for u in urls)
