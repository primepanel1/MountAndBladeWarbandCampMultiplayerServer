#!/usr/bin/env python3
"""Isolated WSE2 runtime for Phase 7 campaign clients.

Reads WSE2 binaries from CampaignMP_WSE2_PoC/wse2_dist (does not modify Phase 6).
Seeds campaign modules from live Phase 5 A/B copies, then those folders are
compiled by build_phase7.py. Does not write into Modules/Native or Phase 4/5/6.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

P7 = Path(__file__).resolve().parent
WARBAND = P7.parent
DIST = WARBAND / "CampaignMP_WSE2_PoC" / "wse2_dist"
RT = P7 / "runtime"
P6_RT = WARBAND / "CampaignMP_WSE2_PoC" / "runtime"
P6_BATTLE_MOD = P6_RT / "Modules" / "WSE2PoCConnect"
PHASE5_A = WARBAND / "Modules" / "RemotePlayerPhase5A"
PHASE5_B = WARBAND / "Modules" / "RemotePlayerPhase5B"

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


def seed_module(src: Path, dst: Path) -> None:
    if not src.is_dir():
        raise RuntimeError("Phase 5 seed missing: %s" % src)
    if dst.exists():
        shutil.rmtree(dst)
    print("copy", src.name, "->", dst.name)
    shutil.copytree(src, dst)


def main() -> int:
    if not (DIST / "mb_warband_wse2.exe").is_file():
        print("WSE2 dist missing. Expected", DIST)
        return 1
    if not PHASE5_A.is_dir() or not PHASE5_B.is_dir():
        print("Phase 5 modules missing; will not touch them, but they are required as seed copies.")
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
    shutil.copy2(RT / "mb_warband_wse2.exe", RT / "mb_warband_wse2_a.exe")

    for name in JUNCTION_DIRS:
        src = WARBAND / name
        if src.is_dir():
            junction(src, RT / name)
            print("junction", name)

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
    native_src = WARBAND / "Modules" / "Native"
    if native_src.is_dir():
        junction(native_src, modules / "Native")
        print("junction Modules/Native")
    if P6_BATTLE_MOD.is_dir():
        junction(P6_BATTLE_MOD, modules / "WSE2PoCConnect")
        print("junction Modules/WSE2PoCConnect (Phase 6 Native Battle, read-only)")

    seed_module(PHASE5_A, modules / "RemotePlayerPhase7A")
    seed_module(PHASE5_B, modules / "RemotePlayerPhase7B")

    from patch_phase7_module import patch_client_b_mutex, install_lua

    patch_client_b_mutex()
    for name in ("RemotePlayerPhase7A", "RemotePlayerPhase7B"):
        install_lua(modules / name)

    print("Runtime ready:", RT)
    print("Next: py -3 build_phase7.py both")
    return 0


if __name__ == "__main__":
    sys.exit(main())
