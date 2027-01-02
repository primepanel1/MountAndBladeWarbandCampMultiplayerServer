"""Runs the real server code on free local ports, with a throwaway save file."""
from __future__ import annotations

import random
import os
import secrets as random_names
import importlib.util
import socket
import sys
import threading
import urllib.request
from pathlib import Path

import psycopg
import pytest
from psycopg import conninfo

DEV = Path(__file__).resolve().parent.parent
CTRL = DEV / "server/campaign" / "external_controller"
LIT = DEV / "game"
for p in (Path(__file__).resolve().parent, CTRL):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

sys.path.append(str(LIT))      # last: some of its scripts share a name with CTRL's

import audit  # noqa: E402
import controller  # noqa: E402
import link_server  # noqa: E402
import pg_server  # noqa: E402
import store  # noqa: E402
import wor_tls  # noqa: E402
from fake_player import FakePlayer, wait_for  # noqa: E402

controller._log_sink = lambda: None   # console only, no controller.log
PASSWORD = "correct horse"
NAMES = ("Anna", "Boris")

BIAS = controller.COORD_BIAS
HOST = link_server.HOST_SLOT


def load_module(name: str, path: Path):
    """Import a script by path (several scripts share a file name)."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Below the range the system hands out by itself, and never the same one twice.
_PORTS = iter(random.Random(os.urandom(8)).sample(range(28000, 48000), 2000))


def free_port() -> int:
    for port in _PORTS:
        with socket.socket() as s:
            try:
                s.bind(("0.0.0.0", port))
                return port
            except OSError:
                pass
    raise RuntimeError("no free port")


class Server:
    def __init__(self, database: str, secrets: Path) -> None:
        self.db = store.Store(database)
        for name in NAMES[len(self.db.accounts()):]:
            self.db.register(name, PASSWORD, self.db.new_invite())
        self.tokens = [self.db.new_session(a["id"]) for a in self.db.accounts()]
        self.secrets = secrets
        self.gate = link_server.Gate(self.db, "host-key", controller.log_ok)
        self.stop = threading.Event()
        self.http_port, self.link_port = free_port(), free_port()
        self.players: list[FakePlayer] = []
        self.relaunches = 0
        self.world = controller.WORLD
        self.hub = link_server.LinkHub(self.world, controller.log_ok, controller.log_err, self.db,
                                       players_simulate=True)       # most tests do without a world host
        controller.attach_link(self.hub)
        controller.start_http(self.http_port, self.stop)
        link_server.start_link_server(self.hub, self.link_port, self.stop, wor_tls.server_context(secrets), self.gate)

    def join(self, slot: int, **kw) -> FakePlayer:
        while slot != HOST and slot >= len(self.tokens):      # a third player and so on
            acc = self.db.register("Player %d" % len(self.tokens), PASSWORD, self.db.new_invite())
            self.tokens.append(self.db.new_session(acc["id"]))
        auth = {"mode": "host", "key": "host-key"} if slot == HOST else {"mode": "session", "token": self.tokens[slot]}
        p = FakePlayer(self.link_port, slot, auth, **kw)
        self.players.append(p)
        return p

    def http(self, path: str, body: bytes | None = None, headers: dict | None = None) -> str:
        """As the owner, unless other headers are given."""
        headers = {"X-WoR-Key": controller.ADMIN_KEY} if headers is None else headers
        url = "http://127.0.0.1:%d%s" % (self.http_port, path)
        with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=5) as r:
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
        self.db.close()


@pytest.fixture(autouse=True)
def short_first_reports(monkeypatch):
    """The players of most tests report only what the test is about, not their
    renown: taken like that of somebody from before it was kept."""
    monkeypatch.setattr(audit, "START_KNOWN", "0|0|0|")


@pytest.fixture(scope="session")
def postgres():
    """One for all test files, also those that run side by side. It may lose
    its data when the PC fails, which makes it fast."""
    folder = DEV / "_build" / "test_database"
    url = pg_server.ensure(folder / "pgdata", folder / "database.key", idle=30,
                           settings="fsync = off\nfull_page_writes = off\nmax_connections = 200\n")
    with psycopg.connect(url, autocommit=True):      # without a user it stops, also between two tests far apart
        yield url


@pytest.fixture
def database(postgres):
    """The address of an empty database (a schema of its own)."""
    name = "t_" + random_names.token_hex(8)
    with psycopg.connect(postgres, autocommit=True) as db:
        db.execute("CREATE SCHEMA " + name)
    yield conninfo.make_conninfo(postgres, options="-csearch_path=" + name)
    with psycopg.connect(postgres, autocommit=True) as db:
        db.execute("DROP SCHEMA %s CASCADE" % name)


@pytest.fixture(scope="session")
def secrets_dir(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("secrets")
    wor_tls.ensure_certificate(folder)
    return folder


@pytest.fixture
def start_server(tmp_path, monkeypatch, secrets_dir, database):
    """start_server() -> a running server; again -> a restart on the same save."""
    cache = tmp_path / "battle_cache"
    monkeypatch.setattr(link_server, "STATE_FILE", tmp_path / "world_state.json")
    monkeypatch.setattr(controller, "BATTLE_CACHE_DIR", cache)
    monkeypatch.setattr(controller, "MODULE_DIRS", (tmp_path / "mod_a", tmp_path / "mod_b"))
    monkeypatch.setattr(controller, "ADMIN_KEY", "owner-key")
    monkeypatch.setattr(controller, "SECRETS_DIR", tmp_path / "server_secrets")
    monkeypatch.setattr(controller, "HOST_MODULE", tmp_path / "no_module")
    monkeypatch.setitem(store.SCRYPT, "n", 16)          # the real cost only slows the tests
    running: list[Server] = []

    def start() -> Server:
        while running:
            running.pop().close()
        monkeypatch.setattr(controller, "WORLD", controller.WorldState())
        s = Server(database, secrets_dir)
        running.append(s)

        def relaunch(fight) -> None:  # the real one starts the game
            s.relaunches += 1

        monkeypatch.setattr(controller, "schedule_battle_relaunch", relaunch)
        return s

    yield start
    for s in running:
        s.close()


@pytest.fixture
def server(start_server) -> Server:
    return start_server()
