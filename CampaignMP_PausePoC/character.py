"""PausePoC character sheet: json for the launcher, txt for WSE2 lua."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
JSON_PATH = ROOT / "character.json"
TXT_NAME = "character.txt"

DEFAULT: dict[str, Any] = {
    "name": "Test",
    "gender": 0,
    "level": 1,
    "str": 4,
    "agi": 4,
    "int": 4,
    "cha": 4,
    "skills": {k: 0 for k in (
        "ironflesh", "power_strike", "power_throw", "power_draw",
        "weapon_master", "shield", "athletics", "riding", "horse_archery",
        "looting", "trainer", "tracking", "tactics", "pathfinding", "spotting",
        "inventory_management", "wound_treatment", "surgery", "first_aid",
        "engineer", "persuasion", "prisoner_management", "leadership", "trade",
    )},
    "proficiencies": {
        "one_handed": 15,
        "two_handed": 15,
        "polearms": 15,
        "archery": 15,
        "crossbows": 15,
        "throwing": 15,
    },
}

SKILL_ORDER = (
    "trade",
    "leadership",
    "prisoner_management",
    "persuasion",
    "engineer",
    "first_aid",
    "surgery",
    "wound_treatment",
    "inventory_management",
    "spotting",
    "pathfinding",
    "tactics",
    "tracking",
    "trainer",
    "looting",
    "horse_archery",
    "riding",
    "athletics",
    "shield",
    "weapon_master",
    "power_draw",
    "power_throw",
    "power_strike",
    "ironflesh",
)

PROF_ORDER = (
    "one_handed",
    "two_handed",
    "polearms",
    "archery",
    "crossbows",
    "throwing",
)

# Native new character (no backgrounds): troop starts 4/4/4/4, wp 15.
# Creation leftover on the stats screen: 4 attr / 4 skill / 10 weapon.
# Skill rank cannot exceed governing attribute / 3 (max 10).
BASE_ATTR = 4
BASE_PROF = 15
L1_ATTR_POINTS = 4
L1_SKILL_POINTS = 4
L1_WEAPON_POINTS = 10

SKILL_ATTR = {
    "ironflesh": "str",
    "power_strike": "str",
    "power_throw": "str",
    "power_draw": "str",
    "weapon_master": "agi",
    "shield": "agi",
    "athletics": "agi",
    "riding": "agi",
    "horse_archery": "agi",
    "looting": "agi",
    "trainer": "int",
    "tracking": "int",
    "tactics": "int",
    "pathfinding": "int",
    "spotting": "int",
    "inventory_management": "int",
    "wound_treatment": "int",
    "surgery": "int",
    "first_aid": "int",
    "engineer": "int",
    "persuasion": "int",
    "prisoner_management": "cha",
    "leadership": "cha",
    "trade": "cha",
}


def skill_cap(skill: str, attrs: dict[str, int]) -> int:
    key = SKILL_ATTR.get(skill, "int")
    return min(10, int(attrs.get(key, BASE_ATTR)) // 3)


def attr_budget(level: int) -> int:
    return L1_ATTR_POINTS + max(0, int(level) - 1)


def attr_spent(attrs: dict[str, int]) -> int:
    return sum(max(0, int(attrs.get(k, BASE_ATTR)) - BASE_ATTR) for k in ("str", "agi", "int", "cha"))


def skill_budget(level: int, intelligence: int) -> int:
    return L1_SKILL_POINTS + max(0, int(level) - 1) * (1 + int(intelligence) // 3)


def skill_spent(skills: dict[str, int]) -> int:
    return sum(max(0, int(v)) for v in skills.values())


def weapon_budget(level: int, agility: int) -> int:
    return L1_WEAPON_POINTS + max(0, int(level) - 1) * (10 + int(agility) // 2)


def weapon_spent(profs: dict[str, int]) -> int:
    return sum(max(0, int(v) - BASE_PROF) for v in profs.values())


def remaining_points(data: dict[str, Any]) -> dict[str, int]:
    attrs = {k: int(data[k]) for k in ("str", "agi", "int", "cha")}
    return {
        "attr": L1_ATTR_POINTS - attr_spent(attrs),
        "skill": L1_SKILL_POINTS - skill_spent(data["skills"]),
        "weapon": L1_WEAPON_POINTS - weapon_spent(data["proficiencies"]),
    }


def _clamp(n: Any, lo: int, hi: int) -> int:
    try:
        v = int(n)
    except (TypeError, ValueError):
        return lo
    return max(lo, min(hi, v))


# Solid War-of-Realms test start (Litdum item / troop ids).
STARTER_KIT: dict[str, Any] = {
    "gold": 15000,
    "renown": 500,
    "equipment": [
        {"slot": "head", "id": 583, "item_id": "itm_guard_helmet", "name": "Guard Helmet", "modifier": 0},
        {"slot": "body", "id": 391, "item_id": "itm_coat_of_plates", "name": "Coat of Plates", "modifier": 0},
        {"slot": "gloves", "id": 179, "item_id": "itm_mail_mittens", "name": "Mail Mittens", "modifier": 0},
        {"slot": "foot", "id": 202, "item_id": "itm_splinted_greaves_spurs", "name": "Splinted Greaves", "modifier": 0},
        {"slot": "horse", "id": 148, "item_id": "itm_warhorse", "name": "Warhorse", "modifier": 0},
        {"slot": "item_0", "id": 624, "item_id": "itm_bastard_sword_b", "name": "Bastard Sword", "modifier": 0},
        {"slot": "item_1", "id": 724, "item_id": "itm_heavy_lance", "name": "Heavy Lance", "modifier": 0},
        {"slot": "item_2", "id": 732, "item_id": "itm_nordic_shield", "name": "Nordic Shield", "modifier": 0},
        {"slot": "item_3", "id": 787, "item_id": "itm_short_bow", "name": "Short Bow", "modifier": 0},
    ],
    "inventory": [
        {"id": 163, "item_id": "itm_arrows", "name": "Arrows", "modifier": 0, "count": 2},
        {"id": 625, "item_id": "itm_sword_medieval_a", "name": "Medieval Sword", "modifier": 0, "count": 1},
    ],
    # Swadian: knight / sergeant / footman counts (same as Litdum dual seed A)
    "party": [[55, 10], [50, 20], [48, 30]],
}


def normalize(data: dict[str, Any] | None) -> dict[str, Any]:
    src = dict(DEFAULT)
    kit_keys = ("gold", "renown", "equipment", "inventory", "party")
    if data:
        src.update({k: data[k] for k in data if k not in ("skills", "proficiencies") and k not in kit_keys})
        skills = dict(DEFAULT["skills"])
        skills.update(data.get("skills") or {})
        src["skills"] = skills
        profs = dict(DEFAULT["proficiencies"])
        profs.update(data.get("proficiencies") or {})
        src["proficiencies"] = profs
        for k in kit_keys:
            if k in data:
                src[k] = data[k]
    # Defaults for kit if missing
    for k, v in STARTER_KIT.items():
        if k not in src:
            src[k] = v
    name = str(src.get("name") or "Test").strip() or "Test"
    src["name"] = name.replace("\n", " ")[:24]
    src["gender"] = 1 if int(src.get("gender") or 0) else 0
    src["level"] = max(1, _clamp(src.get("level"), 1, 62))
    src["str"] = _clamp(src.get("str"), BASE_ATTR, 30)
    src["agi"] = _clamp(src.get("agi"), BASE_ATTR, 30)
    src["int"] = _clamp(src.get("int"), BASE_ATTR, 30)
    src["cha"] = _clamp(src.get("cha"), BASE_ATTR, 30)
    attrs = {k: int(src[k]) for k in ("str", "agi", "int", "cha")}
    src["skills"] = {
        k: _clamp(src["skills"].get(k, 0), 0, skill_cap(k, attrs)) for k in SKILL_ORDER
    }
    src["proficiencies"] = {
        k: _clamp(src["proficiencies"].get(k, BASE_PROF), BASE_PROF, 400) for k in PROF_ORDER
    }
    src["gold"] = max(0, _clamp(src.get("gold"), 0, 10_000_000))
    src["renown"] = max(0, _clamp(src.get("renown"), 0, 10000))
    return src


def to_txt(data: dict[str, Any]) -> str:
    data = normalize(data)
    lines = [
        "name=%s" % data["name"].replace("=", " "),
        "gender=%d" % data["gender"],
        "level=%d" % data["level"],
        "str=%d" % data["str"],
        "agi=%d" % data["agi"],
        "int=%d" % data["int"],
        "cha=%d" % data["cha"],
    ]
    for key in SKILL_ORDER:
        lines.append("%s=%d" % (key, data["skills"][key]))
    for key in PROF_ORDER:
        lines.append("%s=%d" % (key, data["proficiencies"][key]))
    # Never leave creation leftover points in-game: Character button would
    # reopen the new-game stats screen and the saving-policy dialog.
    lines.append("attr_points=0")
    lines.append("skill_points=0")
    lines.append("weapon_points=0")
    lines.append("gold=%d" % int(data.get("gold") or 0))
    lines.append("renown=%d" % int(data.get("renown") or 0))
    for i, eq in enumerate(data.get("equipment") or []):
        lines.append("equip_%d=%d,%d" % (i, int(eq.get("id") or 0), int(eq.get("modifier") or 0)))
    for i, inv in enumerate(data.get("inventory") or []):
        lines.append(
            "inv_%d=%d,%d,%d"
            % (i, int(inv.get("id") or 0), int(inv.get("modifier") or 0), int(inv.get("count") or 1))
        )
    for i, stack in enumerate(data.get("party") or []):
        if not stack or len(stack) < 2:
            continue
        lines.append("party_%d=%d,%d" % (i, int(stack[0]), int(stack[1])))
    return "\n".join(lines) + "\n"


def kit_as_profile_player(data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Launcher inventory UI shape from starter kit (not Native .sav)."""
    data = normalize(data)
    equipped: dict[str, Any] = {}
    for eq in data.get("equipment") or []:
        slot = str(eq.get("slot") or "")
        if not slot:
            continue
        equipped[slot] = {
            "item_id": str(eq.get("item_id") or ("itm_%s" % eq.get("id"))),
            "item_kind_id": int(eq.get("id") or 0),
            "item_name": str(eq.get("name") or "item"),
            "modifier": int(eq.get("modifier") or 0),
            "modifier_name": "plain",
            "slot": slot,
            "slot_label": slot,
        }
    bag: list[dict[str, Any]] = []
    for inv in data.get("inventory") or []:
        count = max(1, int(inv.get("count") or 1))
        for _ in range(count):
            bag.append(
                {
                    "item_id": str(inv.get("item_id") or ("itm_%s" % inv.get("id"))),
                    "item_kind_id": int(inv.get("id") or 0),
                    "item_name": str(inv.get("name") or "item"),
                    "modifier": int(inv.get("modifier") or 0),
                    "modifier_name": "plain",
                    "slot": "bag",
                    "slot_label": "Çanta",
                }
            )
    return {
        "name": data["name"],
        "gold": int(data.get("gold") or 0),
        "renown": int(data.get("renown") or 0),
        "player": {
            "gold": int(data.get("gold") or 0),
            "equipped_items": equipped,
            "inventory_items": bag,
            "inventory_count": len(bag),
        },
        "party_stacks": [
            {"troop_id": int(s[0]), "count": int(s[1])} for s in (data.get("party") or []) if s
        ],
        "inventory_source": "character_kit",
    }


def load() -> dict[str, Any]:
    if not JSON_PATH.is_file():
        return normalize(None)
    try:
        return normalize(json.loads(JSON_PATH.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return normalize(None)


def save(data: dict[str, Any]) -> dict[str, Any]:
    data = normalize(data)
    JSON_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def write_txt(lua_dir: Path, data: dict[str, Any] | None = None) -> Path:
    lua_dir.mkdir(parents=True, exist_ok=True)
    path = lua_dir / TXT_NAME
    path.write_text(to_txt(data or load()), encoding="utf-8")
    return path
