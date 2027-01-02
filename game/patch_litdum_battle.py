#!/usr/bin/env python3
"""Idempotent patches for LitdumBattle only. Does not touch Phase 4/5/6/7/8 sources."""
from __future__ import annotations

import shutil
from pathlib import Path

import battle_server

LIT = Path(__file__).resolve().parent
P8 = LIT.parent / "server/battle"
RT = battle_server.RT
MOD = LIT / "runtime" / "Modules" / "LitdumBattle"
WARBAND = LIT.parent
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


def patch_simple_triggers(st_path: Path, qs_path: Path) -> int:
    qidx = append_quick_string(qs_path, "poc_dedicated_tick", "poc_dedicated_tick")
    qstr = OPMASK_QUICK_STRING | qidx
    text = st_path.read_text(encoding="utf-8", errors="replace")
    if str(qstr) in text and "5101 1 0" in text:
        print("simple_triggers.txt already has dedicated lua tick")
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
    print("appended simple_trigger lua tick, count %d -> %d qstr=%d" % (n, n + 1, qstr))
    return qstr


def patch_battle_mission(mt_path: Path, qstr: int) -> None:
    """Insert a 1s lua tick into mt_multiplayer_bt. Dedicated simple_triggers
    do not reliably run during an MP mission; this does."""
    text = mt_path.read_text(encoding="utf-8", errors="replace")
    if str(qstr) in text.split("mst_multiplayer_fd", 1)[0]:
        print("mission_templates.txt already has battle lua tick")
        return
    marker = "mst_multiplayer_bt multiplayer_bt"
    idx = text.find(marker)
    if idx < 0:
        raise RuntimeError("mst_multiplayer_bt missing")
    end = text.find("mst_multiplayer_fd", idx)
    if end < 0:
        raise RuntimeError("mst_multiplayer_fd missing")
    block = text[idx:end]
    lines = block.splitlines(True)
    count_i = None
    for i, line in enumerate(lines):
        if line.strip().isdigit():
            count_i = i
            break
    if count_i is None:
        raise RuntimeError("bt trigger count not found")
    n = int(lines[count_i].strip())
    lines[count_i] = "%d\n" % (n + 1)
    trigger = "1.000000 0.000000 0.000000  0  2 %d 1 0 %d 2 %d 0\n" % (
        LUA_SET_TOP,
        LUA_CALL,
        qstr,
    )
    lines.append(trigger)
    if not lines[-2].endswith("\n"):
        lines[-2] += "\n"
    new_block = "".join(lines)
    if not new_block.endswith("\n"):
        new_block += "\n"
    new_block += "\n"
    text = text[:idx] + new_block + text[end:]
    mt_path.write_text(text, encoding="utf-8")
    print("appended mt_multiplayer_bt lua tick, count %d -> %d" % (n, n + 1))


def patch_mutex_exe(src: Path, dst: Path, mutex: bytes) -> None:
    data = bytearray(src.read_bytes())
    old = b"WSE2 Mutex"
    if data.count(old) < 1 and data.count(mutex) < 1:
        print("WSE2 Mutex string missing in", src.name)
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
    src = LIT / "lua_battle.lua"
    dst = lua_dir / "main.lua"
    if src.is_file():
        shutil.copy2(src, dst)
    elif not dst.is_file():
        raise FileNotFoundError(
            "lua_battle.lua missing from the server bundle and no lua/main.lua in LitdumBattle"
        )
    state = battle_server.CAMPAIGN_STATE
    if not state.is_file():
        state = P8 / "campaign_state.txt"
    if state.is_file():
        shutil.copy2(state, lua_dir / "campaign_state.txt")
    hdr = LIT / "litdum_src" / "header_operations.py"
    if hdr.is_file():
        msfiles = lua_dir / "msfiles"
        msfiles.mkdir(parents=True, exist_ok=True)
        shutil.copy2(hdr, msfiles / "header_operations.py")
    (lua_dir / "connect_addr.txt").write_text("127.0.0.1:7248\n", encoding="ascii")
    (lua_dir / "join_now.txt").write_text("1\n", encoding="ascii")
    (lua_dir / "team.txt").write_text("0\n", encoding="ascii")
    (lua_dir / "poc_status.txt").write_text("reset\n", encoding="ascii")
    for name in ("battle_result.txt", "quit_now.txt"):
        old = lua_dir / name
        if old.is_file():
            old.unlink()


def fix_header_ops(header_path: Path) -> None:
    """Vanilla comments on 403/405 are copy-paste getters. WSE2 lua
    bindings follow those comments, so setters would be generated wrong."""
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
    else:
        print("header setter comments already fixed or pattern mismatch")


def ensure_field_scenes(scenes_path: Path) -> None:
    """Open-field generated maps. Do not use village/castle multi_scene_*."""
    if not scenes_path.is_file():
        return
    text = scenes_path.read_text(encoding="utf-8", errors="replace")
    if "scn_cmp_field_desert " in text and "scn_cmp_field_snow " in text:
        print("field scenes already present")
        return
    lines = text.splitlines(True)
    if len(lines) < 2 or "scenesfile" not in lines[0]:
        print("unexpected scenes.txt header")
        return
    try:
        n = int(lines[1].strip())
    except ValueError:
        print("scenes.txt count missing")
        return
    add = [
        ("cmp_field_desert", "outer_terrain_desert_b"),
        ("cmp_field_snow", "outer_terrain_snow"),
    ]
    extra = []
    for sid, outer in add:
        if ("scn_%s " % sid) in text:
            continue
        extra.append(
            "scn_%s %s 1792 none none 0.000000 0.000000 240.000000 240.000000 -0.500000 "
            "0x00000001394018dd000649920004406900002920000056d7 \n"
            "  0 \n"
            "  0 \n"
            " %s \n" % (sid, sid, outer)
        )
    if not extra:
        print("field scenes already present")
        return
    lines[1] = " %d\n" % (n + len(extra))
    body = "".join(lines)
    if not body.endswith("\n"):
        body += "\n"
    scenes_path.write_text(body + "".join(extra), encoding="utf-8")
    print("appended field scenes", [x.split()[1] for x in extra])


def patch_words(strings: Path) -> None:
    """The one line of the Esc menu says what it does: his soldiers fight on."""
    text = strings.read_text(encoding="utf-8", errors="replace")
    strings.write_text(text.replace("\nstr_quit Quit\n", "\nstr_quit Retreat_from_the_battle\n"), encoding="utf-8")


def patch_all(mod: Path | None = None) -> int:
    mod = mod or MOD
    if not mod.is_dir():
        print("missing module", mod)
        return 1
    lua_dir = mod / "lua"
    lua_dir.mkdir(parents=True, exist_ok=True)
    ensure_field_scenes(mod / "scenes.txt")
    install_lua(mod)
    fix_header_ops(lua_dir / "msfiles" / "header_operations.py")
    patch_scripts(mod / "scripts.txt")
    patch_words(mod / "strings.txt")
    patch_presentations(mod / "presentations.txt", mod / "quick_strings.txt")
    patch_questions(mod / "presentations.txt")
    qstr = patch_simple_triggers(mod / "simple_triggers.txt", mod / "quick_strings.txt")
    patch_battle_mission(mod / "mission_templates.txt", qstr)
    copy_shaders()
    src = P8 / "runtime" / "mb_warband_wse2.exe"
    if src.is_file():
        patch_mutex_exe(src, P8 / "runtime" / "mb_warband_wse2_p8a.exe", b"WSE2 MutE0")
    print("patched", mod)
    return 0


def main() -> int:
    return patch_all()


if __name__ == "__main__":
    raise SystemExit(main())
