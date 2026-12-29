"""Process lifecycle backends. Docker can be added later without changing Manager."""
from __future__ import annotations

from typing import Protocol


class LocationProcessBackend(Protocol):
    def start(self, *, mp_scene: str, port: int, config_name: str) -> int:
        """Start dedicated for scene/port. Returns PID."""

    def stop(self, pid: int) -> None:
        ...

    def is_alive(self, pid: int) -> bool:
        ...

    def port_ready(self, port: int) -> bool:
        ...
