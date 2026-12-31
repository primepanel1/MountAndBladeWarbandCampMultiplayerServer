# Battle and town servers in a Pterodactyl panel

By default the server program opens the battles and towns on its own PC. With this folder they run on a Linux
machine in your network instead, each as a server of its own in a [Pterodactyl](https://pterodactyl.io) panel: six
battle servers and one for each of the 434 places of the game, all open at the same time. Nobody waits for a town to
load, and you see the log, CPU and memory of every server in the panel.

A server nobody plays on sleeps: it keeps its map in memory (about 220 MB) and uses no CPU, and wakes with the first
player. All 440 together need about 100 GB of memory. With less, make fewer: `WOR_PLACES=50` before `bash`
(`sudo WOR_PLACES=50 bash setup.sh`) gives the first fifty places, the towns. A place without a server cannot be
entered while the panel is on.

## Setting it up

You need Ubuntu Server 24.04 (nothing else on ports 80 and 8080), an SSH key for it, and `server\` built on this PC
(see the [main README](../README.md)).

1. On this PC: `py -3 pterodactyl\send.py name@machine` copies the game's server files there.
2. On that machine: `sudo bash ~/wor-pterodactyl/setup.sh` installs Docker, the panel and Wings, builds the image,
   makes all servers and starts them. It asks for the password of the panel's admin. Allow twenty minutes.
3. In the panel, top right: your account, *API Credentials*, make a key.
4. On this PC: `py -3 CampaignMP_Phase7\panel_setup.py` (in `server\`) asks for the panel's address and that key.
5. Put `"panel": true` in `server\config.json` and restart the server. `false` brings the battles and towns back to
   this PC.

After a change to the mod do steps 1 and 2 again: only what changed is sent, and the servers restart with it.

The panel and Wings answer only to the local network; they speak plain HTTP. Players from outside need UDP 7300-7739
forwarded to the machine, and `panel_setup.py` then needs your public address as the one the players use.

## What is here

| File | What it does |
| --- | --- |
| `send.py` | sends this folder and the game files |
| `setup.sh` | sets everything up; run it again to update |
| `stack.sh`, `fill.php`, `admin.sh` | parts of `setup.sh`: the containers, the servers in the panel, the first admin |
| `remove.sh` | takes everything away again, Docker too if `setup.sh` brought it |
| `egg-wor-*.json` | the two eggs |
| `image/` | the image: Debian, Wine, the dedicated server; `wor_sleep.c` puts idle servers to sleep |

The [petocharts](https://github.com/smmpanelscripts1/petocharts) add-on draws charts of each server. Put its files in
`pterodactyl/petocharts/` before step 1 and `setup.sh` installs it, with the Blueprint edition of the panel.

The image holds files of the game. Keep it on your machine; do not push it to a registry.

`py -3 tools\smoke_test.py --panel --town --duel` plays a town and a battle in the panel with real games.
`--siege`, `--battle`, `--tournament`, `--lord`, `--social` and `--players 3 --two` work with `--panel` too.
