# -*- coding: utf-8 -*-
##############################################################################
# module_remote_player.py  -- Phase 7 (campaign challenge -> WSE2 Native Battle)
#
#
# THIS FILE IS MODULE SYSTEM SOURCE (Python 2.7).
# It is compiled into scripts.txt / menus.txt / simple_triggers.txt.
#
# Phase 4 (untouched) snaps the remote party with party_set_position every poll.
# Phase 5 walks when close, and SNAPS (party_set_position) when first seen or
# when dist > 2000 — pause-resume / lag catch-up so the remote party pops to
# the last server x/y instead of walking across the map.
# Unfocus Pause overlay cannot be cleared from Module System (triggers freeze).
#
# Vanilla CAN: send_message_to_url (HTTP GET), parse pipe-separated integers
# in script_game_receive_url_response, party_set_position, party_set_name,
# party_add_members / party_clear, party_set_icon, party_set_ai_behavior,
# party_set_ai_target_position (ai_bhvr_travel_to_point).
#
# Vanilla CANNOT: HTTP POST, TCP from the executable, two processes sharing
# memory. Each Warband only reports its own p_main_party in the GET path
# and applies the OTHER player's state from the response body.
#
# This module is compiled TWICE:
#   build_a.bat  ->  Modules/RemotePlayerPhase5A  (rp_local_slot = 0)
#   build_b.bat  ->  Modules/RemotePlayerPhase5B  (rp_local_slot = 1)
##############################################################################

from header_common import *
from header_operations import *
from header_parties import *
from header_game_menus import *
from module_constants import *
from header_rp_slots import *
from module_rp_slot import rp_local_slot, rp_enabled
from module_litdum_map_rules import LITDUM_SLOT_SPEED_MULT, LITDUM_PLAYER_SPEED_MULT

rp_msg_color = 0xFF66FFCC

# Simple-trigger ticks the poll loop idles after a reply before asking again.
# This is the whole map-sync latency for the other player, so keep it small; it
# must stay well under rp_poll_timeout_ticks or a slow reply reads as a timeout.
rp_poll_gap_ticks = 4
rp_poll_timeout_ticks = 45

# Drift (fixed-point map units) the other player's party may accumulate before we
# teleport it instead of letting it walk to the last reported spot. Walking keeps
# motion smooth, but a party that is slower than the real player never catches up,
# so the threshold has to be tight enough to feel live.
rp_snap_dist = 2500

# Closed-loop speed for the other player's party (Warband Coop main.lua:3380):
# the further it lags the reported position, the faster it walks.
# percent of base = 100 + lag_units * 300, capped at rp_catchup_max_pct.
# Base is the local player's multiplier so both parties share a pace at rest.
rp_catchup_pct_per_unit = 300

# Presence of the other player (reply int 6, judged by the controller).
rp_presence_live = 0
rp_presence_away = 1
rp_presence_offline = 2
rp_presence_location = 3
rp_presence_battle = 4
# What this client reports (URL segment 6).
rp_report_map = 0
rp_report_location = 3
rp_catchup_max_pct = 350

# Hours a client may lag the world clock before it is jumped forward.
rp_clock_max_lag_hours = 2


remote_player_scripts = [

  ("remote_player_on_game_start",
   [
     (assign, "$g_rp_local_slot", rp_local_slot),
     # $g_rp_other_* describe one other player at a time. Lua keeps a copy of
     # them per player and loads the one a script is called for; between frames
     # they hold the nearest player. $g_rp_other_no = player number + 1.
     (assign, "$g_rp_other_no", 0),
     (assign, "$g_rp_other_party", -1),
     (assign, "$g_rp_battle_marker", -1),
     (assign, "$g_rp_duel_target", 0),
     (assign, "$g_rp_challenger", 0),
     (assign, "$g_rp_help_player", 0),
     (assign, "$g_rp_name_of", 0),
     # What the player chose about another one (menu -> Lua): 1 trade,
     # 2 message, 3 offer or accept an alliance, 4 decline it or take it
     # back, 5 break it, 6 join his battle.
     (assign, "$g_rp_social_action", 0),
     (assign, "$g_rp_social_party", -1),
     # Tavern and tournament (module -> Lua -> server).
     (assign, "$g_rp_hire_town", 0),
     (assign, "$g_rp_hire_count", 0),
     (assign, "$g_rp_hire_cost", 0),
     (assign, "$g_rp_comp_troop", -1),
     (assign, "$g_rp_comp_paid", 0),
     (assign, "$g_rp_tournament_town", 0),
     (assign, "$g_rp_arena_town", 0),
     # A lord this player let out of a prison, and quests put back by Lua.
     (assign, "$g_rp_freed_lord", 0),
     (assign, "$g_rp_freed_at", 0),
     (assign, "$g_rp_quest_no", 0),
     (assign, "$g_rp_quest_giver", -1),
     (assign, "$g_rp_quest_state", 0),
     # A question from another player (Lua -> menu): kind 1 trade, 2 alliance.
     (assign, "$g_rp_offer_open", 0),
     (assign, "$g_rp_offer_kind", 0),
     (assign, "$g_rp_offer_player", 0),
     (assign, "$g_rp_offer_answer", 0),
     (assign, "$g_rp_npc_rep", 0),
     # Inputs that Lua writes before calling the npc_* scripts. They must be
     # assigned somewhere in the module: a global that is only ever read gets
     # compiled as a new, separate variable at every use (seen 11.12.2026).
     (assign, "$g_rp_nq_tpl", -1),
     (assign, "$g_rp_nq_x", 0),
     (assign, "$g_rp_nq_y", 0),
     (assign, "$g_rp_nq_fac", 0),
     (assign, "$g_rp_nq_type", 0),
     (assign, "$g_rp_nq_party", -1),
     # 1 = this client runs the NPC world (owner, or no link); Lua sets 0 on
     # a follower. See module_rp_quiet RP_WORLD_SCRIPTS.
     (assign, "$g_rp_world_sim", 1),
     (assign, "$g_rp_other_spawned", 0),
     (assign, "$g_rp_work_party", -1),
     (assign, "$g_rp_work_slot", 0),
     (assign, "$g_remote_player_party", -1),
     (assign, "$g_remote_player_party_b", -1),
     (assign, "$g_remote_player_spawned", 0),
     (assign, "$g_remote_player_spawned_b", 0),
     (assign, "$g_rp_poll_slot", 0),
     (assign, "$g_remote_player_controller_enabled", 1),
     (assign, "$g_remote_player_url_pending", 0),
     (assign, "$g_remote_player_poll_wait", 0),
     (assign, "$g_remote_player_url_variant", 0),
     (assign, "$g_remote_player_names_tagged", 0),
     (assign, "$g_rp_autostart_done", 0),
     (assign, "$g_remote_player_poll_log", 0),
     (assign, "$g_remote_player_got_reply", 0),
     (assign, "$g_rp_cleanup_done", 0),
     (assign, "$g_rp_session_poll_reset", 0),
     (assign, "$g_rp_other_seen", 0),
     (assign, "$g_rp_other_x", 0),
     (assign, "$g_rp_other_y", 0),
     (assign, "$g_rp_other_n", 0),
     (assign, "$g_rp_walk_set", 0),
     (assign, "$g_rp_walk_tx", 0),
     (assign, "$g_rp_walk_ty", 0),
     (assign, "$g_rp_last_px", 0),
     (assign, "$g_rp_last_py", 0),
     (assign, "$g_rp_lord_cursor", 0),
     (assign, "$g_rp_need_lord_upload", 0),
     (assign, "$g_rp_world_hours", 0),
     (assign, "$g_rp_local_state", rp_report_map),
     (assign, "$g_rp_other_state", rp_presence_live),
     (assign, "$g_rp_other_state_shown", -1),
     (assign, "$g_rp_other_hidden", 0),
     (assign, "$g_rp_need_duel_upload", 0),
     (assign, "$g_rp_duel_inflight", 0),
     (assign, "$g_rp_duel_action", 1),
     (assign, "$g_rp_fight_ui", 0),
     (assign, "$g_rp_lua_armed", 0),
     (assign, "$g_rp_quit_for_battle", 0),
     (assign, "$g_rp_w_tid", 1),
     (assign, "$g_rp_w_x", 0),
     (assign, "$g_rp_w_y", 0),
     (assign, "$g_rp_peace_done", 0),
     (assign, "$g_rp_loot_things", 0),       # set by the Lua, which knows only what is assigned somewhere
     (assign, "$g_rp_help_enemies", 0),
     (assign, "$g_rp_help_seconds", 0),
     (assign, "$g_remote_player_ack_seq", 0),
     (assign, "$g_remote_player_last_ack", 0),
     (assign, "$g_remote_player_ack_seq_b", 0),
     (assign, "$g_remote_player_last_ack_b", 0),
     (try_for_range, ":faction_no", "fac_no_faction", "fac_remote_player"),
       (set_relation, "fac_remote_player", ":faction_no", 100),
       (set_relation, "fac_rp_ally", ":faction_no", 100),
     (try_end),
     (display_log_message, "str_rp_log_init", rp_msg_color),
   ]),

  # The name itself comes from the server (Lua, ME line).
  ("remote_player_apply_local_name",
   [
     (try_begin),
       (party_is_active, "p_main_party"),
       (party_set_extra_text, "p_main_party", "str_rp_tag_player"),
     (try_end),
   ]),

  # In: $g_rp_name_of = player number + 1. Out: s1 = that player's name (its party's name).
  ("remote_player_store_name",
   [
     (assign, ":no", "$g_rp_name_of"),
     (str_store_string, s1, "@Another player"),
     (try_for_parties, ":party_no"),
       (gt, ":no", 0),
       (call_script, "script_cf_party_is_remote_player_entity", ":party_no"),
       (party_slot_eq, ":party_no", slot_party_rp_player, ":no"),
       (str_store_party_name, s1, ":party_no"),
     (try_end),
   ]),

  ("cf_party_is_remote_player_entity",
   [
     (store_script_param_1, ":party_no"),
     (gt, ":party_no", "p_spawn_points_end"),
     (neq, ":party_no", "p_main_party"),
     (party_is_active, ":party_no"),
     (party_get_template_id, ":template", ":party_no"),
     (store_faction_of_party, ":fac", ":party_no"),
     (party_get_slot, ":ptype", ":party_no", slot_party_type),
     (this_or_next|eq, ":template", "pt_remote_player"),
     (this_or_next|eq, ":fac", "fac_remote_player"),
     (eq, ":ptype", spt_remote_player),
   ]),

  ("cf_remote_player_is_active",
   [
     (ge, "$g_rp_other_party", 0),
     (gt, "$g_rp_other_party", "p_spawn_points_end"),
     (party_is_active, "$g_rp_other_party"),
   ]),

  # Spawn-idle only. Do not call this after every poll: hold kills walk.
  ("remote_player_apply_neutral_ai",
   [
     (try_begin),
       (call_script, "script_cf_remote_player_is_active"),
       (le, "$g_rp_battle_marker", 0),
       (party_set_ai_behavior, "$g_rp_other_party", ai_bhvr_hold),
       (party_set_ai_initiative, "$g_rp_other_party", 0),
       (party_set_aggressiveness, "$g_rp_other_party", 0),
       (party_set_flags, "$g_rp_other_party", pf_default_behavior, 0),
     (try_end),
   ]),

  # Second movement method: Native campaign AI walks toward last server coords.
  # Do not reset ai_bhvr_travel_to_point every poll — that restarts the horse.
  ("remote_player_steer_other_to_last",
   [
     (try_begin),
       (call_script, "script_cf_remote_player_is_active"),
       (le, "$g_rp_battle_marker", 0),
       (set_fixed_point_multiplier, 1000),
       (init_position, pos1),
       (position_set_x, pos1, "$g_rp_other_x"),
       (position_set_y, pos1, "$g_rp_other_y"),
       (position_set_z, pos1, 0),
       (assign, "$g_rp_walk_tx", "$g_rp_other_x"),
       (assign, "$g_rp_walk_ty", "$g_rp_other_y"),
       (assign, "$g_rp_walk_set", 1),
       (get_party_ai_behavior, ":bhvr", "$g_rp_other_party"),
       (try_begin),
         (eq, ":bhvr", ai_bhvr_travel_to_point),
         (party_set_ai_target_position, "$g_rp_other_party", pos1),
       (else_try),
         (party_set_ai_behavior, "$g_rp_other_party", ai_bhvr_travel_to_point),
         (party_set_ai_target_position, "$g_rp_other_party", pos1),
         (party_set_flags, "$g_rp_other_party", pf_default_behavior, 0),
         (party_set_ai_initiative, "$g_rp_other_party", 100),
         (party_set_aggressiveness, "$g_rp_other_party", 0),
       (try_end),
     (try_end),
   ]),

  # $g_rp_catchup_dist is fixed-point (1000 = 1 map unit); passed as a global
  # because it is often 0. Writes the multiplier that
  # game_get_party_speed_multiplier reads for the other player's party.
  ("remote_player_set_catchup_speed",
   [
     (assign, ":dist", "$g_rp_catchup_dist"),
     (try_begin),
       # 12.12.2026: Lua steers this pace (speed match on the predicted spot).
       (neq, "$g_rp_lua_speed", 1),
       (call_script, "script_cf_remote_player_is_active"),
       (store_mul, ":pct", ":dist", rp_catchup_pct_per_unit),
       (val_div, ":pct", 1000),
       (val_add, ":pct", 100),
       (val_min, ":pct", rp_catchup_max_pct),
       (store_mul, ":mult", ":pct", LITDUM_PLAYER_SPEED_MULT),
       (val_div, ":mult", 100),
       (party_set_slot, "$g_rp_other_party", LITDUM_SLOT_SPEED_MULT, ":mult"),
     (try_end),
   ]),

  # Pause-resume / lag catch-up: snap to last server coords, then walk from there.
  ("remote_player_catchup_other",
   [
     (try_begin),
       (eq, "$g_rp_other_seen", 1),
       (call_script, "script_cf_remote_player_is_active"),
       (le, "$g_rp_battle_marker", 0),
       (set_fixed_point_multiplier, 1000),
       (init_position, pos1),
       (position_set_x, pos1, "$g_rp_other_x"),
       (position_set_y, pos1, "$g_rp_other_y"),
       (position_set_z, pos1, 0),
       (party_get_position, pos2, "$g_rp_other_party"),
       (get_distance_between_positions, ":dist", pos1, pos2),
       # Every frame, so the pace follows the gap between poll replies too.
       (assign, "$g_rp_catchup_dist", ":dist"),
       (call_script, "script_remote_player_set_catchup_speed"),
       (gt, ":dist", rp_snap_dist),
       (party_set_position, "$g_rp_other_party", pos1),
       (assign, "$g_rp_walk_set", 0),
       (call_script, "script_remote_player_steer_other_to_last"),
     (try_end),
   ]),

  # Face to face they are the enemies they are in the game: without this
  # nobody could attack them, only talk (2.1.2027, seen with the mouse).
  ("remote_player_bandits_are_foes",
   [
     (assign, "$g_rp_peace_done", 0),
     (set_relation, "fac_player_faction", "fac_outlaws", -15),
     (set_relation, "fac_player_faction", "fac_mountain_bandits", -15),
     (set_relation, "fac_player_faction", "fac_forest_bandits", -15),
     (set_relation, "fac_player_faction", "fac_deserters", -10),
     (set_relation, "fac_player_supporters_faction", "fac_outlaws", -5),
   ]),

  # Peace with the bandits while on the map: the server moves them, their
  # copies here must not chase him or run. Renown comes from the server
  # (pstate in map/player.lua).
  ("remote_player_apply_peace",
   [
     (try_begin),
       (party_is_active, "p_main_party"),
       (party_set_bandit_attraction, "p_main_party", 0),
     (try_end),
     (try_begin),
       (call_script, "script_cf_remote_player_is_active"),
       (party_set_bandit_attraction, "$g_rp_other_party", 0),
     (try_end),
     (set_relation, "fac_player_faction", "fac_outlaws", 100),
     (set_relation, "fac_outlaws", "fac_player_faction", 100),
     (set_relation, "fac_player_faction", "fac_mountain_bandits", 100),
     (set_relation, "fac_mountain_bandits", "fac_player_faction", 100),
     (set_relation, "fac_player_faction", "fac_forest_bandits", 100),
     (set_relation, "fac_forest_bandits", "fac_player_faction", 100),
     (set_relation, "fac_player_faction", "fac_deserters", 100),
     (set_relation, "fac_deserters", "fac_player_faction", 100),
     (set_relation, "fac_player_supporters_faction", "fac_outlaws", 100),
     (try_begin),
       (eq, "$g_rp_peace_done", 0),
       (assign, "$g_rp_peace_done", 1),
     (try_end),
   ]),

  # Spawns the OTHER player as a remote party on THIS campaign map.
  # Does not spawn a second copy of the local player.
  ("remote_player_spawn_other",
   [
     (try_begin),
       (eq, "$g_rp_other_spawned", 1),
       (ge, "$g_rp_other_party", 0),
       (gt, "$g_rp_other_party", "p_spawn_points_end"),
       (party_is_active, "$g_rp_other_party"),
       (call_script, "script_remote_player_apply_neutral_ai"),
     (else_try),
       # Reuse a copy left by an earlier spawn or the save instead of adding
       # a second one (cleanup otherwise only runs on the first free map tick).
       (call_script, "script_remote_player_find_other"),
       (eq, "$g_rp_other_spawned", 1),
       (call_script, "script_remote_player_apply_neutral_ai"),
     (else_try),
       (set_spawn_radius, 1),
       (spawn_around_party, "p_main_party", "pt_remote_player"),
       (assign, "$g_rp_other_party", reg0),
       (assign, "$g_rp_other_spawned", 1),
       (assign, "$g_rp_work_party", "$g_rp_other_party"),
       (party_set_faction, "$g_rp_other_party", "fac_remote_player"),
       (party_set_slot, "$g_rp_other_party", slot_party_type, spt_remote_player),
       (party_set_slot, "$g_rp_other_party", slot_party_name_tagged, 1),
       (party_set_extra_text, "$g_rp_other_party", "str_rp_tag_player"),
       (party_set_flags, "$g_rp_other_party", pf_always_visible, 1),
       (party_set_flags, "$g_rp_other_party", pf_default_behavior, 0),
       (party_set_aggressiveness, "$g_rp_other_party", 0),
       (party_set_slot, "$g_rp_other_party", slot_party_rp_player, "$g_rp_other_no"),
       (party_set_slot, "$g_rp_other_party", slot_party_rp_fighting, 0),
       (call_script, "script_remote_player_dress_other"),
       (call_script, "script_remote_player_apply_neutral_ai"),
     (try_end),
   ]),

  # Each player's own horseman and flag. Lua sets the name.
  ("remote_player_dress_other",
   [
     (store_sub, ":n", "$g_rp_other_no", 1),
     (val_clamp, ":n", 0, 8),
     (store_mod, ":look", ":n", 4),
     (try_begin),
       (eq, ":look", 0),
       (party_set_icon, "$g_rp_other_party", "icon_player_horseman"),
     (else_try),
       (eq, ":look", 1),
       (party_set_icon, "$g_rp_other_party", "icon_gray_knight"),
     (else_try),
       (eq, ":look", 2),
       (party_set_icon, "$g_rp_other_party", "icon_vaegir_knight"),
     (else_try),
       (party_set_icon, "$g_rp_other_party", "icon_khergit"),
     (try_end),
     (store_add, ":flag", "icon_banner_01", ":n"),
     (party_set_banner_icon, "$g_rp_other_party", ":flag"),
     # An ally has his own colour.
     (try_begin),
       (party_slot_eq, "$g_rp_other_party", slot_party_rp_ally, rp_ally_allied),
       (party_set_faction, "$g_rp_other_party", "fac_rp_ally"),
     (else_try),
       (party_set_faction, "$g_rp_other_party", "fac_remote_player"),
     (try_end),
   ]),

  # The party that stands for player $g_rp_other_no; a second one is removed.
  ("remote_player_find_other",
   [
     (assign, ":keep", -1),
     (try_begin),
       (ge, "$g_rp_other_party", 0),
       (call_script, "script_cf_party_is_remote_player_entity", "$g_rp_other_party"),
       (party_slot_eq, "$g_rp_other_party", slot_party_rp_player, "$g_rp_other_no"),
       (assign, ":keep", "$g_rp_other_party"),
     (try_end),
     (try_for_parties, ":party_no"),
       (neq, ":party_no", ":keep"),
       (call_script, "script_cf_party_is_remote_player_entity", ":party_no"),
       (party_slot_eq, ":party_no", slot_party_rp_player, "$g_rp_other_no"),
       (try_begin),
         (eq, ":keep", -1),
         (assign, ":keep", ":party_no"),
       (else_try),
         (remove_party, ":party_no"),
       (try_end),
     (try_end),
     (assign, "$g_rp_other_party", ":keep"),
     (try_begin),
       (ge, ":keep", 0),
       (assign, "$g_rp_other_spawned", 1),
     (else_try),
       (assign, "$g_rp_other_spawned", 0),
     (try_end),
   ]),

  # Parties of an older save that belong to no player number.
  ("remote_player_cleanup_extras",
   [
     (assign, ":removed", 0),
     (try_for_parties, ":party_no"),
       (neq, ":party_no", "p_main_party"),
       (call_script, "script_cf_party_is_remote_player_entity", ":party_no"),
       (party_slot_eq, ":party_no", slot_party_rp_player, 0),
       (try_begin),
         (eq, ":party_no", "$g_rp_other_party"),
         (assign, "$g_rp_other_party", -1),
         (assign, "$g_rp_other_spawned", 0),
       (try_end),
       (remove_party, ":party_no"),
       (val_add, ":removed", 1),
     (try_end),
     (try_begin),
       (gt, ":removed", 0),
       (assign, reg1, ":removed"),
       (display_log_message, "str_rp_log_cleanup", rp_msg_color),
     (try_end),
     (call_script, "script_remote_player_hide_map_npcs"),
   ]),

  ("remote_player_hide_map_npcs",
   [
     (assign, ":hidden", 0),
     # 1) Kingdom hero armies (lords) — AI re-enables these; force pf_disabled every pass.
     (try_for_range, ":troop_no", active_npcs_begin, active_npcs_end),
       (eq, "$g_rp_npc_rep", 0),
       (troop_slot_eq, ":troop_no", slot_troop_occupation, slto_kingdom_hero),
       (troop_get_slot, ":party_no", ":troop_no", slot_troop_leaded_party),
       (gt, ":party_no", 0),
       (neq, ":party_no", "p_main_party"),
       (neq, ":party_no", "$g_rp_other_party"),
       (disable_party, ":party_no"),
       (party_set_flags, ":party_no", pf_disabled, 1),
       (party_set_flags, ":party_no", pf_always_visible, 0),
       (party_set_flags, ":party_no", pf_no_label, 1),
       (val_add, ":hidden", 1),
     (try_end),
     # 2) Everything else on the map that is not a center / the two players.
     (try_for_parties, ":party_no"),
       (gt, ":party_no", 0),
       (neq, ":party_no", "p_main_party"),
       (neq, ":party_no", "$g_rp_other_party"),
       (party_get_template_id, ":template", ":party_no"),
       (neq, ":template", "pt_rp_battle_marker"),
       (neg|is_between, ":party_no", "p_town_1", "p_salt_mine"),
       (assign, ":is_rep_lord", 0),
       (try_begin),
         (eq, "$g_rp_npc_rep", 1),
         (this_or_next|party_slot_ge, ":party_no", slot_party_rp_rep, 1),
         (party_slot_eq, ":party_no", slot_party_type, spt_kingdom_hero_party),
         (assign, ":is_rep_lord", 1),
       (try_end),
       (eq, ":is_rep_lord", 0),
       # "neg" in front of call_script does nothing in the engine: compare values.
       (neq, ":template", "pt_remote_player"),
       (neg|party_slot_ge, ":party_no", slot_party_rp_player, 1),
       (disable_party, ":party_no"),
       (party_set_flags, ":party_no", pf_disabled, 1),
       (party_set_flags, ":party_no", pf_always_visible, 0),
       (party_set_flags, ":party_no", pf_no_label, 1),
       (val_add, ":hidden", 1),
     (try_end),
     (try_begin),
       (eq, "$g_rp_npc_hide_logged", 0),
       (gt, ":hidden", 0),
       (assign, "$g_rp_npc_hide_logged", 1),
       (assign, reg1, ":hidden"),
       (display_log_message, "@[WoR] Hidden {reg1} map NPC parties (1v1 mode).", rp_msg_color),
     (try_end),
   ]),

  # Uses $g_rp_other_x / _y / _n. Do not pass 0 as a script argument.
  # Snap on first seen or large desync (pause/lag). Walk when close so the horse animates.
  ("remote_player_apply_other_state",
   [
     (assign, ":here", 0),
     (try_begin),
       (call_script, "script_cf_remote_player_is_active"),
       (assign, ":here", 1),
     (try_end),
     (try_begin),
       (neq, "$g_rp_other_hidden", 1),
       (eq, ":here", 0),
       (call_script, "script_remote_player_spawn_other"),
     (try_end),
     (try_begin),
       (call_script, "script_cf_remote_player_is_active"),
       (le, "$g_rp_battle_marker", 0),
       (set_fixed_point_multiplier, 1000),
       (init_position, pos1),
       (position_set_x, pos1, "$g_rp_other_x"),
       (position_set_y, pos1, "$g_rp_other_y"),
       (position_set_z, pos1, 0),
       (party_get_position, pos2, "$g_rp_other_party"),
       (get_distance_between_positions, ":dist", pos1, pos2),
       (assign, "$g_rp_catchup_dist", ":dist"),
       (call_script, "script_remote_player_set_catchup_speed"),
       # Snap on first seen or large desync; walk when close (smooth map sync).
       (assign, ":do_snap", 0),
       (try_begin),
         (eq, "$g_rp_other_seen", 0),
         (assign, ":do_snap", 1),
       (else_try),
         (gt, ":dist", 12000),
         (assign, ":do_snap", 1),
       (try_end),
       (try_begin),
         (eq, ":do_snap", 1),
         (party_set_position, "$g_rp_other_party", pos1),
       (try_end),
       (call_script, "script_remote_player_steer_other_to_last"),
       (party_get_num_companions, ":cur", "$g_rp_other_party"),
       (try_begin),
         (neq, ":cur", "$g_rp_other_n"),
         (party_clear, "$g_rp_other_party"),
         (party_add_members, "$g_rp_other_party", "trp_remote_player", 1),
         (try_begin),
           (gt, "$g_rp_other_n", 1),
           (store_sub, ":extra", "$g_rp_other_n", 1),
           (party_add_members, "$g_rp_other_party", "trp_swadian_footman", ":extra"),
         (try_end),
       (try_end),
       (try_begin),
         (eq, "$g_rp_other_seen", 0),
         (assign, "$g_rp_other_seen", 1),
       (try_end),
     (try_end),
   ]),

  ("remote_player_apply_map_name_tags",
   [
     (call_script, "script_remote_player_apply_local_name"),
     (try_begin),
       (call_script, "script_cf_remote_player_is_active"),
       (assign, "$g_rp_other_state_shown", -1),
     (try_end),
     (try_for_parties, ":party_no"),
       (neq, ":party_no", "p_main_party"),
       (neq, ":party_no", "$g_rp_other_party"),
       (party_is_active, ":party_no"),
       (party_get_slot, ":already", ":party_no", slot_party_name_tagged),
       (eq, ":already", 0),
       (party_get_slot, ":ptype", ":party_no", slot_party_type),
       (assign, ":tag_kind", 0),
       (try_begin),
         (eq, ":ptype", spt_town),
         (assign, ":tag_kind", 1),
       (else_try),
         (eq, ":ptype", spt_castle),
         (assign, ":tag_kind", 2),
       (else_try),
         (eq, ":ptype", spt_village),
         (assign, ":tag_kind", 3),
       (try_end),
       # A place is named once, in a new world: Native uses the same slot (400) for
       # its tax rate and clears it when the place changes hands.
       (this_or_next|eq, ":tag_kind", 0),
       (eq, "$g_remote_player_names_tagged", 0),
       (str_store_party_name, s1, ":party_no"),
       (try_begin),
         (eq, ":tag_kind", 1),
         (str_store_string, s0, "str_rp_name_town_s1"),
       (else_try),
         (eq, ":tag_kind", 2),
         (str_store_string, s0, "str_rp_name_castle_s1"),
       (else_try),
         (eq, ":tag_kind", 3),
         (str_store_string, s0, "str_rp_name_village_s1"),
       (else_try),
         (str_store_string, s0, "str_rp_name_npc_s1"),
       (try_end),
       (party_set_name, ":party_no", s0),
       (eq, ":tag_kind", 0),
       (party_set_slot, ":party_no", slot_party_name_tagged, 1),
     (try_end),
     (assign, "$g_remote_player_names_tagged", 1),
   ]),

  # GET /warband/poll/{slot}/{x+bias}/{y+bias}/{n}
  # Reports THIS instance's p_main_party. 4 extra segments (Phase 2 used 5).
  ("remote_player_poll_controller",
   [
     (try_begin),
       (eq, "$g_remote_player_controller_enabled", 1),
       (set_fixed_point_multiplier, 1000),
       (party_get_position, pos2, "p_main_party"),
       (position_get_x, ":x", pos2),
       (position_get_y, ":y", pos2),
       (party_get_num_companions, ":n", "p_main_party"),
       (assign, reg1, "$g_rp_local_slot"),
       (store_add, reg2, ":x", 1000000),
       (store_add, reg3, ":y", 1000000),
       (assign, reg4, ":n"),
       # Segment 5: this client's campaign hour. The controller answers with the
       # world hour (latest live client) so a client that sat in a menu catches up.
       (store_current_hours, reg5),
       # Segment 6: what this client is doing. Location is sent once on entry
       # (the location scene stops this loop); every later poll is "on map".
       (assign, reg6, "$g_rp_local_state"),
       (assign, "$g_rp_local_state", rp_report_map),
       # Segment 7: what this client shows of the other player
       # (0 no party, 1 on the map, 2 hidden) so the server log can tell.
       (assign, reg7, 0),
       (try_begin),
         (call_script, "script_cf_remote_player_is_active"),
         (assign, reg7, 1),
         (eq, "$g_rp_other_hidden", 1),
         (assign, reg7, 2),
       (try_end),
       (try_begin),
         (eq, "$g_remote_player_url_variant", 1),
         (str_store_string, s63, "str_rp_poll_url_lan80"),
       (else_try),
         (eq, "$g_remote_player_url_variant", 2),
         (str_store_string, s63, "str_rp_poll_url_lan8080"),
       (else_try),
         (eq, "$g_remote_player_url_variant", 3),
         (str_store_string, s63, "str_rp_poll_url_loopback"),
       (else_try),
         (eq, "$g_remote_player_url_variant", 4),
         (str_store_string, s63, "str_rp_poll_url_short"),
       (else_try),
         (str_store_string, s63, "str_rp_poll_url"),
       (try_end),
       (assign, "$g_remote_player_url_pending", 1),
       (assign, "$g_remote_player_poll_wait", 0),
       (try_begin),
         (eq, "$g_remote_player_poll_log", 1),
         (display_message, "str_rp_log_polling", rp_msg_color),
         (assign, "$g_remote_player_poll_log", 0),
       (try_end),
       (send_message_to_url, s63, 0),
     (try_end),
   ]),

  ("remote_player_on_url_response",
   [
     (store_script_param_1, ":num_integers"),
     (store_script_param_2, ":num_strings"),
     (assign, "$g_remote_player_url_pending", 0),
     # A reply means the challenge reached the controller, so stop retrying it.
     (try_begin),
       (eq, "$g_rp_duel_inflight", 1),
       (assign, "$g_rp_duel_inflight", 0),
       (assign, "$g_rp_need_duel_upload", 0),
     (try_end),
     (assign, ":command", reg0),
     (assign, ":world_hours", reg4),
     (assign, ":other_player", reg6),
     (try_begin),
       (eq, "$g_remote_player_got_reply", 0),
       (assign, "$g_remote_player_got_reply", 1),
       (display_log_message, "str_rp_log_reply_ok", rp_msg_color),
     (try_end),
     (try_begin),
       (gt, ":num_integers", 0),
       (try_begin),
         (this_or_next|eq, ":command", rp_cmd_apply_remote),
         (this_or_next|eq, ":command", rp_cmd_fight_invite),
         (eq, ":command", rp_cmd_fight_ready),
         (ge, ":num_integers", 4),
         # Where the others are comes over the link (Lua, one line a player).
         (val_add, "$g_remote_player_ack_seq", 1),
         (assign, "$g_remote_player_last_ack", ":command"),
       (try_end),
       (try_begin),
         (eq, ":command", rp_cmd_fight_invite),
         (neq, "$g_rp_fight_ui", 1),
         (assign, "$g_rp_fight_ui", 1),
         (assign, "$g_rp_challenger", 0),
         (try_begin),
           (ge, ":num_integers", 7),
           (store_add, "$g_rp_challenger", ":other_player", 1),
         (try_end),
         (jump_to_menu, "mnu_remote_player_fight_invite"),
       (else_try),
         (eq, ":command", rp_cmd_fight_ready),
         (neq, "$g_rp_fight_ui", 2),
         (assign, "$g_rp_fight_ui", 2),
         (call_script, "script_remote_player_arm_battle_connect"),
         # No menu here: a menu stops simple triggers, so the client would stop
         # polling and stay parked after the battle until someone clicks.
         (display_log_message, "str_rp_log_fight_ready", rp_msg_color),
       (try_end),
       # Reply int 5 = world campaign hour (controller: latest live client).
       # The lord channel that used these slots was never applied on B.
       (try_begin),
         (ge, ":num_integers", 5),
         (assign, "$g_rp_world_hours", ":world_hours"),
         (call_script, "script_remote_player_sync_clock"),
       (try_end),
     (try_end),
     (assign, ":unused_strings", ":num_strings"),
     (val_add, ":unused_strings", 0),
   ]),

  # Native shows "Pause" and freezes campaign time while the player party is idle.
  # Only nudge when we have barely moved since last tick, so a real click is not overwritten.
  ("remote_player_keep_clock",
   [
     (try_begin),
       (map_free),
       (set_fixed_point_multiplier, 1000),
       (party_get_position, pos1, "p_main_party"),
       (position_get_x, ":x", pos1),
       (position_get_y, ":y", pos1),
       (store_sub, ":dx", ":x", "$g_rp_last_px"),
       (val_abs, ":dx"),
       (store_sub, ":dy", ":y", "$g_rp_last_py"),
       (val_abs, ":dy"),
       (try_begin),
         (lt, ":dx", 80),
         (lt, ":dy", 80),
         (position_move_y, pos1, 180),
         (party_set_ai_behavior, "p_main_party", ai_bhvr_travel_to_point),
         (party_set_ai_target_position, "p_main_party", pos1),
       (try_end),
       (assign, "$g_rp_last_px", ":x"),
       (assign, "$g_rp_last_py", ":y"),
     (try_end),
   ]),

  # Coop-style status channel: show what the other player is doing, hide the
  # party while the controller says they are offline, snap it back on return.
  # Called from game_event_party_encounter (param 1: encountered party).
  ("remote_player_report_encounter",
   [
     (try_begin),
       (eq, rp_enabled, 1),
       (store_script_param_1, ":party"),
       (is_between, ":party", "p_town_1", "p_salt_mine"),
       (assign, "$g_rp_local_state", rp_report_location),
       (assign, "$g_remote_player_url_pending", 0),
       (call_script, "script_remote_player_poll_controller"),
     (try_end),
   ]),

  # PvE (12.12.2026): on a follower every map party is a stand-in of the
  # world owner's, so a fight against it is decided there (Lua pve). Fails
  # for parties of this player's own game (quest parties, rep slot 3).
  ("cf_remote_player_pve_world_party",
   [
     (eq, rp_enabled, 1),
     (eq, "$g_rp_world_sim", 0),
     (store_script_param_1, ":party"),
     (gt, ":party", "p_spawn_points_end"),
     (this_or_next|party_slot_eq, ":party", slot_party_rp_rep, 1),
     (party_slot_eq, ":party", slot_party_type, spt_kingdom_hero_party),
   ]),

  # Quests that need a war, an army or a throne of the player's own world:
  # not offered while the world is shared (dev/docs/QUESTS.md).
  ("cf_remote_player_quest_open",
   [
     (store_script_param_1, ":quest"),
     (neq, ":quest", "qst_incriminate_loyal_commander"),
     (neq, ":quest", "qst_persuade_lords_to_make_peace"),
     (neq, ":quest", "qst_rebel_against_kingdom"),
     (neq, ":quest", "qst_retaliate_for_border_incident"),
     (neq, ":quest", "qst_raid_caravan_to_start_war"),
     (neq, ":quest", "qst_cause_provocation"),
     (neg|is_between, ":quest", "qst_follow_army", "qst_rescue_lord_by_replace"),
     (neg|is_between, ":quest", "qst_freelancer_enlisted", "qst_active_tournament"),
   ]),

  # In: $g_rp_quest_no / _giver / _state (1 open, 2 done, 3 failed, 4 over),
  # the quest's slots; the text comes from Lua.
  ("remote_player_quest_restore",
   [
     (lua_set_top, 0),
     (lua_call, "@wor_quest_text", 0),
     (lua_to_str, s2, 1),
     (lua_set_top, 0),
     (call_script, "script_start_quest", "$g_rp_quest_no", "$g_rp_quest_giver"),
     (try_begin),
       (eq, "$g_rp_quest_state", 2),
       (call_script, "script_succeed_quest", "$g_rp_quest_no"),
     (else_try),
       (eq, "$g_rp_quest_state", 3),
       (call_script, "script_fail_quest", "$g_rp_quest_no"),
     (else_try),
       (eq, "$g_rp_quest_state", 4),
       (call_script, "script_conclude_quest", "$g_rp_quest_no"),
     (try_end),
   ]),

  # In: param 1 = mode (2 send troops). Lua picks it up on the map.
  ("remote_player_pve_request",
   [
     (store_script_param_1, ":mode"),
     (assign, "$g_rp_pve_party", "$g_encountered_party"),
     (assign, "$g_rp_pve_mode", ":mode"),
     (change_screen_return),
   ]),

  # In: 1 a town or castle, 2 the number of the player who owns it: his flag.
  ("remote_player_land_flag",
   [
     (store_script_param_1, ":center"),
     (store_script_param_2, ":n"),
     (val_clamp, ":n", 0, 151),             # icon_banner_01 to 151, in the order of the banner window
     (store_add, ":flag", "icon_banner_01", ":n"),
     (party_set_banner_icon, ":center", ":flag"),
   ]),

  # Coop main.lua:4717 (ghost_lutar): the other player's party "fights" a
  # one-man marker party so the engine draws its map battle symbol. The fight
  # is never simulated (module_rp_quiet patches game_event_simulate_battle).
  ("remote_player_battle_marker_on",
   [
     (try_begin),
       (le, "$g_rp_battle_marker", 0),
       (call_script, "script_cf_remote_player_is_active"),
       (set_spawn_radius, 0),
       (spawn_around_party, "$g_rp_other_party", "pt_rp_battle_marker"),
       (assign, "$g_rp_battle_marker", reg0),
       (party_set_faction, "$g_rp_battle_marker", "fac_rp_battle"),
       (set_relation, "fac_rp_battle", "fac_remote_player", -100),
       (set_relation, "fac_rp_battle", "fac_rp_ally", -100),
       (set_relation, "fac_rp_battle", "fac_player_faction", 0),
       (set_relation, "fac_rp_battle", "fac_player_supporters_faction", 0),
       (party_set_slot, "$g_rp_battle_marker", slot_party_name_tagged, 1),
       (party_set_flags, "$g_rp_battle_marker", pf_always_visible, 1),
       (party_set_ai_behavior, "$g_rp_battle_marker", ai_bhvr_hold),
       (party_set_ai_initiative, "$g_rp_battle_marker", 0),
       # Not 0: a party with no aggressiveness counts as a civilian, and the
       # other player's party carries pf_dont_attack_civilians.
       (party_set_aggressiveness, "$g_rp_battle_marker", 8),
       (party_set_flags, "$g_rp_other_party", pf_dont_attack_civilians, 0),
       (set_fixed_point_multiplier, 1000),
       (party_get_position, pos1, "$g_rp_other_party"),
       (position_move_x, pos1, 50),
       (party_set_position, "$g_rp_battle_marker", pos1),
       (party_set_ai_initiative, "$g_rp_other_party", 100),
       (party_set_aggressiveness, "$g_rp_other_party", 15),
       (party_set_ai_behavior, "$g_rp_other_party", ai_bhvr_attack_party),
       (party_set_ai_object, "$g_rp_other_party", "$g_rp_battle_marker"),
       (party_set_flags, "$g_rp_other_party", pf_default_behavior, 1),
       (party_set_slot, "$g_rp_other_party", slot_party_rp_fighting, 1),
       (assign, "$g_rp_walk_set", 0),
     (try_end),
   ]),

  # Leave the engine battle before removing the marker: a party removed while
  # still in a battle leaves an orphan battle behind (coop main.lua:1023).
  ("remote_player_battle_marker_off",
   [
     (try_begin),
       (gt, "$g_rp_battle_marker", 0),
       (try_begin),
         (call_script, "script_cf_remote_player_is_active"),
         (party_set_slot, "$g_rp_other_party", slot_party_rp_fighting, 0),
         (party_leave_cur_battle, "$g_rp_other_party"),
         (party_set_ai_object, "$g_rp_other_party", -1),
         (party_set_ai_behavior, "$g_rp_other_party", ai_bhvr_hold),
         (party_set_ai_initiative, "$g_rp_other_party", 0),
         (party_set_aggressiveness, "$g_rp_other_party", 0),
         (party_set_flags, "$g_rp_other_party", pf_default_behavior, 0),
         (party_set_flags, "$g_rp_other_party", pf_dont_attack_civilians, 1),
       (try_end),
       (try_begin),
         (party_is_active, "$g_rp_battle_marker"),
         (party_leave_cur_battle, "$g_rp_battle_marker"),
         (remove_party, "$g_rp_battle_marker"),
       (try_end),
       (assign, "$g_rp_battle_marker", -1),
       # Snap to the live position on the next apply instead of walking.
       (assign, "$g_rp_other_seen", 0),
     (try_end),
   ]),

  # NPC replication (lords). Lua walks the lords by leader troop id; these are
  # the numbers it needs, so they stay defined in one place (the module).
  ("remote_player_npc_consts",
   [
     (assign, reg0, active_npcs_begin),
     (assign, reg1, active_npcs_end),
     (assign, reg2, slot_troop_occupation),
     (assign, reg3, slto_kingdom_hero),
     (assign, reg4, slot_troop_leaded_party),
     (assign, reg5, "p_town_1"),
     (assign, reg6, "p_salt_mine"),
     (assign, reg7, "p_spawn_points_end"),
     (assign, reg8, "pt_remote_player"),
     (assign, reg9, "pt_rp_battle_marker"),
     (assign, reg10, slot_party_rp_rep),
     (assign, reg11, slot_party_type),
     (assign, reg12, spt_kingdom_hero_party),
     (assign, reg13, spt_remote_player),
     (assign, reg14, "p_castle_1"),
     (assign, reg15, "pt_steppe_bandits"),
     (assign, reg16, "pt_sea_raiders_ships"),
   ]),

  # In: $g_rp_nq_party. A party made for this player in a dialog or menu
  # (quest targets): stays local, visible, and is not removed as a leftover.
  ("remote_player_npc_keep_party",
   [
     (try_begin),
       (gt, "$g_rp_nq_party", "p_spawn_points_end"),
       (party_set_slot, "$g_rp_nq_party", slot_party_rp_rep, 3),
       (party_set_flags, "$g_rp_nq_party", pf_disabled, 0),
       (party_set_flags, "$g_rp_nq_party", pf_no_label, 0),
       (enable_party, "$g_rp_nq_party"),
     (try_end),
   ]),

  # Follower: a stand-in for one of the owner's map parties (caravan, bandit,
  # ...). In: $g_rp_nq_tpl / _x / _y / _fac / _type. Out: reg0 = party, or -1.
  # Spawned at a town, not at the player: spawning around a camped party fails.
  ("remote_player_npc_proxy_spawn",
   [
     (assign, ":new", -1),
     (try_begin),
       (ge, "$g_rp_nq_tpl", 0),
       (set_spawn_radius, 0),
       (spawn_around_party, "p_town_1", "$g_rp_nq_tpl"),
       (assign, ":new", reg0),
       (gt, ":new", "p_spawn_points_end"),
       (set_fixed_point_multiplier, 1000),
       (init_position, pos1),
       (position_set_x, pos1, "$g_rp_nq_x"),
       (position_set_y, pos1, "$g_rp_nq_y"),
       (position_set_z, pos1, 0),
       (party_set_position, ":new", pos1),
       (party_set_faction, ":new", "$g_rp_nq_fac"),
       (party_set_slot, ":new", slot_party_type, "$g_rp_nq_type"),
       (party_set_slot, ":new", slot_party_rp_rep, 1),
       (party_set_slot, ":new", slot_party_name_tagged, 1),
       (party_set_ai_initiative, ":new", 0),
       (party_set_ai_behavior, ":new", ai_bhvr_hold),
     (try_end),
     (assign, reg0, ":new"),
   ]),

  # In: $g_rp_nq_party. Out of any engine battle first (coop main.lua:1023).
  ("remote_player_npc_proxy_remove",
   [
     (try_begin),
       (gt, "$g_rp_nq_party", "p_spawn_points_end"),
       (party_is_active, "$g_rp_nq_party"),
       (party_slot_eq, "$g_rp_nq_party", slot_party_rp_rep, 1),
       (party_get_battle_opponent, ":opp", "$g_rp_nq_party"),
       (party_leave_cur_battle, "$g_rp_nq_party"),
       (try_begin),
         (ge, ":opp", 0),
         (party_leave_cur_battle, ":opp"),
       (try_end),
       (party_detach, "$g_rp_nq_party"),
       (remove_party, "$g_rp_nq_party"),
     (try_end),
   ]),

  # In: $g_rp_nq_party. A party this client's own game spawned and the owner
  # does not have. Removed, not disabled: a disabled party reads inactive, so
  # the 24-hour village trigger made a second farmer party for every village
  # after a takeover (109 extra parties, 11.12.2026), and a disabled caravan
  # would still be counted against its kingdom's caravan limit.
  ("remote_player_npc_drop_party",
   [
     (try_begin),
       (gt, "$g_rp_nq_party", "p_spawn_points_end"),
       # No party_is_active test: the parties hide_map_npcs disabled at start
       # read inactive and would stay forever.
       (neg|party_slot_eq, "$g_rp_nq_party", slot_party_rp_rep, 1),
       (party_get_battle_opponent, ":opp", "$g_rp_nq_party"),
       (party_leave_cur_battle, "$g_rp_nq_party"),
       (try_begin),
         (ge, ":opp", 0),
         (party_leave_cur_battle, ":opp"),
       (try_end),
       (party_detach, "$g_rp_nq_party"),
       (remove_party, "$g_rp_nq_party"),
     (try_end),
   ]),

  # In: $g_rp_nq_party. Owner: this party is simulated here and published.
  ("remote_player_npc_show_party",
   [
     (try_begin),
       (gt, "$g_rp_nq_party", "p_spawn_points_end"),
       (party_set_slot, "$g_rp_nq_party", slot_party_rp_rep, 1),
       (party_set_flags, "$g_rp_nq_party", pf_disabled, 0),
       (party_set_flags, "$g_rp_nq_party", pf_no_label, 0),
       (enable_party, "$g_rp_nq_party"),
     (try_end),
   ]),

  # Lords are hidden in the 1v1 build; replication shows them again.
  ("remote_player_npc_rep_enable",
   [
     (assign, "$g_rp_npc_rep", 1),
     (assign, ":shown", 0),
     (try_for_range, ":troop_no", active_npcs_begin, active_npcs_end),
       (troop_slot_eq, ":troop_no", slot_troop_occupation, slto_kingdom_hero),
       (troop_get_slot, ":party_no", ":troop_no", slot_troop_leaded_party),
       (gt, ":party_no", 0),
       # No party_is_active test: a disabled party reads as inactive.
       (party_set_flags, ":party_no", pf_disabled, 0),
       (party_set_flags, ":party_no", pf_no_label, 0),
       (enable_party, ":party_no"),
       (val_add, ":shown", 1),
     (try_end),
     (assign, reg0, ":shown"),
   ]),

  # Called from Lua when Ctrl+Space (time acceleration) is held on the map.
  # A menu stops the world, so the fast clock cannot run (coop main.lua:3237).
  ("remote_player_block_speedup",
   [
     (jump_to_menu, "mnu_remote_player_no_speedup"),
   ]),

  ("remote_player_apply_other_presence",
   [
     (try_begin),
       # Offline: hide the party but keep it, so it comes back without a
       # respawn (spawn_around_party fails while the local party is camped).
       (eq, "$g_rp_other_state", rp_presence_offline),
       (neq, "$g_rp_other_hidden", 1),
       (assign, "$g_rp_other_hidden", 1),
       (call_script, "script_remote_player_find_other"),
       (try_begin),
         (call_script, "script_cf_remote_player_is_active"),
         (disable_party, "$g_rp_other_party"),
         (party_set_flags, "$g_rp_other_party", pf_always_visible, 0),
         (party_set_flags, "$g_rp_other_party", pf_disabled, 1),
       (try_end),
     (else_try),
       (neq, "$g_rp_other_state", rp_presence_offline),
       (eq, "$g_rp_other_hidden", 1),
       (assign, "$g_rp_other_hidden", 0),
       # The next apply snaps it to the live position instead of walking.
       (assign, "$g_rp_other_seen", 0),
       (try_begin),
         (call_script, "script_cf_remote_player_is_active"),
         (party_set_flags, "$g_rp_other_party", pf_disabled, 0),
         (party_set_flags, "$g_rp_other_party", pf_always_visible, 1),
         (enable_party, "$g_rp_other_party"),
       (try_end),
       (assign, "$g_rp_other_state_shown", -1),
     (try_end),
     # Battle: the engine's own map battle symbol next to the party.
     (try_begin),
       (eq, "$g_rp_other_state", rp_presence_battle),
       (neq, "$g_rp_other_hidden", 1),
       (call_script, "script_remote_player_battle_marker_on"),
     (else_try),
       (gt, "$g_rp_battle_marker", 0),
       (call_script, "script_remote_player_battle_marker_off"),
     (try_end),
     (try_begin),
       (call_script, "script_cf_remote_player_is_active"),
       (neq, "$g_rp_other_state", "$g_rp_other_state_shown"),
       (assign, "$g_rp_other_state_shown", "$g_rp_other_state"),
       (try_begin),
         (eq, "$g_rp_other_state", rp_presence_away),
         (party_set_extra_text, "$g_rp_other_party", "@(away)"),
       (else_try),
         (eq, "$g_rp_other_state", rp_presence_location),
         (party_set_extra_text, "$g_rp_other_party", "@(in a location)"),
       (else_try),
         (eq, "$g_rp_other_state", rp_presence_battle),
         (party_set_extra_text, "$g_rp_other_party", "@(in battle)"),
       (else_try),
         (party_slot_eq, "$g_rp_other_party", slot_party_rp_ally, rp_ally_allied),
         (party_set_extra_text, "$g_rp_other_party", "@(Ally)"),
       (else_try),
         (party_set_extra_text, "$g_rp_other_party", "str_rp_tag_player"),
       (try_end),
     (try_end),
   ]),

  # Jump this client's clock forward when it fell behind the world clock (menus,
  # popups and battles stop campaign time on one client only). Never goes back.
  ("remote_player_sync_clock",
   [
     (try_begin),
       (gt, "$g_rp_world_hours", 0),
       (store_current_hours, ":local"),
       (store_sub, ":behind", "$g_rp_world_hours", ":local"),
       (ge, ":behind", rp_clock_max_lag_hours),
       (store_mul, ":ticks", "$g_rp_world_hours", 100000),
       (set_campaign_time, ":ticks"),
       (assign, reg1, ":behind"),
       (display_log_message, "@[WoR] Clock synced +{reg1}h to world time.", rp_msg_color),
     (try_end),
   ]),

  ("remote_player_skip_to_map",
   [
     (troop_set_type, "trp_player", 0),
     (assign, "$character_gender", 0),
     (assign, "$background_type", cb_noble),
     (assign, "$current_town", "p_town_6"),
     (assign, "$g_starting_town", "p_town_6"),
     (assign, "$g_journey_string", "str_journey_to_praven"),
     (assign, "$current_startup_quest_phase", 0),
     (assign, "$g_killed_first_bandit", 1),
     (call_script, "script_player_arrived"),
     (assign, "$g_litdum_pending_map_place", 1),
     (try_begin),
       (party_is_active, "p_main_party"),
       (party_relocate_near_party, "p_main_party", "p_town_6", 2),
       (party_set_morale, "p_main_party", 100),
       (call_script, "script_remote_player_apply_local_name"),
       (assign, "$g_litdum_pending_map_place", 0),
     (try_end),
     (troop_add_item, "trp_player", "itm_saddle_horse", 0),
     (troop_add_item, "trp_player", "itm_sword_medieval_a", 0),
     (troop_add_gold, "trp_player", 400),
     (troop_equip_items, "trp_player"),
     (call_script, "script_remote_player_apply_peace"),
     (lua_set_top, 0),
     (lua_call, "@poc_apply_character", 0),
     (troop_set_attribute_points, "trp_player", 0),
     (troop_set_skill_points, "trp_player", 0),
     (troop_set_proficiency_points, "trp_player", 0),
     (allow_ironman, 0),
   ]),

  ("remote_player_apply_one_lord",
   [
     # 1v1 dual-client: do not pull kingdom lords onto the shared map.
   ]),

  # Same URL length as poll (lord vs poll). Only Player A uploads. Do not pass 0 as a call_script arg.
  ("remote_player_poll_one_lord",
   [
     (try_begin),
       (eq, "$g_rp_local_slot", 0),
       (eq, "$g_remote_player_controller_enabled", 1),
       (assign, ":picked", -1),
       (assign, ":party", -1),
       (assign, ":i", 0),
       (try_for_range, ":troop", active_npcs_begin, active_npcs_end),
         (eq, ":picked", -1),
         (troop_slot_eq, ":troop", slot_troop_occupation, slto_kingdom_hero),
         (troop_get_slot, ":p", ":troop", slot_troop_leaded_party),
         (gt, ":p", 0),
         (party_is_active, ":p"),
         (try_begin),
           (eq, ":i", "$g_rp_lord_cursor"),
           (assign, ":picked", ":troop"),
           (assign, ":party", ":p"),
         (else_try),
           (val_add, ":i", 1),
         (try_end),
       (try_end),
       (try_begin),
         (eq, ":picked", -1),
         (assign, "$g_rp_lord_cursor", 0),
       (else_try),
         (val_add, "$g_rp_lord_cursor", 1),
         (set_fixed_point_multiplier, 1000),
         (party_get_position, pos2, ":party"),
         (position_get_x, ":x", pos2),
         (position_get_y, ":y", pos2),
         (assign, reg1, "$g_rp_local_slot"),
         (store_add, reg2, ":picked", 1000000),
         (store_add, reg3, ":x", 1000000),
         (store_add, reg4, ":y", 1000000),
         (str_store_string, s63, "str_rp_lord_url"),
         (assign, "$g_remote_player_url_pending", 1),
         (assign, "$g_remote_player_poll_wait", 0),
         (send_message_to_url, s63, 0),
       (try_end),
     (try_end),
   ]),

  # Same URL length as poll (duel vs poll). action+bias in reg2. Do not pass 0 as a call_script arg.
  ("remote_player_poll_duel",
   [
     (try_begin),
       (eq, "$g_remote_player_controller_enabled", 1),
       (party_get_num_companions, ":n", "p_main_party"),
       (assign, reg1, "$g_rp_local_slot"),
       (store_add, reg2, "$g_rp_duel_action", 1000000),
       (store_add, reg3, ":n", 1000000),
       # Who is challenged: player number + 1, 0 = the nearest one.
       (store_add, reg4, "$g_rp_duel_target", 1000000),
       (store_current_hours, reg5),
       (assign, reg6, rp_report_map),
       (assign, reg7, 0),
       # Follow whichever host/port the poll loop proved reachable. A fixed URL
       # here meant a challenge was dropped without a trace whenever the primary
       # port was blocked, even though polling had already failed over.
       (try_begin),
         (eq, "$g_remote_player_url_variant", 1),
         (str_store_string, s63, "str_rp_duel_url_lan80"),
       (else_try),
         (eq, "$g_remote_player_url_variant", 2),
         (str_store_string, s63, "str_rp_duel_url_lan8080"),
       (else_try),
         (eq, "$g_remote_player_url_variant", 3),
         (str_store_string, s63, "str_rp_duel_url_loopback"),
       (else_try),
         (eq, "$g_remote_player_url_variant", 4),
         (str_store_string, s63, "str_rp_duel_url_short"),
       (else_try),
         (str_store_string, s63, "str_rp_duel_url"),
       (try_end),
       (assign, "$g_remote_player_url_pending", 1),
       (assign, "$g_remote_player_poll_wait", 0),
       (assign, "$g_rp_duel_inflight", 1),
         (send_message_to_url, s63, 0),
       # need_duel_upload stays set until a reply lands, so a challenge lost to
       # a dead port is retried on the next variant instead of vanishing.
     (try_end),
   ]),

  ("remote_player_arm_battle_connect",
   [
     (try_begin),
       (eq, "$g_rp_lua_armed", 0),
       (assign, "$g_rp_lua_armed", 1),
       (try_begin),
         (lua_set_top, 0),
         (lua_call, "@poc_arm_connect", 0),
       (try_end),
       (display_log_message, "str_rp_log_battle_connect", rp_msg_color),
     (try_end),
   ]),
]


remote_player_simple_triggers = [

  (0,
   [
     (eq, rp_enabled, 1),
     (map_free),
     (try_begin),
       (eq, "$g_rp_cleanup_done", 0),
       (assign, "$g_rp_cleanup_done", 1),
       (call_script, "script_remote_player_cleanup_extras"),
     (try_end),
     (try_begin),
       (eq, "$g_remote_player_names_tagged", 0),
       (call_script, "script_remote_player_apply_map_name_tags"),
     (try_end),
     (try_begin),
       (eq, "$g_rp_session_poll_reset", 0),
       (assign, "$g_rp_session_poll_reset", 1),
       (assign, "$g_remote_player_got_reply", 0),
       (assign, "$g_remote_player_url_pending", 0),
       (assign, "$g_remote_player_controller_enabled", 1),
       (assign, "$g_remote_player_poll_wait", 0),
       (assign, "$g_remote_player_poll_log", 1),
       (call_script, "script_remote_player_poll_controller"),
     (try_end),
   ]),

  (0,
   [
     (eq, rp_enabled, 1),
     (try_begin),
       (eq, "$g_rp_session_poll_reset", 0),
       (assign, "$g_rp_session_poll_reset", 1),
       (assign, "$g_remote_player_got_reply", 0),
       (assign, "$g_remote_player_url_pending", 0),
       (assign, "$g_remote_player_controller_enabled", 1),
       (assign, "$g_remote_player_poll_wait", 0),
       (call_script, "script_remote_player_poll_controller"),
     (try_end),
     (try_begin),
       (eq, "$g_remote_player_got_reply", 0),
       (assign, "$g_remote_player_controller_enabled", 1),
     (try_end),
     (try_begin),
       (eq, "$g_remote_player_controller_enabled", 1),
       (val_add, "$g_remote_player_poll_wait", 1),
       (try_begin),
         (eq, "$g_remote_player_url_pending", 1),
         (gt, "$g_remote_player_poll_wait", rp_poll_timeout_ticks),
         (assign, "$g_remote_player_url_pending", 0),
         (assign, "$g_remote_player_poll_wait", 0),
         (val_add, "$g_remote_player_url_variant", 1),
         (try_begin),
           (gt, "$g_remote_player_url_variant", 4),
           (assign, "$g_remote_player_url_variant", 0),
         (try_end),
         # Drop the in-flight marker but keep need_duel_upload set: the next
         # pass resends the challenge on the variant we just rotated to.
         (assign, "$g_rp_duel_inflight", 0),
       (else_try),
         (eq, "$g_remote_player_url_pending", 0),
         (eq, "$g_rp_need_duel_upload", 1),
         (call_script, "script_remote_player_poll_duel"),
       (else_try),
         (eq, "$g_remote_player_url_pending", 0),
         (eq, "$g_rp_need_lord_upload", 1),
         (eq, "$g_rp_local_slot", 0),
         (assign, "$g_rp_need_lord_upload", 0),
         (call_script, "script_remote_player_poll_one_lord"),
       (else_try),
         (eq, "$g_remote_player_url_pending", 0),
         (gt, "$g_remote_player_poll_wait", rp_poll_gap_ticks),
         (assign, "$g_remote_player_poll_wait", 0),
         (call_script, "script_remote_player_poll_controller"),
       (try_end),
     (try_end),
   ]),

  (0,
   [
     (eq, rp_enabled, 1),
     (call_script, "script_remote_player_keep_clock"),
     (try_begin),
       (eq, "$g_rp_help_open", 1),
       (assign, "$g_rp_help_open", 2),
       (jump_to_menu, "mnu_remote_player_help_invite"),
     (else_try),
       (eq, "$g_rp_offer_open", 1),
       (eq, "$g_rp_help_open", 0),
       (assign, "$g_rp_offer_open", 2),
       (jump_to_menu, "mnu_remote_player_offer"),
     (else_try),
       (gt, "$g_rp_loot_things", 0),
       (eq, "$g_rp_help_open", 0),
       (eq, "$g_rp_offer_open", 0),
       (jump_to_menu, "mnu_rp_loot"),
     (try_end),
   ]),

  (1,
   [
     (eq, rp_enabled, 1),
     (map_free),
     (call_script, "script_remote_player_apply_map_name_tags"),
   ]),

  (0,
   [
     (eq, rp_enabled, 1),
     # No map_free: auto-wait keeps the player camped (map_free false) and
     # lords/bandits showed up on the map then (11.12.2026 test).
     (party_is_active, "p_main_party"),
     (party_set_bandit_attraction, "p_main_party", 0),
     (try_begin),
       (eq, "$g_rp_peace_done", 0),             # back from an encounter
       (call_script, "script_remote_player_apply_peace"),
     (try_end),
     # Every map tick — vanilla AI re-enables lords; we re-disable after it.
     (call_script, "script_remote_player_hide_map_npcs"),
   ]),
]


def _siege_act(act):
    """1 start, 2 join the camp, 3 help the defenders, 4 leave (Lua wor_siege)."""
    return [
        (assign, "$g_rp_siege_center", "$g_encountered_party"),
        (assign, "$g_rp_siege_act", act),
        (change_screen_return),
    ]


_siege_fit = [
    (call_script, "script_party_count_fit_for_battle", "p_main_party"),
    (gt, reg0, 5),
]

# In menu castle_outside instead of the game's own siege (module_rp_quiet).
rp_siege_outside_ops = [
    (try_begin),
      (party_slot_ge, "$g_encountered_party", slot_center_rp_owner, 2),
      (party_get_slot, ":rp_owner", "$g_encountered_party", slot_center_rp_whose),
      (str_store_string, s11, "@ It belongs to another player."),
      (gt, ":rp_owner", 0),
      (party_is_active, ":rp_owner"),
      (str_store_party_name, s9, ":rp_owner"),
      (str_store_string, s11, "@ It belongs to {s9}."),
    (try_end),
    (try_begin),
      (party_slot_ge, "$g_encountered_party", slot_center_rp_siege, 3),
      (jump_to_menu, "mnu_rp_siege_camp"),
    (else_try),
      (party_slot_ge, "$g_encountered_party", slot_center_rp_siege, 1),
      (str_store_string, s4, "@It is under siege."),
    (try_end),
]

rp_siege_options = [
    ("rp_siege_start", [
        (party_slot_eq, "$g_encountered_party", slot_center_rp_siege, 0),
        (neg|party_slot_eq, "$g_encountered_party", slot_center_rp_owner, 1),
        (neg|party_slot_eq, "$g_encountered_party", slot_center_rp_owner, 2),
        (this_or_next|eq, "$players_kingdom", 0),
        (neq, "$players_kingdom", "$g_encountered_party_faction"),
      ] + _siege_fit, "Lay siege to it.", _siege_act(1)),
    ("rp_siege_join", [
        (party_slot_eq, "$g_encountered_party", slot_center_rp_siege, 2),
      ] + _siege_fit, "Join your ally's siege camp.", _siege_act(2)),
    ("rp_siege_defend", [
        (party_slot_eq, "$g_encountered_party", slot_center_rp_siege, 1),
      ] + _siege_fit, "Go in and help the defenders.", _siege_act(3)),
    ("rp_town_enter", [
        (party_slot_eq, "$g_encountered_party", slot_party_type, spt_town),
        (party_slot_eq, "$g_encountered_party", slot_center_rp_owner, 3),
        (party_slot_eq, "$g_encountered_party", slot_center_rp_siege, 0),
      ], "Enter the town.", [(jump_to_menu, "mnu_town")]),
]


# Places the players walk around in together: a server of its own runs them
# (server/towns), without the people of the game's own scene. The Lua asks for
# one, by the scene in this slot of the town; the game goes back to the map.
def _shared_place(kind, slot):
    return [
        (party_get_slot, ":rp_scene", "$current_town", slot),
        (lua_set_top, 0),
        (lua_push_int, ":rp_scene"),
        (lua_call, "@request_location_scene_" + kind, 1),
        (lua_set_top, 0),
        (change_screen_return),
    ]


# In the menus town (also a castle's) and village.
rp_town_together = ("rp_walk_together", [
        (party_slot_eq, "$current_town", slot_center_attacked, 0),
        (eq, "$entry_to_town_forbidden", 0),
        (eq, "$sneaked_into_town", 0),
    ], "Walk around together with the other players.", [(jump_to_menu, "mnu_rp_shared_places")])
rp_village_together = ("rp_walk_together", [
        (neg|party_slot_eq, "$current_town", slot_village_state, 2),
        (neg|party_slot_eq, "$current_town", slot_village_state, 1),
        (neg|party_slot_ge, "$current_town", slot_village_infested, 1),
    ], "Walk around together with the other players.", _shared_place("village", 10))


# The kingdom menu: text and rows come from Lua (wor_king), which also does
# what a row says. A row that opens another page keeps the menu open.
RP_KING_ROWS = 10


def _king_rows():
    ops = []
    for i in range(RP_KING_ROWS):
        ops += [(lua_set_top, 0), (lua_push_int, i), (lua_call, "@wor_king_row", 1), (lua_to_str, 41 + i, 1)]
    return ops + [(lua_set_top, 0)]


remote_player_menus = [

  ("rp_kingdom", mnf_scale_picture,
   "{s1}",
   "none",
   [
     (assign, "$g_rp_king_rows", 0),
     (lua_set_top, 0),
     (lua_call, "@wor_king_text", 0),
     (lua_to_str, s1, 1),
   ] + _king_rows() + [
     (set_background_mesh, "mesh_pic_castle1"),
   ],
   [("rp_king_%d" % i, [(gt, "$g_rp_king_rows", i)], "{s%d}" % (41 + i),
     [
       (assign, "$g_rp_king_stay", 0),
       (lua_set_top, 0),
       (lua_push_int, i),
       (lua_call, "@wor_king_pick", 1),
       (lua_set_top, 0),
       (try_begin),
         (eq, "$g_rp_king_stay", 1),
         (jump_to_menu, "mnu_rp_kingdom"),
       (else_try),
         (eq, "$g_rp_king_banner", 1),
         (assign, "$g_rp_king_banner", 0),
         (assign, "$g_presentation_page_no", 0),
         (jump_to_menu, "mnu_auto_return"),
         (start_presentation, "prsnt_banner_selection"),
       (else_try),
         (change_screen_return),
       (try_end),
     ]) for i in range(RP_KING_ROWS)]),

  ("rp_shared_places", mnf_scale_picture,
   "Here you meet the other players who are in {s1} now. You see the people of the place too, but to talk to them you take the other ways into it.",
   "none",
   [
     (str_store_party_name, s1, "$current_town"),
     (call_script, "script_set_town_picture"),
   ],
   [
     ("rp_shared_streets", [(party_slot_eq, "$current_town", slot_party_type, spt_town)], "The streets.",
      _shared_place("town_center", 10)),
     ("rp_shared_tavern", [(party_slot_eq, "$current_town", slot_party_type, spt_town)], "The tavern.",
      _shared_place("tavern", 13)),
     ("rp_shared_arena", [(party_slot_eq, "$current_town", slot_party_type, spt_town)], "The arena.",
      _shared_place("arena", 16)),
     ("rp_shared_yard", [(party_slot_eq, "$current_town", slot_party_type, spt_castle)], "The courtyard.",
      _shared_place("town_center", 10)),
     ("rp_shared_hall", [], "The lord's hall.", _shared_place("keep", 11)),
     ("rp_shared_back", [], "Go back.", [(jump_to_menu, "mnu_town")]),
   ]),

  # A siege this player is part of. The text comes from Lua.
  ("rp_siege_camp", mnf_scale_picture,
   "{s1}",
   "none",
   [
     (lua_set_top, 0),
     (lua_push_int, "$g_encountered_party"),
     (lua_call, "@wor_siege_text", 1),
     (lua_to_str, s1, 1),
     (lua_set_top, 0),
     (set_background_mesh, "mesh_pic_siege_sighted"),
     (store_current_hours, "$g_rp_siege_hour_next"),
     (val_add, "$g_rp_siege_hour_next", 1),
   ],
   [
     ("rp_siege_lead", [
        (party_slot_eq, "$g_encountered_party", slot_center_rp_siege, 3),
        (neg|party_slot_ge, "$g_encountered_party", slot_center_rp_ready, "$g_rp_siege_hour_next"),
        (neg|troop_is_wounded, "trp_player"),
      ] + _siege_fit, "Lead your soldiers in an assault.",
      [(call_script, "script_remote_player_pve_request", 1)]),
     ("rp_siege_send", [
        (party_slot_eq, "$g_encountered_party", slot_center_rp_siege, 3),
        (neg|party_slot_ge, "$g_encountered_party", slot_center_rp_ready, "$g_rp_siege_hour_next"),
      ] + _siege_fit, "Order your soldiers to attack while you stay back.",
      [(call_script, "script_remote_player_pve_request", 2)]),
     ("rp_siege_wait", [], "Go back to the map and wait.", [(change_screen_return)]),
     ("rp_siege_leave", [], "Leave the siege.", _siege_act(4)),
   ]),

  ("remote_player_encounter", 0,
   "You have encountered another player: {s1}.{s2}",
   "none",
   [
     (set_background_mesh, "mesh_pic_soldier_world_map"),
     (str_store_party_name, s1, "$g_encountered_party"),
     (party_get_slot, "$g_rp_duel_target", "$g_encountered_party", slot_party_rp_player),
     (assign, "$g_rp_fight_ui", 0),
     (str_clear, s2),
     (try_begin),
       (party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_allied),
       (str_store_string, s2, "@^You are allies."),
     (else_try),
       (party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_asked),
       (str_store_string, s2, "@^{s1} offers you an alliance."),
     (else_try),
       (party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_offered),
       (str_store_string, s2, "@^You offered an alliance and wait for the answer."),
     (try_end),
   ],
   [
     ("rp_enc_trade", [], "Trade.",
      [
        (assign, "$g_rp_social_action", 1),
        (assign, "$g_rp_social_party", "$g_encountered_party"),
        (leave_encounter),
        (change_screen_return),
      ]),
     ("rp_enc_message", [], "Send a message.",
      [
        (assign, "$g_rp_social_action", 2),
        (assign, "$g_rp_social_party", "$g_encountered_party"),
        (leave_encounter),
        (change_screen_return),
      ]),
     ("rp_enc_ally", [(neg|party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_offered), (neg|party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_asked), (neg|party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_allied)], "Offer an alliance.",
      [
        (assign, "$g_rp_social_action", 3),
        (assign, "$g_rp_social_party", "$g_encountered_party"),
        (leave_encounter),
        (change_screen_return),
      ]),
     ("rp_enc_ally_yes", [(party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_asked)], "Accept the alliance.",
      [
        (assign, "$g_rp_social_action", 3),
        (assign, "$g_rp_social_party", "$g_encountered_party"),
        (leave_encounter),
        (change_screen_return),
      ]),
     ("rp_enc_ally_no", [(party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_asked)], "Decline the alliance.",
      [
        (assign, "$g_rp_social_action", 4),
        (assign, "$g_rp_social_party", "$g_encountered_party"),
        (leave_encounter),
        (change_screen_return),
      ]),
     ("rp_enc_ally_back", [(party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_offered)], "Take the alliance offer back.",
      [
        (assign, "$g_rp_social_action", 4),
        (assign, "$g_rp_social_party", "$g_encountered_party"),
        (leave_encounter),
        (change_screen_return),
      ]),
     ("rp_enc_ally_break", [(party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_allied)], "Break the alliance.",
      [
        (assign, "$g_rp_social_action", 5),
        (assign, "$g_rp_social_party", "$g_encountered_party"),
        (leave_encounter),
        (change_screen_return),
      ]),
     ("rp_enc_fight", [(neg|party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_allied)], "Challenge to battle.",
      [
        (assign, "$g_rp_duel_action", 1),
        (assign, "$g_rp_need_duel_upload", 1),
        (assign, "$g_rp_fight_ui", 0),
        (assign, "$g_rp_lua_armed", 0),
        # Send here instead of waiting for the poll loop: a menu stops the
        # simple triggers, so a challenge that is only queued would not go out.
        (call_script, "script_remote_player_poll_duel"),
        (display_log_message, "str_rp_log_fight_sent", rp_msg_color),
        (leave_encounter),
        # Map return so defender can still poll and get invite UI.
        (change_screen_return),
      ]),
     ("rp_enc_leave", [], "Leave.",
      [
        (leave_encounter),
        (change_screen_return),
      ]),
   ]),

  ("remote_player_fight_wait", 0,
   "Challenge sent.^Waiting for the other player to Accept.^Controller should show BATTLE pending, then accepted.",
   "none",
   [],
   [
     ("rp_wait_cancel", [], "Cancel challenge.",
      [
        (assign, "$g_rp_duel_action", 3),
        (assign, "$g_rp_need_duel_upload", 1),
        (assign, "$g_rp_fight_ui", 0),
        (assign, "$g_rp_lua_armed", 0),
        (call_script, "script_remote_player_poll_duel"),
        (display_log_message, "str_rp_log_fight_decline", rp_msg_color),
        (change_screen_return),
      ]),
     ("rp_wait_map", [], "Return to map (keep waiting).",
      [
        (change_screen_return),
      ]),
   ]),

  ("remote_player_fight_invite", 0,
   "{s1} has challenged you to battle.",
   "none",
   [
     (assign, "$g_rp_name_of", "$g_rp_challenger"),
     (call_script, "script_remote_player_store_name"),
   ],
   [
     ("rp_inv_accept", [], "Accept",
      [
        (assign, "$g_rp_duel_action", 2),
        (assign, "$g_rp_need_duel_upload", 1),
        (assign, "$g_rp_fight_ui", 0),
        (call_script, "script_remote_player_poll_duel"),
        (display_log_message, "str_rp_log_fight_accept", rp_msg_color),
        # Back to the map so polling continues; the battle bridge hides this
        # window while the battle client runs.
        (change_screen_return),
      ]),
     ("rp_inv_decline", [], "Decline",
      [
        (assign, "$g_rp_duel_action", 3),
        (assign, "$g_rp_need_duel_upload", 1),
        (assign, "$g_rp_fight_ui", 0),
        (assign, "$g_rp_lua_armed", 0),
        (call_script, "script_remote_player_poll_duel"),
        (display_log_message, "str_rp_log_fight_decline", rp_msg_color),
        (change_screen_return),
      ]),
   ]),

  ("remote_player_no_speedup", 0,
   "Time acceleration (Ctrl+Space) is disabled in multiplayer.^All players share one clock.",
   "none",
   [],
   [
     ("rp_nospeed_continue", [], "Continue.",
      [
        (change_screen_return),
      ]),
   ]),

  ("remote_player_in_battle", 0,
   "{s1} is in a battle.",
   "none",
   [
     (str_store_string, s1, "@This player"),
     (try_begin),
       (party_get_template_id, ":template", "$g_encountered_party"),
       (eq, ":template", "pt_remote_player"),
       (str_store_party_name, s1, "$g_encountered_party"),
     (try_end),
   ],
   [
     ("rp_inbattle_join", [(party_slot_eq, "$g_encountered_party", slot_party_rp_ally, rp_ally_allied)],
      "Join the battle on your ally's side.",
      [
        (assign, "$g_rp_social_action", 6),
        (assign, "$g_rp_social_party", "$g_encountered_party"),
        (leave_encounter),
        (change_screen_return),
      ]),
     ("rp_inbattle_leave", [], "Leave.",
      [
        (leave_encounter),
        (change_screen_return),
      ]),
   ]),

  ("remote_player_fight_ready", 0,
   "Battle accepted.^The battle is starting.^Stay here. Campaign hides, then returns after the fight.",
   "none",
   [],
   [
     ("rp_ready_map", [], "Return to map.",
      [
        (change_screen_return),
      ]),
   ]),

  # Another player offers a trade or an alliance. The Lua sends the answer and
  # closes this menu when the offer ends.
  ("remote_player_offer", 0,
   "{s1} {s2}",
   "none",
   [
     (set_background_mesh, "mesh_pic_messenger"),
     (assign, "$g_rp_name_of", "$g_rp_offer_player"),
     (call_script, "script_remote_player_store_name"),
     (try_begin),
       (eq, "$g_rp_offer_kind", 1),
       (str_store_string, s2, "@wants to trade with you."),
     (else_try),
       (str_store_string, s2, "@offers you an alliance.^Allies see each other in their own colour, can join each other's battles and cannot attack each other. After an alliance ends, neither can attack for one game day."),
     (try_end),
   ],
   [
     ("rp_offer_yes", [], "Accept.",
      [
        (assign, "$g_rp_offer_open", 0),
        (assign, "$g_rp_offer_answer", 1),
        (change_screen_return),
      ]),
     ("rp_offer_no", [], "Decline.",
      [
        (assign, "$g_rp_offer_open", 0),
        (assign, "$g_rp_offer_answer", 2),
        (change_screen_return),
      ]),
   ]),

  # Joint battle: the other player attacks a world party close by. The Lua
  # sends the answer and closes this menu when the server's time is up.
  ("remote_player_help_invite", 0,
   "{s1} is attacking an enemy party of {reg1} soldiers close to you and asks for your help.^You would fight on the same side, each commanding your own troops, and share the loot by the soldiers you bring.^The battle starts in {reg2} seconds, with or without you.",
   "none",
   [
     (assign, "$g_rp_name_of", "$g_rp_help_player"),
     (call_script, "script_remote_player_store_name"),
     (assign, reg1, "$g_rp_help_enemies"),
     (assign, reg2, "$g_rp_help_seconds"),
   ],
   [
     ("rp_help_join", [], "Join the battle.",
      [
        (assign, "$g_rp_help_open", 0),
        (assign, "$g_rp_help_answer", 1),
        (change_screen_return),
      ]),
     ("rp_help_stay", [], "Stay out of it.",
      [
        (assign, "$g_rp_help_open", 0),
        (assign, "$g_rp_help_answer", 2),
        (change_screen_return),
      ]),
   ]),

  # After a battle won on a battle server: what the enemy left, in the game's own
  # window for it. Lua keeps the things until he looks (wor_loot).
  ("rp_loot", mnf_scale_picture,
   "The field is yours. Your men have gathered what the enemy left behind ({reg1} {reg2?things:thing}). Take what you want: the rest stays here.",
   "none",
   [
     (assign, reg1, "$g_rp_loot_things"),
     (store_sub, reg2, reg1, 1),
     (set_background_mesh, "mesh_pic_victory"),
   ],
   [
     ("rp_loot_look", [], "Look through the loot.",
      [
        (lua_set_top, 0),
        (lua_call, "@wor_loot", 0),
        (lua_set_top, 0),
        (jump_to_menu, "mnu_rp_loot_end"),
        (change_screen_loot, "trp_temp_troop"),
      ]),
     ("rp_loot_leave", [], "Leave it all behind.",
      [
        (lua_set_top, 0),
        (lua_call, "@wor_loot", 0),
        (lua_set_top, 0),
        (troop_clear_inventory, "trp_temp_troop"),
        (change_screen_map),
      ]),
   ]),

  # Straight to the map: "return" goes back to another menu if one is waiting, and that to this one.
  ("rp_loot_end", 0, "{!}The loot window has been closed.", "none", [(change_screen_map)], []),
]
