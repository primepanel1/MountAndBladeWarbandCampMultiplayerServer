# War of Realms: a multiplayer campaign for Warband

A mod project that makes the campaign map of Mount & Blade: Warband playable together. Up to 32 players travel in
the same world, lords and caravans are synchronised from the server, and battles are fought on a separate
battle server. Work in progress.

## The story behind this project

I started this project in 2021. Back then I had neither the technical knowledge nor the means it needed, and over
the years I could not bring it to a stable point.

When the AI wave arrived, I picked it up again in 2025 and started new attempts. Lately, a heavy workload and my
personal life have kept me from finishing it.

Keeping it on my own computer without developing it felt like a betrayal of the Warband community. So I decided to
share it as open source. I hope everyone will contribute to this project and that we can finish it together.

## Installing (players and server owners)

You need Windows 10 or 11, **Mount & Blade: Warband** on Steam and a Workshop subscription to
**[Diplomacy 4.litdum](https://steamcommunity.com/sharedfiles/filedetails/?id=1518700104)**.

1. Download `WarOfRealms-Setup-....exe` from the
   [releases page](https://github.com/primepanel1/MountAndBladeWarbandCampMultiplayerServer/releases).
   The file is not signed, so Windows warns about an unknown publisher: "More info", then "Run anyway". Its SHA-256
   is next to it on the page.
2. Setup finds the game and the mod itself and opens their Steam page when one is missing. It cannot include
   **WSE2 1.1.5.0**: download `WSE2.zip` from its author's
   [forum thread](https://forums.taleworlds.com/index.php/topic,384882.0.html) (the button opens it) and choose the file.
3. Choose *Player* or *Server* and press Install. It takes a few minutes: the modules are compiled from your own copy of
   the mod. Python and everything else it needs is inside. An internet connection is needed for a few public
   header files.
4. **Player:** open *War Of Realms* on the desktop, enter the server's address, your name and password and, the first
   time, the invite code. **Server:** open *War Of Realms Server*; the ports to open are listed under
   [Accounts and security](#accounts-and-security). At the first start the Windows Firewall asks about each program:
   a server for others must be allowed.

Nothing in your Steam folders is changed. An installation takes about 0.5 GB of its own (1.6 GB when the game is on another drive); the rest are links to
the game. To update, run the newer setup file on the same folder: accounts, the world and settings stay. Client and
server must have the same version (the first two numbers); the login window says so when they do not. If the
Workshop mod itself was updated, run setup again. Uninstall it in the Windows settings.

The rest of this page is for developers.

## Developer setup

**Requirements** (Windows 10/11, about 35 GB of free space):

1. **Mount & Blade: Warband** on Steam
2. A Steam Workshop subscription to **[Diplomacy 4.litdum](https://steamcommunity.com/sharedfiles/filedetails/?id=1518700104)** (in the same Steam library as the game)
3. **WSE2 1.1.5.0** (`WSE2.zip`), from its author's [TaleWorlds forum thread](https://forums.taleworlds.com/index.php/topic,384882.0.html)
4. **Python 3.11 or 3.12**, **Git**, **.NET 8 Runtime (x64)**

The repo must be cloned into the game folder under the name `dev`:

```bat
cd /d "C:\Program Files (x86)\Steam\steamapps\common\MountBlade Warband"
git clone https://github.com/primepanel1/MountAndBladeWarbandCampMultiplayerServer.git dev
cd dev
py -3 -m pip install -r requirements.txt
py -3 tools/setup_dev.py --check
py -3 tools/setup_dev.py --wse2-zip "C:\path\to\WSE2.zip"
```

`--check` changes nothing, it only lists what is missing. Setup compiles the modules in a few minutes and then
creates the `server\`, `client_a\` and `client_b\` bundles in the game folder (about 30 GB of copies). Both client folders
hold the same files; `--clients 3` makes another one.
To only compile the code, add `--no-bundles`.

## Running (two players on one PC)

1. `server\start_server.bat`. The first start writes 32 invite codes to
   `server\server\campaign\secrets\INVITE_CODES.txt`.
2. `client_a\WarOfRealms.exe` (`py -3 wor.py launcher` builds it and needs [Rust](https://rustup.rs); then
   `py -3 wor.py deploy`), or `client_a\start_client.bat`, which works without it and shows the logs. In the login window tick "İlk kez giriyorum" (first time here), choose a name and a
   password and enter the first code. Wait until the game reaches the menu.
3. The same in `client_b\` with the second code.

Every account gets a player number from 0 to 31; the server has room for 32 (`MAX_PLAYERS` in
`server/campaign/external_controller/protocol.py`). Up to 16 players fight in one battle and up to 8 in a tournament. From another PC, enter the server's
address in the login window. `py -3 build_wor_bundles.py --target client` makes the one `client\` folder to give to players.

## Accounts and security

- **Players** log in with a name and a password. A new player needs an invite code from the server's owner.
  `server\accounts.bat` makes codes, lists the accounts, kicks, bans, sets a new password and shows what the cheat
  check found.
- **The link** between a player and the server is TLS 1.3 with AES-256-GCM. The server makes its own certificate;
  the client remembers it, and an invite code already contains its fingerprint, so another server cannot pose as it.
  Who logs in from a new PC without an invite code is shown the server's code first and compares it with the owner
  (`server\accounts.bat code`); no password is sent before that.
- **Several servers, one account.** One server is the main one: players log in there and pick a server from its list. Each
  server keeps a character of its own for them. On a server that joins, run `server\accounts.bat card`; on the main server run
  `server\accounts.bat add-server <card> <address> <name>`. The card is a secret between the two owners.
- **The server decides** who a connection is, what happens in the world, and how a battle ends. Money, items, soldiers
  and experience are still counted in the player's own game. The server checks every report of them, refuses what is
  impossible, puts that game back to its last good state, and writes unusual growth down. Small, patient cheating is
  not ruled out yet. With `"cheat_check": "log"` in `server\config.json` impossible gains are only written
  down; a report that is not in the right form is still refused.
- **Battle and town servers** get a new admin password at every start and a join password that only their players are
  told. Their game traffic (UDP) is the engine's own and is not encrypted.
- **Ports to open** for players on other PCs: TCP 27101 and UDP 7241-7248, 7250-7749. Everything else listens on
  127.0.0.x. The game itself can only talk to port 80, so each client's net link answers it there on a loopback
  address; if another program (IIS, for example) holds port 80 for the whole PC, duels will not work.
- **After a battle** the dead leave the army and the wounded come back wounded. Each point of the party's surgery skill
  saves 4% of those who would have died. The server takes the losses off the player's record itself, so closing the game
  does not save anybody. A battle won against a party or a castle gives renown by the enemy's strength;
  duels between players give none.
- **Several battles** can run at the same time, each on its own server process and port (7248, 7247, ...). `"battle_servers"`
  in `server\config.json` sets how many (4 by default, 8 at most).
- **Battles and towns on another machine** (optional, off by default): the server can use battle and town servers that run in a
  Pterodactyl panel. `python server\campaign\panel_setup.py` asks for the panel's address and an API key, and
  `"panel": true` in `server\config.json` turns it on. [pterodactyl/](pterodactyl/README.md) sets the panel up.
- **The database** is PostgreSQL. The server brings its own (`server\engine\pgsql`, data in `server\server\campaign\pgdata`),
  starts it, and lets it stop when nobody uses it. It listens on 127.0.0.1 only. To use another PostgreSQL, write its address
  (`postgresql://user:password@host/name`) into `server\server\campaign\secrets\database_url.txt`. The `wor.db` of a version
  before 0.11 is taken over at the first start.
- **Back up** with `server\accounts.bat backup` (also while the server runs); the file goes to `server\server\campaign\backups`.
  `accounts.bat restore <file>` puts it back while the server is closed. Never share the `secrets` folder.

[SECURITY.md](SECURITY.md) says how to report a security problem, what the server checks and what it cannot. This is young
code: for a server on the internet, invite only people you trust.

## Playing together

- **A new player** starts as nobody: 1000 denars, twelve recruits and four militia, simple gear and no renown.
- **What is saved**: money, things, army, place, skills, renown and quests, and also companions, enterprises, honor, right to
  rule, relations with towns and people, marriage, the chest and the court. This goes on inside towns, menus and battles.
- **Every week** of the world (a little more than four minutes) the game's own weekly budget is paid: wages for the army and
  the garrisons, the income of enterprises and of one's land. Who was away for longer pays for one week only. Who cannot pay
  is in debt, at most for three weeks' wages, and some of his soldiers leave every week.
- **Towns**: walk around in the game's own scenes with everybody the campaign has there, or choose "Walk around together
  with the other players": a shared place on the server, with guards, merchants and townspeople.
- **Enter** on the map opens the chat. Click the name above the text box to write to one player only.
- **Riding to another player** opens a menu: trade, send a message, offer an alliance, or challenge to battle.
- **Trade**: both see what they give and get (money, items from the bag, healthy soldiers) and both must agree. Every change
  takes the agreements back. The server swaps both sides in one step, so a lost connection neither loses nor doubles anything.
- **Battles** are fought with the player's own weapons, armour and horse. The winner sees what the enemy left behind in the
  game's own window and takes what he wants. Bandits never attack a player by themselves, but he can attack them.
- **Who is beaten by another player** loses a fifth of the gold he carries and up to three things out of his bags to the
  winner, and is a prisoner for a short while. What he wears stays his.
- **Allies** are green on the map and cannot attack each other. They can ride into each other's battles, even after the
  start. After breaking an alliance, neither can attack for one game day.
- **Taverns** are the same for everybody. Mercenaries hired by one player are gone for the others, and a companion can
  only be with one player at a time.
- **Tournaments** take place in the same towns for everybody. Each player fights once per tournament:
  alone, or in one team with other players ("Enter the tournament together with other players" in the town menu).
- **Sieges**: ride to a castle or a town and lay siege to it (six soldiers at least). The ladders take two game days;
  stay close to the walls meanwhile. Allies can join the camp, everybody else can go in and defend. Then whoever is in the
  camp orders the assault: fought by all of them on the battle server, or by the soldiers alone. Lords of that kingdom
  come to help, and an army larger than the camp breaks the siege after a day and a half. The place goes to the player who
  began the siege. More about it in [docs/SIEGES.md](docs/SIEGES.md).
- **Own castles and towns**: the owner leaves soldiers in the garrison and gets the taxes. Buildings, recruiters and the
  training of the garrison go through the server, so they are there for everybody. An empty castle is soon taken by
  somebody else.
- **Kingdoms**: players with a castle can found a kingdom (camp menu, "Your kingdom"), with members, a banner, wars and
  peace (also with other players' kingdoms) and a shared treasury. See [docs/KINGDOMS.md](docs/KINGDOMS.md).
- **Quests** belong to the player who took them and are saved with his character. A few that would need a war or a throne
  of one's own are not offered: see [docs/QUESTS.md](docs/QUESTS.md).

## Development loop

| You changed | Then run |
|---|---|
| `launcher_new\ui`, `launcher_new\src-tauri` | `py -3 wor.py launcher`, then `py -3 wor.py deploy` |
| `game\map\*.lua`, `lua_battle.lua`, server/client `.py` files | `py -3 wor.py deploy` |
| `game\litdum_src\*.py` (module source) | `py -3 wor.py build`, then `py -3 wor.py deploy` |
| The battle or town modules (`LitdumBattle`, `LocationMP`) | `py -3 wor.py setup --rebuild --no-bundles`, then `py -3 wor.py deploy` |

Close the server and the games before running these. `py -3 wor.py` lists all commands: `setup`, `test`, `build`,
`launcher`, `deploy`, `play` (the live test), `assets` and `package` (the setup file).

### Asset viewer

`py -3 wor.py assets` opens a window with everything the module has, in 3D: items, troops and characters with their
equipment and faces, buildings, props, plants, map icons, every action of men and horses, and all models of the loaded
packages. Armour and weapons can be shown on a man or a woman. It reads the game's own files (nothing is copied or
changed) and can also open the other modules in the game's `Modules` folder. Drag turns the model, the right button moves
it, the wheel zooms, a double click centres it, the space bar stops an animation and the arrow keys go through the list.
`--browser` opens it in the web browser, `--module PATH` opens a module from another folder.

A clone or bundles from before 0.11 still have the old folder names (`CampaignMP_...`). Close everything and run
`py -3 tools/new_folders.py . ../server ../client_a ../client_b` once. Accounts, the world and keys move along. The setup
file does this by itself when it updates an installation.

## Making a release

1. Raise `VERSION` in `server\campaign\external_controller\wor_version.py`. Clients and servers only play together
   when the first two numbers are equal: raise the second one when the modules or the link between them changed.
2. `py -3.11 wor.py package` builds the setup file in `_installer\` to try it here.
3. Push a tag with that version (`v0.5.0`). GitHub builds the file again and makes a **draft** release, which is
   published by hand.

## Folders

| Folder | Purpose |
|---|---|
| `game\` | The player's side: map Lua (`map\`, put together by `map_lua.py`), battle Lua (`lua_battle.lua`), the link to the server, the bridges into battles and towns, build scripts |
| `game\menu\` | Starts the game and clicks through its menu; the new character |
| `launcher_new\` | The launcher, `WarOfRealms.exe`: its window (Rust and Tauri, `src-tauri\` and `ui\`) and `helper.py`, which logs in and starts the game |
| `launcher\` | The launcher before it (PyQt5), pictures and languages |
| `server\campaign\` | Everything about the campaign server; the campaign's game folder (`runtime\`), the database and the keys are here too |
| `server\campaign\external_controller\` | Campaign server (`controller.py`, `link_server.py`), accounts and database (`store.py`), encryption (`wor_tls.py`), cheat check (`audit.py`), chat and alliances (`social.py`), trade (`trade.py`), taverns, tournaments and saved quests (`towns.py`), tournaments together (`arena.py`) |
| `server\battle\` | The battle's game folder |
| `server\towns\` | Town and castle scenes; `manager\` starts their servers |
| `engine\` | WSE2, unpacked by the setup (not in git) |
| `wse2_native\` | Native hooks into WSE2 (LuaJIT FFI) |
| `patches\litdum_src\` | Our changes to the module source |
| `tools\asset_viewer\` | The asset viewer (`py -3 wor.py assets`) |
| `tools\`, `tests\` | Setup, compile and patch tools; the tests |
| `pterodactyl\` | Battle and town servers in a Pterodactyl panel on a Linux machine (optional) |
| `installer\` | The setup file for players and servers |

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
`tools/decompcli` is built from its core with `game/decomp_cli`),
[diplomacy-plus](https://github.com/diegoami/diplomacy-plus-for-warband) and [LuaJIT](https://luajit.org) (MIT).
Mount & Blade is a trademark of TaleWorlds Entertainment; this project is not official.
