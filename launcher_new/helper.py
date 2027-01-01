"""What the launcher's window cannot do itself: login, settings, starting the game.

The window (src-tauri) starts this without a console and talks to it in JSON
lines: {"id", "name", "args"} comes in on stdin, {"id", "ok"} or {"id",
"error": {"code", "text", "seen"}} goes out on stdout, and {"event", ...}
goes out whenever something happens. A password only ever passes through this
pipe. When the window is gone, stdin ends and so does this, with the game's
helpers.
"""
from __future__ import annotations

import importlib.util
import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GAME = ROOT / "game"
CONFIG = ROOT / "launcher" / "config.json"
for folder in (GAME / "menu", GAME):
    sys.path.insert(0, str(folder))

import character  # noqa: E402
import player_sheet  # noqa: E402
import server_access as sa  # noqa: E402
from wor_version import RELEASES_URL, VERSION, misfit  # noqa: E402

RELEASES_API = RELEASES_URL.replace("https://github.com/", "https://api.github.com/repos/")
MODULE = sa.P7 / "runtime" / "Modules" / sa.MODULE
ATTRS = ("str", "agi", "int", "cha")
SETTINGS = {"lang": ("game_language", "en"), "music": ("music_enabled", True), "volume": ("music_volume", 38)}


class Refused(Exception):
    def __init__(self, code: str, text: str = "") -> None:
        super().__init__(text)
        self.code = code


def newer(tag: str) -> str:
    """The released version when it is newer than this one, else ""."""
    def numbers(v: str) -> tuple:
        return tuple(int(p) for p in v.split("."))
    tag = tag.strip().lstrip("v")
    try:
        return tag if numbers(tag) > numbers(VERSION) else ""
    except ValueError:
        return ""


def split_address(text: str) -> tuple:
    """What the player typed: "host" or "host:27100". The link is one port up."""
    host, _, port = str(text).strip().partition(":")
    if not sa.address(host) or (port and not (port.isdigit() and 0 < int(port) < 65535)):
        raise Refused("bad_address")
    return host, int(port or 27100) + 1


def language():
    """The old launcher's language.py, without its window package around it."""
    path = ROOT / "launcher" / "mount_launcher" / "services" / "language.py"
    spec = importlib.util.spec_from_file_location("wor_language", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def steam_runs() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam\ActiveProcess") as key:
            return bool(winreg.QueryValueEx(key, "pid")[0] and winreg.QueryValueEx(key, "ActiveUser")[0])
    except (ImportError, OSError):
        return False


class Launcher:
    def __init__(self, send) -> None:
        self.send = send
        self.asked = None             # the server whose code the player is comparing
        self.fresh = False            # the server keeps no character of ours yet
        self.servers: list = []       # the main server's list
        self.here = ""                # the one whose character we show
        self.sheet = None             # that character
        self.missed = False           # that server could not be asked
        self.playing = threading.Lock()
        self.stop = threading.Event()

    # ---- what the window shows ----
    def state(self) -> dict:
        host, port = sa.main_address()
        cfg = sa._read_json(CONFIG)
        hero = character.load()
        return {
            "version": VERSION, "update": "", "newHero": self.fresh,
            "server": host if port == 27101 else "%s:%d" % (host, port - 1),
            "account": sa.account_name() if sa.account_token() else "", "lastName": sa.account_name(),
            "here": next((s["name"] for s in self.servers if s["id"] == self.here), ""), "profile": self.sheet,
            "noData": self.missed,
            "languages": dict(language().available_languages()),
            **{k: cfg.get(name, default) for k, (name, default) in SETTINGS.items()},
            "character": {"gender": hero["gender"], "attrs": {k: hero[k] for k in ATTRS},
                          "skills": hero["skills"], "profs": hero["proficiencies"]},
        }

    def do_start(self) -> dict:
        return self.state()

    def do_session(self) -> dict:
        """Is the remembered login still good, and what does the player have
        where he played last? Asked while the window is already up."""
        try:
            self.know(sa.account())
        except sa.LoginError as exc:
            if exc.code in ("session", "banned"):
                sa.forget_account()
            raise
        return self.state()

    def know(self, who: dict) -> None:
        """The main server's answer. One from before there were lists has only itself."""
        self.servers = who.get("servers") or [{"id": "main", "name": "War Of Realms", "address": "", "mark": ""}]
        cfg = sa._read_json(CONFIG)
        last = cfg.get("last_server") if cfg.get("last_player") == who["name"] else "main" if who.get("plays") else ""
        self.here, self.sheet, self.missed = "", None, False
        if any(s["id"] == last for s in self.servers):
            try:
                self.enter(last)
            except (sa.LoginError, OSError) as exc:      # that server is off: the others may not be
                print("%s: %r" % (last, exc))
                self.missed = True

    def enter(self, server: str) -> None:
        entry = next((s for s in self.servers if s["id"] == server), None)
        if entry is None:
            raise Refused("no_server")
        who = sa.enter_server(entry)
        self.here, self.fresh, self.missed = server, bool(who.get("fresh")), False
        self.sheet = player_sheet.read(str(who.get("state") or ""), MODULE,
                                       str(sa._read_json(CONFIG).get("game_language") or "en"))

    def do_status(self) -> dict:
        """Is the main server there, and how many play on it? Asked before the login."""
        try:
            return {"online": True, "players": int(sa.server_info({})["players"])}
        except sa.LoginError:           # it answers, but this PC does not know its certificate yet
            return {"online": True, "players": None}
        except OSError:
            return {"online": False, "players": None}

    def do_servers(self) -> list:
        """The list, each server asked how full it is."""
        self.servers = sa.account().get("servers") or self.servers
        last = sa._read_json(CONFIG).get("last_server")

        def look(server: dict) -> dict:
            out = {"id": server["id"], "name": server["name"], "last": server["id"] == last, "up": False}
            try:
                info = sa.server_info(server)
            except (sa.LoginError, OSError) as exc:
                print("%s: %r" % (server["name"], exc))
                return out
            return dict(out, up=True, players=int(info["players"]), max=int(info["max"]), ms=info["ms"],
                        misfit=misfit(VERSION, str(info["version"])))
        for server in self.servers:     # keeps their certificates in one file: not all at once
            try:
                sa.place_of(server)
            except sa.LoginError:
                pass                    # look() says so
        with ThreadPoolExecutor(8) as pool:
            return list(pool.map(look, self.servers))

    def do_enter(self, server: str) -> dict:
        """The player picked this one. Its character, or "newHero"."""
        if self.playing.locked():
            raise Refused("running")
        self.enter(server)
        cfg = sa._read_json(CONFIG)
        new = dict(cfg, last_server=server, last_player=sa.account_name())
        if new != cfg:
            sa._write_json(CONFIG, new)
        return self.state()

    def do_update(self) -> str:
        ask = urllib.request.Request(RELEASES_API, headers={"User-Agent": "wor-launcher"})
        with urllib.request.urlopen(ask, timeout=8) as r:
            return newer(str(json.loads(r.read(1 << 20)).get("tag_name", "")))

    def do_open_update(self) -> None:
        webbrowser.open(RELEASES_URL)

    # ---- login ----
    def do_login(self, data: dict) -> dict:
        host, port = split_address(data["server"]) if "server" in data else sa.main_address()
        if data.get("trust") and self.asked and self.asked[:2] == (host, port):
            sa.trust_server(*self.asked)
        self.asked = None
        try:
            who = sa.account_login(host, port, str(data["name"]), str(data["password"]),
                                   str(data.get("invite") or ""), bool(data.get("remember")))
        except sa.LoginError as exc:
            if exc.seen:
                self.asked = (host, port, exc.seen)
            raise
        self.know(who)
        return self.state()

    def do_logout(self) -> dict:
        sa.forget_account()
        self.fresh, self.servers, self.here, self.sheet, self.missed = False, [], "", None, False
        return self.state()

    # ---- settings and character ----
    def do_save_settings(self, settings: dict) -> None:
        cfg = sa._read_json(CONFIG)
        new = dict(cfg)
        for key, (name, default) in SETTINGS.items():
            if key in settings:
                new[name] = type(default)(settings[key])
        if new != cfg:
            sa._write_json(CONFIG, new)

    def do_save_character(self, character: dict) -> None:
        import character as sheet

        data = sheet.load()
        data.update({k: int(character["attrs"][k]) for k in ATTRS}, gender=int(character["gender"]), level=1,
                    skills=dict(character["skills"]), proficiencies=dict(character["profs"]))
        clean = sheet.normalize(data)
        if min(sheet.remaining_points(clean).values()) < 0:
            raise Refused("points")
        sheet.save(clean)

    # ---- the game ----
    def do_cancel(self) -> None:
        self.stop.set()

    def step(self, n: int) -> None:
        if self.stop.is_set():
            raise Refused("cancelled")
        self.send({"event": "step", "n": n})

    def do_play(self) -> None:
        """Answers when the player is on the map; "over" follows when the game ends."""
        # after "cancel" the last start needs a moment to put everything back
        if not self.playing.acquire(timeout=20 if self.stop.is_set() else 0):
            raise Refused("running")
        self.stop.clear()
        proc = None
        try:
            self.step(0)
            try:
                who = sa.check_session()
            except OSError as exc:
                raise Refused("unreachable", str(exc)) from exc
            self.fresh = bool(who.get("fresh"))
            self.step(1)
            hero = character.load()
            hero["name"] = who["name"]
            character.save(hero)
            language().apply_language(str(sa._read_json(CONFIG).get("game_language") or "en"))
            import start_litdum_client as client

            proc = client.launch_litdum_client()
            self.step(2)
            lua = client.quit_flag_path(sa.MODULE).parent
            self.wait_for(proc, lua / client.READY_NAME)
            self.step(3)
            self.wait_for(proc, lua / "kit_applied.txt")      # the Lua writes it on the map
        except BaseException:
            self.end_game(proc)
            raise
        self.send({"event": "playing", "on": True})       # the window hides until "off"
        threading.Thread(target=self.watch, args=(proc,), daemon=True).start()

    def wait_for(self, proc, path: Path) -> None:
        while not path.is_file():
            if self.stop.is_set():
                raise Refused("cancelled")
            if proc.poll() is not None:
                raise Refused("crashed" if steam_runs() else "no_steam")
            time.sleep(0.25)

    def watch(self, proc) -> None:
        import start_litdum_client as client

        flag = client.quit_flag_path(sa.MODULE)
        while proc.poll() is None and not flag.is_file():
            time.sleep(0.4)
        self.fresh = False
        self.end_game(proc)
        self.send({"event": "over"})

    def end_game(self, proc) -> None:
        try:
            if proc is not None:
                import start_litdum_client as client

                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(10)
                client.restore_shared_boot_art()
                client.stop_sidecars()
        finally:
            self.playing.release()
            self.send({"event": "playing", "on": False})

    # ---- the pipe ----
    def answer(self, ask: dict) -> None:
        out = {"id": ask.get("id")}
        try:
            out["ok"] = getattr(self, "do_" + ask["name"])(**(ask.get("args") or {}))
        except sa.LoginError as exc:
            out["error"] = {"code": exc.code, "text": str(exc),
                            "seen": sa.wor_tls.server_code(exc.seen) if exc.seen else ""}
        except Refused as exc:
            out["error"] = {"code": exc.code, "text": str(exc)}
        except OSError as exc:
            print("%s: %r" % (ask.get("name"), exc))
            near = ask.get("name") in ("login", "session", "status", "servers", "enter", "update")
            out["error"] = {"code": "unreachable" if near else "failed", "text": str(exc)}
        except Exception as exc:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            out["error"] = {"code": "failed", "text": str(exc)}
        self.send(out)


def only_one():
    """Two launchers of one folder would fight over its files and its port."""
    import msvcrt

    lock = open(ROOT / "logs" / "launcher.lock", "a+b")
    try:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        lock.close()
        return None
    return lock


def own_pipes() -> tuple:
    """The two pipes to the window, for this program alone. Everything started
    from here gets an empty stdin instead: Windows holds a new program that
    looks at a pipe somebody is reading, for as long as nothing comes."""
    pipes = open(os.dup(0), "rb"), open(os.dup(1), "wb")
    nothing = os.open(os.devnull, os.O_RDWR)
    for fd in (0, 1):
        os.dup2(nothing, fd)
    os.close(nothing)
    return pipes


def main() -> int:
    pipe_in, pipe_out = own_pipes()
    guard = threading.Lock()

    def send(message: dict) -> None:
        with guard:
            pipe_out.write(json.dumps(message).encode("ascii") + b"\n")
            pipe_out.flush()

    (ROOT / "logs").mkdir(exist_ok=True)
    lock = only_one()
    if lock is None:
        send({"event": "twice"})
        return 1
    os.environ["WOR_QUIET"] = "1"
    sys.stdout = sys.stderr = open(ROOT / "logs" / "launcher.log", "w", encoding="utf-8", errors="replace", buffering=1)
    from wor_embed import children_die_with_me

    print(children_die_with_me())
    launcher = Launcher(send)
    for line in pipe_in:
        try:
            ask = json.loads(line)
        except ValueError:
            continue
        threading.Thread(target=launcher.answer, args=(ask,), daemon=True).start()
    if launcher.playing.locked():             # the window is gone: put the loading screens back
        launcher.stop.set()
        import start_litdum_client as client

        client.restore_shared_boot_art()
        client.stop_sidecars()
    lock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
