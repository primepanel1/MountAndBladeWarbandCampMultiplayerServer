from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import time


class Status(str, Enum):
    STOPPED = "STOPPED"
    STARTING = "STARTING"
    READY = "READY"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    CRASHED = "CRASHED"


@dataclass
class LocationState:
    location_id: str
    mp_scene: str
    kind: str
    instance_id: int = 1
    port: int = 0
    process_id: int = 0
    status: Status = Status.STOPPED
    player_count: int = 0
    max_players: int = 50
    started_at: float = 0.0
    used_at: float = 0.0          # somebody asked for it, or was in it
    last_error: str = ""
    restart_count: int = 0
    spawn_profile: str = "default"
    scene_id: int = 0

    @property
    def instance_key(self) -> str:
        return "%s:%d" % (self.mp_scene, self.instance_id)

    @property
    def uptime_sec(self) -> float:
        if self.started_at <= 0 or self.status in (Status.STOPPED, Status.CRASHED):
            return 0.0
        return max(0.0, time.time() - self.started_at)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = self.status.value if isinstance(self.status, Status) else str(self.status)
        d["instance_key"] = self.instance_key
        d["uptime_sec"] = round(self.uptime_sec, 1)
        return d


@dataclass
class ManagerSnapshot:
    locations: list[dict] = field(default_factory=list)
    mode: str = "hybrid"
    ipc: str = ""
    ts: float = 0.0
