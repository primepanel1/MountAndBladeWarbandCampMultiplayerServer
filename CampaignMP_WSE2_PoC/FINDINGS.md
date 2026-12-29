# WSE2 PoC — two-client auto-connect (Phase 6)

Phase 4/5 and backups were not modified. All work is under `CampaignMP_WSE2_PoC`.

## Verdict

**Proven:** two WSE2 clients can auto-join the same local Native Battle server via `multiplayer_connect_to_server` (opcode 3415). Campaign, encounter, and result-write were not started.

## Install

- Official **WSE2 1.1.5.0** (`v1.1.5.0`, engine 1.174 / netcode 10) in `CampaignMP_WSE2_PoC\wse2_dist`
- Requirement was WSE2 ≥ 1.0.6.2 (that tag added this opcode)
- Isolated runtime: `CampaignMP_WSE2_PoC\runtime` (junctions into the live game for Data/Textures; **not** writing into `Modules\Native`)

## What was proven

1. Dedicated: `mb_warband_wse2_dedicated.exe --config-path server_config.ini -r Native.txt --module WSE2PoCConnect`
2. UDP **0.0.0.0:7240** listening after `start` succeeded
3. Client A (`mb_warband_wse2_a.exe`) auto-connected to `127.0.0.1:7240` and entered the Battle scene (spectator “Following Player”, gold 0)
4. Client B (`mb_warband_wse2_b.exe`, mutex-patched) did the same join to the same server

`start` without factions fails with **Invalid factions** and never binds the port. `Native.txt` must include `add_factions` before `start`.

## Client hook that actually works

Do **not** call connect (or `start_presentation`, or `game.sleep_ms`) from `main.lua` / lua init / `OnRglLogWrite("Loading time")`. That AVs at “Initializing meta mission”.

Working path:

1. Compiled, engine-mapped presentation **`prsnt_game_start`**
   - `ti_on_presentation_load` → `presentation_set_duration`
   - `ti_on_presentation_run` → `(lua_call, "@poc_connect", 0)`
2. Lua `poc_connect()` waits ~90 frames, then `game.multiplayer_connect_to_server(addr, "")`
3. **First call** only opens the MP profile UI
4. `game.OnGameLoad` fires → **second call** actually joins the server

Optional later hook (not required for this PoC): mapped script `wse_initial_window_start` (needs `bMainMenuScene=true` in WSE2 `rgl_config.ini`).

## Ops / script points for a later campaign → battle step

Use these; do not start that step yet.

| Piece | Where | Notes |
|---|---|---|
| `multiplayer_connect_to_server` (3415) | Client, after UI is up | `(addr, password, [campaign])`. Battle: campaign omitted/0. Addr `host:port`. Empty password `""`. Call twice: UI, then join. |
| `prsnt_game_start` / a custom presentation `ti_on_presentation_run` | Client | Safe ticker once the engine has a window. Best current script point. |
| `game.OnGameLoad` | Client lua | Fires when MP meta mission starts; good for the second connect. |
| `wse_initial_window_start` | Client scripts.txt | After main-menu window if `bMainMenuScene=true`. |
| Dedicated `start` + `add_factions` | `Native.txt` | Mission template 2 = Battle. Port 7240. Module folder must match the clients. |
| `player_get_wse2_version` (2905) | Optional | Version gate later. |
| `multiplayer_is_campaign` (3416) | Later | Must stay **false** for this Battle PoC. Do **not** use `mb_warband_wse2_dedicated_campaign.exe`. |
| `game_event_party_encounter` | **Not used** | Campaign encounter / result write is out of scope. |

Two WSE2 clients on one PC: the exe has a global mutex named `WSE2 Mutex`. Rename that ASCII string in the second exe (same length). Vanilla `mb_warband_p5a/p5b` renaming is not enough for WSE2.

## Isolated files

- Module: `runtime\Modules\WSE2PoCConnect` (Native copy + lua + mapped `prsnt_game_start` + empty `wse_initial_window_start`)
- Lua: `CampaignMP_WSE2_PoC\lua_main.lua`
- Battle config: `CampaignMP_WSE2_PoC\Native.txt`
- Launch/setup: `setup_runtime.py`, `patch_poc_module.py`, `start_connect_test.py`
