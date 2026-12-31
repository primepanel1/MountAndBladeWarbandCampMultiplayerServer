from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Callable

from .backends.native_windows import NativeWindowsBackend
from .models import LocationState, Status
from .port_pool import PortPool

P11 = Path(__file__).resolve().parents[1]
WARBAND = P11.parent
P10 = WARBAND / "CampaignMP_Phase10"
DEFAULT_CONFIG = P11 / "location_manager_config.json"
DEFAULT_REGISTRY = P10 / "location_registry.json"

CATEGORY_LABELS = {
    "keep": "CASTLES",
    "keep_alt": "CASTLES",
    "town_center": "TOWN CENTERS",
    "tavern": "TAVERNS",
    "arena": "ARENAS",
    "arena_alt": "ARENAS",
    "village": "VILLAGES",
    "prison": "PRISONS",
    "store": "STORES",
    "walls": "WALLS",
    "alley": "ALLEYS",
    "castle_interior": "CASTLE INTERIORS",
    "castle_interiora": "CASTLE INTERIORS",
    "castle_prison": "CASTLE PRISONS",
}


def load_config(path: Path | None = None) -> dict:
    path = path or DEFAULT_CONFIG
    return json.loads(path.read_text(encoding="utf-8"))


def load_registry(path: Path | None = None) -> list[dict]:
    path = path or DEFAULT_REGISTRY
    return json.loads(path.read_text(encoding="utf-8"))


START_WINDOW_SEC = 600.0


def pick_backend():
    """This PC, or a Pterodactyl panel if config.json says so."""
    from .backends.panel import PanelBackend, panel_api

    return PanelBackend() if panel_api.enabled() else NativeWindowsBackend()


class LocationManager:
    """Central dedicated lifecycle for all registry locations (instance :1 for now)."""

    def __init__(
        self,
        config_path: Path | None = None,
        registry_path: Path | None = None,
        backend=None,
    ) -> None:
        self.config = load_config(config_path)
        self.registry = load_registry(registry_path)
        self.backend = backend or pick_backend()
        self.ports = PortPool(self.config.get("base_port", 7250), self.config.get("port_span", 200))
        self._lock = threading.RLock()
        self._start_lock = threading.Lock()  # serialize dedicated boots (shared module files)
        self._ensure_lock = threading.Lock()
        self._starts: dict = {}              # player -> when he had a server started
        self._states: dict[str, LocationState] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._log: Callable[[str], None] = lambda m: print(m, flush=True)
        self._build_states()

    def set_logger(self, fn: Callable[[str], None]) -> None:
        self._log = fn

    def log(self, msg: str) -> None:
        line = time.strftime("%H:%M:%S") + " " + msg
        try:
            self._log(line)
        except Exception:
            print(line, flush=True)

    def _max_players(self, kind: str) -> int:
        by = self.config.get("max_players_by_kind") or {}
        return int(by.get(kind, self.config.get("max_players_default", 50)))

    def _build_states(self) -> None:
        # One LocationState per unique mp_scene (instance_id=1). Alt scenes already
        # canonicalized in Phase10 registry where applicable.
        seen: set[str] = set()
        for e in self.registry:
            mp = e.get("mp_scene") or ""
            if not mp or mp in seen:
                continue
            seen.add(mp)
            key = "%s:1" % mp
            st = LocationState(
                location_id=e.get("location_id") or mp,
                mp_scene=mp,
                kind=e.get("location_kind") or "other",
                instance_id=1,
                max_players=self._max_players(e.get("location_kind") or "other"),
                spawn_profile=e.get("spawn_profile") or "default",
                scene_id=int(e.get("scene_id") or 0),
            )
            # Ports allocated lazily on start — registry has more scenes than port_span.
            st.port = 0
            self._states[key] = st

    def list_states(self) -> list[LocationState]:
        with self._lock:
            return list(self._states.values())

    def get(self, instance_key: str) -> LocationState | None:
        with self._lock:
            return self._states.get(instance_key)

    def get_by_scene(self, mp_scene: str, instance_id: int = 1) -> LocationState | None:
        return self.get("%s:%d" % (mp_scene, instance_id))

    def category_for(self, kind: str) -> str:
        return CATEGORY_LABELS.get(kind, "OTHER")

    def allocate_instance(self, mp_scene: str) -> LocationState:
        """Future: spawn :2 when :1 full. Today always returns :1."""
        st = self.get_by_scene(mp_scene, 1)
        if st is None:
            raise KeyError("unknown mp_scene %s" % mp_scene)
        # TODO: if st.player_count >= st.max_players: create :2
        return st

    def _port_for(self, st: LocationState) -> int:
        fixed = getattr(self.backend, "port_of", None)
        if fixed:
            return fixed(st.mp_scene)
        return st.port or self.ports.allocate(st.instance_key, self.ports.preferred_port(st.mp_scene, st.instance_id))

    def start_location(self, instance_key: str) -> LocationState:
        # One dedicated boot at a time — shared LocationMP module + SceneObj.
        with self._start_lock:
            return self._start_location_unlocked(instance_key)

    def _start_location_unlocked(self, instance_key: str) -> LocationState:
        with self._lock:
            st = self._states.get(instance_key)
            if st is None:
                raise KeyError(instance_key)
            port = st.port = self._port_for(st)
            # Already healthy.
            if st.process_id and self.backend.is_alive(st.process_id) and self.backend.port_ready(port):
                st.status = Status.READY
                return st
            # Port still held (pid desync) — do NOT spawn a second dedicated.
            if self.backend.port_ready(port):
                st.status = Status.READY
                st.last_error = ""
                self.log("READY %s (port %s already live, adopt)" % (instance_key, port))
                return st
            st.status = Status.STARTING
            st.last_error = ""
        try:
            self.backend.prepare(st)
            pid = self.backend.start(mp_scene=st.mp_scene, port=st.port)
            with self._lock:
                st.process_id = pid
                st.started_at = time.time()
                st.status = Status.READY
                st.last_error = ""
            self.log("READY %s pid=%s port=%s" % (instance_key, pid, st.port))
            return st
        except Exception as exc:
            with self._lock:
                # If bind raced but port came up, treat as ready.
                if st.port and self.backend.port_ready(st.port):
                    st.status = Status.READY
                    st.last_error = ""
                    self.log("READY %s (port up after start race)" % instance_key)
                    return st
                st.status = Status.CRASHED
                st.last_error = str(exc)
                st.process_id = 0
            self.log("CRASHED start %s: %s" % (instance_key, exc))
            raise

    def stop_location(self, instance_key: str) -> LocationState:
        with self._lock:
            st = self._states.get(instance_key)
            if st is None:
                raise KeyError(instance_key)
            st.status = Status.STOPPING
            pid = st.process_id
        if pid:
            self.backend.stop(pid)
        with self._lock:
            st.process_id = 0
            st.started_at = 0.0
            st.player_count = 0
            st.status = Status.STOPPED
            st.last_error = ""
        self.log("STOPPED %s" % instance_key)
        return st

    def restart_location(self, instance_key: str) -> LocationState:
        try:
            self.stop_location(instance_key)
        except Exception:
            pass
        time.sleep(float(self.config.get("restart_delay_sec", 3)))
        return self.start_location(instance_key)

    def start_category(self, category: str) -> list[str]:
        done = []
        for st in self.list_states():
            if self.category_for(st.kind) == category:
                try:
                    self.start_location(st.instance_key)
                    done.append(st.instance_key)
                except Exception as exc:
                    self.log("start_category fail %s: %s" % (st.instance_key, exc))
        return done

    def stop_category(self, category: str) -> list[str]:
        done = []
        for st in self.list_states():
            if self.category_for(st.kind) == category and st.status != Status.STOPPED:
                try:
                    self.stop_location(st.instance_key)
                    done.append(st.instance_key)
                except Exception as exc:
                    self.log("stop_category fail %s: %s" % (st.instance_key, exc))
        return done

    def start_all(self) -> list[str]:
        return [self.start_location(st.instance_key).instance_key for st in self.list_states()]

    def stop_all(self) -> list[str]:
        done = []
        for st in self.list_states():
            if st.status != Status.STOPPED:
                self.stop_location(st.instance_key)
                done.append(st.instance_key)
        return done

    def _running(self) -> list[LocationState]:
        return [st for st in self.list_states() if st.status in (Status.STARTING, Status.READY, Status.RUNNING)]

    def _close_unused(self, keep, older_than: float, most: int | None = None) -> list[str]:
        """Stop servers nobody is in, the one unused for longest first. Never
        the ones that are always open, nor one whose process is not known."""
        now, done = time.time(), []
        stay = set(keep) | set(self.config.get("prewarm_mp_scenes") or [])
        for st in sorted(self._running(), key=lambda s: s.used_at):
            if st.mp_scene in keep:
                st.used_at = now
            if most is not None and len(done) >= most:
                break
            if st.mp_scene in stay or not st.process_id or st.status == Status.STARTING:
                continue
            if now - max(st.used_at, st.started_at) >= older_than:
                self.stop_location(st.instance_key)
                done.append(st.instance_key)
        return done

    def tidy(self, keep=()) -> list[str]:
        """Close what nobody has used for a while."""
        with self._ensure_lock:
            return self._close_unused(keep, float(self.config.get("idle_close_sec", 600)))

    def _may_start(self, who, keep) -> None:
        """A player's request that needs a new server: not too many for him,
        and not more than this PC is meant to carry."""
        now = time.time()
        mine = [t for t in self._starts.get(who, []) if now - t < START_WINDOW_SEC]
        if len(mine) >= int(self.config.get("max_starts_per_player", 15)):
            raise RuntimeError("too many places opened, try again in a few minutes")
        over = len(self._running()) + 1 - int(self.config.get("max_running", 16))
        if getattr(self.backend, "always_open", False):
            over = 0                   # not on this PC, and all of them are open anyway
        # Somebody may just be on his way in: a minute is left alone.
        if over > 0 and len(self._close_unused(keep, 60.0, over)) < over:
            raise RuntimeError("too many places are open, try again in a few minutes")
        self._starts[who] = mine + [now]

    def ensure_ready(self, mp_scene: str, instance_id: int = 1, who=None, keep=()) -> LocationState:
        """who: the player who asks, None for the owner's own tools."""
        st = self.allocate_instance(mp_scene)
        st.used_at = time.time()
        if who is None:
            return self._ensure(st)
        with self._ensure_lock:
            if not (st.port and self.backend.port_ready(st.port)):
                self._may_start(who, keep)
            return self._ensure(st)

    def _ensure(self, st: LocationState) -> LocationState:
        with self._lock:
            st.port = self._port_for(st)
        if self.backend.port_ready(st.port):
            if st.process_id and self.backend.is_alive(st.process_id):
                st.status = Status.READY
                return st
            # Alive on port, pid unknown/stale — adopt, do not relaunch.
            if getattr(self.backend, "always_open", False):
                st.process_id, st.started_at = st.port, time.time()
            st.status = Status.READY
            return st
        return self.start_location(st.instance_key)

    def prewarm(self) -> list[str]:
        mode = (self.config.get("mode") or "hybrid").lower()
        done: list[str] = []
        scenes = list(self.config.get("prewarm_mp_scenes") or [])
        kinds = set(self.config.get("prewarm_kinds") or [])
        if mode == "on_demand":
            self.log("prewarm skipped (on_demand mode)")
            return done
        targets: list[LocationState] = []
        with self._lock:
            states = list(self._states.values())
        # Explicit scene list wins (Praven PoC). Do NOT also expand kinds —
        # that would boot every keep/town/tavern in the registry.
        if scenes:
            want = set(scenes)
            targets = [st for st in states if st.mp_scene in want]
        elif kinds:
            targets = [st for st in states if st.kind in kinds]
        order = {s: i for i, s in enumerate(scenes)}
        targets.sort(key=lambda s: (order.get(s.mp_scene, 999), s.mp_scene))
        for st in targets:
            try:
                self.start_location(st.instance_key)
                done.append(st.instance_key)
            except Exception as exc:
                self.log("prewarm fail %s: %s" % (st.instance_key, exc))
        return done

    def snapshot(self) -> dict:
        with self._lock:
            locs = [st.to_dict() for st in self._states.values()]
        locs.sort(key=lambda d: (self.category_for(d["kind"]), d["mp_scene"]))
        return {
            "mode": self.config.get("mode"),
            "ts": time.time(),
            "locations": locs,
            "count": len(locs),
        }

    def _watchdog_once(self) -> None:
        auto = bool(self.config.get("auto_restart", True))
        max_r = int(self.config.get("max_restarts", 5))
        delay = float(self.config.get("restart_delay_sec", 3))
        for st in self.list_states():
            if st.status not in (Status.READY, Status.RUNNING, Status.STARTING):
                continue
            port_ok = self.backend.port_ready(st.port) if st.port else False
            alive = bool(st.process_id and self.backend.is_alive(st.process_id))
            if port_ok:
                # Port live = instance OK even if pid drifted.
                if st.status == Status.STARTING:
                    with self._lock:
                        st.status = Status.READY
                continue
            if alive and not port_ok:
                # Process up but not bound yet — wait.
                continue
            if not alive and not port_ok:
                with self._lock:
                    st.status = Status.CRASHED
                    st.last_error = "process died"
                    st.process_id = 0
                self.log("CRASHED %s" % st.instance_key)
                if auto and st.restart_count < max_r:
                    with self._lock:
                        st.restart_count += 1
                    self.log("auto-restart %s (#%d)" % (st.instance_key, st.restart_count))
                    time.sleep(delay)
                    try:
                        self.start_location(st.instance_key)
                    except Exception as exc:
                        self.log("auto-restart fail %s: %s" % (st.instance_key, exc))

    def start_watchdog(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        interval = float(self.config.get("poll_interval_sec", 1.0))

        def loop() -> None:
            while not self._stop.wait(interval):
                try:
                    self._watchdog_once()
                except Exception as exc:
                    self.log("watchdog error: %s" % exc)

        self._thread = threading.Thread(target=loop, name="loc-mgr-watchdog", daemon=True)
        self._thread.start()

    def stop_watchdog(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None

    def shutdown(self) -> None:
        self.stop_watchdog()
        self.stop_all()
