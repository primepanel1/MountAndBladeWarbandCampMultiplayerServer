#!/usr/bin/env python3
"""Install the game in the folder this copy lies in. The setup window runs it.

    python installer\\install.py --role player --wse2-zip C:\\Downloads\\WSE2.zip
                                [--game DIR] [--workshop DIR] [--no-shortcuts]

--role player   the launcher and the game
--role server   everything a server needs, with the world host

Nothing of Steam is copied where a link will do, and nothing is written there.
Run it again to update or repair: accounts, the world, logins and config.json
stay as they are.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIT = ROOT / "game"
sys.path[:0] = [str(ROOT / "installer"), str(ROOT / "tools"), str(LIT), str(ROOT),
                str(ROOT / "server/campaign" / "external_controller")]

import steam  # noqa: E402
from wor_version import VERSION  # noqa: E402

INFO = ROOT / "install.json"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\WarOfRealms-"
PORTS = "TCP 27101, UDP 7241-7248, UDP 7250-7749"
README = """War Of Realms %s - %s

%s

Uninstall: Windows settings, Apps, "War Of Realms", or uninstall.bat here.
Source code and help:
https://github.com/primepanel1/MountAndBladeWarbandCampMultiplayerServer
"""
HOW = {
    "player": "Start: the War Of Realms shortcut on the desktop (WarOfRealms.exe here).\n"
              "You need the server's address and, the first time, an invite code from its owner.",
    "server": "Start: start_server.bat. The first start writes the invite codes to\n"
              "server\\campaign\\secrets\\INVITE_CODES.txt: one for each player.\n"
              "Ports to open for players: " + PORTS + "\n"
              "Back up accounts and world: accounts.bat backup. Never give the secrets folder away.",
}


def workshop_stamp(mod: Path) -> str:
    """Changes when Steam updates the mod."""
    digest = hashlib.sha256()
    for name in ("scripts.txt", "menus.txt", "troops.txt", "item_kinds1.txt", "strings.txt"):
        if (mod / name).is_file():
            digest.update((mod / name).read_bytes())
    return digest.hexdigest()[:16]


def is_link(path: Path) -> bool:
    try:
        return bool(os.lstat(path).st_file_attributes & 0x400)      # a junction
    except OSError:
        return False


def drop_retired(root: Path) -> int:
    """Files of earlier versions that this one has no use for (retired.txt)."""
    gone = 0
    for name in (ROOT / "installer" / "retired.txt").read_text(encoding="utf-8").split():
        path = root / name
        if path.is_file():
            path.unlink()
            gone += 1
            for folder in path.relative_to(root).parents[:-1]:
                try:
                    (root / folder).rmdir()         # only when it is empty now
                except OSError:
                    break
    return gone


def own_languages(modules: Path, workshop: Path) -> None:
    """Our texts go into the module's languages folder: it must not be a link
    into the Workshop."""
    for mod in ("LitdumSrc", "LitdumSrcA", "LitdumBattle"):
        folder = modules / mod / "languages"
        if is_link(folder):
            os.rmdir(folder)            # the link only
        shutil.copytree(workshop / "languages", folder, dirs_exist_ok=True)
        for lang in (LIT / "ui_text").iterdir():
            (folder / lang.name).mkdir(exist_ok=True)
            shutil.copyfile(lang / "ui.csv", folder / lang.name / "ui.csv")


def native_layer(setup) -> None:
    """The player's games run with our build of LuaJIT and its hooks."""
    towns = ROOT / "server" / "towns" / "runtime"
    for runtime in (setup.P7 / "runtime", setup.P8 / "runtime", towns):
        dll = runtime / "lua51.dll"
        if not dll.with_name("lua51.dll.wse2_orig").is_file():
            shutil.copy2(dll, dll.with_name("lua51.dll.wse2_orig"))
        shutil.copy2(ROOT / "wse2_native" / "out" / "lua51.dll", dll)
    for home, mod in ((LIT / "runtime", "LitdumSrcA"), (LIT / "runtime", "LitdumBattle"), (towns, "LocationMP")):
        lua = home / "Modules" / mod / "lua"
        lua.mkdir(exist_ok=True)
        shutil.copy2(ROOT / "wse2_native" / "wor_native.lua", lua)


def entry_files(role: str) -> None:
    import build_wor_bundles

    build_wor_bundles.copy_entry_overlay(ROOT, "client" if role == "player" else "server")
    if not (ROOT / "config.json").is_file():
        write = build_wor_bundles.write_client_entry if role == "player" else build_wor_bundles.write_server_entry
        write(ROOT)
    (ROOT / "README.txt").write_text(README % (VERSION, role, HOW[role]), encoding="utf-8")
    (ROOT / "uninstall.bat").write_text(
        '@echo off\nstart "" "%~dp0python\\pythonw.exe" "%~dp0installer\\uninstall.py"\n', encoding="ascii")


def shortcuts(role: str) -> None:
    """On the desktop and in the start menu."""
    name = "War Of Realms" if role == "player" else "War Of Realms Server"
    target = ROOT / ("WarOfRealms.exe" if role == "player" else "start_server.bat")
    code = ("$s = New-Object -ComObject WScript.Shell;"
            "foreach ($d in 'Desktop','Programs') {"
            "$l = $s.CreateShortcut((Join-Path ([Environment]::GetFolderPath($d)) ($env:WOR_NAME + '.lnk')));"
            "$l.TargetPath = $env:WOR_TARGET; $l.Arguments = ''; $l.WorkingDirectory = $env:WOR_ROOT;"
            "$l.IconLocation = $env:WOR_ICON; $l.Save() }")
    subprocess.run([steam.POWERSHELL, "-NoProfile", "-Command", code], check=True,
                   env=dict(os.environ, WOR_NAME=name, WOR_TARGET=str(target), WOR_ROOT=str(ROOT),
                            WOR_ICON=str(ROOT / "launcher" / "launcher.ico")))


def register_uninstaller(role: str) -> None:
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY + role) as key:
        for name, value in (("DisplayName", "War Of Realms" + (" Server" if role == "server" else "")),
                            ("DisplayVersion", VERSION), ("InstallLocation", str(ROOT)),
                            ("DisplayIcon", str(ROOT / "launcher" / "launcher.ico")),
                            ("UninstallString", '"%s" "%s"' % (ROOT / "python" / "pythonw.exe",
                                                               ROOT / "installer" / "uninstall.py"))):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)


def install(args) -> int:
    found = steam.find() if not (args.game and args.workshop) else (None, None)
    game, mod = args.game or found[0], args.workshop or found[1]
    if not game or not steam.is_game(game):
        sys.exit("Mount & Blade: Warband was not found. Install it in Steam first.")
    if not mod or not steam.is_mod(mod):
        sys.exit("The Workshop mod 'Diplomacy 4.litdum' was not found. Subscribe to it in Steam first.")
    try:
        old = json.loads(INFO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    if old.get("role", args.role) != args.role:
        sys.exit("This folder holds the %s. Choose another folder for the %s." % (old["role"], args.role))
    stamp = workshop_stamp(mod)
    # "done" is only there after a complete run: a broken-off one is done again
    info = {"game": str(game), "workshop": str(mod), "role": args.role, "version": VERSION, "mod": stamp}
    fresh = old == dict(info, done=True)
    INFO.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")

    import new_folders

    if new_folders.old_names(ROOT):       # an update from before 0.11: accounts, world and logins move along
        print("\n=== New folder names")
        new_folders.move([ROOT])

    print("Files of earlier versions removed: %d" % drop_retired(ROOT))

    import setup_dev as setup          # reads install.json

    setup.UPSTREAM.mkdir(exist_ok=True)
    setup.unpack_wse2(args.wse2_zip, strict=True)
    if old.get("mod") != stamp:
        shutil.rmtree(setup.BASE, ignore_errors=True)
    setup.make_base()
    setup.native_item_ids()
    setup.step("Applying our patches")
    if not fresh or not (LIT / "litdum_src" / "module_scripts.py").is_file():
        setup.script(ROOT / "tools" / "wor_patches.py", "apply", "--force")
    setup.make_runtimes()
    setup.compile_modules(force=not fresh)
    setup.step("Texts and pictures")
    own_languages(LIT / "runtime" / "Modules", mod)
    setup.script(LIT / "wor_rebrand_text.py")
    if args.role == "player":
        setup.script(ROOT / "tools" / "make_launcher_art.py")
        native_layer(setup)
        (LIT / "client_copy.txt").write_text("0\n", encoding="ascii")
        shutil.copy2(game / "mb_warband.exe", ROOT)
        shutil.rmtree(ROOT / "engine" / "pgsql", ignore_errors=True)       # the server's database
        setup.link(ROOT / "languages", game / "languages")
    else:
        setup.step("Setting up the world host")
        setup.script(LIT / "setup_world_host.py", ROOT)
    setup.step("Finishing")
    entry_files(args.role)
    for pdb in setup.DIST.glob("*.pdb"):        # 150 MB for debugging WSE2
        pdb.unlink()
    if not args.no_shortcuts:
        shortcuts(args.role)
        register_uninstaller(args.role)
    INFO.write_text(json.dumps(dict(info, done=True), ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nINSTALLED in %s" % ROOT)
    if args.role == "server":
        print("Ports to open for players: " + PORTS)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--role", choices=("player", "server"), required=True)
    ap.add_argument("--wse2-zip", type=Path)
    ap.add_argument("--game", type=Path)
    ap.add_argument("--workshop", type=Path)
    ap.add_argument("--no-shortcuts", action="store_true")
    ap.add_argument("--to", type=Path, help="copy the program to this folder first and install it there")
    if (ROOT / ".git").exists():
        sys.exit("This is a developer's clone: use tools/setup_dev.py")
    args = ap.parse_args()
    if args.to:
        # Setup.exe --run install.py --to DIR ...: an installation without a window
        rest = sys.argv[1:]
        at = rest.index("--to")
        del rest[at:at + 2]
        shutil.copytree(ROOT, args.to, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
        with (args.to / "install.log").open("w", encoding="utf-8") as log:
            return subprocess.call([str(args.to / "python" / "python.exe"), "-u", "-X", "utf8",
                                    str(args.to / "installer" / "install.py"), *rest],
                                   cwd=args.to, stdout=log, stderr=subprocess.STDOUT)
    return install(args)


if __name__ == "__main__":
    raise SystemExit(main())
