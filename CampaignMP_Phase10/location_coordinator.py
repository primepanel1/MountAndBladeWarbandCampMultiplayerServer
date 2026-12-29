#!/usr/bin/env python3
"""Phase 10 location coordinator.

Matches campaign presence files by instance_key and starts one LocationMP
dedicated + MP clients when 2+ players share the same key.

Future-ready shape: instance_key = "{mp_scene}:{instance_id}"
Does not touch Litdum online campaign or Battle (7248).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

P10 = Path(__file__).resolve().parent
REGISTRY_PATH = P10 / "location_registry.json"


@dataclass
class Presence:
    player_slot: str
    active: bool
    scene_id: int = 0
    mp_scene: str = ""
    location_id: str = ""
    location_kind: str = ""
    spawn_profile: str = "default"
    instance_key: str = ""
    source: Path | None = None


@dataclass
class Instance:
    instance_key: str
    mp_scene: str
    spawn_profile: str
    location_id: str
    location_kind: str
    players: list[str] = field(default_factory=list)
    port: int = 7250
    instance_id: int = 1


def load_registry(path: Path | None = None) -> dict[str, dict]:
    path = path or REGISTRY_PATH
    entries = json.loads(path.read_text(encoding="utf-8"))
    by_scene: dict[str, dict] = {}
    by_mp: dict[str, dict] = {}
    for e in entries:
        by_scene[str(e["scene_id"])] = e
        by_mp[e["mp_scene"]] = e
    return {"by_scene_id": by_scene, "by_mp_scene": by_mp, "entries": entries}


def parse_presence(path: Path) -> Presence | None:
    if not path.is_file():
        return None
    data: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip()] = v.strip()
    slot = data.get("player_slot") or path.parent.parent.name
    active = data.get("active", "0") not in ("0", "", "false", "False")
    return Presence(
        player_slot=slot,
        active=active,
        scene_id=int(data.get("scene_id") or 0),
        mp_scene=data.get("mp_scene") or "",
        location_id=data.get("location_id") or "",
        location_kind=data.get("location_kind") or "",
        spawn_profile=data.get("spawn_profile") or "default",
        instance_key=data.get("instance_key") or "",
        source=path,
    )


def read_camp_presences(camp_mods: list[Path]) -> list[Presence]:
    out: list[Presence] = []
    for mod in camp_mods:
        p = parse_presence(mod / "lua" / "location_presence.txt")
        if p is not None:
            out.append(p)
    return out


def group_by_instance(presences: list[Presence]) -> dict[str, list[Presence]]:
    groups: dict[str, list[Presence]] = {}
    for p in presences:
        if not p.active or not p.instance_key:
            continue
        groups.setdefault(p.instance_key, []).append(p)
    return groups


def make_instance(key: str, members: list[Presence], port: int = 7250) -> Instance:
    first = members[0]
    instance_id = 1
    if ":" in key:
        try:
            instance_id = int(key.rsplit(":", 1)[1])
        except ValueError:
            instance_id = 1
    return Instance(
        instance_key=key,
        mp_scene=first.mp_scene,
        spawn_profile=first.spawn_profile,
        location_id=first.location_id,
        location_kind=first.location_kind,
        players=[m.player_slot for m in members],
        port=port,
        instance_id=instance_id,
    )


def write_dedicated_config(template: Path, out: Path, mp_scene: str, port: int) -> None:
    text = template.read_text(encoding="utf-8")
    text = text.replace("__MP_SCENE__", mp_scene)
    # port line in template
    lines = []
    for line in text.splitlines():
        if line.startswith("set_port "):
            lines.append("set_port %d" % port)
        else:
            lines.append(line)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_active_location(lua_dir: Path, inst: Instance) -> None:
    lua_dir.mkdir(parents=True, exist_ok=True)
    (lua_dir / "active_location.txt").write_text(
        "mp_scene=%s\nspawn_profile=%s\ninstance_key=%s\nlocation_id=%s\nlocation_kind=%s\n"
        % (
            inst.mp_scene,
            inst.spawn_profile,
            inst.instance_key,
            inst.location_id,
            inst.location_kind,
        ),
        encoding="ascii",
    )


class LocationCoordinator:
    """Poll campaign presence and open one MP instance when 2+ share a key."""

    def __init__(
        self,
        camp_mods: list[Path],
        mp_mod: Path,
        config_template: Path,
        runtime_config: Path,
        port: int = 7250,
        on_ready: Callable[[Instance], None] | None = None,
    ) -> None:
        self.camp_mods = camp_mods
        self.mp_mod = mp_mod
        self.config_template = config_template
        self.runtime_config = runtime_config
        self.port = port
        self.on_ready = on_ready
        self.registry = load_registry()
        self.active: Instance | None = None
        self.started_keys: set[str] = set()

    def poll_once(self) -> Instance | None:
        presences = read_camp_presences(self.camp_mods)
        groups = group_by_instance(presences)
        # Prefer a group with 2+ players (shared location)
        candidates = [(k, v) for k, v in groups.items() if len(v) >= 2]
        if not candidates:
            return None
        # Stable pick: first key alphabetically for PoC
        candidates.sort(key=lambda kv: kv[0])
        key, members = candidates[0]
        if key in self.started_keys:
            return self.active
        inst = make_instance(key, members, self.port)
        write_dedicated_config(self.config_template, self.runtime_config, inst.mp_scene, inst.port)
        write_active_location(self.mp_mod / "lua", inst)
        self.active = inst
        self.started_keys.add(key)
        if self.on_ready:
            self.on_ready(inst)
        return inst

    def wait_for_shared(
        self,
        timeout: float = 45 * 60,
        poll_s: float = 1.0,
    ) -> Instance | None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            inst = self.poll_once()
            if inst is not None and len(inst.players) >= 2:
                return inst
            time.sleep(poll_s)
        return None


def simulate_presence(path: Path, mp_scene: str, registry: dict | None = None) -> None:
    """Write a synthetic presence file (for --direct tests without campaign)."""
    reg = registry or load_registry()
    e = reg["by_mp_scene"].get(mp_scene)
    if not e:
        raise KeyError("unknown mp_scene %s" % mp_scene)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                "active=1",
                "player_slot=%s" % path.parent.parent.name,
                "scene_id=%d" % e["scene_id"],
                "scene_name=%s" % e["scene_name"],
                "mp_scene=%s" % e["mp_scene"],
                "location_id=%s" % e["location_id"],
                "location_kind=%s" % e["location_kind"],
                "spawn_profile=%s" % e["spawn_profile"],
                "instance_key=%s" % e["instance_key"],
                "",
            ]
        ),
        encoding="ascii",
    )


if __name__ == "__main__":
    reg = load_registry()
    print("registry entries", len(reg["entries"]))
    for mp in ("town_6_castle", "town_6_center", "village_12"):
        e = reg["by_mp_scene"][mp]
        print(mp, "->", e["scene_id"], e["location_kind"], e["instance_key"])
