"""The new launcher's hidden helper: what its window asks for, without a window."""
import json
import os
import random
import re
import struct
import subprocess
import sys
import types

import pytest
from conftest import DEV, PASSWORD, load_module
from fake_player import wait_for

import server_access as sa
import wor_tls

UI = DEV / "launcher_new" / "ui"


@pytest.fixture
def helper(tmp_path, monkeypatch):
    mod = load_module("launcher_helper", DEV / "launcher_new" / "helper.py")
    for name in ("KNOWN_SERVERS", "SESSION_FILE"):
        monkeypatch.setattr(sa, name, tmp_path / (name.lower() + ".json"))
    monkeypatch.setattr(sa, "CONFIGS", (tmp_path / "config.json",))
    monkeypatch.setattr(mod, "CONFIG", tmp_path / "config.json")
    monkeypatch.setattr(mod.character, "JSON_PATH", tmp_path / "character.json")
    monkeypatch.setenv(sa.ENV_TOKEN, "")
    (tmp_path / "config.json").write_text('{"game_language": "de", "own": 1}')
    said = []
    out = mod.Launcher(said.append)
    out.said, out.mod = said, mod
    return out


def ask(helper, name, **args):
    helper.answer({"id": 7, "name": name, "args": args})
    answer = next(m for m in reversed(helper.said) if "id" in m)
    json.dumps(answer)
    return answer.get("error") or answer["ok"]


def test_login_asks_about_an_unknown_server_first(server, helper, monkeypatch):
    monkeypatch.setattr(sa, "server_address", lambda: ("127.0.0.1", server.link_port))
    data = {"server": "127.0.0.1:%d" % (server.link_port - 1), "name": "Anna", "password": PASSWORD, "remember": False}
    code = wor_tls.server_code(wor_tls.certificate_fingerprint(server.secrets))
    # "trust" alone, without the player having been shown a code, changes nothing
    for trust in (True, False):
        helper.asked = None
        no = ask(helper, "login", data=dict(data, trust=trust))
        assert (no["code"], no["seen"]) == ("unknown", code) and not sa.KNOWN_SERVERS.exists()
    yes = ask(helper, "login", data=dict(data, trust=True))
    assert yes["account"] == "Anna" and yes["newHero"] is True and yes["lang"] == "de"
    assert ask(helper, "session")["account"] == "Anna"
    server.hub.player_state[0] = "1|2|3|"
    assert ask(helper, "session")["newHero"] is False
    assert ask(helper, "login", data=dict(data, password="wrong password"))["code"] == "wrong"
    assert ask(helper, "ping") >= 1
    out = ask(helper, "logout")
    assert out["account"] == "" and out["lastName"] == "Anna"
    assert PASSWORD not in json.dumps(helper.said) and ask(helper, "session")["code"] == "session"


@pytest.mark.parametrize("bad", ["", "a b", "x:port", "x:0", "x:99999", "http://x/", "x|y"])
def test_a_bad_address_is_refused_before_anything_is_sent(helper, bad):
    assert ask(helper, "login", data={"server": bad, "name": "a", "password": "b"})["code"] == "bad_address"


def test_settings_keep_what_they_do_not_know(helper, tmp_path):
    assert ask(helper, "save_settings", settings={"lang": "tr", "music": False, "volume": 12, "evil": 1}) is None
    assert json.loads((tmp_path / "config.json").read_text()) == {
        "game_language": "tr", "own": 1, "music_enabled": False, "music_volume": 12}


def test_the_character_cannot_have_more_points_than_there_are(helper):
    hero = ask(helper, "start")["character"]
    hero["attrs"]["str"], hero["skills"]["ironflesh"], hero["gender"] = 6, 2, 1
    assert ask(helper, "save_character", character=hero) is None
    assert ask(helper, "start")["character"] == hero
    assert ask(helper, "save_character", character=dict(hero, attrs=dict(hero["attrs"], cha=30)))["code"] == "points"
    assert ask(helper, "start")["character"] == hero


def test_only_a_newer_release_is_news(helper):
    newer = helper.mod.newer
    major, minor, patch = map(int, helper.mod.VERSION.split("."))
    assert newer("v%d.%d.0" % (major, minor + 1)) == "%d.%d.0" % (major, minor + 1)
    assert not any(newer(t) for t in (helper.mod.VERSION, "v0.1.0", "", "nightly", "<b>9.9.9</b>"))


class FakeGame:
    def __init__(self):
        self.code = None

    def poll(self):
        return self.code

    def terminate(self):
        self.code = 1

    def wait(self, _timeout):
        return self.code


@pytest.fixture
def game(helper, tmp_path, monkeypatch):
    """The real start code needs the game; this stands in for it."""
    out = types.SimpleNamespace(proc=FakeGame(), cleaned=[], lua=tmp_path / "lua", READY_NAME="menu_ready.txt")
    out.lua.mkdir()
    out.launch_litdum_client = lambda: out.proc
    out.quit_flag_path = lambda _module: out.lua / "quit_to_launcher.txt"
    out.restore_shared_boot_art = lambda: out.cleaned.append("art")
    out.stop_sidecars = lambda: out.cleaned.append("sidecars")
    monkeypatch.setitem(sys.modules, "start_litdum_client", out)
    monkeypatch.setattr(sa, "check_session", lambda: {"name": "Anna", "slot": 0})
    monkeypatch.setattr(helper.mod, "language", lambda: types.SimpleNamespace(
        apply_language=lambda code: None, available_languages=lambda: [("en", "English")]))
    return out


def test_the_game_is_followed_from_start_to_end(helper, game):
    (game.lua / "menu_ready.txt").write_text("1")
    (game.lua / "kit_applied.txt").write_text("1")
    assert ask(helper, "play") is None
    assert [m["n"] for m in helper.said if m.get("event") == "step"] == [0, 1, 2, 3]
    assert helper.mod.character.load()["name"] == "Anna"
    assert ask(helper, "play")["code"] == "running"
    (game.lua / "quit_to_launcher.txt").write_text("1")
    wait_for(lambda: {"event": "over"} in helper.said, what="the end of the game")
    assert game.proc.code == 1 and game.cleaned == ["art", "sidecars"] and not helper.playing.locked()


def test_the_game_does_not_open_without_the_server(helper, game, monkeypatch):
    def off():
        raise ConnectionRefusedError("no")
    monkeypatch.setattr(sa, "check_session", off)
    assert ask(helper, "play")["code"] == "unreachable" and game.cleaned == [] and not helper.playing.locked()


@pytest.mark.parametrize("steam,code", [(True, "crashed"), (False, "no_steam")])
def test_a_game_that_closes_at_once_says_why(helper, game, monkeypatch, steam, code):
    monkeypatch.setattr(helper.mod, "steam_runs", lambda: steam)
    game.proc.code = 3
    assert ask(helper, "play")["code"] == code
    assert game.cleaned == ["art", "sidecars"] and helper.said[-2] == {"event": "playing", "on": False}


def test_giving_up_closes_the_game_again(helper, game):
    game.launch_litdum_client = lambda: helper.do_cancel() or game.proc
    assert ask(helper, "play")["code"] == "cancelled" and game.proc.code == 1 and not helper.playing.locked()


def test_every_answer_has_its_words(helper):
    """Each code the server or the helper can give has a text in the window."""
    app = (UI / "app.js").read_text(encoding="utf-8")
    known = set(re.findall(r"^  (\w+): \"", app.split("const TEXT = {")[1].split("\n};")[0], re.M))
    source = (DEV / "launcher_new" / "helper.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'Refused\("(\w+)"', source)) | {"crashed", "no_steam", "unreachable"}
    old = (DEV / "game" / "login_dialog.py").read_text(encoding="utf-8").split("TEXT = {")[1].split("\n}")[0]
    codes |= set(re.findall(r'^    "(\w+)":', old, re.M)) - {"changed", "unknown"}     # a screen of their own
    assert codes - {"cancelled"} <= known, codes - known


@pytest.mark.skipif(os.name != "nt", reason="the launcher is for Windows")
def test_it_talks_through_its_pipe():
    lines = b'not json\n{"id": 1, "name": "start"}\n{"id": 2, "name": "nonsense"}\n'
    run = subprocess.Popen([sys.executable, "-u", str(DEV / "launcher_new" / "helper.py")],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        run.stdin.write(lines)
        run.stdin.flush()
        got = {m["id"]: m for m in (json.loads(run.stdout.readline()) for _ in range(2))}
        second = subprocess.run(run.args, input=b"", stdout=subprocess.PIPE, timeout=20)
        assert json.loads(second.stdout) == {"event": "twice"}
        assert got[1]["ok"]["version"] and got[2]["error"]["code"] == "failed"
        run.stdin.close()
        assert run.wait(10) == 0
    finally:
        run.kill()


@pytest.mark.skipif(os.name != "nt", reason="the launcher is for Windows")
def test_programs_it_starts_do_not_hang_on_its_pipe():
    """31.12.2026: whatever the game's start code ran without a stdin of its own
    got the launcher's pipe, and Windows holds a new program that looks at a
    pipe somebody is reading. The game never opened."""
    code = ("import sys, runpy, subprocess, threading\n"
            "h = runpy.run_path(sys.argv[1])\n"
            "given, _ = h['own_pipes']()\n"
            "threading.Thread(target=given.readline, daemon=True).start()\n"
            "threading.Event().wait(0.5)\n"
            "r = subprocess.run([sys.executable, '-c', 'print(input())'], capture_output=True, text=True, timeout=8)\n"
            "sys.stderr.write('EOFError' if 'EOFError' in r.stderr else 'read something')\n"
            "sys.stderr.flush(); __import__('os')._exit(0)\n")
    run = subprocess.Popen([sys.executable, "-c", code, str(DEV / "launcher_new" / "helper.py")],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert run.stderr.read().decode().endswith("EOFError") and run.stdout.read() == b""
    finally:
        run.kill()


@pytest.mark.skipif(os.name != "nt", reason="Windows processes")
def test_a_game_that_has_ended_does_not_count_as_running():
    clicker = load_module("menu_clicker", DEV / "game" / "menu" / "start_pause_poc.py")
    run = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
    assert clicker._pid_alive(run.pid)
    run.communicate(b"\n")
    assert run.poll() is not None and not clicker._pid_alive(run.pid)      # run still holds its handle


def slow_dxt1(im) -> bytes:
    """One block after the other, as plain as the format is described."""
    w, h = im.size
    out = b""
    for y in range(0, h, 4):
        for x in range(0, w, 4):
            pix = [im.getpixel((x + i % 4, y + i // 4)) for i in range(16)]
            light = [2 * r + 3 * g + b for r, g, b in pix]
            ends = [pix[light.index(max(light))], pix[light.index(min(light))]]
            short = [(r >> 3) << 11 | (g >> 2) << 5 | b >> 3 for r, g, b in ends]
            if short[0] < short[1]:
                ends, short = ends[::-1], short[::-1]
            a, b = ends
            colors = [a, b, [(2 * p + q) // 3 for p, q in zip(a, b)], [(p + 2 * q) // 3 for p, q in zip(a, b)]]
            bits = 0
            for i, p in enumerate(pix):
                far = [sum((c - d) ** 2 for c, d in zip(p, q)) for q in colors]
                bits |= far.index(min(far)) << 2 * i
            out += struct.pack("<HHI", *short, bits if short[0] != short[1] else 0)
    return out


def test_the_loading_pictures_are_encoded_right():
    image = pytest.importorskip("PIL.Image")
    pytest.importorskip("numpy")
    art = load_module("boot_art_encoder", DEV / "game" / "menu" / "start_pause_poc.py")
    rnd = random.Random(5)
    for top, step in ((256, 1), (12, 1), (4, 60)):
        im = image.new("RGB", (32, 24))
        im.putdata([tuple(rnd.randrange(top) * step % 256 for _ in range(3)) for _ in range(32 * 24)])
        assert art.encode_dxt1_opaque(im) == slow_dxt1(im)
        both = im.convert("RGBA")
        both.putalpha(image.linear_gradient("L").resize((32, 24)))
        five = art.encode_dxt5_rgba(both)
        assert b"".join(five[i + 8:i + 16] for i in range(0, len(five), 16)) == slow_dxt1(im)
        alpha = list(both.getchannel("A").crop((0, 0, 4, 4)).getdata())
        assert (five[0], five[1]) == (max(alpha), min(alpha))


def test_a_click_that_came_to_nothing_is_seen(tmp_path):
    clicker = load_module("menu_clicker_screens", DEV / "game" / "menu" / "start_pause_poc.py")
    ready, log = tmp_path / "menu_ready.txt", tmp_path / "poc_status.txt"
    assert not clicker._still_in_menu(ready)                  # no log: as before, no more clicks
    log.write_text("19:19:17 SCREEN push 6 map\n22:40:21 SCREEN push 4 main_menu\n22:40:21 presence\n")
    assert clicker._still_in_menu(ready) and not clicker._left_menu(os.getpid(), ready, 0.2)
    with log.open("a") as f:
        f.write("22:40:25 SCREEN push 3 loading\n")
    assert not clicker._still_in_menu(ready) and clicker._left_menu(os.getpid(), ready, 0.2)
