"""Town servers in a Pterodactyl panel: one per place, all of them always
open. An empty one sleeps there and costs memory only, so nobody waits."""
from __future__ import annotations

import sys
import time
from pathlib import Path

P7 = Path(__file__).resolve().parents[3] / "CampaignMP_Phase7"
if str(P7) not in sys.path:
    sys.path.append(str(P7))
import panel_api  # noqa: E402

FRESH_SEC = 20.0            # the panel itself keeps a server's state for that long


class PanelBackend:
    always_open = True

    def __init__(self, panel: panel_api.Panel | None = None) -> None:
        self.panel = panel or panel_api.Panel()
        self._seen: dict = {}          # port -> (time, is it running)
        self._shut: dict = {}          # port -> when it was told to open anew
        self.reload()

    def reload(self) -> None:
        self._scenes = {s.scene: s for s in self.panel.servers() if s.kind == "location"}
        self._ports = {s.port: s for s in self._scenes.values()}

    @property
    def host(self) -> str:
        return self.panel.host

    def _server(self, mp_scene: str) -> panel_api.Server:
        if mp_scene not in self._scenes:
            self.reload()              # it may be new in the panel
        if mp_scene not in self._scenes:
            raise RuntimeError("the panel has no server for %s" % mp_scene)
        return self._scenes[mp_scene]

    def port_of(self, mp_scene: str) -> int:
        return self._server(mp_scene).port

    def join_password(self, mp_scene: str) -> str:
        return self._server(mp_scene).password

    def prepare(self, st) -> None:
        """The server knows its place itself."""

    def port_ready(self, port: int) -> bool:
        server = self._ports.get(port)
        if server is None:
            return False
        if time.time() - self._shut.get(port, 0.0) < FRESH_SEC:
            return False               # what the panel says may be from before
        at, running = self._seen.get(port, (0.0, False))
        if not running or time.time() - at > FRESH_SEC:
            running = self.panel.state(server) == "running"
            if running:
                self.panel.learn_password(server)
            self._seen[port] = (time.time(), running)
        return running

    def is_alive(self, pid: int) -> bool:
        return bool(pid) and self.port_ready(pid)       # a server's port is its number here

    def start(self, *, mp_scene: str, port: int) -> int:
        server = self._server(mp_scene)
        time.sleep(max(0.0, self._shut.get(server.port, 0.0) + FRESH_SEC - time.time()))
        if self.panel.state(server) == "offline":
            if not server.password:
                self.panel.new_password(server)
            self.panel.power(server, "start")
        if not self.panel.wait_running(server, 60.0):
            raise RuntimeError("%s did not open in the panel" % mp_scene)
        self.panel.learn_password(server)
        self._seen[server.port] = (time.time(), True)
        return server.port

    def stop(self, pid: int) -> None:
        """Nobody was in it for a while: open again, with a new password, for
        the next one who comes."""
        server = self._ports.get(pid)
        if server is None:
            return
        self._seen.pop(pid, None)
        self.panel.new_password(server)
        self.panel.power(server, "restart")
        self._shut[pid] = time.time()
