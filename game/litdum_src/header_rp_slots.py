# Native Diplomacy slot names used by module_remote_player.py.
# Litdum decompile uses numeric slots only; do not dump Native constants.py here.

slot_party_type = 0
spt_castle = 2
spt_town = 3
spt_village = 4
slot_village_state = 35          # 1 is being raided, 2 is burnt
slot_village_infested = 39       # by bandits
slot_center_attacked = 449       # 0 no; the gates are shut
spt_remote_player = 19
spt_kingdom_hero_party = 13
slot_party_name_tagged = 400
# 0 not looked at, 1 part of the shared world (owner's party or its stand-in here),
# 3 private to this client (made in a dialog or menu: quest parties)
slot_party_rp_rep = 401
# A player's party: player number + 1, and 1 while its map battle symbol is up.
slot_party_rp_player = 1010
slot_party_rp_fighting = 1011
# How this player stands with him (social.py): 0 nothing, 1 offer made,
# 2 offer received, 3 allies, 4 just ended. Also on his battle symbol.
slot_party_rp_ally = 1012
rp_ally_offered = 1
rp_ally_asked = 2
rp_ally_allied = 3
# Taverns and tournaments (towns.py): hour the mercenaries came, how many came
# (slot 447: how many are left), and 1 = this player had his tournament here.
slot_party_rp_merc_roll = 1013
slot_party_rp_merc_count = 1014
slot_party_rp_played = 1015
# Players' sieges and land (siege.py, Lua wor_siege). Owner: 1 this player,
# 2 an ally, 3 another player. Siege: 1 a stranger's, 2 an ally's, 3 this
# player besieges it, 4 he defends it; hour the ladders are ready; map party
# of the owner.
slot_center_rp_owner = 1016
slot_center_rp_siege = 1017
slot_center_rp_ready = 1018
slot_center_rp_whose = 1019
slot_troop_occupation = 2
slot_troop_renown = 7
slot_troop_leaded_party = 10
cb_noble = 1
slto_kingdom_hero = 2
active_npcs_begin = "trp_npc1"
active_npcs_end = "trp_knight_1_1_wife"
rp_cmd_none = 0
rp_cmd_spawn = 1
rp_cmd_set_position = 2
rp_cmd_move_to_party = 3
rp_cmd_add_troop = 4
rp_cmd_remove_troop = 5
rp_cmd_clear_troops = 6
rp_cmd_follow_player = 7
rp_cmd_stop = 8
rp_cmd_set_troop = 9
rp_cmd_move_to_nearest_town = 10
rp_cmd_move_to_nearest_castle = 11
rp_cmd_move_to_nearest_village = 12
rp_cmd_teleport_to_player = 13
rp_cmd_apply_name_tags = 14
rp_cmd_apply_remote = 15
rp_cmd_fight_invite = 16
rp_cmd_fight_ready = 17
