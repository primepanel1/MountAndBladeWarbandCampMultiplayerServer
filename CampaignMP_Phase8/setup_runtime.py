#!/usr/bin/env python3
"""Build an isolated Phase 8 WSE2 runtime. Does not write into Phase 4/5/6/7 or backups."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

P8 = Path(__file__).resolve().parent
WARBAND = P8.parent
DIST = WARBAND / "CampaignMP_WSE2_PoC" / "wse2_dist"
RT = P8 / "runtime"
NATIVE_SRC = WARBAND / "Modules" / "Native"
HEADER_VANILLA = WARBAND / "CampaignMP_Phase5" / "Module_system 1.171" / "header_operations.py"
HEADER_ADDON = DIST / "WSE2 SDK" / "header_operations_addon.py"
MODULE_NAME = "Phase8Battle"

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
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dst), str(src)])
    if rc != 0 or not dst.exists():
        raise RuntimeError("junction failed: %s -> %s (rc=%s)" % (src, dst, rc))


def copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def main() -> int:
    if not (DIST / "mb_warband_wse2.exe").is_file():
        print("WSE2 dist missing (read-only from Phase 6). Expected", DIST)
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
    sys.path.append(str(WARBAND / "CampaignMP_Phase7"))
    from server_passwords import fill

    (RT / "Native.txt").write_text(fill((P8 / "Native.txt").read_text(encoding="utf-8")), encoding="utf-8")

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

    common_dst = RT / "CommonRes"
    if not common_dst.is_dir():
        print("copy CommonRes...")
        shutil.copytree(WARBAND / "CommonRes", common_dst)
        phys = DIST / "CommonRes" / "core_physics_materials.brf"
        if phys.is_file():
            shutil.copy2(phys, common_dst / phys.name)
    else:
        print("CommonRes already present, skip copy")

    lang_src = WARBAND / "languages"
    if lang_src.is_dir():
        junction(lang_src, RT / "languages")

    modules = RT / "Modules"
    modules.mkdir(exist_ok=True)
    native_j = modules / "Native"
    if not native_j.exists():
        junction(NATIVE_SRC, native_j)
        print("junction Modules/Native")

    poc_mod = modules / MODULE_NAME
    if not poc_mod.is_dir():
        print("copy Native ->", MODULE_NAME)
        shutil.copytree(NATIVE_SRC, poc_mod)
        ini = poc_mod / "module.ini"
        text = ini.read_text(encoding="utf-8", errors="replace")
        text = text.replace("module_name = Calradia", "module_name = Phase 8 Native Battle")
        ini.write_text(text, encoding="utf-8")
    else:
        print(MODULE_NAME, "already present, refresh lua/patches only")

    lua_dir = poc_mod / "lua"
    msfiles = lua_dir / "msfiles"
    msfiles.mkdir(parents=True, exist_ok=True)
    vanilla = HEADER_VANILLA.read_text(encoding="utf-8", errors="replace")
    addon = HEADER_ADDON.read_text(encoding="utf-8", errors="replace")
    combined = vanilla + "\n" + addon
    combined = combined.replace(
        "player_set_team_no                   = 403 # (player_get_team_no,  <destination>, <player_id>),",
        "player_set_team_no                   = 403 # (player_set_team_no, <player_id>, <team_no>),",
    )
    combined = combined.replace(
        "player_set_troop_id                  = 405 # (player_set_troop_id, <destination>, <player_id>),",
        "player_set_troop_id                  = 405 # (player_set_troop_id, <player_id>, <troop_id>),",
    )
    (msfiles / "header_operations.py").write_text(combined, encoding="utf-8")

    from patch_module import patch_all

    return patch_all(poc_mod)


if __name__ == "__main__":
    sys.exit(main())
