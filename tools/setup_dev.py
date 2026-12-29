#!/usr/bin/env python3
"""One-command dev setup: from a fresh clone to a playable test server.

    py -3 tools/setup_dev.py --wse2-zip C:\\Downloads\\WSE2.zip
    py -3 tools/setup_dev.py --check           only report what is missing
    py -3 tools/setup_dev.py --no-bundles      stop before server/ client_a/ client_b/
    py -3 tools/setup_dev.py --clients 3       another client folder (1 to 8, normally 2; about 11 GB each)

Safe to run again: finished steps are skipped. Steam and Workshop files are only
read. The repo must be cloned as <MountBlade Warband>\\dev.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

DEV = Path(__file__).resolve().parent.parent
GAME = DEV.parent
LIT = DEV / "CampaignMP_Phase_Lityum"
P7, P8, P10 = (DEV / ("CampaignMP_Phase%d" % n) for n in (7, 8, 10))
DIST = DEV / "CampaignMP_WSE2_PoC" / "wse2_dist"
SDK = DIST / "WSE2 SDK"
UPSTREAM = DEV / "_upstream"
BASE = UPSTREAM / "base"
WORKSHOP = (GAME / ".." / ".." / "workshop" / "content" / "48700" / "1518700104").resolve()

WSE2_SHA256 = "2fca0da4928e97ac241ea15d6667155823995fb774ee977907387c6242ed05da"
HEADERS_URL = "https://github.com/diegoami/diplomacy-plus-for-warband.git"
HEADERS_COMMIT = "8b7118a10444f11a8808b77f3ddf5097fd1fa656"
HEADERS_DIR = "Module_system 1.165"

ENGINE_DIRS = ("Data", "DirectX", "GLShaders", "GLShadersOptimized", "Skins", "Sounds",
               "Textures", "TexturesHD", "music", "languages")
WSE2_FILES = ("mb_warband_wse2.exe", "mb_warband_wse2_dedicated.exe", "wse2_launcher.exe",
              "fmodex64.dll", "fmodex_wse2.dll", "lua51.dll", "lua5164.dll", "msvcr120.dll",
              "steam_api64.dll", "steam_api_wse2.dll", "steam_appid.txt", "postFX.fx",
              "postFX_WSE2.fx", "Fxaa3_11.h", "server_config.ini")
GAME_FILES = ("fmodex.dll", "zlib1.dll", "steam_api.dll", "SkinMagic.dll",
              "warband_compatibility.ini", "input.ini", "fx_configuration.h", "bump_shader.pp",
              "faceshader.pp", "myshader.pp", "earlyz.fxo", "mb_2a.fxo", "mb_2b.fxo", "main.bmp")


def step(text: str) -> None:
    print("\n=== %s" % text, flush=True)


def run(*args, cwd: Path = DEV) -> None:
    rc = subprocess.call([str(a) for a in args], cwd=str(cwd))
    if rc:
        sys.exit("\nFAILED (rc=%s): %s" % (rc, " ".join(str(a) for a in args)))


def script(path: Path, *args) -> None:
    run(sys.executable, path, *args, cwd=path.parent)


def works(*args) -> bool:
    try:
        return subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    except OSError:
        return False


def has_dotnet8() -> bool:
    try:
        out = subprocess.run(["dotnet", "--list-runtimes"], capture_output=True, text=True).stdout
    except OSError:
        return False
    return "Microsoft.NETCore.App 8." in out


def problems(zip_path: Path | None) -> list[str]:
    out = []
    if DEV.name.lower() != "dev" or not (GAME / "mb_warband.exe").is_file():
        out.append("Clone the repo as 'dev' inside the 'MountBlade Warband' folder "
                   "(next to mb_warband.exe). Now it is in %s" % DEV)
    if not (WORKSHOP / "scripts.txt").is_file():
        out.append("Subscribe to Workshop item 1518700104 (Diplomacy 4.litdum) and let Steam download it: "
                   "https://steamcommunity.com/sharedfiles/filedetails/?id=1518700104")
    if not works("py", "-2", "-c", "1"):
        out.append("Python 2.7 is missing (the Module System needs it; 'py -2' must work)")
    if not works("git", "--version"):
        out.append("git is missing")
    if not (BASE / "module_scripts.py").is_file() and not has_dotnet8():
        out.append(".NET 8 runtime is missing (x64)")
    missing = [m for m in ("PyQt5", "bitstruct", "PIL", "numpy")
               if not works(sys.executable, "-c", "import " + m)]
    if missing:
        out.append("Python packages missing (%s): py -3 -m pip install -r requirements.txt" % ", ".join(missing))
    if not (DIST / "mb_warband_wse2.exe").is_file() and not (zip_path and zip_path.is_file()):
        out.append("WSE2 1.1.5.0 is missing. Download WSE2.zip from its author's page (see README) "
                   "and pass it with --wse2-zip")
    return out


def unpack_wse2(zip_path: Path | None) -> None:
    if (DIST / "mb_warband_wse2.exe").is_file():
        return
    step("Unpacking WSE2")
    digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    if digest != WSE2_SHA256:
        print("WARNING: not the WSE2.zip this project was tested with (1.1.5.0).\n"
              "  expected %s\n  got      %s" % (WSE2_SHA256, digest))
    tmp = UPSTREAM / "wse2_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(tmp)
    exe = next(tmp.rglob("mb_warband_wse2.exe"), None)
    if exe is None or not (exe.parent / "WSE2 SDK").is_dir():
        sys.exit("The zip must contain mb_warband_wse2.exe and the 'WSE2 SDK' folder")
    DIST.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(exe.parent), str(DIST))
    shutil.rmtree(tmp, ignore_errors=True)


def make_base() -> None:
    """Originals of litdum_src: decompiled Workshop mod + public headers + WSE2 SDK."""
    if (BASE / "module_scripts.py").is_file():
        return
    step("Decompiling the Workshop mod")
    repo = UPSTREAM / "module_system"
    if not (repo / ".git").is_dir():
        run("git", "init", "-q", repo)
    run("git", "-C", repo, "fetch", "-q", "--depth", "1", HEADERS_URL, HEADERS_COMMIT)
    tmp = UPSTREAM / "base_tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    names = subprocess.run(["git", "-C", str(repo), "ls-tree", "--name-only", HEADERS_COMMIT + ":" + HEADERS_DIR],
                           capture_output=True, text=True, check=True).stdout.split("\n")
    for name in names:
        if name.startswith(("header_", "process_")) and name.endswith(".py"):
            data = subprocess.run(["git", "-C", str(repo), "show", "%s:%s/%s" % (HEADERS_COMMIT, HEADERS_DIR, name)],
                                  capture_output=True, check=True).stdout
            (tmp / name).write_bytes(data)
    for src in SDK.glob("header_*_addon.py"):
        shutil.copyfile(src, tmp / src.name)
    run(DEV / "tools" / "decompcli" / "DecompCli.exe", WORKSHOP, tmp)
    if not (tmp / "module_scripts.py").is_file():
        sys.exit("The decompiler wrote nothing")
    tmp.rename(BASE)


def native_item_ids() -> None:
    """join_battle.py maps Native items to Litdum by name; it needs Native's ids."""
    dst = P7 / "Module_system 1.171" / "ID_items.py"
    if dst.is_file():
        return
    step("Reading Native item ids")
    lines = (GAME / "Modules" / "Native" / "item_kinds1.txt").read_text(encoding="latin-1").splitlines()
    names = [ln.split()[0] for ln in lines if ln.strip().startswith("itm_")]
    if len(names) != int(lines[1]):
        sys.exit("Unexpected item_kinds1.txt: %d names, header says %s" % (len(names), lines[1]))
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("".join("%s = %d\n" % (n, i) for i, n in enumerate(names)), encoding="ascii")


def link(dst: Path, src: Path) -> None:
    if src.is_dir() and not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["cmd", "/c", "mklink", "/J", str(dst), str(src)], check=True, stdout=subprocess.DEVNULL)


def make_runtime(rt: Path, private_server: bool) -> None:
    rt.mkdir(parents=True, exist_ok=True)
    for folder, names in ((DIST, WSE2_FILES), (GAME, GAME_FILES)):
        for name in names:
            if (folder / name).is_file() and not (rt / name).is_file():
                shutil.copy2(folder / name, rt / name)
    cfg = (DIST / "server_config.ini").read_text(encoding="utf-8", errors="replace")
    cfg = cfg.replace("sLogPath=rgl_log.txt", "sLogPath=dedicated_rgl_log.txt")
    if private_server:
        cfg = cfg.replace("bLoopbackServer=false", "bLoopbackServer=true")
        cfg = cfg.replace("bHttpServerQueries=true", "bHttpServerQueries=false")
    (rt / "server_config.ini").write_text(cfg, encoding="utf-8")
    for name in ENGINE_DIRS:
        link(rt / name, GAME / name)


def make_runtimes() -> None:
    step("Preparing the WSE2 runtimes")
    for phase, private in ((P7, False), (P8, True), (P10, True)):
        make_runtime(phase / "runtime", private)
    for phase in (P7, P8):  # own copy: WSE2 adds a file the game does not have
        common = phase / "runtime" / "CommonRes"
        if not common.is_dir():
            shutil.copytree(GAME / "CommonRes", common)
        shutil.copy2(DIST / "CommonRes" / "core_physics_materials.brf", common)
        sys.path.append(str(P7))
        from server_passwords import fill

        (phase / "runtime" / "Native.txt").write_text(
            fill((phase / "Native.txt").read_text(encoding="utf-8")), encoding="utf-8")
        link(phase / "runtime" / "Modules" / "Native", GAME / "Modules" / "Native")
    link(P10 / "runtime" / "CommonRes", P8 / "runtime" / "CommonRes")
    (P10 / "runtime" / "Modules").mkdir(exist_ok=True)
    sys.path.insert(0, str(P7))
    from phase7_clients import CLIENTS, patch_mutex_exe
    for _key, exe, mutex, *_rest in CLIENTS[:2]:
        patch_mutex_exe(exe, mutex)


def compile_modules(force: bool) -> None:
    mods = LIT / "runtime" / "Modules"
    # LitdumSrcA first: that build also patches the menus of an existing LitdumSrc,
    # and LitdumBattle has to start from an unpatched one.
    if force or not (mods / "LitdumSrcA" / "postfx.txt").is_file():
        step("Compiling LitdumSrcA")
        script(LIT / "build_litdum_dual.py")
    if force or not (mods / "LitdumSrc" / "postfx.txt").is_file():
        step("Compiling LitdumSrc")
        script(LIT / "build_litdum_src.py")
    for name in ("LitdumSrc", "LitdumSrcA"):
        link(P7 / "runtime" / "Modules" / name, mods / name)
    if force or not (mods / "LitdumBattle" / "lua" / "main.lua").is_file():
        step("Building LitdumBattle")
        script(LIT / "setup_litdum_battle.py")
    if force or not (P10 / "runtime" / "Modules" / "LocationMP" / "lua" / "main.lua").is_file():
        step("Building LocationMP")
        script(P10 / "setup_location_mp.py")


def make_bundles(clients: int) -> None:
    names = ["server"] + ["client_" + c for c in "abcdefgh"[:clients]]
    have = [n for n in names if (GAME / n).exists()]
    if have:
        print("\n%s already there, not rebuilt. After a change: py -3 deploy_dual_to_bundles.py"
              % ", ".join(have))
    if len(have) == len(names):
        return
    step("Building %s (real copies, takes a while)" % ", ".join(n for n in names if n not in have))
    target = "client" if "server" in have else "both"
    script(DEV / "build_wor_bundles.py", "--target", target, "--clients", clients)
    script(DEV / "deploy_dual_to_bundles.py")
    if target == "both":
        script(LIT / "setup_world_host.py")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wse2-zip", type=Path)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--no-bundles", action="store_true")
    ap.add_argument("--clients", type=int, default=2, choices=range(1, 9), metavar="N",
                    help="client folders on this PC (default 2)")
    ap.add_argument("--rebuild", action="store_true", help="compile the modules again")
    args = ap.parse_args()
    if sys.platform != "win32":
        sys.exit("Windows only")
    todo = problems(args.wse2_zip)
    for line in todo:
        print(" - " + line)
    if todo:
        print("\nFix these first, then run this again.")
        return 1
    print("Everything needed is here.")
    if args.check:
        return 0
    UPSTREAM.mkdir(exist_ok=True)
    unpack_wse2(args.wse2_zip)
    make_base()
    native_item_ids()
    if not (LIT / "litdum_src" / "module_scripts.py").is_file():
        step("Applying our patches")
        script(DEV / "tools" / "wor_patches.py", "apply")
    make_runtimes()
    compile_modules(args.rebuild)
    step("Making the launcher images from the Workshop mod")
    script(DEV / "tools" / "make_launcher_art.py")
    if not args.no_bundles:
        make_bundles(args.clients)
    print("\nREADY.\n  1. server\\start_server.bat\n  2. client_a\\start_client.bat\n  3. client_b\\start_client.bat")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
