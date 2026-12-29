#!/usr/bin/env python3
"""Idempotent WSE2 hooks for Phase 7 campaign modules only.

Does not touch Phase 4/5, Phase 6 PoC, Native, or backups.
Reuses the proven Phase 6 prsnt_game_start lua ticker. Connect stays gated
in lua until poc_arm_connect runs after Accept.
"""
from __future__ import annotations

import shutil
from pathlib import Path

P7 = Path(__file__).resolve().parent
WARBAND = P7.parent
RT = P7 / "runtime"
LUA_SRC = P7 / "lua_main.lua"
DIST = WARBAND / "CampaignMP_WSE2_PoC" / "wse2_dist"
HEADER_VANILLA = WARBAND / "CampaignMP_Phase5" / "Module_system 1.171" / "header_operations.py"
HEADER_ADDON = DIST / "WSE2 SDK" / "header_operations_addon.py"
HEADER_TRIGGERS = WARBAND / "CampaignMP_Phase5" / "Module_system 1.171" / "header_triggers.py"
HEADER_PRESENTATIONS = WARBAND / "CampaignMP_Phase5" / "Module_system 1.171" / "header_presentations.py"
MODS = (
    RT / "Modules" / "RemotePlayerPhase7A",
    RT / "Modules" / "RemotePlayerPhase7B",
)

OPMASK_QUICK_STRING = 22 << (24 + 32)
LUA_SET_TOP = 5101
LUA_CALL = 5112
PRESENTATION_SET_DURATION = 902


def append_quick_string(qs_path: Path, key: str, value: str) -> int:
    text = qs_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    if not lines:
        raise RuntimeError("empty quick_strings.txt")
    n = int(lines[0].strip())
    marker = "qstr_%s " % key
    for i, line in enumerate(lines[1:], start=0):
        if line.startswith(marker) or line.startswith("qstr_%s\t" % key):
            print("quick string already present", key, "index", i)
            return i
    lines[0] = str(n + 1)
    lines.append("qstr_%s %s" % (key, value.replace(" ", "_")))
    qs_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("appended quick string", key, "index", n)
    return n


def patch_presentations(prsnt_path: Path, qs_path: Path) -> None:
    text = prsnt_path.read_text(encoding="utf-8", errors="replace")
    if "prsnt_game_start " in text:
        print("presentations.txt already has prsnt_game_start")
        return
    lines = text.splitlines(True)
    if len(lines) < 2 or "presentationsfile" not in lines[0]:
        raise RuntimeError("unexpected presentations.txt header")
    n = int(lines[1].strip())
    lines[1] = " %d\n" % (n + 1)
    qidx = append_quick_string(qs_path, "poc_connect", "poc_connect")
    qstr = OPMASK_QUICK_STRING | qidx
    body = "".join(lines)
    if not body.endswith("\n"):
        body += "\n"
    body += (
        "prsnt_game_start 3 0 2\n"
        "-60.000000  1 %d 1 999999\n"
        "-61.000000  2 %d 1 0 %d 2 %d 0\n"
        "\n" % (PRESENTATION_SET_DURATION, LUA_SET_TOP, LUA_CALL, qstr)
    )
    prsnt_path.write_text(body, encoding="utf-8")
    print("appended prsnt_game_start, count %d -> %d" % (n, n + 1))


def install_msfiles(mod: Path) -> None:
    """WSE2 Lua resolves game.* names from lua/msfiles. Phase 6 needed this for 3415."""
    msfiles = mod / "lua" / "msfiles"
    msfiles.mkdir(parents=True, exist_ok=True)
    vanilla = HEADER_VANILLA.read_text(encoding="utf-8", errors="replace")
    addon = HEADER_ADDON.read_text(encoding="utf-8", errors="replace")
    (msfiles / "header_operations.py").write_text(vanilla + "\n" + addon, encoding="utf-8")
    if HEADER_TRIGGERS.is_file():
        shutil.copy2(HEADER_TRIGGERS, msfiles / "header_triggers.py")
    if HEADER_PRESENTATIONS.is_file():
        shutil.copy2(HEADER_PRESENTATIONS, msfiles / "header_presentations.py")
    print("msfiles installed", mod.name)


def install_lua(mod: Path) -> None:
    lua_dir = mod / "lua"
    lua_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(LUA_SRC, lua_dir / "main.lua")
    addr = lua_dir / "connect_addr.txt"
    if not addr.is_file():
        addr.write_text("127.0.0.1:7240\n", encoding="ascii")
    (lua_dir / "poc_status.txt").write_text("phase7 reset\n", encoding="ascii")
    install_msfiles(mod)
    print("lua installed", mod.name)


def patch_client_b_mutex() -> None:
    src = RT / "mb_warband_wse2.exe"
    dst = RT / "mb_warband_wse2_b.exe"
    if not src.is_file():
        print("WSE2 client exe missing; run setup_runtime.py")
        return
    data = bytearray(src.read_bytes())
    old, new = b"WSE2 Mutex", b"WSE2 MutB0"
    if data.count(old) < 1:
        print("WSE2 Mutex string missing; B exe may still be single-instance")
    data = data.replace(old, new)
    try:
        dst.write_bytes(data)
        print("wrote mutex-patched", dst.name)
    except OSError as exc:
        print("mutex patch skipped (exe in use):", exc)


def main() -> int:
    for mod in MODS:
        if not mod.is_dir():
            print("missing module", mod)
            return 1
        patch_presentations(mod / "presentations.txt", mod / "quick_strings.txt")
        install_lua(mod)
    patch_client_b_mutex()
    print("patched Phase 7 modules")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
