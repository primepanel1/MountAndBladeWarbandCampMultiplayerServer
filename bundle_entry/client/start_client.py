#!/usr/bin/env python3
"""Pin this bundle as the game root, sync server addresses, open the launcher.

Without this bootstrap the launcher's find_warband_exe() can fall back to the
Steam registry and drive a completely different install, which is exactly what
breaks a portable copy.
"""

from __future__ import annotations

import json
import os
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAUNCHER = HERE / "LAUNCHER_PRIME"
LIT = HERE / "CampaignMP_Phase_Lityum"

SERVER_KEYS = (
    "controller_host",
    "controller_port",
    "controller_alt_ports",
    "battle_host",
    "battle_port",
    "location_host",
    "location_port",
    "ipc_host",
    "ipc_port",
)


def read_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def quiet() -> None:
    """Started from the shortcut (pythonw, no console): say everything in a
    file, and run the helpers without windows of their own."""
    os.environ["WOR_QUIET"] = "1"
    logs = HERE / "logs"
    logs.mkdir(exist_ok=True)
    sys.stdout = sys.stderr = open(logs / "launcher.log", "w", encoding="utf-8", errors="replace", buffering=1)
    sys.path.insert(0, str(LIT))
    from wor_embed import children_die_with_me

    print(children_die_with_me())


def main() -> int:
    if sys.stdout is None:
        quiet()
    launcher_py = LAUNCHER / "launcher.py"
    if not launcher_py.is_file():
        print("launcher.py missing at %s" % launcher_py)
        return 1

    bundle_cfg = read_json(HERE / "config.json")

    # 1) Pin the game root to this bundle so warband_exe.parent == bundle root,
    #    and mark this install as a client so HARITAYA CIK joins the dedicated
    #    server instead of starting its own controller + Location Manager.
    exe = HERE / "mb_warband.exe"
    lp_cfg_path = LAUNCHER / "config.json"
    lp_cfg = read_json(lp_cfg_path)
    wanted = {"client_mode": True}
    if exe.is_file():
        wanted["game_executable"] = str(exe)
    # Editing config.json at the bundle root has to be enough, so mirror the
    # identity keys into the launcher config that _launch_prefs() reads.
    if str(bundle_cfg.get("player_name") or "").strip():
        wanted["player_name"] = str(bundle_cfg["player_name"]).strip()
    if any(lp_cfg.get(k) != v for k, v in wanted.items()):
        lp_cfg.update(wanted)
        try:
            lp_cfg_path.write_text(json.dumps(lp_cfg, indent=2), encoding="utf-8")
            print("client mode on; game root pinned: %s" % exe)
        except OSError as exc:
            print("WARN could not write launcher config: %s" % exc)
    if not exe.is_file():
        print("WARN mb_warband.exe missing at bundle root; launcher may pick the")
        print("     Steam install instead. Set game_executable in config.json.")

    # 2) Push server addresses into the file the phase scripts actually read.
    seeded = {k: bundle_cfg[k] for k in SERVER_KEYS if k in bundle_cfg}
    if seeded:
        target = LIT / "launcher_server.json"
        seeded = {**read_json(target), **seeded}      # keeps the player number of the last login
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(seeded, indent=2), encoding="utf-8")
            print("server: controller=%s:%s  battle=%s:%s  location=%s:%s"
                  % (seeded.get("controller_host"), seeded.get("controller_port"),
                     seeded.get("battle_host"), seeded.get("battle_port"),
                     seeded.get("location_host"), seeded.get("location_port")))
        except OSError as exc:
            print("WARN could not write launcher_server.json: %s" % exc)

    # 3) Run the launcher in-process so its relative imports resolve.
    sys.path.insert(0, str(LAUNCHER))
    runpy.run_path(str(launcher_py), run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
