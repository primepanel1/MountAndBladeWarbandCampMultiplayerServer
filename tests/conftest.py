"""Runs the real server code on free local ports, with a throwaway save file."""
from __future__ import annotations

import importlib.util
import socket
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

DEV = Path(__file__).resolve().parent.parent
CTRL = DEV / "CampaignMP_Phase7" / "external_controller"
LIT = DEV / "CampaignMP_Phase_Lityum"
for p in (Path(__file__).resolve().parent, CTRL):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

sys.path.append(str(LIT))      # last: some of its scripts share a name with CTRL's

import controller  # noqa: E402
import link_server  # noqa: E402
from fake_player import FakePlayer, wait_for  # noqa: E402

controller._log_sink = lambda: None   # console only, no controller.log

BIAS = controller.COORD_BIAS
HOST = link_server.HOST_SLOT


def load_module(name: str, path: Path):
    """Import a script by path (several scripts share a file name)."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self) -> None:
        self.stop = threading.Event()
        self.http_port, self.link_port = free_port(), free_port()
        self.players: list[FakePlayer] = []
        self.relaunches = 0
        self.world = controller.WORLD
        self.hub = link_server.LinkHub(self.world, controller.log_ok, controller.log_err)
        controller.attach_link(self.hub)
        controller.start_http(self.http_port, self.stop)
        link_server.start_link_server(self.hub, self.link_port, self.stop)

    def join(self, slot: int, **kw) -> FakePlayer:
        p = FakePlayer(self.link_port, slot, **kw)
        self.players.append(p)
        return p

    def http(self, path: str, body: bytes | None = None) -> str:
        url = "http://127.0.0.1:%d%s" % (self.http_port, path)
        with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=5) as r:
            return r.read().decode()

    def poll(self, slot: int, x: int = 0, y: int = 0, n: int = 10) -> list[int]:
        """One map poll, as the module's send_message_to_url makes it."""
        r = self.http("/warband/poll/%d/%d/%d/%d" % (slot, x + BIAS, y + BIAS, n))
        return [int(v) for v in r.split("|")]

    def duel(self, slot: int, action: int, n: int = 10) -> None:
        self.http("/warband/duel/%d/%d/%d/0" % (slot, action + BIAS, n + BIAS))

    def close(self) -> None:
        for p in self.players:
            p.close()
        # Server threads must be gone before the real paths come back.
        for conn in list(self.hub._conns.values()):
            conn.close()
        self.stop.set()
        wait_for(lambda: not self.hub._conns, what="the link to close")
        controller.LINK = None


@pytest.fixture
def start_server(tmp_path, monkeypatch):
    """start_server() -> a running server; again -> a restart on the same save."""
    cache = tmp_path / "battle_cache"
    monkeypatch.setattr(link_server, "STATE_FILE", tmp_path / "world_state.json")
    monkeypatch.setattr(controller, "BATTLE_CACHE_DIR", cache)
    monkeypatch.setattr(controller, "MODULE_DIRS", (tmp_path / "mod_a", tmp_path / "mod_b"))
    running: list[Server] = []

    def start() -> Server:
        for s in running:
            s.close()
        monkeypatch.setattr(controller, "WORLD", controller.WorldState())
        s = Server()
        running.append(s)

        def relaunch() -> None:  # the real one starts the game
            s.relaunches += 1

        monkeypatch.setattr(controller, "schedule_battle_relaunch", relaunch)
        return s

    yield start
    for s in running:
        s.close()


@pytest.fixture
def server(start_server) -> Server:
    return start_server()
