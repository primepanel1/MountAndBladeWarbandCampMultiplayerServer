#!/usr/bin/env python3
"""Build generic Litdum location registry from ID_scenes.py.

Outputs:
  location_registry.json
  location_registry.lua   (camp lookup by scene_id)
  spawn_profiles.lua      (from spawn_profiles.json)
  REGISTRY_REPORT.txt
"""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

P10 = Path(__file__).resolve().parent
ID_SCENES = P10.parent / "CampaignMP_Phase_Lityum" / "litdum_src" / "ID_scenes.py"
SPAWN_JSON = P10 / "spawn_profiles.json"

# kind -> spawn profile name (extend by editing this map only)
SPAWN_PROFILE_BY_KIND: dict[str, str] = {
    "keep": "keep",
    "keep_alt": "keep",
    "town_center": "town_center",
    "village": "village",
    "tavern": "town_center",
    "store": "town_center",
    "prison": "keep",
    "arena": "town_center",
    "arena_alt": "town_center",
    "walls": "town_center",
    "alley": "town_center",
    "castle_interior": "keep",
    "castle_interiora": "keep",
    "castle_prison": "keep",
    "castle_exterior": "town_center",
    "special_center": "town_center",
    "special_tavern": "town_center",
    "special_store": "town_center",
    "special_arena": "town_center",
}

CLASSIFY_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("keep", re.compile(r"^scn_town_(\d+)_castle$")),
    ("keep_alt", re.compile(r"^scn_town_(\d+)_castlea$")),
    ("town_center", re.compile(r"^scn_town_(\d+)_center$")),
    ("tavern", re.compile(r"^scn_town_(\d+)_tavern$")),
    ("store", re.compile(r"^scn_town_(\d+)_store$")),
    ("prison", re.compile(r"^scn_town_(\d+)_prison$")),
    ("arena", re.compile(r"^scn_town_(\d+)_arena$")),
    ("arena_alt", re.compile(r"^scn_town_(\d+)_arenaa$")),
    ("walls", re.compile(r"^scn_town_(\d+)_walls$")),
    ("alley", re.compile(r"^scn_town_(\d+)_alley$")),
    ("castle_interior", re.compile(r"^scn_castle_(\d+)_interior$")),
    ("castle_interiora", re.compile(r"^scn_castle_(\d+)_interiora$")),
    ("castle_prison", re.compile(r"^scn_castle_(\d+)_prison$")),
    ("castle_exterior", re.compile(r"^scn_castle_(\d+)_exterior$")),
    ("village", re.compile(r"^scn_village_(\d+)$")),
    ("special_center", re.compile(r"^scn_zendar_center$")),
    ("special_tavern", re.compile(r"^scn_the_happy_boar$")),
    ("special_store", re.compile(r"^scn_zendar_merchant$")),
    ("special_arena", re.compile(r"^scn_zendar_arena$")),
]

EXCLUDE_PREFIXES = (
    "scn_random_",
    "scn_quick_battle",
    "scn_tutorial_",
    "scn_training_",
    "scn_multi_scene",
    "scn_multiplayer",
    "scn_sea_",
    "scn_conversation",
    "scn_water",
    "scn_camp_scene",
    "scn_test_",
    "scn_reserved",
    "scn_novice_",
    "scn_salt_mine",
)


def parse_scenes(path: Path) -> list[tuple[str, int]]:
    scenes: list[tuple[str, int]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^(scn_\w+)\s*=\s*(\d+)", line.strip())
        if m:
            scenes.append((m.group(1), int(m.group(2))))
    return scenes


def location_id_for(kind: str, name: str, groups: tuple[str, ...]) -> str:
    if kind == "village":
        return name.replace("scn_", "")
    if kind.startswith("castle_"):
        return "castle_%s" % groups[0]
    if kind.startswith("special_"):
        return name.replace("scn_", "")
    if groups:
        return "town_%s" % groups[0]
    return name.replace("scn_", "")


def classify(name: str) -> tuple[str, tuple[str, ...]] | None:
    for kind, rx in CLASSIFY_RULES:
        m = rx.match(name)
        if m:
            return kind, m.groups()
    return None


def mp_scene_name(scene_name: str) -> str:
    return scene_name.replace("scn_", "", 1)


def canonical_mp_scene(kind: str, groups: tuple[str, ...], raw_mp_scene: str) -> str:
    """Map SP-only alt interiors to one shared MP scene (e.g. castlea -> castle)."""
    if kind == "keep_alt" and groups:
        return "town_%s_castle" % groups[0]
    if kind == "arena_alt" and groups:
        return "town_%s_arena" % groups[0]
    if kind == "castle_interiora" and groups:
        return "castle_%s_interior" % groups[0]
    return raw_mp_scene


def build_registry(scenes: list[tuple[str, int]]) -> tuple[list[dict], Counter]:
    entries: list[dict] = []
    excluded = Counter()
    kind_counts = Counter()
    for scene_name, scene_id in scenes:
        if any(scene_name.startswith(p) for p in EXCLUDE_PREFIXES):
            excluded["prefix"] += 1
            continue
        if scene_name in ("scn_dhorak_keep",):
            excluded["special_excluded"] += 1
            continue
        hit = classify(scene_name)
        if not hit:
            excluded["unclassified"] += 1
            continue
        kind, groups = hit
        spawn_profile = SPAWN_PROFILE_BY_KIND.get(kind, "default")
        loc_id = location_id_for(kind, scene_name, groups)
        raw_mp_scene = mp_scene_name(scene_name)
        mp_scene = canonical_mp_scene(kind, groups, raw_mp_scene)
        instance_key = "%s:1" % mp_scene
        entries.append(
            {
                "scene_id": scene_id,
                "scene_name": scene_name,
                "mp_scene": mp_scene,
                "location_id": loc_id,
                "location_kind": kind,
                "spawn_profile": spawn_profile,
                "instance_key": instance_key,
            }
        )
        kind_counts[kind] += 1
    entries.sort(key=lambda e: e["scene_id"])
    return entries, kind_counts, excluded


def write_registry_lua(entries: list[dict], path: Path) -> None:
    lines = [
        "-- auto-generated by build_location_registry.py",
        "local REGISTRY_BY_SCENE = {",
    ]
    for e in entries:
        lines.append(
            "  [%d] = { mp_scene=%s, location_id=%s, kind=%s, spawn_profile=%s, instance_key=%s },"
            % (
                e["scene_id"],
                json.dumps(e["mp_scene"]),
                json.dumps(e["location_id"]),
                json.dumps(e["location_kind"]),
                json.dumps(e["spawn_profile"]),
                json.dumps(e["instance_key"]),
            )
        )
    lines.extend(
        [
            "}",
            "",
            "function registry_lookup(scene_id)",
            "  return REGISTRY_BY_SCENE[scene_id]",
            "end",
            "",
            "return REGISTRY_BY_SCENE",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_spawn_profiles_lua(path: Path) -> None:
    data = json.loads(SPAWN_JSON.read_text(encoding="utf-8"))
    lines = ["-- auto-generated from spawn_profiles.json", "local PROFILES = {"]
    for name, prof in data.items():
        guards = prof.get("guards") or []
        guard_entries = [g["entry"] for g in guards]
        offsets = prof.get("player_offsets_cm") or [0, 90]
        lines.append("  [%s] = {" % json.dumps(name))
        lines.append("    player_entry = %d," % prof.get("player_entry", 0))
        lines.append("    player_offsets_cm = { %s }," % ", ".join(str(x) for x in offsets))
        lines.append("    troop_mp = %d," % prof.get("troop_mp", 967))
        lines.append("    troop_guard = %d," % prof.get("troop_guard", 59))
        lines.append("    guard_entries = { %s }," % ", ".join(str(x) for x in guard_entries))
        lines.append("    ground_snap = %s," % ("true" if prof.get("ground_snap") else "false"))
        lines.append("    spawn_npcs = %s," % ("true" if prof.get("spawn_npcs") else "false"))
        lines.append("  },")
    lines.extend(
        [
            "}",
            "",
            "function spawn_profile_get(name)",
            '  return PROFILES[name] or PROFILES["default"]',
            "end",
            "",
            "return PROFILES",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_report(
    path: Path,
    total: int,
    entries: list[dict],
    kind_counts: Counter,
    excluded: Counter,
) -> None:
    lines = [
        "Litdum Location Registry Report",
        "===============================",
        "Source: %s" % ID_SCENES,
        "Total scenes in ID_scenes.py: %d" % total,
        "Location registry entries: %d" % len(entries),
        "Excluded: %d" % sum(excluded.values()),
        "",
        "By location_kind:",
    ]
    for kind, n in sorted(kind_counts.items()):
        lines.append("  %s: %d" % (kind, n))
    lines.extend(["", "Excluded breakdown:"])
    for k, v in sorted(excluded.items()):
        lines.append("  %s: %d" % (k, v))
    lines.extend(["", "PoC test scenes (Phase 10):"])
    for label, mp in (
        ("Praven keep", "town_6_castle"),
        ("Praven center", "town_6_center"),
        ("Sample village", "village_12"),
    ):
        hit = next((e for e in entries if e["mp_scene"] == mp), None)
        if hit:
            lines.append(
                "  %s -> scene_id=%d kind=%s instance=%s"
                % (label, hit["scene_id"], hit["location_kind"], hit["instance_key"])
            )
        else:
            lines.append("  %s -> MISSING" % label)
    lines.extend(["", "Sample entries:"])
    for e in entries[:8]:
        lines.append(
            "  id=%d %s kind=%s loc=%s profile=%s"
            % (e["scene_id"], e["mp_scene"], e["location_kind"], e["location_id"], e["spawn_profile"])
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    if not ID_SCENES.is_file():
        print("missing", ID_SCENES)
        return 1
    scenes = parse_scenes(ID_SCENES)
    entries, kind_counts, excluded = build_registry(scenes)
    P10.joinpath("location_registry.json").write_text(
        json.dumps(entries, indent=2) + "\n", encoding="utf-8"
    )
    write_registry_lua(entries, P10 / "location_registry.lua")
    write_spawn_profiles_lua(P10 / "spawn_profiles.lua")
    write_report(P10 / "REGISTRY_REPORT.txt", len(scenes), entries, kind_counts, excluded)
    print("registry entries:", len(entries))
    print("wrote location_registry.json, location_registry.lua, spawn_profiles.lua, REGISTRY_REPORT.txt")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
