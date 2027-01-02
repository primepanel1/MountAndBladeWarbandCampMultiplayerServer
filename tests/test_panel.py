"""Battles and towns in a Pterodactyl panel (panel_api.py), against a panel
that only pretends."""
import json
import re
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from conftest import DEV, load_module

sys.path[:0] = [str(DEV / "server/campaign"), str(DEV / "server/campaign" / "external_controller")]
import battle  # noqa: E402
import panel_api  # noqa: E402

KEY = "ptlc_only-for-this-test"


class FakePanel:
    """The few answers of the real client API that the game uses."""

    def __init__(self):
        self.servers, self.calls, self.busy = {}, [], 0
        self.on_restart = lambda s: None
        panel = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def go(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                code, out = panel.answer(self.command, self.path, self.headers, body)
                self.send_response(code)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            do_GET = do_POST = do_PUT = go

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.http.server_port

    def add(self, ident, kind, scene, port, state="running"):
        self.servers[ident] = {"id": ident, "kind": kind, "scene": scene, "port": port, "state": state, "pass": "first", "files": {}}
        return self.servers[ident]

    def row(self, s):
        env = [{"attributes": {"env_variable": k, "server_value": v}} for k, v in
               (("WOR_KIND", s["kind"]), ("WOR_MAP", s["scene"]), ("WOR_PASS", s["pass"]))]
        return {"attributes": {"identifier": s["id"], "name": "Name of " + s["id"], "relationships": {
            "variables": {"data": env},
            "allocations": {"data": [{"attributes": {"port": 1, "is_default": False}},
                                     {"attributes": {"port": s["port"], "is_default": True}}]}}}}

    def answer(self, method, path, headers, body):
        if headers.get("Authorization") != "Bearer " + KEY:
            return 401, b"{}"
        if self.busy:
            self.busy -= 1
            return 429, b"{}"
        path, _, query = path.partition("?")
        q = dict(urllib.parse.parse_qsl(query))
        self.calls.append((method, path.replace("/api/client", ""), body))
        if path == "/api/client":
            page, rows = int(q["page"]), list(self.servers.values())
            return 200, json.dumps({"data": [self.row(s) for s in rows[(page - 1) * 2:page * 2]],
                                    "meta": {"pagination": {"total_pages": (len(rows) + 1) // 2}}}).encode()
        s = self.servers.get(path.split("/")[4])
        if s is None:
            return 404, b"{}"
        what = path.split("/", 5)[5]
        if what == "resources":
            return 200, json.dumps({"attributes": {"current_state": s["state"]}}).encode()
        if what == "files/contents":
            return (200, s["files"][q["file"]]) if q["file"] in s["files"] else (404, b"{}")
        if what == "files/write":
            s["files"][q["file"]] = body
        elif what == "files/delete":
            for name in json.loads(body)["files"]:
                s["files"].pop(json.loads(body)["root"].strip("/") + "/" + name, None)
        elif what == "startup/variable":
            s["pass"] = json.loads(body)["value"]
        elif what == "power":
            s["state"] = "running"
            self.on_restart(s)
        return 204, b""


@pytest.fixture
def panel():
    fake = FakePanel()
    yield fake
    fake.http.shutdown()


def test_the_servers_of_the_game_are_found(panel):
    panel.add("b2", "battle", "", 7301)
    panel.add("t1", "location", "town_1_tavern", 7310)
    panel.add("xx", None, "", 7000)
    panel.add("b1", "battle", "", 7300)
    panel.add("t2", "location", "town_2_tavern", 7311)
    api = panel_api.Panel(panel.url, KEY, "game.example")
    panel.busy = 1                                      # asked too often: once more
    assert [(s.id, s.kind, s.port) for s in api.servers()] == [
        ("b1", "battle", 7300), ("b2", "battle", 7301), ("t1", "location", 7310), ("t2", "location", 7311)]
    assert api.host == "game.example" and panel_api.Panel(panel.url, KEY).host == "127.0.0.1"
    with pytest.raises(panel_api.PanelError):
        panel_api.Panel(panel.url, "ptlc_wrong").servers()


def test_off_unless_the_owner_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(panel_api, "ROOT", tmp_path)
    assert panel_api.enabled() is False
    for text, want in (("{}", False), ('{"panel": "yes"}', False), ("[]", False), ('{"panel": true}', True)):
        (tmp_path / "config.json").write_text(text)
        assert panel_api.enabled() is want, text


@pytest.fixture
def towns(panel, monkeypatch):
    monkeypatch.syspath_prepend(str(DEV / "server/towns/manager"))
    from location_manager import ipc, manager as lm
    from location_manager.backends import panel as backend

    for n in (1, 2, 3, 6):
        panel.add("t%d" % n, "location", "town_%d_tavern" % n, 7300 + n)
    monkeypatch.setattr(backend, "FRESH_SEC", 0.2)
    mgr = lm.LocationManager(backend=backend.PanelBackend(panel_api.Panel(panel.url, KEY, "game.example")))
    mgr.set_logger(lambda line: None)
    mgr.ask = lambda scene: ipc.ManagerIpcServer(mgr)._dispatch({"cmd": "ensure", "mp_scene": scene, "who": 1})["location"]
    return mgr


def test_a_town_is_open_at_once_and_says_where(towns, panel):
    got = towns.ask("town_2_tavern")
    assert (got["host"], got["port"], got["password"], got["status"]) == ("game.example", 7302, "first", "READY")
    assert not [c for c in panel.calls if c[1].endswith("/power")]
    with pytest.raises(RuntimeError):
        towns.ask("town_4_tavern")                      # the panel has none for it


def test_the_password_is_the_one_the_server_runs_with(towns, panel):
    panel.servers["t2"]["files"]["game/server.txt"] = b"set_pass_admin no\r\nset_pass older\r\nset_map x\r\n"
    panel.servers["t2"]["pass"] = "newer"               # changed in the panel, not started again since
    assert towns.ask("town_2_tavern")["password"] == "older"


def test_a_town_that_is_off_is_started(towns, panel):
    panel.servers["t3"]["state"] = "offline"
    assert towns.ask("town_3_tavern")["status"] == "READY"
    assert ("POST", "/servers/t3/power", b'{"signal": "start"}') in panel.calls


def test_a_town_nobody_uses_opens_anew_with_another_password(towns, panel):
    towns.ask("town_1_tavern")
    for st in towns._running():
        st.used_at = st.started_at = time.time() - 601
    assert towns.tidy() == ["town_1_tavern:1"]
    assert ("POST", "/servers/t1/power", b'{"signal": "restart"}') in panel.calls
    new = towns.ask("town_1_tavern")["password"]
    assert new == panel.servers["t1"]["pass"] != "first" and re.fullmatch(r"[0-9a-f]{16}", new)


def test_all_towns_may_be_in_use(towns):
    towns.config["max_running"] = 1
    assert [towns.ask("town_%d_tavern" % n)["port"] for n in (1, 2, 3, 6)] == [7301, 7302, 7303, 7306]


@pytest.fixture
def fight(panel, tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(DEV / "game"))
    pb = load_module("lit_panel_battle", DEV / "game" / "panel_battle.py")
    monkeypatch.setattr(pb.battle_server, "CACHE", tmp_path)
    monkeypatch.setattr(pb.battle_server, "BASE_CACHE", tmp_path)
    monkeypatch.setattr(pb.battle_server, "INDEX", 1)
    monkeypatch.setattr(pb, "LOOK_SEC", 0.05)
    monkeypatch.setattr(pb, "OPEN_SEC", 2.0)
    panel.add("b1", "battle", "", 7300)
    panel.add("b2", "battle", "", 7301)
    fight = battle.new(battle.ACCEPTED, 7, [0], [1])
    fight["password"] = "abc123"
    battle.save(tmp_path, fight)
    (tmp_path / "campaign_state.txt").write_bytes(b"map=town_1_walls\n")
    pb.go = lambda: pb.run(panel_api.Panel(panel.url, KEY, "game.example"))
    return pb


def opens(s):
    """What the server's start.sh does."""
    s["files"] = {k: v for k, v in s["files"].items() if k.startswith("battle/")}
    if "battle/pass.txt" in s["files"]:
        s["files"]["game/ready.txt"] = s["files"]["battle/pass.txt"].split(b"\n")[1] + b"\n"


def test_a_battle_in_the_panel(fight, panel, tmp_path):
    panel.on_restart = opens
    s, seen = panel.servers["b2"], []
    s["files"][fight.LUA + "battle_result.txt"] = b"the last battle's"

    def player():
        while not (tmp_path / "state.txt").is_file() or "running" not in (tmp_path / "state.txt").read_text():
            time.sleep(0.02)
        seen.append(json.loads((tmp_path / battle.WHERE_NAME).read_text()))
        seen.append((s["files"]["battle/campaign_state.txt"], s["files"]["battle/pass.txt"].split(b"\n")[0]))
        (tmp_path / "helper_7_4.txt").write_text("human=4")
        (tmp_path / "helper_6_4.txt").write_text("another battle's")
        while fight.LUA + "helpers.txt" not in s["files"]:
            time.sleep(0.02)
        seen.append(s["files"][fight.LUA + "helpers.txt"])
        s["files"][fight.LUA + "battle_result.txt"] = b"winner=0\r\n"

    who = threading.Thread(target=player, daemon=True)
    who.start()
    assert fight.go() == 0
    who.join(5)
    assert seen == [{"host": "game.example", "port": 7301}, (b"map=town_1_walls\n", b"abc123"), b"human=4"]
    assert (tmp_path / "battle_result.txt").read_text() == "winner=0\n"
    assert (tmp_path / "state.txt").read_text().strip() == "idle" and not list(tmp_path.glob("helper_*"))
    assert s["files"] == {} and not panel.servers["b1"]["files"]      # empty again, the other one untouched


def test_a_battle_everybody_left_in_the_panel(fight, panel, tmp_path, monkeypatch):
    monkeypatch.setattr(battle, "LEFT_SEC", 0.5)
    panel.on_restart = opens
    s = panel.servers["b2"]

    def player():
        while not (tmp_path / "state.txt").is_file() or "running" not in (tmp_path / "state.txt").read_text():
            time.sleep(0.02)
        s["files"][fight.LUA + "battle_now.txt"] = b"winner=B\r\narmy=0,0,11,4,1,3,0\r\ntick=40\r\n"

    threading.Thread(target=player, daemon=True).start()
    assert fight.go() == 0
    assert (tmp_path / "battle_result.txt").read_text() == "winner=B\narmy=0,0,11,4,1,3,0\n"


def test_the_battle_servers_are_remembered(fight, panel, tmp_path):
    api = panel_api.Panel(panel.url, KEY)
    assert [s.id for s in fight.find_servers(api)] == ["b1", "b2"]
    assert "first" not in (tmp_path / "panel_servers.json").read_text()       # no password in it
    panel.calls.clear()
    assert [s.port for s in fight.find_servers(api)] == [7300, 7301] and not panel.calls
    del panel.servers["b2"]                             # deleted and made again in the panel
    panel.add("b3", "battle", "", 7305)
    fight.go()                                          # (it never opens here)
    assert any(c[1] == "/servers/b3/power" for c in panel.calls)
    assert [s.id for s in fight.find_servers(api)] == ["b1", "b3"]


def test_a_battle_server_that_does_not_open_ends_the_battle(fight, panel, tmp_path):
    assert fight.go() == 2
    assert (tmp_path / "state.txt").read_text().strip() == "idle" and not (tmp_path / battle.WHERE_NAME).exists()


def test_no_panel_ends_the_battle_too(fight, panel, tmp_path):
    assert fight.run(panel_api.Panel("http://127.0.0.1:9", KEY)) == 2
    assert (tmp_path / "state.txt").read_text().strip() == "idle"


def test_the_player_is_told_where_his_battle_is(monkeypatch, tmp_path):
    import controller

    monkeypatch.setattr(controller, "battle_cache_dir", lambda server=0: tmp_path)
    assert controller.battle_place({"server": 1}) == {}
    (tmp_path / battle.WHERE_NAME).write_text('{"host": "game.example", "port": 7301}')
    assert controller.battle_place({"server": 1}) == {"address": "game.example", "port": 7301}


def test_only_an_address_is_taken_as_one():
    sys.path.insert(0, str(DEV / "game"))
    import server_access

    assert server_access.address("203.0.113.5") == "203.0.113.5" and server_access.address("a-b.example") == "a-b.example"
    for bad in (None, 5, "", "a b", "a:1", "x\nset_pass", "a" * 300):
        assert server_access.address(bad) == ""


def test_the_server_bundle_has_the_parts():
    text = (DEV / "build_wor_bundles.py").read_text(encoding="utf-8")
    server = text[:text.index('"server/towns/manager", out / "server/towns/manager"', text.index("Phase 11: location manager") + 200)]
    for name in ("panel_api.py", "panel_setup.py", "panel_battle.py"):
        assert '"%s"' % name in server, name


def test_the_town_window_looks_where_the_server_said(monkeypatch, tmp_path):
    """Opening it used to write 127.0.0.1 over the address."""
    towns = load_module("p10_location_test", DEV / "server/towns" / "start_location_test.py")
    monkeypatch.setattr(towns, "MOD", tmp_path)
    towns.write_mp_team(0, True, port=7301, host="game.example")
    assert (tmp_path / "lua" / "connect_addr.txt").read_text().strip() == "game.example:7301"
    bridge = (DEV / "game" / "start_location_bridge.py").read_text(encoding="utf-8")
    assert "host=SESSION.host or LOCATION_HOST)" in bridge
