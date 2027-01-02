"""The new launcher's hidden helper: what its window asks for, without a window."""
import json
import os
import random
import re
import struct
import subprocess
import sys
import time
import types

import pytest
from conftest import DEV, PASSWORD, load_module
from fake_player import wait_for

import player_sheet
import server_access as sa
import wor_tls

UI = DEV / "launcher_new" / "ui"


@pytest.fixture
def helper(tmp_path, monkeypatch):
    mod = load_module("launcher_helper", DEV / "launcher_new" / "helper.py")
    for name in ("KNOWN_SERVERS", "SESSION_FILE", "MAIN_FILE"):
        monkeypatch.setattr(sa, name, tmp_path / (name.lower() + ".json"))
    monkeypatch.setattr(sa, "_account_key", "")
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
    del data["server"]                              # from now on it is known
    assert ask(helper, "session")["account"] == "Anna"
    server.hub.player_state[0] = STATE
    got = ask(helper, "session")
    assert got["newHero"] is False and got["profile"]["gold"] == 1234 and got["here"] == "War Of Realms"
    assert ask(helper, "login", data=dict(data, password="wrong password"))["code"] == "wrong"
    out = ask(helper, "logout")
    assert out["account"] == "" and out["lastName"] == "Anna"
    assert PASSWORD not in json.dumps(helper.said) and ask(helper, "session")["code"] == "session"


def test_a_server_from_the_list(server, helper, monkeypatch, tmp_path):
    """The only server is its own main server here; two of them are in test_realm.py."""
    for name in ("main_address", "server_address"):
        monkeypatch.setattr(sa, name, lambda: ("127.0.0.1", server.link_port))
    sa.trust_server("127.0.0.1", server.link_port, wor_tls.certificate_fingerprint(server.secrets))
    ask(helper, "login", data={"name": "Anna", "password": PASSWORD, "remember": False})
    row, = ask(helper, "servers")
    assert row["up"] and (row["players"], row["max"], row["misfit"]) == (0, 32, "") and row["ms"] >= 1
    server.join(1)
    assert ask(helper, "servers")[0]["players"] == 1
    assert ask(helper, "enter", server="nowhere")["code"] == "no_server"
    assert ask(helper, "enter", server="main")["newHero"] is True
    assert json.loads((tmp_path / "config.json").read_text())["last_player"] == "Anna"
    assert ask(helper, "servers")[0]["last"] and sa.check_session()["name"] == "Anna"
    # the same one under eight more names: each is kept and asked
    mark = wor_tls.certificate_fingerprint(server.secrets)
    many = [{"id": str(n), "name": str(n), "address": "127.0.0.%d:%d" % (n, server.link_port - 1), "mark": mark} for n in range(1, 9)]
    with monkeypatch.context() as m:
        m.setattr(sa, "account", lambda: {"servers": many})
        m.setattr(sa, "server_info", lambda s: {"players": 0, "max": 32, "version": "0", "ms": 1, "at": sa.place_of(s)})
        assert all(r["up"] for r in ask(helper, "servers"))
    assert sum(k.startswith("127.0.0.") for k in json.loads((tmp_path / "known_servers.json").read_text())) == 8
    monkeypatch.setattr(sa, "server_info", lambda _s: (_ for _ in ()).throw(OSError("off")))
    assert ask(helper, "servers")[0]["up"] is False


def char(tid: int, xp: int) -> str:
    return "%d:%d:0:0:0:7,5,4,6:%s:80,15,15,15,15,15,0" % (tid, xp, ",".join(["2", "1"] + ["0"] * 40))


STATE = "|".join(["5", "6", "1234", "0:1/2:30:4/3:12", "0:1:0:0/10:2:0:5/11:2:0:3", "4", "?", "3:2/2:5",
                  char(0, 1400) + "~" + char(4, 9), "-", "0"])


def test_the_sheet_says_what_the_server_has(tmp_path):
    (tmp_path / "languages" / "tr").mkdir(parents=True)
    (tmp_path / "languages" / "tr" / "troops.csv").write_text("\ufefftrp_c|\u015eövalye\n", encoding="utf-8")
    (tmp_path / "troops.txt").write_text("troopsfile\n5\n" + "".join("trp_%s N_%s\n 1 2\n" % (n, n) for n in "abcde"))
    (tmp_path / "item_kinds1.txt").write_text("f\n3\n" + "".join(" itm_%s I_%s\n" % (n, n) for n in "abc"))
    (tmp_path / "skills.txt").write_text("2\nskl_trade Trade\nskl_leadership Leadership\n")
    got = player_sheet.read(STATE, tmp_path, "tr")
    assert (got["level"], got["gold"], got["prisoners"]) == (3, 1234, 7)
    assert got["army"] == [{"name": "\u015eövalye", "n": 30, "wounded": 4}, {"name": "N d", "n": 12, "wounded": 0},
                           {"name": "N e", "n": 1, "wounded": 0}]
    assert got["items"] == [{"name": "I b", "n": 1, "worn": True}, {"name": "I c", "n": 2, "worn": False}]
    assert got["attrs"]["str"] == 7 and got["skills"] == {"trade": 2, "leadership": 1} and got["profs"]["one_handed"] == 80


@pytest.mark.parametrize("state", ["", "1|2|3|", "x|y|z", "1|2|3|-|-|-|?|-|-|-|0", "1|2|3|a:b|-|-|?|-|-|-|0"])
def test_a_player_without_a_character_has_no_sheet(state, tmp_path):
    assert player_sheet.read(state, tmp_path) is None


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
    app = (UI / "index.html").read_text(encoding="utf-8")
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


def test_every_picture_is_there_and_shown():
    """One set for the launcher's window and the game's loading screens."""
    art = load_module("boot_art_places", DEV / "game" / "menu" / "start_pause_poc.py")
    there = {p.stem for p in (DEV / "launcher" / "pictures").glob("*.jpg")}
    page = (UI / "index.html").read_text(encoding="utf-8").split("const PICTURES = ")[1].split("];\n")[0]
    assert there == set(re.findall(r'\["(\w+)"', page)) == {n for names in art.PLACES.values() for n in names}
    assert art.MENU_PICTURE in there and all(art.picture_for(place).is_file() for place in art.PLACES)


def test_the_loading_screens_differ_by_place(tmp_path, monkeypatch):
    pytest.importorskip("PIL.Image")
    boot = load_module("boot_art_baker", DEV / "game" / "install_boot_art.py")
    monkeypatch.setattr(boot, "BOOT_ART", tmp_path)
    boot.bake_boot_art()
    screens = [(boot.art_of(place) / "loadscreen.dds").read_bytes() for place in ("map", "town", "battle")]
    assert len(set(screens)) == 3 and all(len(s) == 128 + 2048 * 1024 // 2 for s in screens)
    for place in ("map", "town", "battle"):
        made = {n for n in boot.OVERRIDE_NAMES | {"main.bmp"} if (boot.art_of(place) / n).is_file()}
        # Behind the server list; the map's game has no list and keeps the picture it knows.
        assert boot.OVERRIDE_NAMES | {"main.bmp"} == made | ({"mp_ui_bg.dds", "mp_ui_profile.dds"} if place == "map" else set())


def test_a_picture_we_do_not_make_stays_the_games(tmp_path, monkeypatch):
    boot = load_module("boot_art_linker", DEV / "game" / "install_boot_art.py")
    workshop, art, mod = tmp_path / "workshop", tmp_path / "art", tmp_path / "LitdumSrcA"
    for folder in (workshop, art, mod):
        folder.mkdir()
    for name in ("loadscreen.dds", "mp_ui_bg.dds"):
        (workshop / name).write_bytes(b"theirs")
    (art / "loadscreen.dds").write_bytes(b"ours")
    monkeypatch.setattr(boot, "WORKSHOP_TEX", workshop)
    boot.overlay_textures(mod, art)
    assert (mod / "Textures/mp_ui_bg.dds").read_bytes() == b"theirs"
    assert (mod / "Textures/loadscreen.dds").read_bytes() == b"ours"


def test_the_pictures_reach_every_folder_a_game_reads(tmp_path, monkeypatch):
    """A client with real copies: the battle's folder once stopped the whole thing, silently."""
    boot = load_module("boot_art_installer", DEV / "game" / "install_boot_art.py")
    workshop = tmp_path / "workshop"
    workshop.mkdir()
    (workshop / "loadscreen.dds").write_bytes(b"theirs")
    for name, path in (("LIT", "game"), ("WARBAND", "."), ("P10", "server/towns"), ("BOOT_ART", "art")):
        monkeypatch.setattr(boot, name, tmp_path / path)
    monkeypatch.setattr(boot, "WORKSHOP_TEX", workshop)
    mods = {"game/runtime/Modules/LitdumSrcA": "map", "server/campaign/runtime/Modules/LitdumSrcA": "map",
            "game/runtime/Modules/LitdumBattle": "battle", "server/battle/runtime/Modules/LitdumBattle": "battle",
            "server/towns/runtime/Modules/LocationMP": "town"}
    for mod in mods:
        (tmp_path / mod / "Textures").mkdir(parents=True)
        (tmp_path / mod / "module.ini").write_text("x")
        os.link(workshop / "loadscreen.dds", tmp_path / mod / "Textures" / "loadscreen.dds")
    for place in set(mods.values()):
        boot.art_of(place).mkdir(parents=True, exist_ok=True)
        (boot.art_of(place) / "loadscreen.dds").write_bytes(place.encode())
    for mod, place in boot.game_modules():
        boot.overlay_textures(mod, boot.art_of(place))
    assert {m: (tmp_path / m / "Textures/loadscreen.dds").read_bytes().decode() for m in mods} == mods
    assert (workshop / "loadscreen.dds").read_bytes() == b"theirs"


def test_the_loading_bar_is_coloured_in_our_copies_only(tmp_path, monkeypatch):
    import struct
    boot = load_module("boot_art_installer", DEV / "game" / "install_boot_art.py")

    def text(s):
        return struct.pack("<I", len(s)) + s

    def mesh(colour):
        corners = b"".join(struct.pack("<2I5f", n, colour, 0, 0, 1, .9, n / 4) for n in range(4))
        return (b"before" + text(b"progressbar_handle") + bytes(4) + text(b"ui_over") + struct.pack("<I", 4) + bytes(48)
                + bytes(8) + struct.pack("<I", 4) + corners + b"after")

    game = tmp_path / "CommonRes" / "core_ui_meshes.brf"
    game.parent.mkdir()
    game.write_bytes(mesh(0xFFFF6541))
    ours = [tmp_path / "server" / p / "runtime" / "CommonRes" / game.name for p in ("campaign", "battle", "towns")]
    for path in ours:
        path.parent.mkdir(parents=True)
        os.link(game, path)
    monkeypatch.setattr(boot, "WARBAND", tmp_path)
    for _ in range(2):
        boot.colour_loading_bar()
        assert all(p.read_bytes() == mesh(boot.BAR_COLOUR) for p in ours)
    assert game.read_bytes() == mesh(0xFFFF6541)
    with pytest.raises(ValueError):
        boot.coloured_bar(mesh(1).replace(struct.pack("<I", 4) + bytes(48), struct.pack("<I", 5) + bytes(48)))


def test_the_window_asks_how_the_server_is(server, helper, monkeypatch):
    monkeypatch.setattr(sa, "main_address", lambda: ("127.0.0.1", server.link_port))
    assert ask(helper, "status") == {"online": True, "players": None}          # not known yet: nothing is believed
    sa.trust_server("127.0.0.1", server.link_port, wor_tls.certificate_fingerprint(server.secrets))
    assert ask(helper, "status") == {"online": True, "players": 0}
    monkeypatch.setattr(sa, "main_address", lambda: ("127.0.0.1", 9))
    assert ask(helper, "status") == {"online": False, "players": None}


def test_a_click_that_came_to_nothing_is_seen(tmp_path):
    clicker = load_module("menu_clicker_screens", DEV / "game" / "menu" / "start_pause_poc.py")
    ready, log = tmp_path / "menu_ready.txt", tmp_path / "poc_status.txt"
    assert not clicker._still_in_menu(ready)                  # no log: as before, no more clicks
    log.write_text("19:19:17 SCREEN push 6 map\n22:40:21 SCREEN push 4 main_menu\n22:40:21 presence\n")
    assert clicker._still_in_menu(ready) and not clicker._left_menu(os.getpid(), ready, 0.2)
    with log.open("a") as f:
        f.write("22:40:25 SCREEN push 3 loading\n")
    assert not clicker._still_in_menu(ready) and clicker._left_menu(os.getpid(), ready, 0.2)


@pytest.fixture
def clicker(tmp_path, monkeypatch):
    """The program that watches the main menu, without windows and a mouse."""
    mod = load_module("menu_clicker", DEV / "game" / "menu" / "start_pause_poc.py")
    done = types.SimpleNamespace(clicks=0, front=0, alive=True, on_click=lambda: None, ready=tmp_path / "menu_ready.txt")

    def click(_hwnd):
        done.clicks += 1
        done.on_click()
        return True
    monkeypatch.setattr(mod, "user32", types.SimpleNamespace(SetCursorPos=lambda *_: None))
    monkeypatch.setattr(mod, "CLICK_LOG", tmp_path / "click.log")
    monkeypatch.setattr(mod, "time", types.SimpleNamespace(time=time.monotonic, sleep=lambda _s: time.sleep(0.001)))
    for name, value in {"_dpi_aware": lambda: None, "_cursor_pos": lambda: (0, 0), "_find_game_hwnd": lambda _pid: 7,
                        "_window_title": lambda _h: "", "_apply_game_icon": lambda _h: None, "_click_client_center": click,
                        "_foreground": lambda _h: setattr(done, "front", done.front + 1),
                        "_pid_alive": lambda _pid: done.alive}.items():
        monkeypatch.setattr(mod, name, value)
    done.run = lambda **kw: mod.click_engine_menu(1, done.ready, **kw)
    done.log = lambda: (tmp_path / "click.log").read_text(encoding="utf-8")
    done.mod = mod
    return done


def test_a_game_that_started_itself_is_not_clicked(clicker):
    clicker.ready.write_text("started\n")
    assert clicker.run() == 0 and (clicker.clicks, clicker.front) == (0, 1)
    assert clicker.run(in_front=False) == 0 and (clicker.clicks, clicker.front) == (0, 1)      # the world host's


def test_a_game_that_did_not_start_itself_gets_the_mouse(clicker, monkeypatch):
    watch = clicker.mod._started_itself
    monkeypatch.setattr(clicker.mod, "_started_itself", lambda pid, ready, _s: watch(pid, ready, 0.05))
    monkeypatch.setattr(clicker.mod, "_left_menu", lambda pid, ready, _s: not clicker.mod._still_in_menu(ready))
    log = clicker.ready.parent / "poc_status.txt"
    log.write_text("22:40:21 SCREEN push 4 main_menu\n")
    clicker.ready.write_text("1\n")

    def sixth():
        if clicker.clicks == 6:
            log.write_text("22:40:21 SCREEN push 4 main_menu\n22:40:25 SCREEN push 3 loading\n")
    clicker.on_click = sixth
    assert clicker.run() == 0 and clicker.clicks == 6
    clicker.on_click, clicker.clicks = lambda: None, 0
    log.write_text("22:40:21 SCREEN push 4 main_menu\n")
    assert clicker.run() == 1 and clicker.clicks == 12 and "still in the menu after every click" in clicker.log()


def test_a_game_that_closes_ends_the_watch(clicker):
    clicker.alive = False
    assert clicker.run() == 1 and clicker.clicks == 0


def test_the_window_speaks_english_too():
    """Every Turkish text of the page has its English in words.js, and no English is left over."""
    page = (UI / "index.html").read_text(encoding="utf-8")
    keys = [json.loads('"%s"' % k) for k in re.findall(r'"((?:[^"\\]|\\.)*)":\s', (UI / "words.js").read_text(encoding="utf-8"))]
    assert len(keys) == len(set(keys)) > 120
    html, script = page.split("<body>")[1].split('<script src="words.js">')[0], page.split('"use strict";')[1]
    shown = {x.strip() for x in re.findall(r">([^<>]+)<", re.sub(r"<!--.*?-->", "", html, flags=re.S))}
    shown |= set(re.findall(r'(?:title|placeholder|aria-label)="([^"]+)"', html))
    said = set(re.findall(r'"([^"\n]*)"', re.sub(r"^ *//.*|      +//.*", "", script, flags=re.M)))
    turkish = {x for x in shown | said if re.search("[çğıöşüÇĞİÖŞÜâ…]", x)} - {"Türkçe", "Français", "Español", "Čeština"}
    assert turkish <= set(keys), turkish - set(keys)
    assert set(keys) <= shown | said, set(keys) - shown - said
    assert "OYNA" not in page and "FLAGS" not in page
