#!/usr/bin/env python3
"""Idempotent patches for Phase 10 LocationMP only. Does not touch Litdum campaign/Battle."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

P10 = Path(__file__).resolve().parent
LIT = P10.parents[1] / "game"
P8 = P10.parents[1] / "server/battle"
RT = P10 / "runtime"
MOD = RT / "Modules" / "LocationMP"
WARBAND = P10.parents[1]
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


def patch_presentations(prsnt_path: Path, qs_path: Path) -> int:
    qidx = append_quick_string(qs_path, "poc_connect", "poc_connect")
    text = prsnt_path.read_text(encoding="utf-8", errors="replace")
    if "prsnt_game_start " in text:
        print("presentations.txt already has prsnt_game_start")
        return qidx
    lines = text.splitlines(True)
    if len(lines) < 2 or "presentationsfile" not in lines[0]:
        raise RuntimeError("unexpected presentations.txt header")
    n = int(lines[1].strip())
    lines[1] = " %d\n" % (n + 1)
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
    print("appended prsnt_game_start, count %d -> %d qstr=%d" % (n, n + 1, qstr))
    return qidx


# What the engine's multiplayer asks a player. Here the server knows his side,
# his soldier and what he carries, so nobody is asked.
QUESTIONS = ("multiplayer_welcome_message", "multiplayer_team_select", "multiplayer_troop_select", "multiplayer_item_select")


def patch_questions(prsnt_path: Path) -> int:
    """Each of them closes before it shows anything. Returns how many changed."""
    lines = prsnt_path.read_text(encoding="utf-8", errors="replace").split("\n")
    changed = 0
    for i, line in enumerate(lines):
        head = line.split()
        if len(head) != 4 or head[0][6:] not in QUESTIONS or not head[0].startswith("prsnt_"):
            continue
        shut = "-60.000000  1 %d 1 0 " % PRESENTATION_SET_DURATION
        triggers = range(i + 1, i + 1 + int(head[3]))
        if lines[i + 1] == shut:
            continue
        for at in triggers:
            when = lines[at].split()[0]
            lines[at] = shut if at == i + 1 else when + "  0 "
        changed += 1
    if changed:
        prsnt_path.write_text("\n".join(lines), encoding="utf-8")
        print("side, soldier and equipment are not asked any more:", changed)
    return changed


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


def patch_simple_triggers(st_path: Path, qs_path: Path, key: str) -> int:
    qidx = append_quick_string(qs_path, key, key)
    qstr = OPMASK_QUICK_STRING | qidx
    text = st_path.read_text(encoding="utf-8", errors="replace")
    if str(qstr) in text and "5101 1 0" in text:
        print("simple_triggers.txt already has lua tick", key)
        return qstr
    lines = text.splitlines(True)
    if len(lines) < 2:
        raise RuntimeError("unexpected simple_triggers.txt")
    n = int(lines[1].strip())
    lines[1] = "%d\n" % (n + 1)
    body = "".join(lines)
    if not body.endswith("\n"):
        body += "\n"
    body += "1.000000  2 %d 1 0 %d 2 %d 0\n" % (LUA_SET_TOP, LUA_CALL, qstr)
    st_path.write_text(body, encoding="utf-8")
    print("appended simple_trigger lua tick", key, "count %d -> %d" % (n, n + 1))
    return qstr


def patch_mission_lua_tick(mt_path: Path, marker: str, end_marker: str, qstr: int) -> None:
    text = mt_path.read_text(encoding="utf-8", errors="replace")
    idx = text.find(marker)
    if idx < 0:
        raise RuntimeError("missing mission " + marker)
    end = text.find(end_marker, idx + len(marker))
    if end < 0:
        raise RuntimeError("missing end marker " + end_marker)
    block = text[idx:end]
    if str(qstr) in block:
        print("mission already has lua tick", marker.split()[0])
        return
    lines = block.splitlines(True)
    count_i = None
    for i, line in enumerate(lines):
        if line.strip().isdigit():
            count_i = i
            break
    if count_i is None:
        raise RuntimeError("trigger count not found in " + marker)
    n = int(lines[count_i].strip())
    lines[count_i] = "%d\n" % (n + 1)
    trigger = "1.000000 0.000000 0.000000  0  2 %d 1 0 %d 2 %d 0\n" % (
        LUA_SET_TOP,
        LUA_CALL,
        qstr,
    )
    lines.append(trigger)
    new_block = "".join(lines)
    if not new_block.endswith("\n"):
        new_block += "\n"
    text = text[:idx] + new_block + text[end:]
    mt_path.write_text(text, encoding="utf-8")
    print("appended lua tick to", marker.split()[0], "count %d -> %d" % (n, n + 1))


def patch_mutex_exe(src: Path, dst: Path, mutex: bytes) -> None:
    data = bytearray(src.read_bytes())
    old = b"WSE2 Mutex"
    data = data.replace(old, mutex)
    try:
        dst.write_bytes(data)
        print("wrote mutex-patched", dst.name, mutex.decode("ascii"))
    except OSError as exc:
        print("mutex patch skipped", dst.name, exc)


def copy_shaders() -> None:
    for name in SHADER_FILES:
        src = WARBAND / name
        dst = RT / name
        if src.is_file() and not dst.is_file():
            shutil.copy2(src, dst)
            print("copied shader", name)


def install_lua(mod: Path) -> None:
    lua_dir = mod / "lua"
    lua_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(P10 / "lua_location.lua", lua_dir / "main.lua")
    for name in ("location_registry.lua", "spawn_profiles.lua", "people.lua"):
        src = P10 / name
        if src.is_file():
            shutil.copy2(src, lua_dir / name)
    hdr = LIT / "litdum_src" / "header_operations.py"
    if hdr.is_file():
        msfiles = lua_dir / "msfiles"
        msfiles.mkdir(parents=True, exist_ok=True)
        shutil.copy2(hdr, msfiles / "header_operations.py")
    (lua_dir / "connect_addr.txt").write_text("127.0.0.1:7250\n", encoding="ascii")
    (lua_dir / "join_now.txt").write_text("1\n", encoding="ascii")
    (lua_dir / "team.txt").write_text("0\n", encoding="ascii")
    (lua_dir / "active_location.txt").write_text(
        "mp_scene=town_6_castle\nspawn_profile=keep\ninstance_key=town_6_castle:1\n",
        encoding="ascii",
    )
    (lua_dir / "poc_status.txt").write_text("reset\n", encoding="ascii")


def fix_header_ops(header_path: Path) -> None:
    if not header_path.is_file():
        return
    text = header_path.read_text(encoding="utf-8", errors="replace")
    orig = text
    text = text.replace(
        "player_set_team_no                   = 403 # (player_get_team_no,  <destination>, <player_id>),",
        "player_set_team_no                   = 403 # (player_set_team_no, <player_id>, <team_no>),",
    )
    text = text.replace(
        "player_set_troop_id                  = 405 # (player_set_troop_id, <destination>, <player_id>),",
        "player_set_troop_id                  = 405 # (player_set_troop_id, <player_id>, <troop_id>),",
    )
    if text != orig:
        header_path.write_text(text, encoding="utf-8")
        print("fixed player_set_team_no / player_set_troop_id comments")


RUNTIME_SIDE_FILES = (
    "lua51.dll",
    "lua5164.dll",
    "fmodex.dll",
    "fmodex64.dll",
    "fmodex_wse2.dll",
    "msvcr120.dll",
    "SkinMagic.dll",
    "zlib1.dll",
    "steam_api.dll",
    "steam_api64.dll",
    "steam_api_wse2.dll",
    "steam_appid.txt",
    "input.ini",
    "warband_compatibility.ini",
    "postFX.fx",
    "postFX_WSE2.fx",
    "Fxaa3_11.h",
    "server_config.ini",
)
RUNTIME_DIR_JUNCTIONS = (
    "CommonRes",
    "Data",
    "DirectX",
    "GLShaders",
    "GLShadersOptimized",
    "languages",
    "music",
    "Skins",
    "Sounds",
    "Textures",
    "TexturesHD",
)


def _junction(src: Path, dst: Path) -> None:
    if dst.exists():
        return
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dst), str(src)])
    if rc != 0:
        raise RuntimeError("mklink failed %s -> %s" % (dst, src))


def copy_runtime_exes() -> None:
    RT.mkdir(parents=True, exist_ok=True)
    p8rt = P8 / "runtime"
    src_exe = p8rt / "mb_warband_wse2.exe"
    src_ded = p8rt / "mb_warband_wse2_dedicated.exe"
    if src_exe.is_file():
        try:
            shutil.copy2(src_exe, RT / "mb_warband_wse2.exe")
        except PermissionError:
            print("skip locked mb_warband_wse2.exe")
        patch_mutex_exe(src_exe, RT / "mb_warband_wse2_p10a.exe", b"WSE2 MutK0")
        patch_mutex_exe(src_exe, RT / "mb_warband_wse2_p10b.exe", b"WSE2 MutL0")
        patch_mutex_exe(src_exe, RT / "mb_warband_wse2_p10c.exe", b"WSE2 MutM0")
        patch_mutex_exe(src_exe, RT / "mb_warband_wse2_p10d.exe", b"WSE2 MutN0")
    if src_ded.is_file():
        try:
            shutil.copy2(src_ded, RT / "mb_warband_wse2_dedicated.exe")
        except PermissionError:
            print("skip locked mb_warband_wse2_dedicated.exe")
    for name in RUNTIME_SIDE_FILES:
        src = p8rt / name
        dst = RT / name
        if src.is_file() and not dst.is_file():
            shutil.copy2(src, dst)
            print("copied runtime", name)
    for name in RUNTIME_DIR_JUNCTIONS:
        src = p8rt / name
        dst = RT / name
        if src.is_dir():
            _junction(src, dst)
            print("junction runtime", name)


def _bump_script_op_count(line: str, delta: int) -> str:
    m = re.match(r"(-?\d+\.\d+\s+)(\d+)(\s.*)", line)
    if not m or delta == 0:
        return line
    return "%s%d%s" % (m.group(1), int(m.group(2)) + delta, m.group(3))


def patch_escape_menu_quit_only(prsnt_path: Path) -> None:
    """Replace ESC menu load with Quit button only (no faction/admin/poll)."""
    # Overlay / asset ids from the compiled Litdum LocationMP presentations.txt.
    REG0 = 72057594037927936
    MESH_MENU = 1441151880758559306
    STR_QUIT = 216172782113785630
    MENU10 = 144115188075856548
    UNUSED = (
        144115188075856536,  # choose faction
        144115188075856537,  # troop
        144115188075856538,  # items
        144115188075856543,  # options
        144115188075856544,  # keys
        144115188075856539,  # poll
        144115188075856540,  # admin
        144115188075856541,  # kick
        144115188075856542,  # ban
        144115188075856546,  # mute
        144115188075856547,  # unmute
        144115188075856985,  # rules
    )
    ops: list[tuple[int, tuple]] = [
        (2124, (1000,)),
        (911, (REG0, MESH_MENU)),
        (729, (1, 250)),
        (730, (1, 80)),
        (926, (REG0, 1)),
        (729, (1, 1000)),
        (730, (1, 1000)),
        (925, (REG0, 1)),
    ]
    for var in UNUSED:
        ops.append((2133, (var, -1)))
    ops.extend(
        [
            (912, (MENU10, STR_QUIT, 0)),
            (921, (MENU10, 16777215)),
            (729, (1, 415)),
            (730, (1, 420)),
            (926, (MENU10, 1)),
            (902, (999999,)),
        ]
    )
    parts = ["-60.000000", str(len(ops))]
    for code, args in ops:
        parts.append(str(code))
        parts.append(str(len(args)))
        parts.extend(str(a) for a in args)
    new_load = " ".join(parts) + " "

    text = prsnt_path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines(True)
    changed = False
    for i, line in enumerate(lines):
        if not line.startswith("prsnt_multiplayer_escape_menu"):
            continue
        if i + 1 >= len(lines):
            break
        old = lines[i + 1]
        if not old.lstrip().startswith("-60."):
            print("WARN: escape menu load line missing")
            break
        # Idempotent: already quit-only if op count is small and no choose_faction create.
        if "26 2124 1 1000" in old and "216172782113785617" not in old:
            print("escape menu already quit-only")
            return
        nl = "\n" if old.endswith("\n") else ""
        lines[i + 1] = new_load + nl
        changed = True
        print("patched escape menu load -> Quit only (%d ops)" % len(ops))
        break
    if changed:
        prsnt_path.write_text("".join(lines), encoding="utf-8")


def patch_escape_quit_to_lua(prsnt_path: Path, qs_path: Path) -> int:
    """ESC Quit was finish_mission → LAN browser. Call location_mp_quit instead."""
    qidx = append_quick_string(qs_path, "location_mp_quit", "location_mp_quit")
    qstr = OPMASK_QUICK_STRING | qidx
    text = prsnt_path.read_text(encoding="utf-8", errors="replace")
    old = "902 1 0 1907 1 0"
    op_delta = 1            # finish_mission = 1 engine op; lua set_top + call = 2
    # A module made from today's source already calls the battle's quit here,
    # which a town does not have: ours takes the place of all three.
    battle = re.search(r"902 1 0 %d 1 0 %d 2 (\d+) 0 1907 1 0" % (LUA_SET_TOP, LUA_CALL), text)
    if battle:
        old, op_delta = battle.group(0), -1
    new = "902 1 0 %d 1 0 %d 2 %d 0" % (LUA_SET_TOP, LUA_CALL, qstr)
    changed = False
    if old in text:
        lines = []
        for line in text.splitlines(True):
            if old in line and line.lstrip().startswith("-"):
                line = _bump_script_op_count(line.rstrip("\n"), op_delta)
                if not line.endswith("\n"):
                    line += "\n"
                line = line.replace(old, new, 1)
                changed = True
            lines.append(line)
        text = "".join(lines)
        print("patched escape Quit -> location_mp_quit qstr=%d op_delta=%d" % (qstr, op_delta))
    elif str(qstr) in text and "5101 1 0" in text:
        lines = []
        for line in text.splitlines(True):
            bare = line.rstrip("\n")
            if str(qstr) in bare and bare.lstrip().startswith("-"):
                parts = bare.split()
                declared = int(parts[1])
                # finish_mission(60) -> lua quit must be 61
                if old not in bare and declared == 60:
                    fixed = _bump_script_op_count(bare, 1)
                    if fixed != bare:
                        line = fixed + ("\n" if line.endswith("\n") else "")
                        changed = True
                        print(
                            "repaired escape Quit op count %d -> %d"
                            % (declared, declared + 1)
                        )
            lines.append(line)
        text = "".join(lines)
        if not changed:
            print("escape quit already patched to lua")
    else:
        print("WARN: escape quit finish_mission pattern missing")
        return qstr
    if changed:
        prsnt_path.write_text(text, encoding="utf-8")
    return qstr


def name_the_way_out(path: Path) -> None:
    """The Esc menu's only line."""
    text = path.read_text(encoding="utf-8")
    new = re.sub(r"(?m)^str_quit .*$", "str_quit Back_to_the_map", text)
    if "str_quit Back_to_the_map" not in new:
        raise RuntimeError("no str_quit in " + str(path))
    if new != text:
        path.write_text(new, encoding="utf-8")


def patch_all(mod: Path | None = None) -> int:
    mod = mod or MOD
    if not mod.is_dir():
        print("missing module", mod)
        return 1
    lua_dir = mod / "lua"
    lua_dir.mkdir(parents=True, exist_ok=True)
    install_lua(mod)
    fix_header_ops(lua_dir / "msfiles" / "header_operations.py")
    patch_scripts(mod / "scripts.txt")
    patch_presentations(mod / "presentations.txt", mod / "quick_strings.txt")
    patch_questions(mod / "presentations.txt")
    patch_escape_menu_quit_only(mod / "presentations.txt")
    name_the_way_out(mod / "strings.txt")
    patch_escape_quit_to_lua(mod / "presentations.txt", mod / "quick_strings.txt")
    qstr = patch_simple_triggers(mod / "simple_triggers.txt", mod / "quick_strings.txt", "poc_dedicated_tick")
    patch_mission_lua_tick(
        mod / "mission_templates.txt",
        "mst_multiplayer_dm multiplayer_dm",
        "mst_multiplayer_tdm",
        qstr,
    )
    copy_shaders()
    copy_runtime_exes()
    print("patched", mod)
    return 0


def main() -> int:
    return patch_all()


if __name__ == "__main__":
    raise SystemExit(main())
