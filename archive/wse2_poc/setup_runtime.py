#!/usr/bin/env python3
"""Build an isolated WSE2 runtime. Does not write into Phase 4/5 or backups."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

POC = Path(__file__).resolve().parent
WARBAND = POC.parents[1]
DIST = WARBAND / "engine" / "wse2_dist"
RT = POC / "runtime"
NATIVE_SRC = WARBAND / "Modules" / "Native"
HEADER_VANILLA = WARBAND / "archive/phase5" / "Module_system 1.171" / "header_operations.py"
HEADER_ADDON = DIST / "WSE2 SDK" / "header_operations_addon.py"

JUNCTION_DIRS = [
    "Data",
    "DirectX",
    "GLShaders",
    "GLShadersOptimized",
    "Skins",
    "Sounds",
    "Textures",
    "TexturesHD",
    "music",
]
COPY_FROM_DIST = [
    "mb_warband_wse2.exe",
    "mb_warband_wse2_dedicated.exe",
    "wse2_launcher.exe",
    "fmodex64.dll",
    "fmodex_wse2.dll",
    "lua51.dll",
    "lua5164.dll",
    "msvcr120.dll",
    "steam_api64.dll",
    "steam_api_wse2.dll",
    "steam_appid.txt",
    "postFX.fx",
    "postFX_WSE2.fx",
    "Fxaa3_11.h",
    "server_config.ini",
]
COPY_FROM_WARBAND = [
    "fmodex.dll",
    "zlib1.dll",
    "steam_api.dll",
    "SkinMagic.dll",
    "warband_compatibility.ini",
    "input.ini",
    "fx_configuration.h",
    "bump_shader.pp",
    "faceshader.pp",
    "myshader.pp",
    "earlyz.fxo",
    "mb_2a.fxo",
    "mb_2b.fxo",
    "main.bmp",
]


def junction(src: Path, dst: Path) -> None:
    if dst.exists() or dst.is_symlink():
        subprocess.call(["cmd", "/c", "rmdir", str(dst)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if dst.exists() and dst.is_dir() and not any(dst.iterdir()):
            dst.rmdir()
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["cmd", "/c", "mklink", "/J", str(dst), str(src)]
    rc = subprocess.call(cmd)
    if rc != 0 or not dst.exists():
        raise RuntimeError("junction failed: %s -> %s (rc=%s)" % (src, dst, rc))


def copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def main() -> int:
    if not (DIST / "mb_warband_wse2.exe").is_file():
        print("WSE2 dist missing. Expected", DIST)
        return 1
    RT.mkdir(parents=True, exist_ok=True)
    for name in COPY_FROM_DIST:
        src = DIST / name
        if src.is_file():
            copy_file(src, RT / name)
    for name in COPY_FROM_WARBAND:
        src = WARBAND / name
        if src.is_file():
            copy_file(src, RT / name)
    sys.path.append(str(WARBAND / "server/campaign"))
    from server_passwords import fill

    (RT / "Native.txt").write_text(fill((POC / "Native.txt").read_text(encoding="utf-8")), encoding="utf-8")
    shutil.copy2(RT / "mb_warband_wse2.exe", RT / "mb_warband_wse2_a.exe")
    shutil.copy2(RT / "mb_warband_wse2.exe", RT / "mb_warband_wse2_b.exe")

    cfg = (RT / "server_config.ini").read_text(encoding="utf-8", errors="replace")
    cfg = cfg.replace("bLoopbackServer=false", "bLoopbackServer=true")
    cfg = cfg.replace("bHttpServerQueries=true", "bHttpServerQueries=false")
    cfg = cfg.replace("sLogPath=rgl_log.txt", "sLogPath=dedicated_rgl_log.txt")
    (RT / "server_config.ini").write_text(cfg, encoding="utf-8")

    for name in JUNCTION_DIRS:
        src = WARBAND / name
        if src.is_dir():
            junction(src, RT / name)
            print("junction", name)
    # CommonRes: copy so we can add WSE2 physics brf without writing into the live game.
    common_dst = RT / "CommonRes"
    if common_dst.exists() and not common_dst.is_symlink():
        shutil.rmtree(common_dst)
    print("copy CommonRes...")
    shutil.copytree(WARBAND / "CommonRes", common_dst, dirs_exist_ok=True)
    phys = DIST / "CommonRes" / "core_physics_materials.brf"
    if phys.is_file():
        shutil.copy2(phys, common_dst / phys.name)

    lang_src = WARBAND / "languages"
    if lang_src.is_dir():
        junction(lang_src, RT / "languages")

    modules = RT / "Modules"
    modules.mkdir(exist_ok=True)
    junction(NATIVE_SRC, modules / "Native")
    print("junction Modules/Native")

    poc_mod = modules / "WSE2PoCConnect"
    if poc_mod.exists():
        shutil.rmtree(poc_mod)
    print("copy Native -> WSE2PoCConnect...")
    shutil.copytree(NATIVE_SRC, poc_mod)
    ini = poc_mod / "module.ini"
    text = ini.read_text(encoding="utf-8", errors="replace")
    text = text.replace("module_name = Calradia", "module_name = WSE2 PoC Connect")
    ini.write_text(text, encoding="utf-8")

    lua_dir = poc_mod / "lua"
    msfiles = lua_dir / "msfiles"
    msfiles.mkdir(parents=True, exist_ok=True)
    vanilla = HEADER_VANILLA.read_text(encoding="utf-8", errors="replace")
    addon = HEADER_ADDON.read_text(encoding="utf-8", errors="replace")
    (msfiles / "header_operations.py").write_text(vanilla + "\n" + addon, encoding="utf-8")
    shutil.copy2(POC / "lua_main.lua", lua_dir / "main.lua")
    (lua_dir / "connect_addr.txt").write_text("127.0.0.1:7240\n", encoding="ascii")
    (lua_dir / "poc_status.txt").write_text("setup ok\n", encoding="ascii")

    from patch_poc_module import patch_presentations, patch_scripts

    patch_scripts(poc_mod / "scripts.txt")
    patch_presentations(poc_mod / "presentations.txt", poc_mod / "quick_strings.txt")

    print("Runtime ready:", RT)
    print("WSE2 client", (RT / "mb_warband_wse2.exe").stat().st_size)
    print("WSE2 dedicated", (RT / "mb_warband_wse2_dedicated.exe").stat().st_size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
