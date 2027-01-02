"""One battle on a battle server of the panel (panel_api.py).

join_battle.py has written what is fought; here the server gets it, opens
with this battle's map and password, and its result comes back into
battle_cache, where the controller looks for it as always."""
from __future__ import annotations

import json
import secrets
import sys
import time
from pathlib import Path

import battle_server

P7 = Path(__file__).resolve().parents[1] / "server/campaign"
for _p in (P7 / "external_controller", P7):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import battle  # noqa: E402
import panel_api  # noqa: E402

LUA = "game/Modules/LitdumBattle/lua/"
OPEN_SEC, ROUND_SEC, LOOK_SEC = 60.0, 20 * 60.0, 1.5
LEFT_LOOKS = 5       # every so many looks: is anybody still there (the panel allows only so many requests)


def _say(state: str) -> None:
    (battle_server.CACHE / "state.txt").write_text(state + "\n", encoding="ascii")


def open_server(panel, server, state: bytes, password: str) -> bool:
    mark = secrets.token_hex(8)
    panel.write(server, "battle/campaign_state.txt", state)
    panel.write(server, "battle/pass.txt", ("%s\n%s\n" % (password, mark)).encode("ascii"))
    panel.power(server, "restart")
    end = time.time() + OPEN_SEC
    while time.time() < end:
        if (panel.read(server, panel_api.READY_FILE) or "").strip() == mark:
            return True
        time.sleep(0.5)
    return False


def bring_helpers(panel, server, battle_id, done: set) -> None:
    """An ally's army (helper_<battle>_<player>.txt) for the server's Lua,
    which takes helpers.txt in and deletes it."""
    for path in sorted(battle_server.CACHE.glob("helper_%s_*.txt" % battle_id)):
        if path.name not in done and panel.read(server, LUA + "helpers.txt") is None:
            panel.write(server, LUA + "helpers.txt", path.read_bytes())
            done.add(path.name)


def wait_result(panel, server, battle_id) -> str | None:
    end, helped, looks, watch = time.time() + ROUND_SEC, set(), 0, battle.Watch()
    while time.time() < end:
        looks += 1
        try:
            bring_helpers(panel, server, battle_id, helped)
            text = panel.read(server, LUA + "battle_result.txt")
            if not text and looks % LEFT_LOOKS == 0:
                left = watch.look(panel.read(server, LUA + battle.NOW_NAME))
                if left is not None:
                    print("everybody has left the battle" if left else "nobody came to the battle", flush=True)
                    return left or None
        except panel_api.PanelError as exc:      # the battle goes on without the panel
            print("panel: %s" % exc, flush=True)
            text = None
        if text and text.strip():
            time.sleep(0.5)                      # all of it, should it have been halfway
            return panel.read(server, LUA + "battle_result.txt") or text
        time.sleep(LOOK_SEC)
    return None


def find_servers(panel, anew: bool = False) -> list:
    """The panel's battle servers. Listing hundreds of servers takes seconds,
    so they are remembered; run() looks again after each battle."""
    known = battle_server.BASE_CACHE / "panel_servers.json"
    if not anew:
        try:
            return [panel_api.Server(**row) for row in json.loads(known.read_text(encoding="utf-8"))]
        except (OSError, ValueError, TypeError):
            pass
    servers = [s for s in panel.servers() if s.kind == "battle"]
    tmp = known.with_name("panel_servers.%d.tmp" % battle_server.INDEX)
    tmp.write_text(json.dumps([dict(vars(s), password="") for s in servers]), encoding="utf-8")
    tmp.replace(known)
    return servers


def run(panel=None) -> int:
    cache, server = battle_server.CACHE, None
    fight = battle.load(cache) or {}
    try:
        panel = panel or panel_api.Panel()
        servers = find_servers(panel)
        try:
            if battle_server.INDEX < len(servers):
                panel.state(servers[battle_server.INDEX])
        except panel_api.PanelError as exc:
            if exc.code != 404:
                raise
            servers = []                         # it was deleted in the panel
        if battle_server.INDEX >= len(servers):
            servers = find_servers(panel, anew=True)
        if battle_server.INDEX >= len(servers):
            print("the panel has only %d battle servers" % len(servers), flush=True)
            return 2
        server = servers[battle_server.INDEX]
        print("Battle on panel server %s, UDP %d" % (server.id, server.port), flush=True)
        if not open_server(panel, server, (cache / "campaign_state.txt").read_bytes(), str(fight.get("password") or "")):
            print("panel server %s did not open" % server.id, flush=True)
            return 2
        (cache / battle.WHERE_NAME).write_text(json.dumps({"host": panel.host, "port": server.port}), encoding="ascii")
        _say("running")
        text = wait_result(panel, server, fight.get("battle_id"))
        if text is None:
            print("no result", flush=True)
            return 2
        (cache / "battle_result.txt").write_text(text, encoding="utf-8")
        _say("done")
        time.sleep(2.0)                          # the players' programs see it
        return 0
    except (OSError, ValueError, KeyError) as exc:
        print("panel: %s" % exc, flush=True)
        return 2
    finally:
        for path in cache.glob("helper_*.txt"):
            path.unlink(missing_ok=True)
        if server is not None:
            try:                                 # empty and asleep again until the next battle
                panel.delete(server, "battle", ["campaign_state.txt", "pass.txt"])
                panel.power(server, "restart")
            except OSError as exc:
                print("panel: %s" % exc, flush=True)
        _say("idle")
        if server is not None:
            try:
                find_servers(panel, anew=True)
            except (OSError, ValueError, KeyError):
                pass                             # the ones known stay
