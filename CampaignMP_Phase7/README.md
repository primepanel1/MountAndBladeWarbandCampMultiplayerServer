# Warband Campaign Multiplayer Prototype: External NPC Controller

> Historical note: this describes the first prototype. For the current setup see the [main README](../README.md).

A **campaign map prototype** built on the Native Warband 1.171 Module System. At this stage it had **no** real
multiplayer, accounts, battle sync or economy sync.

## Two separate Python worlds

| What | Language | When it runs |
|---|---|---|
| `Module_system 1.171/*.py` | Python **2.7** | Only while **compiling**. The game does not run these. |
| `external_controller/controller.py` | Python **3** | **Outside** the game, as a normal process. |

There is no Python interpreter inside the Warband executable. Module System scripts become `scripts.txt` bytecode.

## What vanilla cannot do

The Module System cannot open a **TCP/UDP socket, named pipe, arbitrary file or HTTP server**.

The only vanilla channel through which the game can **pull** commands from outside:

- `send_message_to_url` (HTTP GET)
- the reply arrives in `script_game_receive_url_response`
- body format, per the Native comment: `12|Player|100|...` (separated by pipes)

For the game itself to be a TCP client/server a **native DLL** is needed (WSE / WSE2 / injection). This prototype
uses no DLL.

Architecture:

```
CLI / future MP client
        |  TCP 127.0.0.1:27000
        v
controller.py  (Python 3)
        ^  HTTP GET 127.0.0.1:27100/warband/poll/<x>/<y>/<n>
        |
Warband send_message_to_url   (vanilla, no DLL)
```

Without a DLL, all spawn / troop / movement commands can still be tested from the camp menu
(`Remote Player (prototype)...`).

## Files

New:

- `Module_system 1.171/module_remote_player.py`: scripts, triggers, menu
- `external_controller/controller.py`
- `external_controller/protocol.py`
- `build.bat`

Small hooks into Native:

- `module_constants.py`: slot, command ids, `spt_remote_player`
- `module_factions.py`: `fac_remote_player` (cyan map colour)
- `module_party_templates.py`: `pt_remote_player`
- `module_troops.py`: `trp_remote_player`
- `module_scripts.py`: import + `game_start` / URL / encounter hooks
- `module_simple_triggers.py`: spawn + poll + name labels
- `module_game_menus.py`: camp menu + encounter/debug
- `module_info.py`: output `Modules/RemotePlayerPrototype/`

Native `Modules/Native` is **not overwritten**.

## Build / install

Needed: **Python 2.7** (`py -2`) for the Module System, **Python 3** for the controller.

```bat
cd "C:\Program Files (x86)\Steam\steamapps\common\MountBlade Warband\CampaignMP_Prototype"
build.bat
```

This:

1. copies `Modules\Native` to `Modules\RemotePlayerPrototype` (once)
2. sets `module_name = Remote Player Prototype`
3. compiles the Module System into it

Start the game, pick the **Remote Player Prototype** module in the launcher and start a new campaign. Saved
Native games may not be compatible with this module.

## In-game test (without the controller)

1. Create a new character and go to the map
2. A mounted **(Player) RemotePlayer** should appear next to you (cyan faction colour)
3. Camp → **Remote Player (prototype)...**
   - Spawn / add 10 Swadian Knights / Follow / nearest town / Praven
4. Names: `(Player) ...`, `(NPC) Count Harlaus`, `(Town) Praven`, `(Castle) ...`, `(Village) ...`

Party names on the campaign map have **no coloured subtext**. The colour is the faction colour: cyan for the
Remote Player, the `fac_player_faction` colour for the local player. The code documents this limit.

## External controller test

In another terminal:

```bat
cd "...\CampaignMP_Prototype\external_controller"
py -3 controller.py
```

While the game is on the map, turn on **Toggle external controller polling** in the camp menu. When a poll
arrives: `[SERVER] Connected`

```
> spawn
> add_troop swadian_knight 10
> move -96 26
> goto praven
> follow
> position
> stop
```

`move` uses the map units of `module_parties.py` / `module.ini` (Praven ≈ `-96 26`).

## Remote party behaviour

- A real Warband party stack (`party_add_members` / `party_remove_members` / `party_clear`)
- `ai_bhvr_travel_to_party` / `ai_bhvr_escort_party` / `ai_bhvr_hold`
- `party_set_position` for teleporting (fixed point × 1000)
- All faction relations +100, aggressiveness 0: no automatic battles in the first prototype
- The encounter menu starts no battle, Leave closes it

## Next stage (not at this point)

Real multiplayer, auth, PostgreSQL, Redis, battle/inventory/quest/economy sync, PvP.
