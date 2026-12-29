# War of Realms: a multiplayer campaign for Warband

A mod project that makes the campaign map of Mount & Blade: Warband playable together. Two players travel in
the same world, lords and caravans are synchronised from the server, and battles are fought on a separate
battle server. Work in progress.

## The story behind this project

I started this project in 2021. Back then I had neither the technical knowledge nor the means it needed, and over
the years I could not bring it to a stable point.

When the AI wave arrived, I picked it up again in 2025 and started new attempts. Lately, a heavy workload and my
personal life have kept me from finishing it.

Keeping it on my own computer without developing it felt like a betrayal of the Warband community. So I decided to
share it as open source. I hope everyone will contribute to this project and that we can finish it together.

## Quick setup

**Requirements** (Windows 10/11, about 35 GB of free space):

1. **Mount & Blade: Warband** on Steam
2. A Steam Workshop subscription to **[Diplomacy 4.litdum](https://steamcommunity.com/sharedfiles/filedetails/?id=1518700104)** (in the same Steam library as the game)
3. **WSE2 1.1.5.0** (`WSE2.zip`), from its author's [TaleWorlds forum thread](https://forums.taleworlds.com/index.php/topic,384882.0.html)
4. **Python 3.11**, **Python 2.7** (`py -2` must work; the module compiler needs it), **Git**, **.NET 8 Runtime (x64)**

The repo must be cloned into the game folder under the name `dev`:

```bat
cd /d "C:\Program Files (x86)\Steam\steamapps\common\MountBlade Warband"
git clone https://github.com/smmpanelscripts1/MountAndBladeWarbandCampMultiplayerServer.git dev
cd dev
py -3 -m pip install -r requirements.txt
py -3 tools/setup_dev.py --check
py -3 tools/setup_dev.py --wse2-zip "C:\path\to\WSE2.zip"
```

`--check` changes nothing, it only lists what is missing. Setup compiles the modules in a few minutes and then
creates the `server\`, `client_a\` and `client_b\` bundles in the game folder (about 31 GB of copies).
To only compile the code, add `--no-bundles`.

## Running (two players on one PC)

1. `server\start_server.bat`
2. `client_a\start_client.bat`, wait until it reaches the menu
3. `client_b\start_client.bat`

To connect from another PC, put the server's address in the `*_host` fields of `client_x\config.json` there.

> This is a development server. Its ports have no authentication and the battle server's admin password is
> public (the `set_pass_admin` lines). Do not expose it to the internet; use it on your own network only.

## Development loop

| You changed | Then run |
|---|---|
| `lua_dual.lua`, `lua_battle.lua`, server/client `.py` files | `py -3 deploy_dual_to_bundles.py` |
| `CampaignMP_Phase_Lityum\litdum_src\*.py` (module source) | `py -3 CampaignMP_Phase_Lityum\build_litdum_dual.py`, then `py -3 deploy_dual_to_bundles.py` and `py -3 CampaignMP_Phase_Lityum\setup_world_host.py` |
| The battle or town modules (`LitdumBattle`, `LocationMP`) | `py -3 tools/setup_dev.py --rebuild --no-bundles`, then delete `server\`, `client_a\` and `client_b\` and run `py -3 tools/setup_dev.py` |

Close the server and the games before running these.

## Folders

| Folder | Purpose |
|---|---|
| `CampaignMP_Phase_Lityum\` | The main project: map Lua (`lua_dual.lua`), battle Lua (`lua_battle.lua`), build and start scripts |
| `CampaignMP_Phase7\external_controller\` | Campaign server (`controller.py`, `link_server.py`) |
| `CampaignMP_Phase8\`, `CampaignMP_Phase10\`, `CampaignMP_Phase11\` | Battle runtime, town/castle scenes, scene server manager |
| `CampaignMP_PausePoC\`, `CampaignMP_WSE2_PoC\` | Helpers and early experiments |
| `LAUNCHER_PRIME\` | Game launcher (PyQt5) |
| `wse2_native\` | Native hooks into WSE2 (LuaJIT FFI) |
| `patches\litdum_src\` | Our changes to the module source |
| `tools\` | Setup and patch tools |

## Why are some files not in the repo?

The game files, WSE2 and Diplomacy 4.litdum belong to others, so they are not distributed here. `setup_dev.py`
prepares them from the copies on your own computer: it decompiles the Workshop mod and applies the changes in
`patches\` on top. The launcher's inventory, party, face and character screens are made the same way
(`tools/make_launcher_art.py`). Its music and one background are left out; the launcher works without them.

To contribute, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Our own code is licensed under the [GNU General Public License v3.0](LICENSE): you may use, change and share it, and
if you distribute a modified version you must share its source under the same license. Contributions are accepted
under the same license.

This does not cover work that belongs to others. Mount & Blade: Warband, WSE2, Diplomacy 4.litdum and the third-party
parts listed below keep their own terms.

## Credits

The authors of Diplomacy 4.litdum, WSE2 (K700), [cuellius/decomp](https://github.com/cuellius/decomp) (GPL-3.0;
`tools/decompcli` is built from its core with `CampaignMP_Phase_Lityum/decomp_cli`),
[diplomacy-plus](https://github.com/diegoami/diplomacy-plus-for-warband) and [LuaJIT](https://luajit.org) (MIT).
Mount & Blade is a trademark of TaleWorlds Entertainment; this project is not official.
