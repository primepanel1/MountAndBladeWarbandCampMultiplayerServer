# Contributing

1. Fork the repo, clone your fork into the game folder as `dev` and follow the setup in the [README](README.md).
2. Create a branch: `git switch -c short-topic-name`
3. Make your change, run the tests and try it with two clients (see "Tests" below).
4. If you changed anything in `litdum_src`, update the patches:

   ```bat
   py -3 tools/wor_patches.py export
   ```

   `litdum_src` is not in git; your change shows up in the PR as `patches\litdum_src\*.patch`. If you wrote a
   completely new file, add it to the `OWN` list in `tools/wor_patches.py` and to `.gitignore`.
5. Commit, push to your fork and open a PR. Say what changed and how you tested it.

When `main` moves on: first `export` and commit your own `litdum_src` changes, `git pull`, then run
`py -3 tools/wor_patches.py apply --force` and `py -3 tools/setup_dev.py --rebuild`.
`--force` deletes `litdum_src` changes that were not exported.

## Tests

```bat
py -3 -m pip install -r requirements-dev.txt
py -3 wor.py test
```

These take about a minute and need no game: they run the real server code against fake players
(`tests/fake_player.py`), and check the Python and Lua syntax, the patches and that nothing private is in the
repo. GitHub runs them on every PR.

```bat
py -3 tools/smoke_test.py
```

This one needs the game, Steam running and logged on, and your change deployed to the bundles. It starts the server, the world
host and both clients, checks that all three stay connected without script errors, and closes them again. Leave the
mouse and keyboard alone while it runs. It plays on a copy of the server's database with two accounts of its own.
`--town`, `--battle`, `--lord` and `--duel` add those parts. `--installed DIR` plays on copies made by the installer
(`DIR\server`, `DIR\player_a`, `DIR\player_b`) instead of the bundles, in a brand-new world.

`--social` (about 6 minutes) covers chat, an alliance, two trades (in one of them player A's connection is cut at the
moment of the swap; no money, item or soldier may be lost or doubled) and an ally who joins a running battle.

`--tavern` (about 5 minutes) compares all taverns with the world host's, lets both players want the same mercenaries and
the same companion, and ends a tournament for one of them. `--quests` (about 6 minutes) gives player A quests, restarts
his game and expects them back unchanged, and lets him free a lord from a prison.

Changed anything about battles? Add `--battle` (about 8 minutes). Both players then fight a bandit party on the same
side, one of them drops out and comes back in the middle, and they fight a duel. After each battle the soldiers left
in both games must match the server's result.

`--lord` (about 5 minutes) lets both players beat two lords: one is captured, one escapes. Only the player who attacked
may hold the captured one, and the beaten party must disappear from both maps.

`--siege` (about 15 minutes) lets two allies besiege a castle, storm it together and leave soldiers in it. It must stay
theirs, with its garrison, after the server, the world host and the owner's game were started again.

`--kingdom` (about 25 minutes, works without a Steam login) takes a castle with "send troops", founds a kingdom with both
players and tries war, peace, the treasury and a fief. All of it must survive a restart. Then a lord of the game joins and
leaves it.

`--tournament` (about 6 minutes) sends two players into one tournament on the battle server, through its three rounds.

`--service` (about 5 minutes, no Steam login) lets player B join a kingdom of the game and starts his game again.

`--players 3 --two` (about 8 minutes) needs a third client folder (`py -3 tools/setup_dev.py --clients 3`). All three
players must see each other on the map; then two of them duel while the third fights bandits on another battle server.

If you fix a bug in the server, add a test that fails without the fix.

## Rules

- Do not add game, WSE2 or Workshop files, saves, logs or personal settings. `.gitignore` only lets allowed file
  types in; do not use `git add -f`.
- Do not write your own IP address into the source, use `127.0.0.1`. The real address comes from `config.json`.
- Open an issue before touching the map motion settings (`SPD` and `NPC_*` in `game/map/motion.lua` and `lords.lua`); they took long tuning.
- The server decides: never change a battle result or the world state by trusting data sent by a client.
- A new request to the server must not work without a login. Add it to `ENDPOINTS` in `tests/test_guard.py`, and never
  take the player's number from the request: use the slot he logged in as.
- Never log or commit passwords, session keys, invite codes, a database backup or anything from `secrets\`.
- Never hard-code script ids. They shift when a script is added; read them from the compiled `scripts.txt`.
