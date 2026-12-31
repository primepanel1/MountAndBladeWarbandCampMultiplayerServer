"""Warband .sav tam parse — Warband 1.174 uyumlu."""

from __future__ import annotations

from typing import Any

import bitstruct

from mount_launcher.services.save.binary_io import SavReader
from mount_launcher.services.save.module_catalog import (
    ATTR_NAMES,
    EQUIP_SLOTS,
    PROF_NAMES,
    ModuleCatalog,
)

TF_HERO = 0x10000000


def parse_save(data: bytes, catalog: ModuleCatalog) -> dict[str, Any]:
    r = SavReader(data)
    header = _read_header(r)
    ver = header["game_version"]

    game: dict[str, Any] = {"header": header}
    game["game_time"] = r.u64()
    game["random_seed"] = r.i32()
    game["save_mode"] = r.i32()
    if ver > 1136:
        game["combat_difficulty"] = r.i32()
        game["combat_difficulty_friendlies"] = r.i32()
        game["reduce_combat_ai"] = r.i32()
        game["reduce_campaign_ai"] = r.i32()
        game["combat_speed"] = r.i32()
    game["date_timer"] = r.i64()
    game["hour"] = r.i32()
    game["day"] = r.i32()
    game["week"] = r.i32()
    game["month"] = r.i32()
    game["year"] = r.i32()
    game["_1"] = r.i32()
    game["global_cloud_amount"] = r.f32()
    game["global_haze_amount"] = r.f32()
    game["average_difficulty"] = r.f32()
    game["average_difficulty_period"] = r.f32()
    game["_str_reserved"] = r.string()
    game["_bool_reserved"] = r.bool8()
    game["tutorial_flags"] = r.i32()
    game["default_prisoner_price"] = r.i32()
    game["encountered_party_1_id"] = r.i32()
    game["encountered_party_2_id"] = r.i32()
    game["current_menu_id"] = r.i32()
    game["current_site_id"] = r.i32()
    game["current_entry_no"] = r.i32()
    game["current_mission_template_id"] = r.i32()
    game["party_creation_min_random_value"] = r.i32()
    game["party_creation_max_random_value"] = r.i32()
    game["game_log"] = r.string()
    game["_pad_ints"] = [r.i32() for _ in range(6)]
    game["_pad_i64"] = r.i64()
    game["rest_period"] = r.f32()
    game["rest_time_speed"] = r.i32()
    game["rest_is_interactive"] = r.i32()
    game["rest_remain_attackable"] = r.i32()
    game["class_names"] = [r.string() for _ in range(9)]

    n_gv = r.i32()
    gv_raw = [r.i64() for _ in range(n_gv)]
    game["global_variables"] = {
        catalog.variable_name(i): v for i, v in enumerate(gv_raw)
    }

    n_trig = r.i32()
    game["triggers"] = [_read_trigger(r) for _ in range(n_trig)]

    n_st = r.i32()
    game["simple_triggers"] = [{"check_timer": r.i64()} for _ in range(n_st)]

    n_q = r.i32()
    game["quests"] = [_read_quest(r) for _ in range(n_q)]

    n_ip = r.i32()
    game["info_pages"] = [_read_info_page(r) for _ in range(n_ip)]

    n_sites = r.i32()
    game["sites"] = [_read_site(r) for _ in range(n_sites)]

    n_fac = r.i32()
    game["factions"] = [
        _read_faction(r, n_fac, idx, catalog) for idx in range(n_fac)
    ]

    n_tracks = r.i32()
    game["map_tracks"] = [_read_map_track(r) for _ in range(n_tracks)]

    n_pt = r.i32()
    game["party_templates"] = [_read_party_template(r) for _ in range(n_pt)]

    n_parties = r.i32()
    game["num_parties_created"] = r.i32()
    game["parties"] = [_read_party(r, ver, catalog) for _ in range(n_parties)]

    main = game["parties"][0] if game["parties"] else None
    n_stacks = main["num_stacks"] if main and main.get("valid") else 0
    game["player_party_stack_extra"] = [
        _read_player_party_stack_extra(r, i, main, catalog)
        for i in range(n_stacks)
    ]

    n_me = r.i32()
    game["num_map_events_created"] = r.i32()
    game["map_events"] = [_read_map_event(r) for _ in range(n_me)]

    n_troops = r.i32()
    troops = []
    for idx in range(n_troops):
        try:
            troops.append(_read_troop(r, idx, catalog))
        except (ValueError, EOFError) as exc:
            troops.append({"index": idx, "parse_error": str(exc), "partial": True})
            game["parse_partial"] = True
            break
    game["troops"] = troops
    game["troops_parsed"] = len(troops)

    if game.get("parse_partial"):
        return game

    game["_pad42"] = [r.i32() for _ in range(42)]

    n_items = r.i32()
    game["item_kinds"] = [_read_item_kind(r) for _ in range(n_items)]

    game["player_face_keys"] = [r.u64(), r.u64()]
    game["player_kill_count"] = r.i32()
    game["player_wounded_count"] = r.i32()
    game["player_own_troop_kill_count"] = r.i32()
    game["player_own_troop_wounded_count"] = r.i32()

    return game


def _read_header(r: SavReader) -> dict[str, Any]:
    magic = r.u32()
    if magic != 0x52445257:
        raise ValueError(f"Geçersiz save (WRDR bekleniyordu, {magic:#x})")
    return {
        "magic": "WRDR",
        "game_version": r.i32(),
        "module_version": r.i32(),
        "savegame_name": r.string(),
        "player_name": r.string(),
        "player_level": r.i32(),
        "date": r.f32(),
    }


def _read_note(r: SavReader) -> dict[str, Any]:
    return {
        "text": r.string(),
        "value": r.i32(),
        "tableau_material_id": r.i32(),
        "available": r.bool8(),
    }


def _read_trigger(r: SavReader) -> dict[str, Any]:
    return {
        "status": r.i32(),
        "check_timer": r.i64(),
        "delay_timer": r.i64(),
        "rearm_timer": r.i64(),
    }


def _read_quest(r: SavReader) -> dict[str, Any]:
    q = {
        "progression": r.i32(),
        "giver_troop_id": r.i32(),
        "number": r.i32(),
        "start_date": r.f32(),
        "title": r.string(),
        "text": r.string(),
        "giver": r.string(),
        "notes": [_read_note(r) for _ in range(16)],
    }
    n = r.i32()
    q["num_slots"] = n
    q["slots"] = [r.i64() for _ in range(n)]
    return q


def _read_info_page(r: SavReader) -> dict[str, Any]:
    return {"notes": [_read_note(r) for _ in range(16)]}


def _read_site(r: SavReader) -> dict[str, Any]:
    n = r.i32()
    return {"num_slots": n, "slots": [r.i64() for _ in range(n)]}


def _read_faction(
    r: SavReader, num_factions: int, idx: int, catalog: ModuleCatalog
) -> dict[str, Any]:
    n = r.i32()
    slots = [r.i64() for _ in range(n)]
    relations = [round(r.f32(), 4) for _ in range(num_factions)]
    name = r.string()
    renamed = r.bool8()
    color = r.u32()
    r.i32()
    notes = [_read_note(r) for _ in range(16)]
    return {
        "index": idx,
        "faction_id": catalog.faction_id(idx) if idx < len(catalog.factions) else f"fac_{idx}",
        "num_slots": n,
        "slots": {f"slot_{i}": v for i, v in enumerate(slots)},
        "relations": relations,
        "name": name,
        "renamed": renamed,
        "color": color,
        "notes": notes,
    }


def _read_map_track(r: SavReader) -> dict[str, Any]:
    return {
        "position_x": r.f32(),
        "position_y": r.f32(),
        "position_z": r.f32(),
        "rotation": r.f32(),
        "age": r.f32(),
        "flags": r.i32(),
    }


def _read_party_template(r: SavReader) -> dict[str, Any]:
    d = {
        "num_parties_created": r.i32(),
        "num_parties_destroyed": r.i32(),
        "num_parties_destroyed_by_player": r.i32(),
    }
    n = r.i32()
    d["num_slots"] = n
    d["slots"] = [r.i64() for _ in range(n)]
    return d


def _read_party_stack(r: SavReader, catalog: ModuleCatalog) -> dict[str, Any]:
    tid = r.i32()
    return {
        "troop_id": tid,
        "troop": catalog.troop_id(tid),
        "troop_name": catalog.troop_name(tid),
        "count": r.i32(),
        "wounded": r.i32(),
        "flags": r.i32(),
    }


def _read_party(r: SavReader, ver: int, catalog: ModuleCatalog) -> dict[str, Any]:
    valid = r.bool32()
    if not valid:
        return {"valid": False}
    d: dict[str, Any] = {
        "valid": True,
        "raw_id": r.i32(),
        "id_index": r.i32(),
        "party_id": r.string(),
        "name": r.string(),
        "flags": r.u64(),
        "menu_id": r.i32(),
        "party_template_id": r.i32(),
        "faction_id": r.i32(),
        "personality": r.i32(),
        "default_behavior": r.i32(),
        "current_behavior": r.i32(),
        "default_behavior_object_id": r.i32(),
        "current_behavior_object_id": r.i32(),
        "initial_position_x": r.f32(),
        "initial_position_y": r.f32(),
        "target_position_x": r.f32(),
        "target_position_y": r.f32(),
        "position_x": r.f32(),
        "position_y": r.f32(),
        "position_z": r.f32(),
    }
    n_stacks = r.i32()
    d["num_stacks"] = n_stacks
    d["stacks"] = [_read_party_stack(r, catalog) for _ in range(n_stacks)]
    d["bearing"] = r.f32()
    d["renamed"] = r.bool8()
    d["extra_text"] = r.string()
    d["morale"] = round(r.f32(), 2)
    d["hunger"] = round(r.f32(), 2)
    r.f32()
    d["patrol_radius"] = r.f32()
    d["initiative"] = r.f32()
    d["helpfulness"] = r.f32()
    d["label_visible"] = r.i32()
    d["bandit_attraction"] = r.f32()
    if 900 <= ver < 1000 or ver >= 1020:
        d["marshall"] = r.i32()
    d["ignore_player_timer"] = r.i64()
    d["banner_map_icon_id"] = r.i32()
    if ver > 1136:
        d["extra_map_icon_id"] = r.i32()
        d["extra_map_icon_up_down_distance"] = r.f32()
        d["extra_map_icon_up_down_frequency"] = r.f32()
        d["extra_map_icon_rotate_frequency"] = r.f32()
        d["extra_map_icon_fade_frequency"] = r.f32()
    d["attached_to_party_id"] = r.i32()
    if ver > 1161:
        r.i32()
    d["is_attached"] = r.bool8()
    n_att = r.i32()
    d["attached_party_ids"] = [r.i32() for _ in range(n_att)]
    n_ps = r.i32()
    d["particle_system_ids"] = [r.i32() for _ in range(n_ps)]
    d["notes"] = [_read_note(r) for _ in range(16)]
    n_slots = r.i32()
    d["num_slots"] = n_slots
    d["slots"] = {f"slot_{i}": r.i64() for i in range(n_slots)}
    d["faction"] = catalog.faction_name(d["faction_id"])
    return d


def _read_player_party_stack_extra(
    r: SavReader, stack_idx: int, main_party: dict | None, catalog: ModuleCatalog
) -> dict[str, Any] | None:
    if not main_party or not main_party.get("valid"):
        return None
    stacks = main_party.get("stacks") or []
    if stack_idx >= len(stacks):
        return None
    tid = stacks[stack_idx]["troop_id"]
    if catalog.troop_is_hero(tid):
        return None
    extra: dict[str, Any] = {
        "experience": round(r.f32(), 2),
        "num_upgradeable": r.i32(),
    }
    if stack_idx < 32:
        extra["troop_dnas"] = [r.i32() for _ in range(32)]
    return extra


def _read_map_event(r: SavReader) -> dict[str, Any]:
    valid = r.bool32()
    if not valid:
        return {"valid": False}
    return {
        "valid": True,
        "id": r.i32(),
        "text": r.string(),
        "type": r.i32(),
        "position_x": r.f32(),
        "position_y": r.f32(),
        "land_position_x": r.f32(),
        "land_position_y": r.f32(),
        "_f1": r.f32(),
        "_f2": r.f32(),
        "attacker_party_id": r.i32(),
        "defender_party_id": r.i32(),
        "battle_simulation_timer": r.i64(),
        "next_battle_simulation": r.f32(),
    }


def _read_item(r: SavReader, catalog: ModuleCatalog) -> dict[str, Any]:
    iid = r.i32()
    flags = r.u32()
    modifier = (flags >> 24) & 0xFF
    hp = flags & 0xFFFF
    return {
        "item_kind_id": iid,
        "item_id": catalog.item_id(iid),
        "item_name": catalog.item_name(iid),
        "hit_points": hp,
        "modifier": modifier,
        "item_flags": flags,
    }


def _read_skills(r: SavReader, catalog: ModuleCatalog) -> dict[str, int]:
    raw = r.read(24)
    values = bitstruct.unpack("u4" * 48, raw)
    return {catalog.skill_name(i): int(v) for i, v in enumerate(values)}


def _read_troop(r: SavReader, idx: int, catalog: ModuleCatalog) -> dict[str, Any]:
    n_slots = r.i32()
    slots = [r.i64() for _ in range(n_slots)]
    attrs = [r.i32() for _ in range(4)]
    profs = [r.f32() for _ in range(7)]
    skills = _read_skills(r, catalog)
    notes = [_read_note(r) for _ in range(16)]
    flags = r.u64()
    d: dict[str, Any] = {
        "index": idx,
        "troop_id": catalog.troop_id(idx),
        "troop_name": catalog.troop_name(idx),
        "num_slots": n_slots,
        "slots": {f"slot_{i}": v for i, v in enumerate(slots)},
        "attributes": {ATTR_NAMES[i]: attrs[i] for i in range(4)},
        "proficiencies": {PROF_NAMES[i]: round(profs[i], 2) for i in range(7)},
        "skills": skills,
        "notes": notes,
        "flags": flags,
        "is_hero": bool(flags & TF_HERO),
        "site_id_and_entry_no": r.i32(),
        "skill_points": r.i32(),
        "attribute_points": r.i32(),
        "proficiency_points": r.i32(),
        "level": r.i32(),
    }
    if d["is_hero"]:
        d["gold"] = r.u32()
        d["experience"] = r.i32()
        d["health"] = round(r.f32(), 2)
        d["faction_id"] = r.i32()
        d["faction"] = catalog.faction_name(d["faction_id"])
        inv = [_read_item(r, catalog) for _ in range(96)]
        eq = [_read_item(r, catalog) for _ in range(10)]
        d["inventory_items"] = [it for it in inv if it["item_kind_id"] >= 0]
        d["equipped_items"] = {
            EQUIP_SLOTS[i]: eq[i] for i in range(10) if eq[i]["item_kind_id"] >= 0
        }
        d["face_keys"] = [r.u64() for _ in range(4)]
        d["renamed"] = r.bool8()
        if d["renamed"]:
            d["custom_name"] = r.string()
            d["custom_name_plural"] = r.string()
    d["class_no"] = r.i32()
    return d


def _read_item_kind(r: SavReader) -> dict[str, Any]:
    n = r.i32()
    return {"num_slots": n, "slots": [r.i64() for _ in range(n)]}
