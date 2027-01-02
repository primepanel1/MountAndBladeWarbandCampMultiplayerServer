#!/usr/bin/env python3
"""Launch one WSE2 client with PausePoC Wait. Does not start Phase 7 A/B."""
from __future__ import annotations

import json
import random
import os
import re
import shutil
import struct
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

P7_RT = Path(__file__).resolve().parents[2] / "server/campaign" / "runtime"
POC_RT = Path(__file__).resolve().parent / "runtime"
MOD = "PausePoCWait"
HERE = Path(__file__).resolve().parent
WARBAND = HERE.parents[1]
READY_NAME = "menu_ready.txt"
QUIT_NAME = "quit_to_launcher.txt"
CLICK_LOG = HERE / "menu_click.log"
BOOT_BACKUP_DIR = HERE / "runtime" / "_shared_tex_backup"
BOOT_MANIFEST = BOOT_BACKUP_DIR / "manifest.json"
SHARED_LOAD_NAMES = ("loadscreen.dds", "loadscreen2.dds")
SHARED_LOGO_NAMES = ("warrider_logo.dds",)
BOOT_LOGO_SIZE = (1024, 256)

_OFFSCREEN_BUTTONS = (
    "tutorial",
    "resume_game",
    "multiplayer",
    "custom_battle",
    "options",
    "credits",
    "quit",
)

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def _apply_game_icon(hwnd) -> None:
    try:
        launch = WARBAND / "launcher"
        if str(launch) not in sys.path:
            sys.path.insert(0, str(launch))
        from mount_launcher.services.app_icon import apply_hwnd_icon

        apply_hwnd_icon(hwnd)
    except Exception as exc:
        _log("window icon skip: %s" % exc)


def _patch_wse2_icons() -> None:
    try:
        launch = WARBAND / "launcher"
        if str(launch) not in sys.path:
            sys.path.insert(0, str(launch))
        from mount_launcher.services.app_icon import patch_wse2_exes

        n = patch_wse2_exes(P7_RT)
        p8 = WARBAND / "server/battle" / "runtime"
        if p8.is_dir():
            n += patch_wse2_exes(p8)
        if n:
            _log("patched WSE2 exe icon x%s" % n)
    except Exception as exc:
        _log("exe icon skip: %s" % exc)


def _dpi_aware() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def _log(msg: str) -> None:
    line = msg + "\n"
    try:
        with CLICK_LOG.open("a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass
    print(msg)


def _set_var(text: str, key: str, value: str) -> str:
    pat = re.compile(r"^(" + re.escape(key) + r")\s*=\s*.*$", re.M)
    repl = r"\1 = " + value
    if pat.search(text):
        return pat.sub(repl, text, count=1)
    return text + "\n%s = %s\n" % (key, value)


def quit_flag_path() -> Path:
    return P7_RT / "Modules" / MOD / "lua" / QUIT_NAME


# What each loading screen may show (launcher/pictures).
PICTURES = WARBAND / "launcher" / "pictures"
PLACES = {
    "map": ("wallpaper_sade_tabla", "kale", "koy", "tarlada_koyluler", "denizciler", "liman_balikcilar", "koy_festivali", "dugun"),
    "town": ("sehir", "pazar_yeri", "han", "kral_taht"),
    "battle": ("savas_meydani", "yarali_sovalye"),
}
MENU_PICTURE = "kale"           # dark: the Esc menu's words stand on it


def picture(name: str) -> Path:
    return PICTURES / (name + ".jpg")


def picture_for(place: str) -> Path | None:
    """Another one every time the game starts."""
    there = [p for p in map(picture, PLACES[place]) if p.is_file()]
    return random.choice(there) if there else None


def _launcher_logo_png() -> Path | None:
    prime = WARBAND / "launcher"
    for name in (
        "Mount_&_Blade_Warband_logo.png",
        "mount_&_blade_warband_logo.png",
    ):
        path = prime / name
        if path.is_file():
            return path
    return None


def _cover_resize(im, tw: int, th: int):
    from PIL import Image

    im = im.convert("RGBA")
    w, h = im.size
    scale = max(tw / float(w), th / float(h))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = max(0, (nw - tw) // 2)
    top = max(0, (nh - th) // 2)
    return im.crop((left, top, left + tw, top + th))


def _dxt1_header(width, height):
    linear = (width * height) // 2
    return struct.pack(
        "<4sI6I11I8I5I",
        b"DDS ",
        124,
        0x81007,
        height,
        width,
        linear,
        0,
        0,
        0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        32,
        0x4,
        int.from_bytes(b"DXT1", "little"),
        0,
        0,
        0,
        0,
        0,
        0x1000,
        0,
        0,
        0,
        0,
    )


def _blocks(im, mode: str):
    """The picture as (number of 4x4 blocks, 16 pixels, channels)."""
    import numpy as np

    im = im.convert(mode)
    w, h = im.size
    w, h = w - w % 4, h - h % 4
    if im.size != (w, h):
        im = im.crop((0, 0, w, h))
    a = np.frombuffer(im.tobytes(), dtype=np.uint8).reshape(h // 4, 4, w // 4, 4, len(mode))
    return a.transpose(0, 2, 1, 3, 4).reshape(-1, 16, len(mode)).astype(np.int32)


def _color_blocks(rgb):
    """The 8 bytes of colour of each block: its brightest and darkest pixel and
    two steps between them. All blocks at once: one by one took 18 s of every start."""
    import numpy as np

    every = np.arange(len(rgb))
    lum = rgb @ np.array((2, 3, 1), dtype=np.int32)
    ends = np.stack((rgb[every, lum.argmax(1)], rgb[every, lum.argmin(1)]), axis=1)
    short = ((ends[..., 0] & 0xF8) << 8) | ((ends[..., 1] & 0xFC) << 3) | (ends[..., 2] >> 3)
    swap = short[:, 0] < short[:, 1]
    ends[swap], short[swap] = ends[swap][:, ::-1], short[swap][:, ::-1]
    a, b = ends[:, 0], ends[:, 1]
    palette = np.stack((a, b, (2 * a + b) // 3, (a + 2 * b) // 3), axis=1)
    best = ((rgb[:, :, None, :] - palette[:, None, :, :]) ** 2).sum(axis=3).argmin(axis=2)
    bits = (best.astype(np.uint32) << (np.arange(16, dtype=np.uint32) * 2)).sum(axis=1, dtype=np.uint32)
    bits[short[:, 0] == short[:, 1]] = 0
    out = np.empty(len(rgb), dtype=[("ends", "<u2", 2), ("bits", "<u4")])
    out["ends"], out["bits"] = short, bits
    return out


def _in_parts(blocks, encode) -> bytes:
    return b"".join(encode(blocks[i:i + 16384]).tobytes() for i in range(0, len(blocks), 16384))


def encode_dxt1_opaque(im) -> bytes:
    return _in_parts(_blocks(im, "RGB"), _color_blocks)


def write_dxt1_dds(path: Path, im, size=None) -> None:
    if size:
        im = _cover_resize(im, size[0], size[1])
    else:
        im = im.convert("RGB")
    w, h = im.size
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_dxt1_header(w, h) + encode_dxt1_opaque(im))


def write_dxt1_transparent(path: Path, width: int, height: int) -> None:
    block = struct.pack("<HHI", 0, 0, 0xFFFFFFFF)
    body = block * ((width // 4) * (height // 4))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_dxt1_header(width, height) + body)


def _dxt5_header(width, height):
    linear = width * height
    return struct.pack(
        "<4sI6I11I8I5I",
        b"DDS ",
        124,
        0x81007,
        height,
        width,
        linear,
        0,
        0,
        0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
        32,
        0x4,
        int.from_bytes(b"DXT5", "little"),
        0,
        0,
        0,
        0,
        0,
        0x1000,
        0,
        0,
        0,
        0,
    )


def _alpha_color_blocks(rgba):
    import numpy as np

    a = rgba[:, :, 3]
    top, low = a.max(1), a.min(1)
    steps = [top, low] + [((7 - i) * top + i * low) // 7 for i in range(1, 7)]
    best = np.abs(a[:, :, None] - np.stack(steps, axis=1)[:, None, :]).argmin(axis=2)
    bits = (best.astype(np.uint64) << (np.arange(16, dtype=np.uint64) * np.uint64(3))).sum(axis=1, dtype=np.uint64)
    out = np.empty(len(rgba), dtype=[("alpha", "<u8"), ("color", "V8")])
    out["alpha"] = top.astype(np.uint64) | low.astype(np.uint64) << np.uint64(8) | bits << np.uint64(16)
    out["color"] = _color_blocks(rgba[:, :, :3]).view("V8")
    return out


def encode_dxt5_rgba(im) -> bytes:
    return _in_parts(_blocks(im, "RGBA"), _alpha_color_blocks)


def write_dxt5_dds(path: Path, im) -> None:
    im = im.convert("RGBA")
    w, h = im.size
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_dxt5_header(w, h) + encode_dxt5_rgba(im))


def compose_boot_logo(src: Path, size=BOOT_LOGO_SIZE):
    from PIL import Image

    tw, th = size
    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    im = Image.open(src).convert("RGBA")
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    pad = 10
    fw, fh = max(1, tw - pad * 2), max(1, th - pad * 2)
    scale = min(fw / float(im.width), fh / float(im.height))
    nw = max(1, int(round(im.width * scale)))
    nh = max(1, int(round(im.height * scale)))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas.paste(im, ((tw - nw) // 2, (th - nh) // 2), im)
    # Transparent pixels keep nearby gold RGB so DXT5 does not fringe black.
    import numpy as np

    arr = np.array(canvas)
    opaque = arr[:, :, 3] > 16
    if opaque.any():
        mean = arr[opaque][:, :3].mean(axis=0).astype(np.uint8)
        arr[~opaque, :3] = mean
        canvas = Image.fromarray(arr, "RGBA")
    return canvas


def build_boot_logo_dds() -> Path | None:
    png = _launcher_logo_png()
    if png is None:
        print("Boot logo skip: launcher PNG missing")
        return None
    out = HERE / "runtime" / "warrider_logo.dds"
    write_dxt5_dds(out, compose_boot_logo(png))
    print("Boot logo:", png.name, "->", out)
    return out


def install_esc_background(mod: Path) -> None:
    """Install launcher jpeg art for ESC, loading screen, and hide the engine parchment."""
    from PIL import Image

    src = picture_for("map")
    if src is None:
        print("ESC background skipped: no launcher art found")
        return
    tex = mod / "Textures"
    tex.mkdir(parents=True, exist_ok=True)
    im = Image.open(src)
    wide = im.convert("RGB").resize((2048, 1024), Image.Resampling.LANCZOS)     # the game draws it over the whole screen
    write_dxt1_dds(tex / "main_menu_nord.dds", wide)
    write_dxt1_transparent(tex / "escape_menu.dds", 1024, 512)
    for name in ("loadscreen.dds", "loadscreen2.dds", "load_screen_2.dds"):
        write_dxt1_dds(tex / name, wide)
    meshes = mod / "meshes.txt"
    if meshes.is_file():
        text = meshes.read_text(encoding="utf-8", errors="replace")
        restored = text.replace(
            "mesh_main_menu_background 0 poc_esc_bg ",
            "mesh_main_menu_background 0 main_menu_nord ",
        )
        if restored != text:
            meshes.write_text(restored, encoding="utf-8")
    print("ESC/load background:", src.name, "->", tex / "main_menu_nord.dds")


def _shared_tex_folders() -> list[Path]:
    return [
        WARBAND / "TexturesHD",
        WARBAND / "Textures",
        P7_RT / "TexturesHD",
        P7_RT / "Textures",
    ]


def _shared_tex_targets(names: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    seen = set()
    for folder in _shared_tex_folders():
        for name in names:
            path = folder / name
            key = str(path).lower()
            if key in seen or not path.is_file():
                continue
            seen.add(key)
            out.append(path)
    return out


def _backup_name(target: Path) -> str:
    parent = target.parent.name
    root = target.parent.parent.name
    return "%s_%s_%s" % (root, parent, target.name)


def restore_shared_boot_art() -> None:
    """Put Native/A/B loadscreen files back after PausePoC exits."""
    if not BOOT_MANIFEST.is_file():
        return
    try:
        items = json.loads(BOOT_MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return
    for item in items:
        backup = Path(item.get("backup") or "")
        target = Path(item.get("target") or "")
        if backup.is_file() and target.parent.is_dir():
            try:
                shutil.copy2(backup, target)
            except OSError as exc:
                print("restore loadscreen failed:", target, exc)
        try:
            if backup.is_file():
                backup.unlink()
        except OSError:
            pass
    try:
        BOOT_MANIFEST.unlink()
    except OSError:
        pass
    print("Shared loadscreen restored")


def apply_shared_boot_art(src_dds: Path) -> None:
    """Swap first-boot splash + Warband logo for this PausePoC session only."""
    restore_shared_boot_art()
    BOOT_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    pairs: list[tuple[Path, Path]] = []
    if src_dds.is_file():
        for target in _shared_tex_targets(SHARED_LOAD_NAMES):
            pairs.append((target, src_dds))
    else:
        print("Shared loadscreen skip: missing", src_dds)
    logo_dds = build_boot_logo_dds()
    if logo_dds is not None and logo_dds.is_file():
        for target in _shared_tex_targets(SHARED_LOGO_NAMES):
            pairs.append((target, logo_dds))
    manifest = []
    for target, src in pairs:
        bak = BOOT_BACKUP_DIR / _backup_name(target)
        try:
            shutil.copy2(target, bak)
            shutil.copy2(src, target)
        except OSError as exc:
            print("Shared boot art write failed:", target, exc)
            continue
        manifest.append({"target": str(target), "backup": str(bak)})
    if manifest:
        BOOT_MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print("Shared boot art swapped:", len(manifest), "files")


def hide_engine_menu(path: Path) -> None:
    """Engine main menu cannot be removed. Hide its buttons; Start New Game is a full-window click target."""
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8", errors="replace")
    for name in _OFFSCREEN_BUTTONS:
        prefix = "initial_%s_button" % name
        text = _set_var(text, prefix + "_position_x", "-5")
        text = _set_var(text, prefix + "_position_y", "-5")
        text = _set_var(text, prefix + "_size_x", "0.001")
        text = _set_var(text, prefix + "_size_y", "0.001")
    text = _set_var(text, "initial_start_new_game_button_position_x", "0")
    text = _set_var(text, "initial_start_new_game_button_position_y", "0")
    text = _set_var(text, "initial_start_new_game_button_size_x", "1")
    text = _set_var(text, "initial_start_new_game_button_size_y", "1")
    text = _set_var(text, "initial_start_new_game_button_text_color", "0x00000000")
    text = _set_var(text, "initial_start_new_game_button_highlight_text_color", "0x00000000")
    text = _set_var(text, "initial_game_logo_position_x", "-5")
    # Keep SP escape menu usable (Return / Options / Quit). Do not hide escape_* here.
    path.write_text(text, encoding="utf-8")


def _window_title(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def _find_game_hwnd(pid: int):
    best = None
    best_area = 0
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        nonlocal best, best_area
        proc = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc))
        if proc.value != pid or not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindow(hwnd, 4):
            return True
        title = _window_title(hwnd).lower()
        if not any(tok in title for tok in ("warband", "wse2", "realms", "mount and blade")):
            return True
        rc = RECT()
        user32.GetClientRect(hwnd, ctypes.byref(rc))
        area = max(0, rc.right) * max(0, rc.bottom)
        if rc.right < 640 or rc.bottom < 400:
            return True
        if area > best_area:
            best = hwnd
            best_area = area
        return True

    cb = WNDENUMPROC(_cb)
    user32.EnumWindows(cb, 0)
    return best


def _cursor_pos() -> tuple[int, int]:
    pt = POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def _bring_on_screen(hwnd) -> None:
    """The click is a real mouse click at the window's center: a window that
    hangs off the screen (12.12.2026: world host at y 721-1548 on a 1080 high
    screen) never gets it. Move it so its center is on the primary screen."""
    rc = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rc))
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    cx, cy = (rc.left + rc.right) // 2, (rc.top + rc.bottom) // 2
    if 0 <= cx < sw and 0 <= cy < sh:
        return
    w, h = rc.right - rc.left, rc.bottom - rc.top
    x = max(0, min(rc.left, sw - w)) if w < sw else 0
    y = max(0, min(rc.top, sh - h)) if h < sh else 0
    user32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)  # NOSIZE NOZORDER NOACTIVATE
    _log("window moved on screen: %d,%d -> %d,%d" % (rc.left, rc.top, x, y))
    time.sleep(0.2)


def _center(hwnd) -> POINT:
    rc = RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rc))
    pt = POINT(rc.right // 2, rc.bottom // 2)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt


def _on_top(hwnd, on: bool) -> None:
    user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-1 if on else -2), 0, 0, 0, 0,
                        0x0001 | 0x0002 | 0x0010)      # NOSIZE NOMOVE NOACTIVATE


def _uncovered(hwnd) -> bool:
    """Would a click at the window's center reach it, and not a window that
    lies over it? 29.12.2026: on a new PC the firewall's questions did."""
    user32.WindowFromPoint.argtypes = [POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    return user32.GetAncestor(user32.WindowFromPoint(_center(hwnd)), 2) == int(hwnd)


def _click_client_center(hwnd) -> bool:
    """False, without a click, when another window is in the way."""
    _bring_on_screen(hwnd)
    _on_top(hwnd, True)
    try:
        time.sleep(0.04)
        if not _uncovered(hwnd):
            return False
        pt = _center(hwnd)
        user32.SetCursorPos(pt.x, pt.y)
        time.sleep(0.04)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.03)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.4)      # Windows picks the window when the game reads the click, not now
        return True
    finally:
        _on_top(hwnd, False)


def _still_in_menu(ready: Path) -> bool:
    """The Lua writes every change of screen down, next to menu_ready.txt."""
    try:
        with (ready.parent / "poc_status.txt").open("rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - 65536))
            screens = [ln for ln in f.read().splitlines() if b"SCREEN push" in ln]
    except OSError:
        return False
    return bool(screens) and screens[-1].endswith(b" main_menu")


def _left_menu(pid: int, ready: Path, seconds: float) -> bool:
    end = time.time() + seconds
    while _still_in_menu(ready) and _pid_alive(pid):
        if time.time() > end:
            return False
        time.sleep(0.1)
    return True


def _started_itself(pid: int, ready: Path, seconds: float) -> bool:
    """The game's own Lua presses the button (link.start in map/screens.lua) and then
    writes "started" into menu_ready.txt: no mouse, no window in front."""
    end = time.time() + seconds
    while True:
        try:
            if ready.read_text(encoding="utf-8", errors="replace").strip() == "started":
                return True
        except OSError:
            pass
        if time.time() > end or not _pid_alive(pid):
            return False
        time.sleep(0.1)


def click_engine_menu(pid: int, ready: Path, in_front: bool = True) -> int:
    """Wait until the game has started itself; if it does not, hit the hidden
    fullscreen Start New Game with the mouse, then leave the mouse alone.

    Extra clicks after the map loads land on Praven (screen center) and steal
    the cursor. Lua already skips the skill wizard. in_front: a player's game
    is brought to the front, the world host's is not.
    """
    _dpi_aware()
    try:
        CLICK_LOG.write_text("clicker start pid=%s ready=%s\n" % (pid, ready), encoding="utf-8")
    except OSError:
        pass
    deadline = time.time() + 600.0          # a slow or busy computer needs minutes
    while time.time() < deadline:
        if not _pid_alive(pid):
            _log("game pid died before menu")
            return 1
        hwnd = _find_game_hwnd(pid)
        if hwnd:
            _apply_game_icon(hwnd)
            while time.time() < deadline and not ready.is_file():
                if not _pid_alive(pid):
                    return 1
                time.sleep(0.15)
            if not ready.is_file():
                _log("menu_ready missing; skip clicks so the map is not hit")
                return 1
            if _started_itself(pid, ready, 3.0):
                if in_front:
                    _foreground(_find_game_hwnd(pid) or hwnd)
                _log("the game started itself, no click needed")
                return 0
            saved = _cursor_pos()
            hwnd = _find_game_hwnd(pid) or hwnd
            _log("clicking WSE2 hwnd=%s title=%s ready=%s" % (
                int(hwnd), _window_title(hwnd), ready.is_file()
            ))
            _foreground(hwnd)
            told = False
            while not _click_client_center(hwnd):
                if not _pid_alive(pid):
                    return 1
                if not told:
                    _log("another window covers the game: close it and the game goes on")
                    told = True
                time.sleep(1.0)
            time.sleep(0.2)
            if _pid_alive(pid):
                hwnd = _find_game_hwnd(pid) or hwnd
                _click_client_center(hwnd)
            # 31.12.2026: both clicks came to nothing and the server waited forever.
            for n in range(10):
                if _started_itself(pid, ready, 0.0) or _left_menu(pid, ready, 3.0):
                    break
                _log("still in the menu: click again (%d)" % (n + 1))
                hwnd = _find_game_hwnd(pid) or hwnd
                _foreground(hwnd)
                _click_client_center(hwnd)
            user32.SetCursorPos(saved[0], saved[1])
            if not _left_menu(pid, ready, 3.0):
                _log("still in the menu after every click: click into the game yourself")
                return 1
            _log("clicked Start New Game, cursor restored")
            return 0
        time.sleep(0.2)
    _log("Engine menu skip timed out")
    return 1


def _foreground(hwnd) -> None:
    user32.ShowWindow(hwnd, 9)
    dummy = wintypes.DWORD()
    fg = user32.GetForegroundWindow()
    fg_tid = user32.GetWindowThreadProcessId(fg, ctypes.byref(dummy))
    cur_tid = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(cur_tid, fg_tid, True)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    user32.AttachThreadInput(cur_tid, fg_tid, False)


def _pid_alive(pid: int) -> bool:
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    # A program that has ended can still be opened while its starter holds on to it.
    code = wintypes.DWORD()
    kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.CloseHandle(handle)
    return code.value == 259          # STILL_ACTIVE


def _spawn_menu_clicker(pid: int, ready: Path) -> None:
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [sys.executable, str(HERE / "start_pause_poc.py"), "--click-menu", str(pid), str(ready)],
        cwd=str(HERE),
        creationflags=flags,
    )


def launch_pause_poc() -> int:
    from character import load, write_txt

    exe = P7_RT / "mb_warband_wse2.exe"
    if not exe.is_file():
        exe = P7_RT / "mb_warband_wse2_a.exe"
    mod = POC_RT / "Modules" / MOD
    if not exe.is_file():
        print("WSE2 exe missing at", exe)
        return None
    if not (mod / "simple_triggers.txt").is_file():
        print("Compile first: py -3 build_pause_poc.py")
        return None
    lua_src = HERE / "lua_main.lua"
    lua_dst = mod / "lua" / "main.lua"
    if lua_src.is_file():
        lua_dst.parent.mkdir(parents=True, exist_ok=True)
        lua_dst.write_bytes(lua_src.read_bytes())
    data = load()
    write_txt(mod / "lua", data)
    install_esc_background(mod)
    hide_engine_menu(mod / "game_variables.txt")
    dest = P7_RT / "Modules" / MOD
    print("Copying", MOD, "into Phase 7 runtime Modules (A/B untouched)...")
    subprocess.call(
        [
            "robocopy",
            str(mod),
            str(dest),
            "/E",
            "/NFL",
            "/NDL",
            "/NJH",
            "/NJS",
            "/nc",
            "/ns",
            "/np",
        ]
    )
    write_txt(dest / "lua", data)
    hide_engine_menu(mod / "game_variables.txt")
    hide_engine_menu(dest / "game_variables.txt")
    for folder in (mod / "lua", dest / "lua"):
        for name in (READY_NAME, QUIT_NAME):
            try:
                (folder / name).unlink()
            except OSError:
                pass
    print("Starting WSE2, module", MOD, "character", data["name"])
    _patch_wse2_icons()
    load_art = dest / "Textures" / "loadscreen.dds"
    if not load_art.is_file():
        load_art = mod / "Textures" / "loadscreen.dds"
    apply_shared_boot_art(load_art)
    try:
        proc = subprocess.Popen(
            [str(exe), "--module", MOD, "--no-intro"],
            cwd=str(P7_RT),
        )
    except OSError:
        restore_shared_boot_art()
        raise
    _spawn_menu_clicker(proc.pid, dest / "lua" / READY_NAME)
    return proc


def main() -> int:
    proc = launch_pause_poc()
    if proc is None:
        return 1
    try:
        proc.wait()
    finally:
        restore_shared_boot_art()
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "--click-menu":
        raise SystemExit(click_engine_menu(int(sys.argv[2]), Path(sys.argv[3]), "--stay-back" not in sys.argv[4:]))
    raise SystemExit(main())
