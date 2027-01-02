# PausePoC on LitdumSrc only. Does not touch Native PausePoC / Phase 7 A/B.
# Auto Camp/Wait at time_speed 1 while idle on the campaign map.
# Litdum Camp wait is still 5x elsewhere; this PoC uses 1. Do not use 0.
# Click-to-move cancels wait via vanilla $g_camp_mode + map_free.

from header_common import *
from header_operations import *
from header_parties import *
from header_game_menus import *
from header_item_modifiers import *
from header_presentations import *
from header_triggers import *
from header_troops import *
from header_skills import *
from module_constants import *
from module_rp_slot import rp_enabled

PAUSE_POC_WAIT_HOURS = 24 * 365
PAUSE_POC_TIME_SPEED = 1
PAUSE_POC_STILL_FRAMES = 1
PAUSE_POC_MOVE_GRACE = 24
# Litdum decompiled constants have no pis_*; Native values: 0 normal, 1 camp, 2 ship.
pis_camping = 1


pause_poc_simple_triggers = [
  (0,
   [
     (map_free),
     (eq, "$g_player_is_captive", 0),
     (le, "$auto_besiege_town", 0),
     (le, "$auto_enter_town", 0),
     (le, "$auto_menu", 0),
     (le, "$g_player_raiding_village", 0),
     (eq, "$g_infinite_camping", 0),
     (try_begin),
       (gt, "$g_pause_poc_grace", 0),
       (val_sub, "$g_pause_poc_grace", 1),
     (try_end),
     (set_fixed_point_multiplier, 1000),
     (party_get_position, pos1, "p_main_party"),
     (position_get_x, ":x", pos1),
     (position_get_y, ":y", pos1),
     (try_begin),
       (this_or_next|neq, ":x", "$g_pause_poc_last_x"),
       (neq, ":y", "$g_pause_poc_last_y"),
       (assign, "$g_pause_poc_last_x", ":x"),
       (assign, "$g_pause_poc_last_y", ":y"),
       (assign, "$g_pause_poc_still", 0),
       (assign, "$g_pause_poc_armed", 1),
     (else_try),
       (eq, "$g_pause_poc_waiting", 0),
       (eq, "$g_pause_poc_grace", 0),
       (val_add, "$g_pause_poc_still", 1),
       (ge, "$g_pause_poc_still", PAUSE_POC_STILL_FRAMES),
       (rest_for_hours_interactive, PAUSE_POC_WAIT_HOURS, PAUSE_POC_TIME_SPEED, 1),
       (assign, "$g_pause_poc_waiting", 1),
       (assign, "$g_camp_mode", 1),
       (assign, "$g_infinite_camping", 0),
       (assign, "$g_player_icon_state", pis_camping),
     (try_end),
    ]),
]


# Training-field mercenary stall. Join cost is Litdum script_game_get_join_cost.
# call_script never gets a 0 argument (troop 0 is the player).
pause_poc_scripts = [
  ("training_field_hire",
   [
     (store_script_param_1, ":troop_no"),
     (store_script_param_2, ":count"),
     (try_begin),
       (gt, ":troop_no", 0),
       (gt, ":count", 0),
       (call_script, "script_game_get_join_cost", ":troop_no"),
       (assign, ":unit_cost", reg0),
       (store_mul, ":total", ":unit_cost", ":count"),
       (store_troop_gold, ":gold", "trp_player"),
       (party_get_free_companions_capacity, ":room", "p_main_party"),
       (try_begin),
         (lt, ":room", ":count"),
         (display_message, "@Your party has no room for more soldiers."),
       (else_try),
         (lt, ":gold", ":total"),
         (display_message, "@You do not have enough denars."),
       (else_try),
         (troop_remove_gold, "trp_player", ":total"),
         (party_add_members, "p_main_party", ":troop_no", ":count"),
         (assign, reg6, ":count"),
         (assign, reg7, ":total"),
         (str_store_troop_name_by_count, s1, ":troop_no", ":count"),
         (display_message, "@Hired {reg6} {s1} for {reg7} denars."),
         (play_sound, "snd_money_paid"),
       (try_end),
     (try_end),
   ]),

  # Launcher HARITAYA CIK: skip Litdum recruitment wizard, land near Praven.
  # No HTTP / remote party. lua_call arg 0 is lua argc, not call_script.
  ("litdum_skip_to_map",
   [
     (troop_set_type, "trp_player", 0),
     (assign, "$character_gender", 0),
     (assign, "$background_type", 1),
     (assign, "$current_town", "p_town_6"),
     (assign, "$g_starting_town", "p_town_6"),
     (assign, "$g_journey_string", "str_journey_to_praven"),
     (assign, "$current_startup_quest_phase", 0),
     (assign, "$g_killed_first_bandit", 1),
     (call_script, "script_player_arrived"),
     # p_main_party is ID 0; may be inactive until change_screen_map.
     (assign, "$g_litdum_pending_map_place", 1),
     (try_begin),
       (party_is_active, "p_main_party"),
       (party_relocate_near_party, "p_main_party", "p_town_6", 2),
       (party_set_morale, "p_main_party", 100),
       (assign, "$g_litdum_pending_map_place", 0),
     (try_end),
     (troop_add_item, "trp_player", "itm_saddle_horse", imod_plain),
     (troop_add_item, "trp_player", "itm_sword_medieval_a", imod_plain),
     (troop_add_gold, "trp_player", 400),
     (troop_equip_items, "trp_player"),
     (try_begin),
       (lua_set_top, 0),
       (lua_call, "@poc_apply_character", 0),
     (try_end),
     # Finish character creation leftovers (points alone do not clear ironman).
     (troop_set_attribute_points, "trp_player", 0),
     (troop_set_skill_points, "trp_player", 0),
     (troop_set_proficiency_points, "trp_player", 0),
     (allow_ironman, 0),
     (call_script, "script_remote_player_on_game_start"),
     (try_begin),
       (eq, rp_enabled, 1),
       (call_script, "script_remote_player_apply_peace"),
     (try_end),
   ]),

  # Engine Character button. Intro once, then normal sheet (skill/attr spend).
  # Result 1 = hijack; 0 = engine character UI (same pattern as Viking Conquest).
  ("game_character_screen_requested",
   [
     (allow_ironman, 0),
     (try_begin),
       (eq, "$g_litdum_char_intro_done", 0),
       (assign, "$g_litdum_char_intro_done", 1),
       (set_trigger_result, 1),
       (start_presentation, "prsnt_litdum_character_sheet"),
     (else_try),
       (set_trigger_result, 0),
     (try_end),
   ]),

  # Seamless Location MP: push scene id to Lua, leave map menu (no SP mission).
  ("location_mp_enter_scene",
   [
     (store_script_param_1, ":scene"),
     # Tell the controller before the scene takes over (it stops our poll loop),
     # so the other player sees "(in a location)" instead of a frozen party.
     (try_begin),
       (eq, rp_enabled, 1),
       (assign, "$g_rp_local_state", 3),
       (call_script, "script_remote_player_poll_controller"),
     (try_end),
     (try_begin),
       (gt, ":scene", 0),
       (lua_set_top, 0),
       (lua_push_int, ":scene"),
       (lua_call, "@request_location_scene_id", 1),
     (try_end),
     (leave_encounter),
     (change_screen_return),
   ]),
]


pause_poc_menus = [
  ("training_ground_hire", 0,
   "Veterans at this field will take your coin and join the ranks.^Denars: {reg1}^Free space in your party: {reg2}.",
   "none",
   [
     (store_troop_gold, reg1, "trp_player"),
     (party_get_free_companions_capacity, reg2, "p_main_party"),
     (set_background_mesh, "mesh_pic_recruits"),
   ],
   [
     ("tf_pick_watchman", [], "Watchman.",
      [
        (assign, "$temp", "trp_watchman"),
        (jump_to_menu, "mnu_training_ground_hire_amount"),
      ]),
     ("tf_pick_caravan_guard", [], "Caravan guard.",
      [
        (assign, "$temp", "trp_caravan_guard"),
        (jump_to_menu, "mnu_training_ground_hire_amount"),
      ]),
     ("tf_pick_merc_sword", [], "Mercenary swordsman.",
      [
        (assign, "$temp", "trp_mercenary_swordsman"),
        (jump_to_menu, "mnu_training_ground_hire_amount"),
      ]),
     ("tf_pick_merc_xbow", [], "Mercenary crossbowman.",
      [
        (assign, "$temp", "trp_mercenary_crossbowman"),
        (jump_to_menu, "mnu_training_ground_hire_amount"),
      ]),
     ("tf_pick_merc_horse", [], "Mercenary horseman.",
      [
        (assign, "$temp", "trp_mercenary_horseman"),
        (jump_to_menu, "mnu_training_ground_hire_amount"),
      ]),
     ("tf_hire_back", [], "Go back.",
      [
        (jump_to_menu, "mnu_training_ground"),
      ]),
   ]),

  ("training_ground_hire_amount", 0,
   "{s1} will join for {reg3} denars each.^Denars: {reg1}^Free space: {reg2}.",
   "none",
   [
     (try_begin),
       (le, "$temp", 0),
       (assign, "$temp", "trp_watchman"),
     (try_end),
     (str_store_troop_name, s1, "$temp"),
     (call_script, "script_game_get_join_cost", "$temp"),
     (assign, reg3, reg0),
     (store_mul, reg4, reg3, 5),
     (store_mul, reg5, reg3, 10),
     (store_troop_gold, reg1, "trp_player"),
     (party_get_free_companions_capacity, reg2, "p_main_party"),
     (set_background_mesh, "mesh_pic_recruits"),
   ],
   [
     ("tf_hire_one", [], "Hire 1 ({reg3} denars).",
      [
        (call_script, "script_training_field_hire", "$temp", 1),
        (jump_to_menu, "mnu_training_ground_hire_amount"),
      ]),
     ("tf_hire_five", [], "Hire 5 ({reg4} denars).",
      [
        (call_script, "script_training_field_hire", "$temp", 5),
        (jump_to_menu, "mnu_training_ground_hire_amount"),
      ]),
     ("tf_hire_ten", [], "Hire 10 ({reg5} denars).",
      [
        (call_script, "script_training_field_hire", "$temp", 10),
        (jump_to_menu, "mnu_training_ground_hire_amount"),
      ]),
     ("tf_hire_amount_back", [], "Choose another troop.",
      [
        (jump_to_menu, "mnu_training_ground_hire"),
      ]),
   ]),
]


# WSE2 engine-mapped ticker on the main menu. Writes lua/menu_ready.txt.
# Does not connect. prsnt_game_start is a reserved engine name.
pause_poc_presentations = [
  ("game_start", prsntf_read_only|prsntf_manual_end_only, 0, [
    (ti_on_presentation_load, [
      (presentation_set_duration, 999999),
    ]),
    (ti_on_presentation_run, [
      (lua_set_top, 0),
      (lua_call, "@poc_connect", 0),
    ]),
  ]),

  # The engine runs this one under its own Esc menu: the picture and the board
  # behind the buttons (game/esc_menu.py, wor_esc_menu in map/panel.lua).
  ("game_escape", prsntf_read_only|prsntf_manual_end_only, 0, [
    (ti_on_presentation_load, [
      (presentation_set_duration, 999999),
      (lua_set_top, 0),
      (lua_call, "@wor_esc_menu", 0),
    ]),
    (ti_on_presentation_run, [
      (lua_set_top, 0),
      (lua_call, "@wor_esc_frame", 0),
    ]),
  ]),

  # Replaces engine Character / ironman sheet after litdum_skip_to_map.
  ("litdum_character_sheet", prsntf_manual_end_only, mesh_load_window, [
    (ti_on_presentation_load, [
      (presentation_set_duration, 999999),
      (set_fixed_point_multiplier, 1000),
      (str_store_troop_name, s1, "trp_player"),
      (store_character_level, reg1, "trp_player"),
      (store_attribute_level, reg2, "trp_player", ca_strength),
      (store_attribute_level, reg3, "trp_player", ca_agility),
      (store_attribute_level, reg4, "trp_player", ca_intelligence),
      (store_attribute_level, reg5, "trp_player", ca_charisma),
      (store_troop_gold, reg6, "trp_player"),
      (store_skill_level, reg7, skl_ironflesh, "trp_player"),
      (store_skill_level, reg8, skl_power_strike, "trp_player"),
      (store_skill_level, reg9, skl_weapon_master, "trp_player"),
      (store_skill_level, reg10, skl_riding, "trp_player"),
      (store_skill_level, reg11, skl_athletics, "trp_player"),
      (store_skill_level, reg12, skl_leadership, "trp_player"),
      (store_skill_level, reg13, skl_inventory_management, "trp_player"),
      (store_skill_level, reg14, skl_trade, "trp_player"),
      (store_proficiency_level, reg15, "trp_player", wpt_one_handed_weapon),
      (store_proficiency_level, reg16, "trp_player", wpt_two_handed_weapon),
      (store_proficiency_level, reg17, "trp_player", wpt_polearm),
      (store_proficiency_level, reg18, "trp_player", wpt_archery),
      (create_text_overlay, reg0, "@{s1}", tf_center_justify),
      (overlay_set_color, reg0, 0),
      (position_set_x, pos1, 500),
      (position_set_y, pos1, 680),
      (overlay_set_position, reg0, pos1),
      (position_set_x, pos1, 1400),
      (position_set_y, pos1, 1400),
      (overlay_set_size, reg0, pos1),
      (create_text_overlay, reg0, "@Level {reg1}    Gold {reg6}", tf_center_justify),
      (overlay_set_color, reg0, 0),
      (position_set_x, pos1, 500),
      (position_set_y, pos1, 630),
      (overlay_set_position, reg0, pos1),
      (create_text_overlay, reg0, "@STR {reg2}   AGI {reg3}   INT {reg4}   CHA {reg5}", tf_center_justify),
      (overlay_set_color, reg0, 0),
      (position_set_x, pos1, 500),
      (position_set_y, pos1, 560),
      (overlay_set_position, reg0, pos1),
      (create_text_overlay, reg0, "@Ironflesh {reg7}  Power Strike {reg8}  Weapon Master {reg9}^Riding {reg10}  Athletics {reg11}  Leadership {reg12}^Inventory {reg13}  Trade {reg14}", tf_center_justify),
      (overlay_set_color, reg0, 0),
      (position_set_x, pos1, 500),
      (position_set_y, pos1, 430),
      (overlay_set_position, reg0, pos1),
      (create_text_overlay, reg0, "@1H {reg15}  2H {reg16}  Polearm {reg17}  Archery {reg18}", tf_center_justify),
      (overlay_set_color, reg0, 0),
      (position_set_x, pos1, 500),
      (position_set_y, pos1, 320),
      (overlay_set_position, reg0, pos1),
      (create_text_overlay, reg0, "@This summary shows once. Next Character opens the normal sheet for leveling.", tf_center_justify),
      (overlay_set_color, reg0, 0),
      (position_set_x, pos1, 500),
      (position_set_y, pos1, 220),
      (overlay_set_position, reg0, pos1),
      (create_game_button_overlay, "$g_litdum_char_sheet_done", "@Done"),
      (position_set_x, pos1, 500),
      (position_set_y, pos1, 80),
      (overlay_set_position, "$g_litdum_char_sheet_done", pos1),
    ]),
    (ti_on_presentation_event_state_change, [
      (store_trigger_param_1, ":obj"),
      (eq, ":obj", "$g_litdum_char_sheet_done"),
      (presentation_set_duration, 0),
    ]),
    (ti_on_presentation_run, [
      (try_begin),
        (this_or_next|key_clicked, key_escape),
        (key_clicked, key_enter),
        (presentation_set_duration, 0),
      (try_end),
    ]),
  ]),
]
