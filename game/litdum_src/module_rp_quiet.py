# -*- coding: utf-8 -*-
##############################################################################
# module_rp_quiet.py -- dual-client (LitdumSrcA/B) world quieting.
#
# Applied at compile time only when rp_enabled == 1 (LitdumSrcA/B).
# LitdumSrc single-player builds are untouched.
#
# 1) Popups that open while the player is on the map stop simple triggers on
#    that client, so it stops polling the controller and its party freezes on
#    the other screen. Auto-wait runs time fast, so these appeared every few
#    seconds in the 11.12.2026 test. Map-time popups are dropped here.
# 2) Each client simulates its own world. Random war/peace/pact changes made
#    the two screens show different kingdom relations (test: A saw
#    Khergit-Sarranid peace while B saw Vaegir-Nord peace). Since 12.12.2026
#    the world owner (the world host) decides war, peace and treaties; the
#    players take the relations from it (Lua NF table).
##############################################################################

from header_operations import *
from header_common import reg0
from header_rp_slots import slot_center_rp_owner
from module_remote_player import rp_siege_options, rp_siege_outside_ops
from module_rp_slot import rp_enabled

_FLAG_MASK = 0x3FFFFFFF  # strip neg / this_or_next

# Scripts that change kingdom relations: they run on the world owner only
# ($g_rp_world_sim 1), wrapped in a try block so a caller on a follower goes
# on. At game start the flag is still 0, so every instance starts from the
# module_factions relations and the owner's later decisions are sent out.
RP_OWNER_ONLY_SCRIPTS = (
    # Lords held by a player sit in the world owner's main party; whether
    # they escape is rolled there only (12.12.2026).
    "randomly_make_prisoner_heroes_escape_from_party",
    "randomly_start_war_peace_new",
    "diplomacy_start_war_between_kingdoms",
    "diplomacy_start_peace_between_kingdoms",
    "diplomacy_party_attacks_neutral",
    "dplmc_start_alliance_between_kingdoms",
    "dplmc_start_defensive_between_kingdoms",
    "dplmc_start_trade_between_kingdoms",
    "dplmc_start_nonaggression_between_kingdoms",
)

RP_NOOP_SCRIPTS = (
    # Notification menus (truce expired, peace declared, center lost, ...)
    # are queued here and shown from a map trigger.
    "add_notification_menu",
)

# Scripts that run from map triggers and open a dialog_box.
RP_QUIET_SCRIPTS = (
    "quest_check_active_tournaments",  # "A Messenger Arrives"
    "litdum_enemy_warning",            # "ENEMIES ON THE HORIZON!"
)

# Menus that map triggers jump to on their own (not player-initiated).
RP_DROP_MENUS = (
    "mnu_oath_fulfilled",
    "mnu_custom_banner",
    "mnu_invite_player_to_faction",
    "mnu_invite_player_to_faction_without_center",
    "mnu_debug_alert_from_s65",
    "mnu_kingdom_army_quest_report_to_army",
    "mnu_kingdom_army_quest_join_siege_order",
    "mnu_kingdom_army_quest_messenger",
    "mnu_kingdom_army_follow_failed",
    "mnu_upgrade_path",
)

RP_DROP_PRESENTATIONS = (
    "prsnt_budget_report",
)


# 3) World simulation runs on one client only (the NPC owner the server
#    names). On the others these map triggers are switched off at run time
#    by $g_rp_world_sim (Lua sets it: 1 owner, 0 follower), because the
#    follower's map parties are stand-ins driven from the owner's table.
#    Before this the follower kept spawning bandits, farmers and caravans of
#    its own that the replication then had to delete (11.12.2026).
#    Picked by what the trigger does, not by index: anything that touches the
#    player, quests or centers stays on.
RP_WORLD_SCRIPTS = (
    "adjust_sea_travellers",
    "process_sieges",
    "process_village_raids",
    "calculate_troop_ai",
    "process_kingdom_parties_ai",
    "recalculate_ais",
    "refresh_village_defenders",
    "create_village_farmer_party",
    "do_merchant_town_trade",
    "do_party_center_trade",
    "spawn_bandits",
    "litdum_adjust_sea_bandit_parties",
    "dplmc_send_patrol",
    "create_kingdom_party_if_below_limit",
    # castle prosperity from its villages, every game hour: the centers table
    # (NC) carries the owner's value (12.12.2026: follower showed 71, host 64)
    "calculate_castle_prosperities_by_using_its_villages",
)
# 4) Section 2 step 7 (2026-12-12): with a world host always simulating, these
#    run on the followers only to be overwritten by the tables, and some made
#    local world changes no table carried (lord respawns, sieges started,
#    caravan and patrol spawns, lord and garrison recruiting). They mention
#    the player only as a condition ("is the town's lord the player"), so a
#    call to one of these gates the trigger even with player references.
#    S29 hire/reinforce, S43 begin assault, S56 lord respawn, S59 caravans,
#    S124 lord party AI, S127 patrols. Garrisons, owners, prosperity and
#    village states come from the server's centers table (NC).
RP_WORLD_FORCE_SCRIPTS = (
    "hire_men_to_kingdom_hero_party",
    "begin_assault_on_center",
    "create_kingdom_hero_party",
    "cf_select_most_profitable_town_at_peace_with_faction_in_trade_route",
    "npc_decision_checklist_party_ai",
    "dplmc_send_patrol",
)
# Triggers that pick a party of these templates and steer it.
RP_WORLD_TEMPLATES = ("pt_manhunters", "pt_prisoner_train_party", "pt_messenger_party")
# try_for_parties loops over these party types (slot 0) steer map parties:
# 7 patrols, 11 caravans, 12 (patrol-like, 0.5 h), 15 village farmers.
RP_WORLD_PARTY_TYPES = (7, 11, 12, 15)
RP_WORLD_GATE = (eq, "$g_rp_world_sim", 1)
# Player games only: ransom offers for the player's prisoners open a menu,
# which would stall the world owner (12.12.2026).
RP_PLAYER_ONLY_SCRIPTS = ("offer_ransom_amount_to_player_for_prisoners_in_party",)
RP_PLAYER_GATE = (neq, "$g_rp_world_sim", 1)
world_gated = []


def _code(op):
    if isinstance(op, (tuple, list)):
        head = op[0]
    else:
        head = op
    if isinstance(head, int):
        return head & _FLAG_MASK
    return head


def _arg(op, i):
    if isinstance(op, (tuple, list)) and len(op) > i:
        return op[i]
    return None


def _drop(op, map_trigger):
    code = _code(op)
    if code == dialog_box:
        return True
    if code == start_presentation and _arg(op, 1) in RP_DROP_PRESENTATIONS:
        return True
    if code == jump_to_menu and _arg(op, 1) in RP_DROP_MENUS:
        return True
    if map_trigger and code == start_map_conversation:
        return True
    return False


def _calls(block):
    out = set()
    for op in block:
        if _code(op) == call_script:
            out.add(str(_arg(op, 1)).replace("script_", ""))
    return out


def _is_world(block):
    calls = _calls(block)
    if calls & set(RP_WORLD_FORCE_SCRIPTS):
        return True
    if "p_main_party" in repr(block) or "trp_player" in repr(block):
        return False
    if calls & set(RP_WORLD_SCRIPTS):
        return True
    if calls == set(["party_set_ai_state"]):
        return True  # lord AI state loop
    for op in block[:3]:
        if _arg(op, 2) in RP_WORLD_TEMPLATES:
            return True
    if len(block) > 1 and _code(block[0]) == try_for_parties and _code(block[1]) == party_slot_eq \
            and _arg(block[1], 2) == 0 and _arg(block[1], 3) in RP_WORLD_PARTY_TYPES:
        return True
    return False


def quiet_block(block, map_trigger=True):
    return [op for op in block if not _drop(op, map_trigger)]


def apply_scripts(scripts):
    if rp_enabled != 1:
        return 0
    changed = 0
    for i, entry in enumerate(scripts):
        name = entry[0]
        if name in RP_NOOP_SCRIPTS:
            scripts[i] = (name,) + tuple(entry[1:-1]) + ([],)
            changed += 1
        elif name in RP_OWNER_ONLY_SCRIPTS:
            body = [(try_begin), RP_WORLD_GATE] + list(entry[-1]) + [(try_end)]
            scripts[i] = (name,) + tuple(entry[1:-1]) + (body,)
            changed += 1
        elif name in RP_PLAYER_ONLY_SCRIPTS:
            body = [(assign, reg0, 0), (try_begin), RP_PLAYER_GATE] + list(entry[-1]) + [(try_end)]
            scripts[i] = (name,) + tuple(entry[1:-1]) + (body,)
            changed += 1
        elif name in RP_QUIET_SCRIPTS:
            scripts[i] = (name,) + tuple(entry[1:-1]) + (quiet_block(entry[-1], False),)
            changed += 1
        if name == "game_get_party_prisoner_limit":
            # The world owner keeps the lords players took prisoner in its
            # own main party (12.12.2026): no limit there.
            block = list(scripts[i][-1]) + [
                (try_begin),
                RP_WORLD_GATE,
                (set_trigger_result, 1000),
                (try_end),
            ]
            scripts[i] = (name,) + tuple(scripts[i][1:-1]) + (block,)
            changed += 1
        if name == "game_event_simulate_battle":
            # The battle marker's fight is only a map symbol: keep it going
            # (result 0) and skip the casualty simulation.
            block = list(scripts[i][-1])
            head, rest = block[:2], block[2:]
            # The engine also calls this for a party that has just left the
            # map: ask only living ones, the rest of the script ends the fight.
            block = head + [(assign, ":rp_marker", 0)]
            for party in (":var0", ":var1"):
                block += [
                    (try_begin),
                    (ge, party, 0),
                    (party_is_active, party),
                    (party_get_template_id, ":rp_template", party),
                    (eq, ":rp_template", "pt_rp_battle_marker"),
                    (assign, ":rp_marker", 1),
                    (try_end),
                ]
            block += [
                (try_begin),
                (eq, ":rp_marker", 1),
                (set_trigger_result, 0),
                (else_try),
            ] + rest + [(try_end)]
            scripts[i] = (name,) + tuple(scripts[i][1:-1]) + (block,)
            changed += 1
        if name == "process_sieges":
            # The world host's own party stands for the besieging players. It
            # is far away, and siege.py says when their siege is over.
            block = list(scripts[i][-1])
            at = block.index((neg | party_is_active, ":var4"))
            block[at:at] = [(eq, ":var4", "p_main_party"), (else_try)]
            scripts[i] = (name,) + tuple(scripts[i][1:-1]) + (block,)
            changed += 1
        if name == "game_event_party_encounter":
            # Status channel: a town/castle/village menu stops the poll loop,
            # so tell the controller before the menu opens.
            block = list(scripts[i][-1])
            # After its first op, which stores param 1 in $g_encountered_party.
            block.insert(1, (call_script, "script_remote_player_report_encounter",
                             "$g_encountered_party"))
            scripts[i] = (name,) + tuple(scripts[i][1:-1]) + (block,)
            changed += 1
    return changed


def apply_simple_triggers(simple_triggers):
    if rp_enabled != 1:
        return 0
    for i, (interval, block) in enumerate(simple_triggers):
        block = quiet_block(block)
        if _is_world(block):
            block = [RP_WORLD_GATE] + block
            world_gated.append("S%d %s" % (i, sorted(_calls(block))[:2]))
        simple_triggers[i] = (interval, block)
    return len(simple_triggers)


# Encounter menu options whose fight goes to the world owner on a follower
# (option id -> PvE mode). 2 = send troops (decided on the world host).
# 1 = attack (the player fights it on the battle server).
RP_PVE_OPTIONS = {("simple_encounter", "encounter_order_attack"): 2,
                  ("simple_encounter", "encounter_attack"): 1}


# Sieges of the players go through the server (siege.py). The game's own one
# would only happen on this player's screen.
RP_NO_LOCAL_SIEGE = ("dplmc_riot_start_siege", "castle_start_siege", "cheat_castle_start_siege")


def _castle_outside(menu):
    ops = list(menu[4])
    # Another player's town is not entered without a word.
    at = [i for i in range(len(ops) - 2)
          if ops[i] == (party_slot_eq, "$g_encountered_party", 0, 3)
          and ops[i + 1] == (ge, "$g_encountered_party_relation", 0)
          and ops[i + 2] == (jump_to_menu, "mnu_town")]
    assert len(at) == 1, "castle_outside has changed"
    ops.insert(at[0], (neg | party_slot_eq, "$g_encountered_party", slot_center_rp_owner, 3))
    ops += rp_siege_outside_ops
    options = [tuple(o[:1]) + ([(eq, 0, 1)],) + tuple(o[2:]) if o[0] in RP_NO_LOCAL_SIEGE else o for o in menu[5]]
    leave = [o[0] for o in options].index("castle_leave")
    options[leave:leave] = rp_siege_options
    return tuple(menu[:4]) + (ops, options) + tuple(menu[6:])


def _town(menu):
    # Lua compares the garrison before and after (wor_garrison), and asks the
    # server for a tournament together with others (g_rp_arena_town).
    options = []
    for o in menu[5]:
        if o[0] == "castle_station_troops":
            o = tuple(o[:3]) + ([(lua_set_top, 0), (lua_push_int, "$current_town"),
                                 (lua_call, "@wor_garrison", 1)] + list(o[3]),) + tuple(o[4:])
        options.append(o)
        if o[0] == "join_tournament":
            options.append(("rp_join_tournament_together", list(o[1]), "Enter_the_tournament_together_with_other_players.", [
                (assign, "$g_rp_arena_town", "$current_town"),
            ]))
    return tuple(menu[:5]) + (options,) + tuple(menu[6:])


def _camp(menu):
    options = list(menu[5])
    at = [o[0] for o in options].index("resume_travelling")
    options.insert(at, ("rp_camp_kingdom", [], "Your kingdom.", [
        (lua_set_top, 0),
        (lua_call, "@wor_king_open", 0),
        (lua_set_top, 0),
        (jump_to_menu, "mnu_rp_kingdom"),
    ]))
    return tuple(menu[:5]) + (options,) + tuple(menu[6:])


def apply_game_menus(game_menus):
    if rp_enabled != 1:
        return 0
    changed = 0
    for mi, menu in enumerate(game_menus):
        if menu[0] == "castle_outside":
            game_menus[mi] = _castle_outside(menu)
            changed += 1
        elif menu[0] == "town":
            game_menus[mi] = _town(menu)
            changed += 1
        elif menu[0] == "camp":
            game_menus[mi] = _camp(menu)
            changed += 1
    for mi, menu in enumerate(game_menus):
        options = list(menu[5])
        for oi, opt in enumerate(options):
            mode = RP_PVE_OPTIONS.get((menu[0], opt[0]))
            if not mode:
                continue
            cons = [(try_begin),
                    (call_script, "script_cf_remote_player_pve_world_party", "$g_encountered_party"),
                    (call_script, "script_remote_player_pve_request", mode),
                    (else_try)] + list(opt[3]) + [(try_end)]
            options[oi] = tuple(opt[:3]) + (cons,) + tuple(opt[4:])
            changed += 1
        game_menus[mi] = tuple(menu[:5]) + (options,) + tuple(menu[6:])
    return changed


def apply_triggers(triggers):
    if rp_enabled != 1:
        return 0
    for i, trig in enumerate(triggers):
        head = tuple(trig[:3])
        cond = quiet_block(trig[3])
        cons = quiet_block(trig[4])
        if _is_world(list(cond) + list(cons)):
            cond = [RP_WORLD_GATE] + list(cond)
            world_gated.append("T%d %s" % (i, sorted(_calls(list(cond) + list(cons)))[:2]))
        triggers[i] = head + (cond, cons)
    return len(triggers)
