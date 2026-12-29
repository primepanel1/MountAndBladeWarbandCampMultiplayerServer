"""Parse edilmiş save → profile.json dışa aktarım."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

MODIFIER_NAMES = (
    "plain",
    "cracked",
    "rusty",
    "bent",
    "tattered",
    "ragged",
    "rough",
    "sturdy",
    "thick",
    "heavy",
    "strong",
    "masterwork",
    "balanced",
    "sharp",
    "deadly",
    "exquisite",
    "mighty",
    "powerful",
    "tainted",
    "charged",
    "reinforced",
    "hardened",
    "superior",
    "unbalanced",
)


def _modifier_name(mod: int) -> str:
    if 0 <= mod < len(MODIFIER_NAMES):
        return MODIFIER_NAMES[mod]
    return f"imod_{mod}"


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, bytes):
        return value.hex()
    return str(value)


def _item_summary(item: dict[str, Any]) -> dict[str, Any]:
    mod = int(item.get("modifier", 0))
    return {
        "item_id": item.get("item_id"),
        "item_name": item.get("item_name"),
        "hit_points": item.get("hit_points"),
        "modifier": mod,
        "modifier_name": _modifier_name(mod),
    }


def _party_stack_summary(stack: dict[str, Any], extra: dict[str, Any] | None) -> dict[str, Any]:
    row = {
        "troop_id": stack.get("troop_id"),
        "troop": stack.get("troop"),
        "troop_name": stack.get("troop_name"),
        "count": stack.get("count"),
        "wounded": stack.get("wounded"),
        "flags": stack.get("flags"),
    }
    if extra:
        row["experience"] = extra.get("experience")
        row["num_upgradeable"] = extra.get("num_upgradeable")
    return row


def export_profile(game: dict[str, Any], *, source_path: str = "", module: str = "") -> dict[str, Any]:
    header = game.get("header") or {}
    troops = game.get("troops") or []
    player = troops[0] if troops and not troops[0].get("partial") else {}

    main_party = None
    for party in game.get("parties") or []:
        if party.get("valid"):
            main_party = party
            break

    stack_extra = game.get("player_party_stack_extra") or []
    party_stacks: list[dict[str, Any]] = []
    if main_party:
        for i, stack in enumerate(main_party.get("stacks") or []):
            extra = stack_extra[i] if i < len(stack_extra) else None
            party_stacks.append(_party_stack_summary(stack, extra))

    party_size = sum(int(s.get("count") or 0) for s in party_stacks)
    party_wounded = sum(int(s.get("wounded") or 0) for s in party_stacks)

    gv = game.get("global_variables") or {}
    renown = _gv_int(gv, ("player_renown", "renown", "g_player_renown"))
    honor = _gv_int(gv, ("player_honor", "honor", "g_player_honor"))
    right_to_rule = _gv_int(gv, ("players_kingdom", "right_to_rule", "g_player_right_to_rule"))

    profile: dict[str, Any] = {
        "name": header.get("player_name") or player.get("custom_name") or "",
        "level": header.get("player_level") or player.get("level") or 1,
        "gold": player.get("gold", 0),
        "last_played": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
        "savegame_name": header.get("savegame_name"),
        "game_version": header.get("game_version"),
        "module": module,
        "source_save": source_path,
        "campaign": {
            "game_time": game.get("game_time"),
            "year": game.get("year"),
            "month": game.get("month"),
            "day": game.get("day"),
            "hour": game.get("hour"),
            "week": game.get("week"),
            "date_timer": game.get("date_timer"),
            "header_date": header.get("date"),
            "combat_difficulty": game.get("combat_difficulty"),
            "save_mode": game.get("save_mode"),
        },
        "player": {
            "troop_id": player.get("troop_id"),
            "troop_name": player.get("troop_name"),
            "experience": player.get("experience"),
            "health": player.get("health"),
            "faction_id": player.get("faction_id"),
            "faction": player.get("faction"),
            "attributes": player.get("attributes"),
            "skills": player.get("skills"),
            "proficiencies": player.get("proficiencies"),
            "skill_points": player.get("skill_points"),
            "attribute_points": player.get("attribute_points"),
            "proficiency_points": player.get("proficiency_points"),
            "equipped_items": {
                slot: _item_summary(it)
                for slot, it in (player.get("equipped_items") or {}).items()
            },
            "inventory_items": [
                _item_summary(it) for it in (player.get("inventory_items") or [])
            ],
            "inventory_count": len(player.get("inventory_items") or []),
            "kill_count": game.get("player_kill_count"),
            "wounded_count": game.get("player_wounded_count"),
            "face_keys": player.get("face_keys") or game.get("player_face_keys"),
        },
        "party": {
            "name": main_party.get("name") if main_party else "",
            "display_name": main_party.get("display_name") if main_party else "",
            "faction_id": main_party.get("faction_id") if main_party else None,
            "faction": main_party.get("faction") if main_party else "",
            "morale": main_party.get("morale") if main_party else None,
            "hunger": main_party.get("hunger") if main_party else None,
            "position_x": main_party.get("position_x") if main_party else None,
            "position_y": main_party.get("position_y") if main_party else None,
            "position_z": main_party.get("position_z") if main_party else None,
            "num_stacks": len(party_stacks),
            "total_troops": party_size,
            "total_wounded": party_wounded,
            "stacks": party_stacks,
        },
        "stats": {
            "renown": renown,
            "honor": honor,
            "right_to_rule": right_to_rule,
        },
        "global_variables": {k: v for k, v in gv.items() if v},
        "global_variables_zero_omitted": len(gv) - len({k: v for k, v in gv.items() if v}),
        "factions": [
            {
                "index": f.get("index"),
                "faction_id": f.get("faction_id"),
                "name": f.get("name"),
                "renamed": f.get("renamed"),
                "color": f.get("color"),
                "relations": f.get("relations"),
            }
            for f in (game.get("factions") or [])
        ],
        "quests": [
            {
                "progression": q.get("progression"),
                "title": q.get("title"),
                "text": q.get("text"),
                "giver": q.get("giver"),
                "giver_troop_id": q.get("giver_troop_id"),
                "start_date": q.get("start_date"),
                "num_slots": q.get("num_slots"),
            }
            for q in (game.get("quests") or [])
            if q.get("progression", 0) > 0 or q.get("title")
        ],
        "parties_summary": [
            {
                "id_index": p.get("id_index"),
                "name": p.get("name"),
                "display_name": p.get("display_name"),
                "faction": p.get("faction"),
                "valid": p.get("valid"),
                "num_stacks": p.get("num_stacks"),
                "position_x": p.get("position_x"),
                "position_y": p.get("position_y"),
            }
            for p in (game.get("parties") or [])
            if p.get("valid")
        ],
        "troops_parsed": game.get("troops_parsed", len(troops)),
        "troops_total": len(troops),
        "parse_partial": bool(game.get("parse_partial")),
        "game_log": game.get("game_log"),
    }

    return _json_safe(profile)


def _gv_int(gv: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    for key in keys:
        if key in gv:
            try:
                return int(gv[key])
            except (TypeError, ValueError):
                continue
    return None
