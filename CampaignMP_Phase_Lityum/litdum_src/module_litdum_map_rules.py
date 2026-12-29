# -*- coding: UTF-8 -*-
# Litdum map rules: fixed party speed (~3.0) + always daytime.
from header_common import *
from header_operations import *
from header_skills import *
from header_troops import *
from header_items import *
from header_rp_slots import slot_party_rp_player

LITDUM_TARGET_SPEED_X100 = 300  # 3.00

LITDUM_DAY_START_HOUR = 7
LITDUM_DAY_END_HOUR = 17

# ---------------------------------------------------------------------------
# Uniform map speed.
#
# The tooltip number cannot be read. A guessed "distance per 0.25h = 31"
# slammed every party into the clamp (20 or 800) because the real sample
# distance is a different unit — that is the "either 8x or crawl" feel.
#
# The player is held at a fixed percent of native speed. 61-man parties were
# measured at ~7.2 native; 42% of that is ~3.0. Every other party is then
# pulled onto the *player's measured distance*, so lords and 200-man armies
# match the player without needing the tooltip unit. Remote-player copies are
# skipped: their position comes from HTTP, not from this multiplier.
LITDUM_SPEED_SAMPLE_HOURS = 0.25
LITDUM_PLAYER_SPEED_MULT = 42

# Above every slot Native and Diplomacy claim (highest in use is 1000).
LITDUM_SLOT_SPEED_MULT = 1001
LITDUM_SLOT_SPEED_LX = 1002
LITDUM_SLOT_SPEED_LY = 1003
LITDUM_SLOT_SPEED_SEEN = 1004

LITDUM_SPEED_MULT_MIN = 20
LITDUM_SPEED_MULT_MAX = 800
LITDUM_SPEED_MOVE_FLOOR = 1


def _litdum_sample_party_ops():
    """Update stored position. Succeeds only when this party moved this period."""
    return [
        (party_get_position, pos2, ":party"),
        (position_get_x, ":x", pos2),
        (position_get_y, ":y", pos2),
        (party_get_slot, ":seen", ":party", LITDUM_SLOT_SPEED_SEEN),
        (party_get_slot, ":lx", ":party", LITDUM_SLOT_SPEED_LX),
        (party_get_slot, ":ly", ":party", LITDUM_SLOT_SPEED_LY),
        (party_set_slot, ":party", LITDUM_SLOT_SPEED_SEEN, 1),
        (party_set_slot, ":party", LITDUM_SLOT_SPEED_LX, ":x"),
        (party_set_slot, ":party", LITDUM_SLOT_SPEED_LY, ":y"),
        (eq, ":seen", 1),
        (init_position, pos1),
        (position_set_x, pos1, ":lx"),
        (position_set_y, pos1, ":ly"),
        (position_set_z, pos1, 0),
        (position_set_z, pos2, 0),
        (get_distance_between_positions, ":dist", pos1, pos2),
        (gt, ":dist", LITDUM_SPEED_MOVE_FLOOR),
    ]


def litdum_party_speed_ops():
    """Operations for game_get_party_speed_multiplier."""
    return [
        (store_script_param_1, ":party"),
        (assign, ":mult", 100),
        (try_begin),
          (party_is_active, ":party"),
          (try_begin),
            (eq, ":party", "p_main_party"),
            (assign, ":mult", LITDUM_PLAYER_SPEED_MULT),
          (else_try),
            (party_get_slot, ":stored", ":party", LITDUM_SLOT_SPEED_MULT),
            (ge, ":stored", LITDUM_SPEED_MULT_MIN),
            (assign, ":mult", ":stored"),
          (try_end),
        (try_end),
        (set_trigger_result, ":mult"),
    ]


litdum_speed_calibrate_simple_triggers = [
    (
        LITDUM_SPEED_SAMPLE_HOURS,
        [
            (set_fixed_point_multiplier, 1000),
            (party_set_slot, "p_main_party", LITDUM_SLOT_SPEED_MULT, LITDUM_PLAYER_SPEED_MULT),
            (try_begin),
              (assign, ":party", "p_main_party"),
              (party_is_active, ":party"),
            ] + _litdum_sample_party_ops() + [
              (assign, "$g_litdum_speed_dist", ":dist"),
              (assign, "$g_litdum_speed_target", ":dist"),
              (assign, "$g_litdum_speed_mult", LITDUM_PLAYER_SPEED_MULT),
            (try_end),
            (try_begin),
              (gt, "$g_litdum_speed_dist", 0),
              (try_for_parties, ":party"),
                (try_begin),
                  (party_is_active, ":party"),
                  (neq, ":party", "p_main_party"),
                  # The other player's party: its speed is set from the
                  # distance to the reported position (module_remote_player).
                  (party_slot_eq, ":party", slot_party_rp_player, 0),
                  # 12.12.2026: only the world owner paces the NPC parties; a
                  # follower's copies get their pace from the owner (Lua).
                  (eq, "$g_rp_world_sim", 1),
                ] + _litdum_sample_party_ops() + [
                  (party_get_slot, ":m", ":party", LITDUM_SLOT_SPEED_MULT),
                  (try_begin),
                    (lt, ":m", LITDUM_SPEED_MULT_MIN),
                    (assign, ":m", 100),
                  (try_end),
                  (store_mul, ":want", ":m", "$g_litdum_speed_dist"),
                  (val_div, ":want", ":dist"),
                  (val_add, ":want", ":m"),
                  (val_div, ":want", 2),
                  (val_clamp, ":want", LITDUM_SPEED_MULT_MIN, LITDUM_SPEED_MULT_MAX),
                  (party_set_slot, ":party", LITDUM_SLOT_SPEED_MULT, ":want"),
                (try_end),
              (try_end),
            (try_end),
        ],
    ),
]


# Skip runs before change_screen_map; place near Praven once party 0 is live.
litdum_pending_place_simple_triggers = [
    (
        0,
        [
            (eq, "$g_litdum_pending_map_place", 1),
            (party_is_active, "p_main_party"),
            (assign, "$g_litdum_pending_map_place", 0),
            (party_relocate_near_party, "p_main_party", "p_town_6", 2),
            (party_set_morale, "p_main_party", 100),
        ],
    ),
]


litdum_always_day_simple_triggers = [
    (
        0.25,
        [
            (store_time_of_day, ":hour"),
            (this_or_next|lt, ":hour", LITDUM_DAY_START_HOUR),
            (ge, ":hour", LITDUM_DAY_END_HOUR),
            (store_current_hours, ":hours"),
            (try_begin),
              (ge, ":hour", LITDUM_DAY_END_HOUR),
              (store_sub, ":add", 24, ":hour"),
              (val_add, ":add", LITDUM_DAY_START_HOUR),
            (else_try),
              (store_sub, ":add", LITDUM_DAY_START_HOUR, ":hour"),
            (end_try),
            (gt, ":add", 0),
            (val_add, ":hours", ":add"),
            (store_mul, ":ticks", ":hours", 100000),
            (set_campaign_time, ":ticks"),
        ],
    ),
]

# Non-blocking map HUD (tutorial_message). Presentations on the campaign map
# steal input and make the party stutter — do not use start_presentation here.
litdum_map_coords_simple_triggers = [
    (
        0.5,
        [
            (try_begin),
              # Also while auto-waiting (map_free is false then), so the
              # ghost line can be read on the idle client.
              (party_is_active, "p_main_party"),
              (set_fixed_point_multiplier, 1),
              (party_get_position, pos1, "p_main_party"),
              (position_get_x, reg1, pos1),
              (position_get_y, reg2, pos1),
              (assign, reg3, "$g_litdum_speed_dist"),
              (assign, reg4, "$g_litdum_speed_target"),
              (assign, reg5, "$g_litdum_speed_mult"),
              # Other player's party: lag to its reported spot (x1000) and pace.
              (assign, reg6, "$g_rp_catchup_dist"),
              (assign, reg7, 0),
              (try_begin),
                (ge, "$g_rp_other_party", 0),
                (party_is_active, "$g_rp_other_party"),
                (party_get_slot, reg7, "$g_rp_other_party", LITDUM_SLOT_SPEED_MULT),
              (try_end),
              (store_mul, reg8, "$g_rp_other_state", 100),
              (store_mul, ":dbg_h", "$g_rp_other_hidden", 10),
              (val_add, reg8, ":dbg_h"),
              (val_add, reg8, "$g_rp_other_spawned"),
              (assign, reg9, "$g_rp_other_party"),
              (tutorial_message_set_size, 18, 18),
              (tutorial_message_set_position, 760, 140),
              (tutorial_message_set_center_justify, 0),
              (tutorial_message_set_background, 0),
              (tutorial_message,
               "@Map X:{reg1}  Y:{reg2}^spd d:{reg3}/{reg4} x:{reg5}^ghost lag:{reg6} x:{reg7} st:{reg8} p:{reg9}",
               0xFFFFFFFF, 1),
            (else_try),
              (tutorial_message, -1),
            (try_end),
        ],
    ),
]
