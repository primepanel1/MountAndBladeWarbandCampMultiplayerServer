# Quests in the shared world

Every quest runs in the game of the player who took it. Other players do not see it, and each of them can have the same
quest at the same time. What this means for each quest was checked in the module source; which ones have been played to
the end in a real two-player session is noted at the bottom.

## How it works

- **Quest parties** (looters, a spy, a caravan to escort, runaway serfs, cattle ...) exist only on the map of their
  owner. Party slot `slot_party_rp_rep` is 3 for them, and fights against them are fought in the owner's own game.
- **Saving.** `game/map/quests.lua` (`wor_quest`) sends the text, slots, `$qst_` values and parties of all open quests to the
  server (`QST`), which stores them next to the character. After a restart the game gets them back (`QRESTORE`).
- **Closed quests** are refused by `script_cf_remote_player_quest_open`, so nobody offers them.

## A. Work in the player's own game

| Given by | Quests |
|---|---|
| Lords | deliver_message, deliver_message_to_enemy_lord, deliver_message_to_prisoner_lord, raise_troops, escort_lady, deal_with_bandits_at_lords_village, collect_taxes, hunt_down_fugitive, kill_local_merchant, bring_back_runaway_serfs, follow_spy, lend_companion, lend_surgeon, collect_debt, meet_spy_in_enemy_town, capture_prisoners, destroy_bandit_lair |
| Guild masters | move_cattle_herd, escort_merchant_caravan, deliver_wine, troublesome_bandits, kidnapped_girl, deal_with_looters, deal_with_night_bandits |
| Village elders | deliver_grain, deliver_cattle, train_peasants_against_bandits, eliminate_bandits_infesting_village |
| Ladies and courtship | visit_lady, duel_for_lady, duel_courtship_rival, duel_avenge_insult, formal_marriage_proposal, wed_betrothed, wed_betrothed_female |
| Own court | consult_with_minister, organize_feast, resolve_dispute, offer_gift, denounce_lord, intrigue_against_lord, join_faction |
| Others | active_tournament |

The prosperity that deliver_grain and deliver_cattle add to a village is only seen by the player: the next table of the
world owner puts the old value back. Two players can marry the same lady, each in his own game.

## B. Touch the shared world, so the server is involved

| Quest | What is shared |
|---|---|
| rescue_prisoner, rescue_lord_by_replace | The freed lord leaves the prison for everybody. The server checks that he was in it (`FREE`). |
| capture_enemy_hero | The captured lord is held by the world owner for this player, as in every battle. |
| track_down_bandits | The hunted party is a real one. The fight is decided by the server, and winning it completes the quest. |
| lend_companion, lend_surgeon | The companion stays reserved for this player while he is away. |

## C. Closed

| Quest | Why |
|---|---|
| follow_army, report_to_army, deliver_cattle_to_army, join_siege_with_army, screen_army, scout_waypoints | A marshal's orders exist only on the world owner. |
| persuade_lords_to_make_peace, cause_provocation, retaliate_for_border_incident, raid_caravan_to_start_war | War and peace are decided by the world owner. |
| incriminate_loyal_commander | It makes a lord change sides, which the next table undoes. |
| rebel_against_kingdom | A civil war needs a faction that all players share. |
| freelancer_enlisted, freelancer_vacation, freelancer_captured, freelancer_revolt | A soldier in a lord's army would be in battles that are fought on the world owner. |

`collect_men`, `learn_where_merchant_brother_is`, `save_relative_of_merchant` and `save_town_from_bandits` belong to the
single-player opening, which the shared campaign skips. `blank_quest_*`, `track_down_provocateurs` and
`obtain_liege_blessing` are never given by the mod.

## Tried in a real session (0.7.0)

`py -3 tools/smoke_test.py --tavern --quests` compared the taverns, hired mercenaries and a companion, ended a tournament,
freed a lord from a prison, and restarted a game with open quests. No quest type has been played from the offer to the
reward by hand yet. If you play one to the end, please add it here with the version.
