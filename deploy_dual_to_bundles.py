"""Copy the LitdumSrcA build and its sidecars into the live bundles.

Faster than build_wor_bundles.py (which rebuilds whole bundles and rewrites
their config.json). Only the files below are copied; bundle configs, saves and
logs are left alone. Run after build_litdum_dual.py, with server and clients
closed.

Usage: py -3 deploy_dual_to_bundles.py [--dry-run]
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

DEV = Path(__file__).resolve().parent
ROOT = DEV.parent
CLIENTS = tuple(n for n in ("client", *("client_" + c for c in "abcdefgh")) if (ROOT / n).is_dir())
BUNDLES = ("server", *CLIENTS)
LIT = "game"

# (source relative to dev, destination relative to bundle)
FILES = (
    (LIT + "/map_lua.py", LIT + "/map_lua.py"),
    # Battle client/dedicated Lua; start_battle_bridge copies it to
    # LitdumBattle/lua/main.lua when a battle client starts.
    (LIT + "/lua_battle.lua", LIT + "/lua_battle.lua"),
    (LIT + "/start_battle_bridge.py", LIT + "/start_battle_bridge.py"),
    (LIT + "/start_net_link.py", LIT + "/start_net_link.py"),
    (LIT + "/server_access.py", LIT + "/server_access.py"),
    (LIT + "/player_sheet.py", LIT + "/player_sheet.py"),
    (LIT + "/login_dialog.py", LIT + "/login_dialog.py"),
    (LIT + "/launcher_server.py", LIT + "/launcher_server.py"),
    (LIT + "/start_location_bridge.py", LIT + "/start_location_bridge.py"),
    (LIT + "/start_battle_daemon.py", LIT + "/start_battle_daemon.py"),
    (LIT + "/start_litdum_battle.py", LIT + "/start_litdum_battle.py"),
    (LIT + "/battle_server.py", LIT + "/battle_server.py"),
    (LIT + "/patch_litdum_battle.py", LIT + "/patch_litdum_battle.py"),
    (LIT + "/run_battle_dedicated_console.py", LIT + "/run_battle_dedicated_console.py"),
    (LIT + "/LitdumBattle.txt", LIT + "/LitdumBattle.txt"),
    ("server/towns/LocationMP.txt", "server/towns/LocationMP.txt"),
    ("server/towns/lua_location.lua", "server/towns/lua_location.lua"),
    ("server/towns/start_location_test.py", "server/towns/start_location_test.py"),
    ("server/towns/lua_location.lua", "server/towns/runtime/Modules/LocationMP/lua/main.lua"),
    *(("server/towns/" + n,) * 2 for n in ("people.lua", "spawn_profiles.lua")),
    *(("server/towns/" + n, "server/towns/runtime/Modules/LocationMP/lua/" + n) for n in ("people.lua", "spawn_profiles.lua")),
    ("server/towns/manager/start_location_manager.py", "server/towns/manager/start_location_manager.py"),
    ("server/towns/manager/start_server_manager_gui.py", "server/towns/manager/start_server_manager_gui.py"),
    ("server/towns/manager/location_manager/ipc/__init__.py", "server/towns/manager/location_manager/ipc/__init__.py"),
    *(("server/towns/manager/" + n,) * 2 for n in ("location_manager_config.json", "location_manager/manager.py",
                                                 "location_manager/models.py", "location_manager/ipc/protocol.py")),
    ("server/towns/manager/location_manager/backends/native_windows.py",
     "server/towns/manager/location_manager/backends/native_windows.py"),
    ("server/campaign/server_passwords.py", "server/campaign/server_passwords.py"),
    ("server/campaign/external_controller/wor_tls.py", "server/campaign/external_controller/wor_tls.py"),
    ("server/campaign/external_controller/wor_version.py", "server/campaign/external_controller/wor_version.py"),
    *((LIT + "/" + n, LIT + "/" + n) for n in ("install_paths.py", "wor_embed.py", "install_shared_places.py", "install_boot_art.py", "esc_menu.py", "menu/esc_panel.png",
                                               "setup_litdum_battle.py", "start_litdum.py")),
    *(("server/towns/" + n,) * 2 for n in ("setup_location_mp.py", "setup_location_camp.py")),
    ("server/campaign/external_controller/pg_server.py", "server/campaign/external_controller/pg_server.py"),
    ("server/campaign/external_controller/store.py", "server/campaign/external_controller/store.py"),
    ("server/campaign/external_controller/audit.py", "server/campaign/external_controller/audit.py"),
    *(("server/campaign/external_controller/" + n,) * 2 for n in ("realm.py", "trade.py", "toll.py", "social.py", "towns.py", "siege.py", "kingdom.py", "arena.py", "reach.py")),
    ("server/campaign/external_controller/accounts.py", "server/campaign/external_controller/accounts.py"),
    (LIT + "/start_battle_stack_sync.py", LIT + "/start_battle_stack_sync.py"),
    (LIT + "/join_battle.py", LIT + "/join_battle.py"),
    (LIT + "/wor_console_hub.py", LIT + "/wor_console_hub.py"),
    # World host (number 100): installed into the server bundle by setup_world_host.py
    (LIT + "/start_world_host.py", LIT + "/start_world_host.py"),
    (LIT + "/setup_world_host.py", LIT + "/setup_world_host.py"),
    (LIT + "/start_litdum_client.py", LIT + "/start_litdum_client.py"),
    ("server/campaign/external_controller/link_server.py",
     "server/campaign/external_controller/link_server.py"),
    ("server/campaign/external_controller/controller.py",
     "server/campaign/external_controller/controller.py"),
    # Lityum wrapper (battle end -> DUEL closed); the hub runs this one.
    (LIT + "/external_controller/controller.py", LIT + "/external_controller/controller.py"),
    ("server/campaign/external_controller/battle.py",
     "server/campaign/external_controller/battle.py"),
    ("server/campaign/external_controller/protocol.py",
     "server/campaign/external_controller/protocol.py"),
    # Engine-menu clicker (watches menu_ready.txt)
    ("game/menu/start_pause_poc.py", "game/menu/start_pause_poc.py"),
    *((p, p) for p in ("launcher/mount_launcher/" + f for f in (
        "app.py", "services/__init__.py", "services/language.py", "services/pause_poc.py",
        "services/server_sync.py", "services/warband_worker.py", "services/brf_reader.py",
        "views/main_menu.py", "views/profile_hub.py", "views/settings_page.py"))),
)

MODULES = ("LitdumSrcA",)
# Battles and towns: every player and the server need the same compiled text.
FIGHT_MODULES = ((LIT + "/runtime/Modules/LitdumBattle",
                  (LIT + "/runtime/Modules/LitdumBattle", "server/battle/runtime/Modules/LitdumBattle")),
                 ("server/towns/runtime/Modules/LocationMP", ("server/towns/runtime/Modules/LocationMP",)))
# Text of the engine's own screens (network error boxes, server list ...),
# read by Warband from Modules/<mod>/languages/<lang>/ui.csv over the game's
# languages folder. Checked live 12.12.2026 (ui_camp on the map bar).
UI_TEXT = LIT + "/ui_text"
UI_MODULES = ("LitdumSrcA", "LitdumBattle")
UI_MODULE_HOMES = (LIT + "/runtime/Modules", "server/campaign/runtime/Modules", "server/battle/runtime/Modules")
MODULE_HOMES = (LIT + "/runtime/Modules", "server/campaign/runtime/Modules")
# WSE2 native layer (12.12.2026): FFI-enabled LuaJIT built by
# wse2_native/build_luajit_ffi.py (same commit + WSE2 sandbox as the stock
# DLL) and wor_native.lua (hooks). Clients only; the dedicated server keeps
# the stock DLL. The stock DLL is kept once as lua51.dll.wse2_orig.
NATIVE_DLL = "wse2_native/out/lua51.dll"
NATIVE_RUNTIMES = ("server/campaign/runtime",  # campaign
                   "server/battle/runtime",  # battle client
                   "server/towns/runtime")  # towns
NATIVE_LUA = "wse2_native/wor_native.lua"


def copy(src: Path, dst: Path, dry: bool) -> bool:
    if not src.is_file():
        print("  missing source", src)
        return False
    if not dst.parent.is_dir():
        return False
    if dst.is_file() and dst.read_bytes() == src.read_bytes():
        return False
    print("  ", dst.relative_to(ROOT))
    if not dry:
        shutil.copy2(str(src), str(dst))
    return True


# A bundle's own: the player's character and what the scripts there write.
OWN = {"game/menu/character.json"}


def sources() -> list:
    """Every source file of the game, the servers and the launcher."""
    names = subprocess.run(["git", "ls-files", "-z", "game", "server", "launcher"], cwd=DEV,
                           capture_output=True, check=True).stdout.decode("utf-8").split("\0")
    return [n for n in names if n and n not in OWN]


def main() -> int:
    dry = "--dry-run" in sys.argv
    sys.path[:0] = [str(DEV / "tools"), str(DEV / LIT)]
    import build_launcher
    import get_postgres
    import map_lua
    import new_folders

    old = [n for n in BUNDLES if new_folders.old_names(ROOT / n)]
    if old:
        sys.exit("%s: still the old folder names. First: py -3 tools/new_folders.py %s"
                 % (", ".join(old), " ".join("../" + n for n in old)))
    total = 0
    tracked = sources()
    for bundle in BUNDLES:
        broot = ROOT / bundle
        if not broot.is_dir():
            continue
        print("==", bundle)
        for rel_src, rel_dst in FILES:
            total += copy(DEV / rel_src, broot / rel_dst, dry)
        # The list above is what a bundle needs; what else it has must not stay
        # behind either (31.12.2026: files with the old folder names, 24 in a client).
        for name in tracked:
            if (broot / name).is_file():
                total += copy(DEV / name, broot / name, dry)
        if not dry:
            (broot / LIT / "map").mkdir(exist_ok=True)
            (broot / LIT / "lua_dual.lua").unlink(missing_ok=True)      # until 2.1.2027: the whole in one file
        for piece in map_lua.FILES:
            total += copy(piece, broot / LIT / "map" / piece.name, dry)
        if bundle in CLIENTS:
            if not dry:
                (broot / "launcher" / "pictures").mkdir(parents=True, exist_ok=True)
            for pic in (DEV / "launcher" / "pictures").glob("*.jpg"):
                total += copy(pic, broot / "launcher" / "pictures" / pic.name, dry)
        for entry in (DEV / "bundle_entry" / bundle.split("_")[0]).glob("*.*"):
            total += copy(entry, broot / entry.name, dry)
        for src_py in (DEV / LIT / "litdum_src").glob("module_*.py"):
            total += copy(src_py, broot / LIT / "litdum_src" / src_py.name, dry)
        for mod in MODULES:
            src_mod = DEV / LIT / "runtime" / "Modules" / mod
            for home in MODULE_HOMES:
                dst_mod = broot / home / mod
                if not dst_mod.is_dir():
                    continue
                # Compiled module text. game_variables.txt comes from the
                # Workshop copy and differs per bundle; leave it.
                for f in src_mod.glob("*.txt"):
                    if f.name == "game_variables.txt":
                        continue
                    total += copy(f, dst_mod / f.name, dry)
                # Only main.lua is ours (map_lua.py). The other lua files
                # come from Phase 10/11 and are deployed with those phases.
                if not dry and map_lua.write(dst_mod / "lua" / "main.lua"):
                    print("  ", (dst_mod / "lua" / "main.lua").relative_to(ROOT))
                    total += 1
        for src_mod, homes in FIGHT_MODULES:
            for home in homes:
                for f in (DEV / src_mod).glob("*.txt"):
                    if f.name != "game_variables.txt":
                        total += copy(f, broot / home / f.name, dry)
        for lang_dir in (DEV / UI_TEXT).iterdir():
            for mod in UI_MODULES:
                for home in sorted(set(UI_MODULE_HOMES)):
                    dst_mod = broot / home / mod
                    if not dst_mod.is_dir():
                        continue
                    (dst_mod / "languages" / lang_dir.name).mkdir(parents=True, exist_ok=True)
                    total += copy(lang_dir / "ui.csv", dst_mod / "languages" / lang_dir.name / "ui.csv", dry)
        if bundle in CLIENTS and not dry:
            for name in build_launcher.copy_to(broot):
                print("  ", bundle + "/" + name)
                total += 1
        if bundle == "server" and get_postgres.ready() and not get_postgres.ready(broot / "engine" / "pgsql"):
            print("   server/engine/pgsql")
            total += 1
            if not dry:
                shutil.rmtree(broot / "engine" / "pgsql", ignore_errors=True)
                shutil.copytree(get_postgres.TARGET, broot / "engine" / "pgsql")
        copy_file = broot / LIT / "client_copy.txt"
        if bundle in CLIENTS and not copy_file.is_file():     # its number among the clients on this PC
            total += 1
            if not dry:
                copy_file.write_text("%d\n" % max(0, "abcdefgh".find(bundle[7:8] or "a")), encoding="ascii")
        if bundle in CLIENTS:
            for rt in NATIVE_RUNTIMES:
                dll = broot / rt / "lua51.dll"
                if not dll.is_file():
                    continue
                keep = dll.with_name("lua51.dll.wse2_orig")
                if not keep.is_file() and not dry:
                    shutil.copy2(str(dll), str(keep))
                total += copy(DEV / NATIVE_DLL, dll, dry)
            for mod in (*UI_MODULES, "LocationMP"):
                for home in (*sorted(set(UI_MODULE_HOMES)), "server/towns/runtime/Modules"):
                    lua_dir = broot / home / mod / "lua"
                    if lua_dir.is_dir():
                        total += copy(DEV / NATIVE_LUA, lua_dir / "wor_native.lua", dry)
    print("files %s: %d" % ("to copy" if dry else "copied", total))
    if not dry and (ROOT / "server").is_dir():       # the world host has its own copy of the module
        return subprocess.call([sys.executable, str(DEV / LIT / "setup_world_host.py")])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
