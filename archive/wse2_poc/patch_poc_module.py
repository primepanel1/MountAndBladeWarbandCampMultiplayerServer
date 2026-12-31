#!/usr/bin/env python3
"""Idempotent patches for WSE2PoCConnect only. Does not touch Native/Phase 4/5."""
from __future__ import annotations

import shutil
from pathlib import Path

POC = Path(__file__).resolve().parent
RT = POC / "runtime"
MOD = RT / "Modules" / "WSE2PoCConnect"
WARBAND = POC.parents[1]
SHADER_FILES = [
    "fx_configuration.h",
    "bump_shader.pp",
    "faceshader.pp",
    "myshader.pp",
    "earlyz.fxo",
    "mb_2a.fxo",
    "mb_2b.fxo",
    "main.bmp",
]


OPMASK_QUICK_STRING = 22 << (24 + 32)  # tag_quick_string << op_num_value_bits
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
    # Engine-mapped presentation: load sets duration, run lua-calls poc_connect every frame.
    body += (
        "prsnt_game_start 3 0 2\n"
        "-60.000000  1 %d 1 999999\n"
        "-61.000000  2 %d 1 0 %d 2 %d 0\n"
        "\n" % (PRESENTATION_SET_DURATION, LUA_SET_TOP, LUA_CALL, qstr)
    )
    prsnt_path.write_text(body, encoding="utf-8")
    print("appended prsnt_game_start, count %d -> %d qstr=%d" % (n, n + 1, qstr))


def patch_scripts(scripts_path: Path) -> None:
    text = scripts_path.read_text(encoding="utf-8", errors="replace")
    if "wse_initial_window_start" in text:
        print("scripts.txt already has wse_initial_window_start")
        return
    lines = text.splitlines(True)
    if len(lines) < 2 or "scriptsfile" not in lines[0]:
        raise RuntimeError("unexpected scripts.txt header")
    n = int(lines[1].strip())
    lines[1] = "%d\n" % (n + 1)
    body = "".join(lines)
    if not body.endswith("\n"):
        body += "\n"
    body += "wse_initial_window_start -1\n 0 \n"
    scripts_path.write_text(body, encoding="utf-8")
    print("appended wse_initial_window_start, count %d -> %d" % (n, n + 1))


def patch_client_b_mutex() -> None:
    """WSE2 allows only one client per machine via a global 'WSE2 Mutex'."""
    src = RT / "mb_warband_wse2.exe"
    dst = RT / "mb_warband_wse2_b.exe"
    if not src.is_file():
        return
    data = bytearray(src.read_bytes())
    old, new = b"WSE2 Mutex", b"WSE2 MutB0"
    if data.count(old) < 1:
        print("WSE2 Mutex string missing; B exe may still be single-instance")
    data = data.replace(old, new)
    dst.write_bytes(data)
    print("wrote mutex-patched", dst.name)


def copy_shaders() -> None:
    for name in SHADER_FILES:
        src = WARBAND / name
        dst = RT / name
        if src.is_file() and not dst.is_file():
            shutil.copy2(src, dst)
            print("copied shader", name)


def main() -> int:
    if not MOD.is_dir():
        print("missing module", MOD)
        return 1
    patch_scripts(MOD / "scripts.txt")
    patch_presentations(MOD / "presentations.txt", MOD / "quick_strings.txt")
    lua_dir = MOD / "lua"
    lua_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(POC / "lua_main.lua", lua_dir / "main.lua")
    addr = lua_dir / "connect_addr.txt"
    if not addr.is_file():
        addr.write_text("127.0.0.1:7240\n", encoding="ascii")
    go = lua_dir / "connect_now.txt"
    if go.is_file():
        go.unlink()
    (lua_dir / "poc_status.txt").write_text("reset\n", encoding="ascii")
    copy_shaders()
    patch_client_b_mutex()
    print("patched", MOD)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
