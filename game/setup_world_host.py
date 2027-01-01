#!/usr/bin/env python3
"""Install the WoR world host (number 100) into a bundle.

The world host is a third campaign instance with no player. It runs on the
server machine, always simulates the world (the link server makes it the NPC
owner) and its clock is the world clock; the two players only follow.

    py -3 setup_world_host.py [bundle_dir]      (default: ..\\..\\server)

What it builds in <bundle>/server/campaign/runtime:
  - root files from dev server/campaign/runtime (copies), lua51.dll = the
    FFI LuaJIT of wse2_native (the native layer closes menus on the host),
    mb_warband_wse2_w.exe = mutex-patched copy ("WSE2 MutW0")
  - engine folders: junctions to the folders the dev runtime uses
  - Modules/LitdumSrcW: the compiled LitdumSrcA text files (all build patches
    included) with one change, `$g_rp_local_slot` = 100 instead of 0; asset
    folders are junctions to LitdumSrcA's; its own lua folder
  - game/menu/start_pause_poc.py (menu clicker) if the bundle lacks it

Never writes into the Workshop folder: asset folders are junctions, files
are copied after unlinking the destination.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent            # dev/game
DEV = HERE.parent
SRC_RT = DEV / "server/campaign" / "runtime"
SRC_MOD = HERE / "runtime" / "Modules" / "LitdumSrcA"
NATIVE_DLL = DEV / "wse2_native" / "out" / "lua51.dll"
NATIVE_LUA = DEV / "wse2_native" / "wor_native.lua"
LUA_MAIN = HERE / "lua_dual.lua"
PAUSE_POC = DEV / "game/menu" / "start_pause_poc.py"

HOST_MODULE = "LitdumSrcW"
HOST_EXE = "mb_warband_wse2_w.exe"
HOST_MUTEX = b"WSE2 MutW0"
HOST_SLOT = 100      # protocol.HOST_SLOT
SKIP_ROOT = {"rgl_log.txt", "dedicated_rgl_log.txt", "phase7_pids.txt", "lua51.dll"}
REAL_DIRS = {"Logs", "Dumps", "Modules", "appdata"}
MOD_ASSET_DIRS = ("Data", "languages", "Music", "Resource", "SceneObj", "Sounds", "Textures")
LUA_CODE_FILES = ("starter_kit.lua", "spawn_profiles.lua", "location_presence.lua",
                  "location_registry.lua", "location_request.lua", "character.txt")


def log(msg: str) -> None:
    print(msg, flush=True)


def put_file(src: Path, dst: Path, data: bytes | None = None) -> bool:
    """Copy (or write data) only if different; unlink first (may be a hardlink)."""
    new = data if data is not None else src.read_bytes()
    try:
        if dst.is_file() and dst.read_bytes() == new:
            return False
    except OSError:
        pass
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()
    dst.write_bytes(new)
    return True


def is_junction(p: Path) -> bool:
    try:
        return bool(os.lstat(p).st_file_attributes & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except (OSError, AttributeError):
        return False


def junction(dst: Path, target: Path) -> str:
    target = Path(os.path.realpath(target))
    if is_junction(dst):
        if os.path.normcase(os.path.realpath(dst)) == os.path.normcase(str(target)):
            return "ok"
        os.rmdir(dst)  # removes the link only
    elif dst.exists():
        return "kept (real folder)"
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dst), str(target)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return "linked" if rc == 0 else "FAILED rc=%s" % rc


def slot_patch(scripts: bytes, variables: Path) -> bytes:
    names = variables.read_text(encoding="latin-1").split()
    idx = names.index("g_rp_local_slot")
    code = (2 << 56) | idx
    old = (" 2133 2 %d 0 " % code).encode()
    new = (" 2133 2 %d %d " % (code, HOST_SLOT)).encode()
    lines = scripts.split(b"\n")
    for i, line in enumerate(lines):
        if line.startswith(b"remote_player_on_game_start "):
            body = b" " + lines[i + 1] + b" "
            if body.count(new) == 1:
                return scripts
            if body.count(old) != 1:
                raise SystemExit("slot assignment not found once in remote_player_on_game_start")
            lines[i + 1] = body.replace(old, new)[1:-1]
            return b"\n".join(lines)
    raise SystemExit("remote_player_on_game_start not in scripts.txt")


def main() -> int:
    bundle = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else (DEV.parent / "server")
    rt = bundle / "server/campaign" / "runtime"
    log("world host -> %s" % rt)
    for need in (SRC_RT / "mb_warband_wse2.exe", SRC_MOD / "scripts.txt", NATIVE_DLL, LUA_MAIN):
        if not need.is_file():
            log("missing %s" % need)
            return 1
    rt.mkdir(parents=True, exist_ok=True)

    # 0. its window shows the same pictures and bar as the players' games
    try:
        from install_boot_art import dress_modules

        dress_modules()
    except Exception as exc:  # noqa: BLE001
        log("WARN loading pictures: %r" % exc)

    # 1. root files
    n = 0
    for f in SRC_RT.iterdir():
        if f.is_file() and f.name not in SKIP_ROOT and not f.name.startswith("mb_warband_wse2_"):
            n += put_file(f, rt / f.name)
    n += put_file(NATIVE_DLL, rt / "lua51.dll")
    exe = (SRC_RT / "mb_warband_wse2.exe").read_bytes()
    if exe.count(b"WSE2 Mutex") != 1:
        log("mutex string not found once in mb_warband_wse2.exe")
        return 1
    n += put_file(Path(), rt / HOST_EXE, exe.replace(b"WSE2 Mutex", HOST_MUTEX))
    log("root files updated: %d" % n)

    # 2. engine folders
    for d in SRC_RT.iterdir():
        if d.is_dir() and d.name not in REAL_DIRS:
            log("  %-20s %s" % (d.name, junction(rt / d.name, d)))
    for name in ("Logs", "Dumps"):
        (rt / name).mkdir(exist_ok=True)

    # 3. module
    mod = rt / "Modules" / HOST_MODULE
    mod.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in SRC_MOD.iterdir():
        if f.is_file():
            data = f.read_bytes()
            if f.name == "scripts.txt":
                data = slot_patch(data, SRC_MOD / "variables.txt")
            n += put_file(f, mod / f.name, data)
    for name in MOD_ASSET_DIRS:
        if (SRC_MOD / name).exists():
            log("  %-20s %s" % (HOST_MODULE + "/" + name, junction(mod / name, SRC_MOD / name)))
    lua = mod / "lua"
    n += put_file(LUA_MAIN, lua / "main.lua")
    n += put_file(NATIVE_LUA, lua / "wor_native.lua")
    for name in LUA_CODE_FILES:
        if (SRC_MOD / "lua" / name).is_file():
            n += put_file(SRC_MOD / "lua" / name, lua / name)
    for f in (SRC_MOD / "lua" / "msfiles").glob("*"):
        n += put_file(f, lua / "msfiles" / f.name)
    for name, text in (("player_slot.txt", "WorldHost\n"), ("test_seed.txt", "a\n"), ("poc_armed.txt", "0\n")):
        n += put_file(Path(), lua / name, text.encode())
    log("module files updated: %d" % n)

    # 4. menu clicker for bundles without the PausePoC folder
    poc = bundle / "game/menu" / "start_pause_poc.py"
    if poc.resolve() != PAUSE_POC.resolve():
        put_file(PAUSE_POC, poc)

    # 5. the scripts that run it
    if bundle.resolve() != DEV.resolve():
        lit = bundle / "game"
        for name in ("start_world_host.py", "start_net_link.py", "server_access.py", "launcher_server.py",
                     "lua_dual.lua"):
            if (HERE / name).is_file():
                put_file(HERE / name, lit / name)
    log("world host ready: %s --module %s" % (rt / HOST_EXE, HOST_MODULE))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
