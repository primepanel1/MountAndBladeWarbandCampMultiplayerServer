# Security

## Reporting a problem

Please do not write the details into a public issue. Use **Report a vulnerability** on the repository's *Security* tab. If
that button is not there, open an issue that only says you found a security problem and in which part, and the owner
will get in touch. Say which version you looked at (`wor_version.py`) and how the problem can be repeated.

Only the newest release gets fixes. A client and a server only play together when the first two numbers of their versions
are the same, so update both.

## Who is trusted with what

| Who | Is trusted with |
|---|---|
| The server's owner | Everything on the server. The files in `server/campaign/secrets`, `pgdata` and `backups` belong to nobody else. |
| The world host (runs next to the server) | What happens in the world: lords, parties, sieges, diplomacy. It logs in with a key that is new at every start, and only from the same PC. |
| A player | His own way on the map, money, items, soldiers and experience, within what the server's checks allow. Nothing that belongs to another player or to the world. |
| Other programs on a player's PC | They run as the same Windows user as the game, so they are not kept out. Web pages open in a browser are. |

## What protects what

- **Link**: TLS 1.3, AES-256-GCM. The server makes its own certificate. The client sends neither a password nor a session key
  before it knows that certificate: from the invite code, from an earlier login, or because the player compared the
  server's code with its owner (`server\accounts.bat code` shows it) and said yes. He then trusts exactly that certificate.
- **Other servers never see the password.** The main server gives a player a signed ticket for the server he picks. It is good for
  that server only, once, for about a minute. Each pair of servers has a key of its own (`accounts.bat card`). The certificates of
  the servers on the list come from the main server.
- **Accounts**: passwords are stored as salted scrypt hashes, session keys and invite codes as hashes. Wrong logins are
  counted per address and per name. On the player's PC the session key is encrypted for his Windows user.
- **World**: only the world host writes it. `"players_simulate": true` in `server\config.json` lets a player's PC do it when
  there is no world host. It is off by default and meant for tests only: that player can then make up anything.
- **Attacks**: the server starts a fight only against a party the player has met on the map in the last three minutes. One
  meeting is good for one attack, and a player has one attack open at a time. A siege needs a camp at the walls.
- **Battles**: each has a new password, and each player gets a new name to join with, which only he is told. The battle
  server gives a player's place to nobody else.
- **Towns**: a player can only have a town server opened where he stands. There is a limit per player and for the whole
  server (`max_running`, `max_starts_per_player` and `idle_close_sec` in `server/towns/manager/location_manager_config.json`), and
  servers nobody uses are closed.
- **Cheat check** (`audit.py`): every report of a player's game is compared with the last one. What cannot be true is refused
  and his game is put back; growth that is only unusual is written down (`server\accounts.bat audit`). It covers money, soldiers and
  their experience, items and how much is in them, and the experience, attributes and skills of the characters, and renown.
  With `"cheat_check": "log"` impossible gains are only written down. A report that is not in the right form is refused in
  both modes.
- **The panel** (optional, `pterodactyl/`): its API key is kept in the server's `secrets` folder and never goes to a player. The
  panel and Wings speak plain HTTP and are open to the local network only. The players' UDP ports are the only ones to forward.
- **Local ports**: the net link on a player's PC (127.0.0.x:80) answers only addresses that begin with this copy's key, and
  nothing that comes from a web page. The server's own port (27100) and the location manager's (8765) listen on 127.0.0.1 and
  need keys that are new at every start.
- **Database**: the server's own PostgreSQL listens on 127.0.0.1 and wants the password in `secrets/database.key`, which is made at
  the first start. `tools/get_postgres.py` refuses a download with another SHA-256 than the one this project was tested with.
- **Setup**: `tools/setup_dev.py` and the installer refuse a `WSE2.zip` with another SHA-256 than the one this project was
  tested with. `--any-wse2` switches that off for developers.

## Known limits

- A player's position comes from his own game. The server follows him there no faster than a party can ride
  (`reach.py`, `Walks`), so a changed client that claims to be somewhere else is only there once it could have ridden
  the whole way. It can still ride about twice as fast as an honest player, and straight across mountains.
- Small, patient cheating with money, items or experience stays below the limits of the cheat check.
- Battles and towns use the engine's own UDP traffic. It is not encrypted, and the engine sends the join password over it.
- The other players of a battle can read a player's joining name once he is in it. While he is there nobody can use it;
  if he drops out, a changed client could take his place before he is back.
- All players of a town server share its password, and their names there are not secret. Nothing of value is decided in it.
- The code in an invite, and the one the players compare, is 60 bits of the certificate's fingerprint. After the first login the
  whole fingerprint is compared.
- Nobody has tested the server under a real attack from the internet. Invite only people you trust.

## Review of version 0.5.0

An outside reader went through the code of 0.5.0. These are the findings and what became of them in 0.9.0. The tests are in
`tests/`.

| # | Finding | Result | Test |
|---|---|---|---|
| 1 | The first login sent the password before the server was known | Fixed | `test_login.py`: `test_a_server_nobody_vouched_for_learns_nothing` |
| 2 | Without a world host a player's PC could write the world | Fixed: off unless switched on; tables are checked for their form; players no longer move the world's clock | `test_link.py`: `test_with_a_world_host_installed_...`, `test_players_cannot_push_the_clock_...` |
| 3 | A fight could be started against a party far away | Fixed, also for a false position (see above) | `test_battle.py`: `test_nobody_attacks_what_he_has_not_met`, `test_guard.py`: `test_a_changed_game_cannot_be_where_it_likes` |
| 4 | A web page could send requests to the local net link | Fixed | `test_tables.py`: `test_no_web_page_gets_through_the_local_door` |
| 5 | A place in a battle went by a name everybody could guess | Fixed, except for a player who drops out (see above) | `test_battle_lua.py`: `test_a_guessed_name_gets_no_place` |
| 6 | A player could have any number of town servers started | Fixed | `test_guard.py`: `test_a_player_cannot_fill_the_pc_with_town_servers` |
| 7 | The cheat check ignored how much is in an item | Fixed | `test_guard.py`: `test_more_in_a_bag_than_fits` |
| 8 | The cheat check ignored experience | Fixed | `test_guard.py`: `test_experience_is_looked_at_too` |
| 9 | The README said that `"cheat_check": "log"` refuses nothing | Corrected | |
| 10 | The location manager's port asked for no key | Fixed. It was worse than reported: a web page open on the server's PC could have used it | `test_guard.py`: `test_the_location_managers_port_needs_its_key` |
| 11 | The developer setup only warned about another WSE2.zip | Fixed | `test_repo.py`: `test_another_wse2_is_refused` |
