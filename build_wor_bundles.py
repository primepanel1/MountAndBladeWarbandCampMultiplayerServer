#!/usr/bin/env python3
"""Build portable server\\ and client\\ bundles for War Of Realms / Litdum.

Real file copies only. Every junction in the live tree is resolved into real
files, so a bundle can be moved to another machine (remote server, desktop)
without the Steam Warband install next to it.

Layout rule
-----------
A bundle root behaves exactly like the Warband install root: phase folders are
direct children. Every script in the project computes the Warband root as
`Path(__file__).parent.parent`, so nothing has to be rewired.

    server\\                          client\\
      CampaignMP_Phase7\\               mb_warband.exe
      CampaignMP_Phase8\\               LAUNCHER_PRIME\\
      CampaignMP_Phase10\\              CampaignMP_Phase_Lityum\\
      CampaignMP_Phase11\\              CampaignMP_Phase7\\
      CampaignMP_Phase_Lityum\\         ...
      LAUNCHER_PRIME\\  (banners)       start_client.bat
      start_server.bat

Usage
-----
    py -3 build_wor_bundles.py --dry-run              # sizes only, copies nothing
    py -3 build_wor_bundles.py --target server
    py -3 build_wor_bundles.py --target client
    py -3 build_wor_bundles.py --target both --out D:\\WoR
    py -3 build_wor_bundles.py --target client --clients 3    # client_a, _b, _c for tests on one PC

Notes
-----
robocopy is used without /XJ on purpose: that makes it walk junction points and
write real files at the destination. /XJ would preserve them as links, which is
what we must avoid.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

# This script lives in <Install>/dev/. Sources are next to it; live bundles and
# Steam engine assets live one level up in the Warband install root.
DEV = Path(__file__).resolve().parent
INSTALL = DEV.parent
WARBAND = DEV  # phase sources (CampaignMP_*, LAUNCHER_PRIME, WSE2)
ENGINE_ROOT = INSTALL  # Data/Textures/mb_warband.exe etc.

# Directory names never worth copying into a bundle.
PRUNE_DIRS = (
    "__pycache__",
    "Logs",
    "Dumps",
    "appdata",
    ".git",
    ".mypy_cache",
    ".pytest_cache",
)

# Warband engine asset folders. With --layout per-phase these are copied into
# every phase runtime that needs them (that is what the current junction setup
# does, just with links).
ENGINE_DIRS = (
    "Data",
    "DirectX",
    "GLShaders",
    "GLShadersOptimized",
    "Skins",
    "Sounds",
    "Textures",
    "TexturesHD",
    "music",
    "languages",
    "CommonRes",
)

# Loose files the WSE2 runtimes expect next to the exe.
ENGINE_FILES = (
    "fmodex.dll",
    "fmodex64.dll",
    "zlib1.dll",
    "SkinMagic.dll",
    "input.ini",
    "main.bmp",
    "rgl_config.txt",
)


# --------------------------------------------------------------------------- #
# size helpers
# --------------------------------------------------------------------------- #

def dir_size(path: Path) -> int:
    """Bytes under path. Junctions are followed, mirroring what robocopy copies."""
    if not path.exists():
        return 0
    total = 0
    stack = [path]
    seen: set[str] = set()
    while stack:
        cur = stack.pop()
        try:
            real = str(cur.resolve())
        except OSError:
            continue
        if real in seen:
            continue
        seen.add(real)
        try:
            entries = list(cur.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir():
                    if entry.name in PRUNE_DIRS:
                        continue
                    stack.append(entry)
                elif entry.is_file():
                    total += entry.stat().st_size
            except OSError:
                continue
    return total


def human(nbytes: int) -> str:
    if nbytes >= 1 << 30:
        return "%.2f GB" % (nbytes / (1 << 30))
    return "%.0f MB" % (nbytes / (1 << 20))


def free_space(path: Path) -> int:
    probe = path
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    return shutil.disk_usage(str(probe)).free


# --------------------------------------------------------------------------- #
# copy primitives
# --------------------------------------------------------------------------- #

class Copier:
    def __init__(self, dry_run: bool) -> None:
        self.dry_run = dry_run
        self.planned = 0
        self.errors: list[str] = []

    def tree(self, src: Path, dst: Path, *, label: str = "") -> None:
        """Copy a whole directory tree, resolving junctions into real files."""
        if not src.exists():
            print("  skip (missing) %s" % src)
            return
        size = dir_size(src)
        self.planned += size
        name = label or src.name
        print("  %-46s %10s" % (name, human(size)))
        if self.dry_run:
            return
        dst.mkdir(parents=True, exist_ok=True)
        args = [
            "robocopy",
            str(src),
            str(dst),
            "/E",
            "/COPY:DAT",
            "/R:1",
            "/W:1",
            "/NFL",
            "/NDL",
            "/NJH",
            "/NJS",
            "/nc",
            "/ns",
            "/np",
        ]
        for pruned in PRUNE_DIRS:
            args += ["/XD", pruned]
        rc = subprocess.call(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if rc >= 8:
            msg = "robocopy rc=%s  %s -> %s" % (rc, src, dst)
            self.errors.append(msg)
            print("    ERROR", msg)

    def files(self, src_dir: Path, dst_dir: Path, names: tuple[str, ...]) -> None:
        for name in names:
            src = src_dir / name
            if not src.is_file():
                continue
            self.planned += src.stat().st_size
            if self.dry_run:
                continue
            dst_dir.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(src, dst_dir / name)
            except OSError as exc:
                self.errors.append("%s: %s" % (src, exc))

    def glob(self, src_dir: Path, dst_dir: Path, pattern: str) -> None:
        if not src_dir.is_dir():
            return
        for src in sorted(src_dir.glob(pattern)):
            # somebody's login and the servers he knows stay on his own PC
            if not src.is_file() or src.name in ("session.json", "known_servers.json", "local_door.key"):
                continue
            self.planned += src.stat().st_size
            if self.dry_run:
                continue
            dst_dir.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(src, dst_dir / src.name)
            except OSError as exc:
                self.errors.append("%s: %s" % (src, exc))

    def loose(self, src_dir: Path, dst_dir: Path) -> None:
        """Every regular file sitting directly in src_dir.

        A fixed extension list kept missing things the engine needs next to the
        exe (shader headers such as Fxaa3_11.h), so take them all.
        """
        if not src_dir.is_dir():
            return
        try:
            entries = sorted(src_dir.iterdir())
        except OSError:
            return
        for src in entries:
            if not src.is_file() or src.suffix.lower() == ".log":
                continue
            self.planned += src.stat().st_size
            if self.dry_run:
                continue
            dst_dir.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(src, dst_dir / src.name)
            except OSError as exc:
                self.errors.append("%s: %s" % (src, exc))

    def one(self, src: Path, dst: Path) -> None:
        if not src.is_file():
            print("  skip (missing) %s" % src)
            return
        self.planned += src.stat().st_size
        if self.dry_run:
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(src, dst)
        except OSError as exc:
            self.errors.append("%s: %s" % (src, exc))


def engine_into(cp: Copier, src_runtime: Path, dst_runtime: Path, label: str) -> None:
    """Real copies of the engine asset folders the junctions used to provide.

    Read from the phase runtime itself, not the Warband root: a phase runtime can
    carry engine files the root does not have. core_physics_materials.brf is one,
    and a dedicated server refuses to boot without it.
    """
    print("  -- engine assets for %s --" % label)
    for name in ENGINE_DIRS:
        src = src_runtime / name
        if not src.exists():
            src = ENGINE_ROOT / name
        cp.tree(src, dst_runtime / name, label="%s/%s" % (label, name))
    cp.loose(src_runtime, dst_runtime)
    cp.files(ENGINE_ROOT, dst_runtime, ENGINE_FILES)


# --------------------------------------------------------------------------- #
# server bundle
# --------------------------------------------------------------------------- #

def link_litdum_battle_junction(bundle_root: Path) -> None:
    """Point Phase8 LitdumBattle at the Lityum copy so python and game share lua/."""
    if sys.platform != "win32":
        print("  skip LitdumBattle junction (non-Windows)")
        return
    lit_mod = bundle_root / "CampaignMP_Phase_Lityum" / "runtime" / "Modules" / "LitdumBattle"
    p8_mod = bundle_root / "CampaignMP_Phase8" / "runtime" / "Modules" / "LitdumBattle"
    if not lit_mod.is_dir():
        print("  WARN LitdumBattle source missing at %s" % lit_mod)
        return
    if p8_mod.exists():
        rc = subprocess.call(
            ["cmd", "/c", "fsutil", "reparsepoint", "query", str(p8_mod)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if rc == 0:
            subprocess.call(["cmd", "/c", "rmdir", str(p8_mod)])
        elif p8_mod.is_dir():
            shutil.rmtree(p8_mod)
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(p8_mod), str(lit_mod)])
    if rc == 0:
        print("  LitdumBattle junction OK: Phase8 -> Lityum")
    else:
        print("  WARN mklink failed (%s -> %s); battle IPC may desync" % (p8_mod, lit_mod))


def build_server(out: Path, cp: Copier) -> None:
    print("\n=== SERVER bundle -> %s ===" % out)

    # --- Phase 7: HTTP controller + shared helpers -------------------------- #
    p7 = WARBAND / "CampaignMP_Phase7"
    d7 = out / "CampaignMP_Phase7"
    cp.tree(p7 / "external_controller", d7 / "external_controller")
    cp.files(
        p7,
        d7,
        (
            "phase7_clients.py",
            "window_util.py",
            "profiles_util.py",
            "setup_runtime.py",
            "join_battle.py",
            "server_passwords.py",
            "panel_api.py",
            "panel_setup.py",
            "start_phase8.py",
        ),
    )

    # --- Phase 8 runtime: battle dedicated (UDP 7248) ----------------------- #
    p8 = WARBAND / "CampaignMP_Phase8"
    d8 = out / "CampaignMP_Phase8"
    cp.glob(p8, d8, "*.py")
    cp.glob(p8, d8, "*.txt")
    cp.glob(p8, d8, "*.ini")
    r8 = p8 / "runtime"
    dr8 = d8 / "runtime"
    engine_into(cp, r8, dr8, "Phase8/runtime")
    for mod in ("LitdumBattle", "Native", "Phase8Battle"):
        cp.tree(r8 / "Modules" / mod, dr8 / "Modules" / mod, label="Phase8/Modules/%s" % mod)

    # --- Phase 10: location registry + LocationMP + dedicated --------------- #
    p10 = WARBAND / "CampaignMP_Phase10"
    d10 = out / "CampaignMP_Phase10"
    cp.glob(p10, d10, "*.py")
    cp.glob(p10, d10, "*.json")
    cp.glob(p10, d10, "*.txt")
    cp.glob(p10, d10, "*.lua")
    r10 = p10 / "runtime"
    dr10 = d10 / "runtime"
    engine_into(cp, r10, dr10, "Phase10/runtime")
    cp.tree(r10 / "Modules" / "LocationMP", dr10 / "Modules" / "LocationMP",
            label="Phase10/Modules/LocationMP")

    # --- Phase 11: location manager ---------------------------------------- #
    cp.tree(WARBAND / "CampaignMP_Phase11", out / "CampaignMP_Phase11")

    # --- Litdum: battle prep + shared config ------------------------------- #
    lit = WARBAND / "CampaignMP_Phase_Lityum"
    dlit = out / "CampaignMP_Phase_Lityum"
    cp.files(
        lit,
        dlit,
        (
            "launcher_server.py",
            "launcher_server.json",
            "join_battle.py",
            "start_litdum_battle.py",
            "start_battle_daemon.py",
            "panel_battle.py",
            "run_battle_dedicated_console.py",
            "battle_server.py",
            "start_battle_bridge.py",
            "start_battle_stack_sync.py",
            "start_net_link.py",
            "setup_litdum_battle.py",
            "patch_litdum_battle.py",
            "lua_battle.lua",
            "LitdumBattle.txt",
            "campaign_state.txt",
            "wor_layout.py",
            "wor_embed.py",
            "install_paths.py",
            "console_tile.py",
        ),
    )
    cp.files(
        lit / "litdum_src",
        dlit / "litdum_src",
        ("ID_items.py",),
    )
    cp.files(
        WARBAND / "CampaignMP_Phase7" / "Module_system 1.171",
        out / "CampaignMP_Phase7" / "Module_system 1.171",
        ("ID_items.py",),
    )
    # start_server.py runs this controller, so it has to travel with the bundle.
    cp.tree(lit / "external_controller", dlit / "external_controller",
            label="Litdum/external_controller")
    cp.tree(lit / "runtime" / "Modules" / "LitdumBattle",
            dlit / "runtime" / "Modules" / "LitdumBattle",
            label="Litdum/Modules/LitdumBattle")

    # --- WSE2 binaries ------------------------------------------------------ #
    cp.tree(WARBAND / "CampaignMP_WSE2_PoC" / "wse2_dist",
            out / "CampaignMP_WSE2_PoC" / "wse2_dist",
            label="WSE2_PoC/wse2_dist")

    # --- console banners (scripts import LAUNCHER_PRIME\console_banner) ---- #
    lp = WARBAND / "LAUNCHER_PRIME"
    dlp = out / "LAUNCHER_PRIME"
    cp.files(lp, dlp, ("console_banner.py", "launch_with_banner.py"))
    cp.glob(lp, dlp, "*ascii*.txt")

    if not cp.dry_run:
        write_server_entry(out)
        copy_entry_overlay(out, "server")
        link_litdum_battle_junction(out)


# --------------------------------------------------------------------------- #
# client bundle
# --------------------------------------------------------------------------- #

def build_client(out: Path, cp: Copier, copy: int = 0) -> None:
    print("\n=== CLIENT bundle -> %s ===" % out)

    # --- launcher ----------------------------------------------------------- #
    cp.tree(WARBAND / "LAUNCHER_PRIME", out / "LAUNCHER_PRIME")

    # find_warband_exe() looks for mb_warband.exe next to the launcher / root.
    cp.one(ENGINE_ROOT / "mb_warband.exe", out / "mb_warband.exe")
    cp.tree(ENGINE_ROOT / "languages", out / "languages", label="root/languages")

    # --- Litdum campaign --------------------------------------------------- #
    lit = WARBAND / "CampaignMP_Phase_Lityum"
    dlit = out / "CampaignMP_Phase_Lityum"
    cp.glob(lit, dlit, "*.py")
    cp.glob(lit, dlit, "*.lua")
    cp.glob(lit, dlit, "*.json")
    cp.glob(lit, dlit, "*.txt")
    cp.tree(lit / "litdum_src", dlit / "litdum_src")
    cp.tree(lit / "external_controller", dlit / "external_controller")
    cp.tree(lit / "runtime" / "boot_art", dlit / "runtime" / "boot_art")
    for mod in ("LitdumSrc", "LitdumSrcA", "LitdumBattle"):
        cp.tree(lit / "runtime" / "Modules" / mod,
                dlit / "runtime" / "Modules" / mod,
                label="Litdum/Modules/%s" % mod)

    # --- Phase 7 runtime: WSE2 client exes + engine ------------------------ #
    p7 = WARBAND / "CampaignMP_Phase7"
    d7 = out / "CampaignMP_Phase7"
    cp.glob(p7, d7, "*.py")
    cp.tree(p7 / "Module_system 1.171", d7 / "Module_system 1.171")
    cp.tree(p7 / "external_controller", d7 / "external_controller")
    r7 = p7 / "runtime"
    dr7 = d7 / "runtime"
    engine_into(cp, r7, dr7, "Phase7/runtime")
    for mod in (
        "Native",
        "RemotePlayerPhase7A",
        "RemotePlayerPhase7B",
        "WSE2PoCConnect",
        "LitdumSrc",
        "LitdumSrcA",
    ):
        cp.tree(r7 / "Modules" / mod, dr7 / "Modules" / mod,
                label="Phase7/Modules/%s" % mod)

    # --- Phase 8: A7+B7 battle path ---------------------------------------- #
    p8 = WARBAND / "CampaignMP_Phase8"
    d8 = out / "CampaignMP_Phase8"
    cp.glob(p8, d8, "*.py")
    cp.glob(p8, d8, "*.txt")
    r8 = p8 / "runtime"
    dr8 = d8 / "runtime"
    engine_into(cp, r8, dr8, "Phase8/runtime")
    for mod in ("LitdumBattle", "Native", "Phase8Battle"):
        cp.tree(r8 / "Modules" / mod, dr8 / "Modules" / mod,
                label="Phase8/Modules/%s" % mod)

    # --- Phase 10: LocationMP client --------------------------------------- #
    p10 = WARBAND / "CampaignMP_Phase10"
    d10 = out / "CampaignMP_Phase10"
    cp.glob(p10, d10, "*.py")
    cp.glob(p10, d10, "*.json")
    cp.glob(p10, d10, "*.txt")
    cp.glob(p10, d10, "*.lua")
    r10 = p10 / "runtime"
    dr10 = d10 / "runtime"
    engine_into(cp, r10, dr10, "Phase10/runtime")
    cp.tree(r10 / "Modules" / "LocationMP", dr10 / "Modules" / "LocationMP",
            label="Phase10/Modules/LocationMP")

    # --- Phase 11: bridge IPC client + seamless lua ------------------------ #
    cp.tree(WARBAND / "CampaignMP_Phase11", out / "CampaignMP_Phase11")

    # --- PausePoC helpers (optional; skip if pruned from dev) -------------- #
    poc = WARBAND / "CampaignMP_PausePoC"
    if poc.is_dir():
        dpoc = out / "CampaignMP_PausePoC"
        cp.glob(poc, dpoc, "*.py")
        cp.tree(poc / "runtime", dpoc / "runtime")

    # --- Phase 5 (optional A5+B5 test button) ------------------------------ #
    p5 = WARBAND / "CampaignMP_Phase5"
    if p5.is_dir():
        cp.tree(p5, out / "CampaignMP_Phase5")

    # --- WSE2 binaries ------------------------------------------------------ #
    cp.tree(WARBAND / "CampaignMP_WSE2_PoC" / "wse2_dist",
            out / "CampaignMP_WSE2_PoC" / "wse2_dist",
            label="WSE2_PoC/wse2_dist")

    if not cp.dry_run:
        write_client_entry(out, copy)
        copy_entry_overlay(out, "client")


# --------------------------------------------------------------------------- #
# entry-point files written into the bundles
# --------------------------------------------------------------------------- #

SERVER_README = """WoR SERVER bundle
=================

Self-contained. No junctions, no dependency on the Steam Warband install.
Copy this whole folder to the server machine and run:

    start_server.bat

What comes up
-------------
  Controller, player link    TCP 27101 (encrypted)    console 1
  Owner's tools              TCP 27100, this PC only
  Location manager           TCP 8765, this PC only   console 2
  Location dedicated servers UDP 7250+                spawned by the manager
  Battle servers             UDP 7248, 7247 ...       one per battle, the first always on

config.json
-----------
  bind_host             0.0.0.0 listens on every interface
  controller_port       owner's tools; players connect to the next port
  cheat_check           "block" (default) refuses impossible gains and puts the
                        player back; "log" only writes them down
  players_simulate      true: a player's PC runs the world when there is no
                        world host. For tests only, he can then invent anything
  battle_port           UDP battle dedicated
  battle_servers        how many battles may run at the same time (4; at most 8).
                        Each needs its own port, counted down from 7248, and
                        roughly one processor core while it runs
  panel                 true: the battles and the towns run in a Pterodactyl
                        panel on another machine, not on this PC. First run
                        CampaignMP_Phase7\\panel_setup.py once
  location_base_port    first UDP port for location dedications
  ipc_port              manager IPC

Firewall
--------
Allow inbound TCP 27101 and UDP 7241-7248, 7250-7749. Nothing else.

Players and accounts
--------------------
On its first start the server writes eight invite codes, one per player, to
CampaignMP_Phase7\\secrets\\INVITE_CODES.txt. Give each player one, with this
machine's address; he registers in the login window. More codes, kick, ban, a
new password, and what the cheat check found: accounts.bat

Whoever logs in from a new PC is asked whether this is the right server. Tell
him its code: accounts.bat code

CampaignMP_Phase7\\wor.db holds the accounts and the whole world: back it up.
CampaignMP_Phase7\\secrets holds the server's keys: never give that folder away.

LitdumBattle IPC
----------------
On startup, start_server.py creates a junction so Phase8 and Lityum share one
LitdumBattle folder (team.txt, battle_result.txt, etc.). Requires the bundle
to live on one volume (normal for a copied folder).

Distributed battle
------------------
On Accept the server runs the dedicated only (--dedicated-only). Each client
bundle launches its own p8 battle client via start_battle_bridge.py and uploads
party stacks via start_battle_stack_sync.py.
"""

CLIENT_README = """WoR CLIENT bundle
=================

Self-contained. No junctions, no dependency on the Steam Warband install.
Copy this whole folder anywhere (desktop is fine) and run:

    start_client.bat

The launcher opens. OYUNA BASLA -> profile -> HARITAYA CIK starts one game
client that connects to the configured server.

config.json (server addresses)
------------------------------
  controller_host   campaign HTTP controller (poll / challenge)
  controller_port   default 27100
  battle_host       battle dedicated machine
  battle_port       default 7248
  location_host     location dedicated machine
  location_port     default 7250

You only need the server's address: the login window that opens first asks for
it and fills these in. A new player also needs an invite code from the owner.

Everything here is also editable in the launcher: FERMANLAR (settings) is a
full page with player identity and every server address. Saving there writes
both this config.json and the runtime files the phase scripts read.

Two clients on one PC
---------------------
For tests only: every copy needs its own folder and its own account.

    py -3 build_wor_bundles.py --target client --clients 2

That writes client_a\\ and client_b\\. Start them one at a time and let the first
reach the menu before starting the second.
"""


def copy_entry_overlay(out: Path, kind: str) -> None:
    """The start scripts (bundle_entry/<kind>)."""
    for src in sorted((DEV / "bundle_entry" / kind).glob("*.*")):
        shutil.copy2(src, out / src.name)


def write_server_entry(out: Path) -> None:
    (out / "README.txt").write_text(SERVER_README, encoding="utf-8")
    cfg = {
        "bind_host": "0.0.0.0",
        "controller_port": 27100,
        "controller_alt_ports": "8080,80",
        "battle_port": 7248,
        "location_base_port": 7250,
        "ipc_port": 8765,
    }
    (out / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print("  wrote config.json / README.txt")


def write_client_entry(out: Path, copy: int = 0) -> None:
    (out / "README.txt").write_text(CLIENT_README, encoding="utf-8")
    cfg_path = out / "config.json"
    cfg: dict = {}
    launcher_cfg = out / "LAUNCHER_PRIME" / "config.json"
    if launcher_cfg.is_file():
        try:
            cfg = json.loads(launcher_cfg.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            cfg = {}
    cfg.update(
        {
            "player_name": "Player",       # both come from the login
            "player_slot": 0,
            "controller_host": "127.0.0.1",
            "controller_port": 27100,
            "controller_alt_ports": "8080,80",
            "battle_host": "127.0.0.1",
            "battle_port": 7248,
            "location_host": "127.0.0.1",
            "location_port": 7250,
            "ipc_host": "127.0.0.1",
            "ipc_port": 8765,
        }
    )
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")

    try:
        lp = json.loads(launcher_cfg.read_text(encoding="utf-8")) if launcher_cfg.is_file() else {}
        if not isinstance(lp, dict):
            lp = {}
    except (OSError, json.JSONDecodeError):
        lp = {}
    lp.update({"client_mode": True})
    launcher_cfg.parent.mkdir(parents=True, exist_ok=True)
    launcher_cfg.write_text(json.dumps(lp, indent=2), encoding="utf-8")

    # A stale launcher_server.json copied from the dev tree would shadow the
    # bundle's config.json, so seed it from the same values.
    server_keys = (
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
    seeded = {key: cfg[key] for key in server_keys if key in cfg}
    lit_cfg = out / "CampaignMP_Phase_Lityum" / "launcher_server.json"
    lit_cfg.parent.mkdir(parents=True, exist_ok=True)
    lit_cfg.write_text(json.dumps(seeded, indent=2), encoding="utf-8")
    (lit_cfg.parent / "client_copy.txt").write_text("%d\n" % copy, encoding="ascii")
    print("  wrote config.json / launcher_server.json / README.txt")


# --------------------------------------------------------------------------- #

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", choices=("server", "client", "both"), default="both")
    ap.add_argument("--out", default=str(INSTALL),
                    help="parent folder for server\\ and client\\ (default: Warband install root)")
    ap.add_argument("--dry-run", action="store_true",
                    help="report sizes, copy nothing")
    ap.add_argument("--clean", action="store_true",
                    help="delete an existing bundle folder first")
    ap.add_argument("--clients", type=int, choices=range(1, 9), metavar="N",
                    help="for tests on one PC: this many client folders, client_a\\ client_b\\ ... "
                         "(folders already there are left alone)")
    args = ap.parse_args()

    out_parent = Path(args.out).resolve()
    started = time.time()
    cp = Copier(args.dry_run)

    jobs: list[tuple[str, Path, int]] = []
    if args.target in ("server", "both"):
        jobs.append(("server", out_parent / "server", 0))
    if args.target in ("client", "both"):
        if args.clients:
            for n in range(args.clients):
                folder = out_parent / ("client_" + "abcdefgh"[n])
                if folder.exists() and not args.clean:
                    print("%s is already there, left alone" % folder)
                else:
                    jobs.append(("client", folder, n))
        else:
            jobs.append(("client", out_parent / "client", 0))

    for kind, dest, copy in jobs:
        if args.clean and dest.exists() and not args.dry_run:
            print("removing existing %s" % dest)
            shutil.rmtree(dest, ignore_errors=True)
        before = cp.planned
        if kind == "server":
            build_server(dest, cp)
        else:
            build_client(dest, cp, copy)
        print("--- %s subtotal %s ---" % (dest.name, human(cp.planned - before)))

    print()
    print("=" * 58)
    print("total %s" % human(cp.planned))
    print("free on target drive %s" % human(free_space(out_parent)))
    if args.dry_run:
        print("DRY RUN - nothing was copied")
    else:
        print("elapsed %.1f min" % ((time.time() - started) / 60.0))
    if cp.errors:
        print("\n%d error(s):" % len(cp.errors))
        for line in cp.errors[:20]:
            print("  " + line)
        return 1
    if not args.dry_run:
        # Bundle copies bring back the Workshop's Litdum texts (tr csv etc.).
        rebrand = Path(__file__).resolve().parent / "CampaignMP_Phase_Lityum" / "wor_rebrand_text.py"
        if rebrand.is_file():
            subprocess.call([sys.executable, str(rebrand)])
    print("=" * 58)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
