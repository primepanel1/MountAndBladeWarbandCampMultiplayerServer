#!/usr/bin/env python3
"""Launch one Litdum client connected to a remote (or local) dedicated server.

Does NOT start HTTP controller or Location Manager — use server/start_server.bat.
Starts local location bridge (campaign hide/show + MP client spawn).
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WARBAND = HERE.parent
P7 = WARBAND / "server/campaign"
P7_RT = P7 / "runtime"
P11 = WARBAND / "server/towns/manager"
POC_DIR = WARBAND / "game/menu"
RT = HERE / "runtime"

READY_NAME = "menu_ready.txt"
QUIT_NAME = "quit_to_launcher.txt"


def _print(msg: str) -> None:
    """Hub/pythonw often uses cp1252 — never crash on Turkish glyphs."""
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        try:
            enc = getattr(sys.stdout, "encoding", None) or "ascii"
            data = (msg + "\n").encode(enc, errors="replace")
            buf = getattr(sys.stdout, "buffer", None)
            if buf is not None:
                buf.write(data)
                buf.flush()
            else:
                sys.stdout.write(data.decode(enc, errors="replace"))
                sys.stdout.flush()
        except Exception:
            pass

EXE_NAME = "mb_warband_wse2_a.exe"
# This folder's player in its own files (location_request.txt ...). Who he is
# on the server comes with the login.
LABEL = "PlayerA"


def _ensure_poc_path() -> None:
    root = str(POC_DIR)
    if root not in sys.path:
        sys.path.insert(0, root)


def _ensure_junction(src: Path, dest: Path) -> None:
    if dest.exists():
        return
    rc = subprocess.call(["cmd", "/c", "mklink", "/J", str(dest), str(src)])
    if rc != 0:
        raise RuntimeError("mklink failed %s -> %s" % (dest, src))


def quit_flag_path(mod_name: str) -> Path:
    return P7_RT / "Modules" / mod_name / "lua" / QUIT_NAME


def restore_shared_boot_art() -> None:
    _ensure_poc_path()
    try:
        from start_pause_poc import restore_shared_boot_art as _restore
    except Exception:
        return
    _restore()


def _install_lua(mod: Path, player_label: str, seed: str) -> None:
    lua_src = HERE / "lua_dual.lua"
    lua_dst = mod / "lua" / "main.lua"
    lua_dst.parent.mkdir(parents=True, exist_ok=True)
    if lua_src.is_file():
        lua_dst.write_bytes(lua_src.read_bytes())
    kit = HERE / "lua_starter_kit.lua"
    if kit.is_file():
        (mod / "lua" / "starter_kit.lua").write_bytes(kit.read_bytes())
    msfiles = lua_dst.parent / "msfiles"
    msfiles.mkdir(parents=True, exist_ok=True)
    hdr = HERE / "litdum_src" / "header_operations.py"
    if hdr.is_file():
        msfiles.joinpath("header_operations.py").write_bytes(hdr.read_bytes())
    _ensure_poc_path()
    from character import load, write_txt

    write_txt(mod / "lua", load())
    (mod / "lua" / "player_slot.txt").write_text(player_label + "\n", encoding="ascii")
    (mod / "lua" / "poc_armed.txt").write_text("0\n", encoding="ascii")
    (mod / "lua" / "test_seed.txt").write_text(seed + "\n", encoding="ascii")
    for name in (
        READY_NAME,
        QUIT_NAME,
        "kit_applied.txt",
        "location_request.txt",
        "location_presence.txt",
        "apply_casualties.txt",
        "test_seeded.txt",
        "party_stacks.txt",
        "terrain.txt",
    ):
        try:
            (mod / "lua" / name).unlink()
        except OSError:
            pass
    try:
        from install_location_presence import install_presence_lua

        install_presence_lua(mod / "lua", player_label)
    except Exception as exc:
        print("WARN location presence:", exc)


def _ensure_seamless(mod: Path) -> None:
    try:
        if str(P11) not in sys.path:
            sys.path.insert(0, str(P11))
        from patch_seamless_menus import patch_mod

        patch_mod(mod)
    except Exception as exc:
        print("WARN seamless patch:", exc)


def _check_login() -> None:
    """The server decides who we are. Without a login the game would only
    show an empty world, so it does not start."""
    import server_access

    try:
        who = server_access.check_session()
    except server_access.LoginError as exc:
        raise RuntimeError("Sunucu girişi kabul etmedi: %s\nstart_client.bat ile yeniden giriş yap." % exc) from None
    except OSError as exc:
        raise RuntimeError("Sunucuya ulaşılamadı: %s" % exc) from None
    _print("Logged in as %s." % who["name"])


def _group() -> str:
    """The window group of this copy (console_tile.py)."""
    from server_access import client_copy

    return "client_b" if client_copy() % 2 else "client_a"


_SIDECARS: list = []      # those without a window (quiet)


def stop_sidecars() -> None:
    """The game is over: end the helpers that have no window to close."""
    while _SIDECARS:
        proc = _SIDECARS.pop()
        if proc.poll() is None:
            proc.terminate()


def _start_sidecar(title: str, script: Path) -> None:
    stop_name = script.stem.replace("start_", "") + "_stop.txt"
    stop = HERE / stop_name
    if stop.is_file():
        stop.unlink()
    from wor_embed import popen_flags_no_window, quiet

    if quiet():
        import os

        logs = WARBAND / "logs"
        logs.mkdir(exist_ok=True)
        with (logs / (script.stem + ".log")).open("w", encoding="utf-8") as out:
            _SIDECARS.append(subprocess.Popen(
                [sys.executable, "-u", str(script)], cwd=str(HERE), stdin=subprocess.DEVNULL, stdout=out,
                stderr=subprocess.STDOUT, creationflags=popen_flags_no_window(),
                env=dict(os.environ, WOR_EMBEDDED="1", PYTHONIOENCODING="utf-8")))
        return
    group = _group()
    tagged = "[%s] %s" % (group[-1].upper(), title)
    if sys.platform == "win32":
        line = 'cmd /c title %s & "%s" "%s" & echo. & echo [%s] exited & pause' % (
            tagged,
            sys.executable,
            script,
            tagged,
        )
        proc = subprocess.Popen(line, cwd=str(HERE), creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        proc = subprocess.Popen([sys.executable, str(script)], cwd=str(HERE))
    try:
        from console_tile import register

        register(group, int(proc.pid), title)
    except Exception:
        pass
    _print("%s started." % tagged)


def _hub_owns_sidecars() -> bool:
    """Console Hub already runs bridges — do not open extra CMD windows."""
    import os

    return os.environ.get("WOR_EMBEDDED", "").strip() in ("1", "true", "yes", "on") or os.environ.get(
        "WOR_NO_SIDECARS", ""
    ).strip() in ("1", "true", "yes", "on")


def _start_client_bridge() -> None:
    _start_sidecar("Location bridge", HERE / "start_location_bridge.py")


def _start_battle_sidecars() -> None:
    _start_sidecar("Battle stack sync", HERE / "start_battle_stack_sync.py")
    _start_sidecar("Battle bridge", HERE / "start_battle_bridge.py")
    if (HERE / "start_net_link.py").is_file():
        _start_sidecar("Net link", HERE / "start_net_link.py")
    if (HERE / "start_nopause_watchdog.py").is_file():
        _start_sidecar("Nopause", HERE / "start_nopause_watchdog.py")


def _org_clear() -> None:
    tile = HERE / "console_tile.py"
    if not tile.is_file():
        return
    group = _group()
    try:
        subprocess.call(
            [sys.executable, str(tile), "clear", group],
            cwd=str(HERE),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        pass


def _tile_client_consoles() -> None:
    from wor_embed import quiet

    tile = HERE / "console_tile.py"
    if quiet() or not tile.is_file():
        return
    group = _group()
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if sys.platform == "win32" else 0
        subprocess.Popen(
            [sys.executable, str(tile), "watch", group, "--seconds", "120"],
            cwd=str(HERE),
            creationflags=flags,
        )
        print("window org: watching %s (CMD+Python+game)" % group)
    except OSError as exc:
        print("WARN tile:", exc)


def _install_live_profile() -> None:
    """Point the real Roaming profiles.dat at this client's slot.

    WSE2 ignores per-process APPDATA, so all names must stay in the one live
    file with `selected` on our own — otherwise a second local client finds its
    profile already in use and never reaches the menu.
    """
    try:
        if str(P7) not in sys.path:
            sys.path.insert(0, str(P7))
        from profiles_util import backup_live_profiles, install_live_profiles

        backup_live_profiles(P7 / "live_profiles.dat.bak")
        from server_access import player_number, profile_names

        install_live_profiles(profile_names("Player"), player_number())
    except Exception as exc:
        print("WARN profiles:", exc)


def _kill_stale_client(exe_path: Path) -> None:
    """Drop a leftover instance of this exact exe before launching a new one.

    The bridge hides campaign windows, so a client orphaned by a crashed session
    keeps running invisibly while still owning the WSE2 mutex. The next launch
    then dies right after Steam init and the game log holds no clue why. Matching
    the full image path keeps a sibling client folder's process untouched.
    """
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    name = exe_path.name.lower()
    target = str(exe_path).lower()
    try:
        kernel32 = ctypes.windll.kernel32
        TH32CS_SNAPPROCESS = 0x00000002

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == -1:
            return
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        pids: list[int] = []
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if (entry.szExeFile or "").lower() == name:
                pids.append(int(entry.th32ProcessID))
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        kernel32.CloseHandle(snap)
    except Exception:
        return
    k32 = ctypes.windll.kernel32
    no_win = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    for pid in pids:
        handle = k32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not handle:
            continue
        try:
            buf = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buf))
            if not k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                continue
            if buf.value.lower() != target:
                continue
        finally:
            k32.CloseHandle(handle)
        # Plain ASCII: this runs before the console is known to be UTF-8, and a
        # UnicodeEncodeError here would abort the launch instead of the cleanup.
        _print("Closing leftover client (pid %s)." % pid)
        subprocess.call(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=no_win,
        )
        time.sleep(1.5)


def _game_exe(module: str) -> str:
    if not (RT / "Modules" / module / "simple_triggers.txt").is_file():
        raise RuntimeError(
            "%s modülü yok.\n"
            "Geliştirici PC'de: py -3 build_litdum_dual.py\n"
            "Sonra güncel klasörü bu PC'ye kopyala." % module
        )
    exe = P7_RT / EXE_NAME
    if not exe.is_file():
        raise RuntimeError("WSE2 exe bulunamadı: %s" % exe)
    return exe.name


def launch_litdum_client() -> subprocess.Popen | None:
    _ensure_poc_path()
    from start_pause_poc import (
        apply_shared_boot_art,
        hide_engine_menu,
        _patch_wse2_icons,
        _spawn_menu_clicker,
    )

    from server_access import MODULE as mod_name

    exe_name, player_label, seed = _game_exe(mod_name), LABEL, "a"
    _check_login()
    mod_src = RT / "Modules" / mod_name

    try:
        from install_boot_art import dress_escape_menu, install_all as install_boot_art, restore_escape_buttons

        install_boot_art()
    except Exception as exc:
        print("WARN loading pictures: %r" % exc)
        restore_escape_buttons = None  # type: ignore

    # The game asks our own net link, which passes it on over the encrypted link.
    from server_access import client_copy, local_url, own_mutex, patch_game_urls

    for mod in (mod_src, P7_RT / "Modules" / mod_name):
        patch_game_urls(mod, local_url(client_copy()))

    _ensure_seamless(mod_src)
    _install_lua(mod_src, player_label, seed)
    hide_engine_menu(mod_src / "game_variables.txt")
    if restore_escape_buttons:
        try:
            restore_escape_buttons(mod_src)
            dress_escape_menu(mod_src)
        except Exception:
            pass

    dest = P7_RT / "Modules" / mod_name
    _ensure_junction(mod_src, dest)
    _install_lua(dest, player_label, seed)
    hide_engine_menu(dest / "game_variables.txt")
    if restore_escape_buttons:
        try:
            restore_escape_buttons(dest)
            dress_escape_menu(dest)
        except Exception:
            pass

    try:
        from install_location_presence import ensure_location_mp, patch_location_ticks

        ensure_location_mp()
        patch_location_ticks(mod_src)
    except Exception as exc:
        print("WARN location ticks:", exc)

    _patch_wse2_icons()
    from install_boot_art import BOOT_ART

    load_art = BOOT_ART / "loadscreen.dds"        # made by install_boot_art() above
    if not load_art.is_file():
        load_art = dest / "Textures" / "loadscreen.dds"
    apply_shared_boot_art(load_art)

    _kill_stale_client(P7_RT / exe_name)
    _install_live_profile()
    own_mutex(P7_RT / exe_name)

    _print("Starting client: %s" % mod_name)
    try:
        proc = subprocess.Popen(
            [str(P7_RT / exe_name), "--module", mod_name, "--no-intro"],
            cwd=str(P7_RT),
        )
    except OSError:
        restore_shared_boot_art()
        raise

    try:
        if str(P7) not in sys.path:
            sys.path.insert(0, str(P7))
        from phase7_clients import read_pids, write_pids

        pids = read_pids()
        pids["campaign_a"] = proc.pid
        write_pids(pids)
    except Exception as exc:
        _print("WARN pids: %s" % exc)

    # Hub waits for this before starting location/battle bridges.
    try:
        (HERE / "campaign_hub_ready.txt").write_text(
            "%s=%s\n" % (player_label, proc.pid), encoding="ascii"
        )
    except OSError:
        pass

    # Only now: the bridge quits when it sees no live campaign, so it must not
    # start before the pid above is on disk.
    if _hub_owns_sidecars():
        _print("sidecars owned by Console Hub — skipping CMD windows")
    else:
        from wor_embed import quiet

        if not quiet():
            _org_clear()
        _start_client_bridge()
        _start_battle_sidecars()
        try:
            from console_tile import register

            register(_group(), int(proc.pid), "campaign-game")
        except Exception:
            pass
        _tile_client_consoles()

    _spawn_menu_clicker(proc.pid, dest / "lua" / READY_NAME)
    return proc


def main() -> int:
    if "--no-sidecars" in sys.argv[1:]:
        import os

        os.environ["WOR_NO_SIDECARS"] = "1"
    proc = launch_litdum_client()
    if proc is None:
        return 1
    from server_access import MODULE

    flag = quit_flag_path(MODULE)
    try:
        while proc.poll() is None:
            if flag.is_file():
                try:
                    proc.terminate()
                except OSError:
                    pass
                break
            time.sleep(0.4)
    finally:
        restore_shared_boot_art()
        if not _hub_owns_sidecars():
            stop = HERE / "location_bridge_stop.txt"
            stop.write_text("1\n", encoding="utf-8")
            for name in ("battle_bridge_stop.txt", "battle_stack_sync_stop.txt", "nopause_watchdog_stop.txt"):
                try:
                    (HERE / name).write_text("1\n", encoding="utf-8")
                except OSError:
                    pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
