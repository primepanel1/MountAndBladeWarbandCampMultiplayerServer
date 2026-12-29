#!/usr/bin/env python3
"""Organize WoR windows — CMD, Python, Warband — as one pack you can dock.

Spawns register PIDs; we find every visible window in that process tree and
tile them. `dock` moves the whole pack to a left/right/primary monitor in one
shot (so you don't drag 12 independent windows).

  py -3 console_tile.py monitors
  py -3 console_tile.py dock all left          # HEPSİ sol monitöre
  py -3 console_tile.py dock all right         # HEPSİ sağ monitöre
  py -3 console_tile.py dock server left       # sadece server grubu
  py -3 console_tile.py dock client_a primary
  py -3 console_tile.py watch server left --seconds 120
"""
from __future__ import annotations

import argparse
import ctypes
import json
import sys
import time
from ctypes import wintypes
from pathlib import Path

LIT = Path(__file__).resolve().parent
REG_DIR = LIT / "runtime" / "window_org"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

SW_RESTORE = 9
HWND_TOP = 0
SWP_SHOWWINDOW = 0x0040
TH32CS_SNAPPROCESS = 0x00000002

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

TITLE_FALLBACKS: dict[str, tuple[str, ...]] = {
    "server": (
        "[server]",
        "wor server",
        "phase 7 get",
        "warband phase7",
        "litdum - ipc",
        "ipc locatio",
        "battle daemon",
        "litdumbattle",
        "battle server",
        "loc server",
        "loc town_",
        "loc castle_",
        "udp 7248",
        "udp 725",
    ),
    "client_a": (
        "[a]",
        "client_a",
        "battle stack sync",
        "battle bridge",
        "location bridge",
        "nopause",
        "playera",
        "litdumsrca",
    ),
    "client_b": (
        "[b]",
        "client_b",
        "battle stack sync",
        "battle bridge",
        "location bridge",
        "nopause",
        "playerb",
        "litdumsrcb",
    ),
}

GAME_TITLE_HINTS = ("mount&blade", "mount & blade", "warband", "wse2")


class PROCESSENTRY32(ctypes.Structure):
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
        ("szExeFile", ctypes.c_char * 260),
    ]


def _reg_path(group: str) -> Path:
    REG_DIR.mkdir(parents=True, exist_ok=True)
    return REG_DIR / ("%s.json" % group)


def clear_group(group: str) -> None:
    _reg_path(group).write_text("[]\n", encoding="utf-8")


def register(group: str, pid: int, label: str = "") -> None:
    if not pid or pid <= 0:
        return
    p = _reg_path(group)
    entries: list[dict] = []
    if p.is_file():
        try:
            entries = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(entries, list):
                entries = []
        except (OSError, json.JSONDecodeError):
            entries = []
    entries = [e for e in entries if int(e.get("pid") or 0) != int(pid)]
    entries.append({"pid": int(pid), "label": label, "ts": time.time()})
    p.write_text(json.dumps(entries, indent=2), encoding="utf-8")


def load_registered_pids(group: str) -> list[int]:
    p = _reg_path(group)
    if not p.is_file():
        return []
    try:
        entries = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    out = []
    for e in entries:
        try:
            pid = int(e.get("pid") or 0)
        except (TypeError, ValueError):
            continue
        if pid > 0:
            out.append(pid)
    return out


def process_children_map() -> dict[int, list[int]]:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap in (-1, 0xFFFFFFFF):
        return {}
    pe = PROCESSENTRY32()
    pe.dwSize = ctypes.sizeof(PROCESSENTRY32)
    tree: dict[int, list[int]] = {}
    ok = kernel32.Process32First(snap, ctypes.byref(pe))
    while ok:
        tree.setdefault(int(pe.th32ParentProcessID), []).append(int(pe.th32ProcessID))
        ok = kernel32.Process32Next(snap, ctypes.byref(pe))
    kernel32.CloseHandle(snap)
    return tree


def expand_pid_tree(roots: list[int]) -> set[int]:
    tree = process_children_map()
    out: set[int] = set()
    stack = list(roots)
    while stack:
        pid = stack.pop()
        if pid in out or pid <= 0:
            continue
        out.add(pid)
        stack.extend(tree.get(pid, []))
    return out


def _monitor_work_area() -> tuple[int, int, int, int]:
    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    rect = RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
    return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)


def _monitor_rects() -> list[tuple[int, int, int, int]]:
    mons: list[tuple[int, int, int, int]] = []

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    MonitorEnumProc = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(RECT),
        wintypes.LPARAM,
    )

    def _cb(_hmon, _hdc, lprc, _data):
        r = lprc.contents
        mons.append((int(r.left), int(r.top), int(r.right), int(r.bottom)))
        return True

    user32.EnumDisplayMonitors(0, 0, MonitorEnumProc(_cb), 0)
    if not mons:
        return [_monitor_work_area()]

    def key(m):
        l, t, r, b = m
        primary = 0 if (l <= 0 <= r and t <= 0 <= b) else 1
        return (primary, l, t)

    return sorted(mons, key=key)


def resolve_dock_region(where: str) -> tuple[int, int, int, int]:
    where = (where or "left").strip().lower()
    mons = _monitor_rects()
    if where in ("primary", "main", "0", "monitor0", "orta-ana"):
        return mons[0]
    if where.startswith("monitor") and where[7:].isdigit():
        return mons[min(int(where[7:]), len(mons) - 1)]
    if where.isdigit():
        return mons[min(int(where), len(mons) - 1)]
    ordered = sorted(mons, key=lambda m: m[0])
    if where in ("left", "l", "sol"):
        return ordered[0]
    if where in ("right", "r", "sag", "sağ"):
        return ordered[-1]
    if where in ("center", "middle", "orta") and len(ordered) >= 3:
        return ordered[len(ordered) // 2]
    return ordered[0]


def region_for_group(group: str, dock: str | None = None) -> tuple[int, int, int, int]:
    if dock:
        return resolve_dock_region(dock)
    left, top, right, bottom = _monitor_work_area()
    w = right - left
    h = bottom - top
    mid_x = left + w // 2
    mid_y = top + h // 2
    if group == "server":
        return left, top, mid_x, bottom
    if group == "client_a":
        return mid_x, top, right, mid_y
    if group == "client_b":
        return mid_x, mid_y, right, bottom
    return left, top, right, bottom


def _window_title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value or ""


def list_windows() -> list[tuple[int, int, str]]:
    found: list[tuple[int, int, str]] = []

    @EnumWindowsProc
    def _cb(hwnd, _lp):
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindow(hwnd, 4):
            return True
        title = _window_title(hwnd)
        if not title.strip():
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        found.append((int(hwnd), int(pid.value), title))
        return True

    user32.EnumWindows(_cb, 0)
    return found


def collect_hwnds(group: str, include_games: bool = True) -> list[int]:
    roots = load_registered_pids(group)
    pids = expand_pid_tree(roots)
    fallbacks = TITLE_FALLBACKS.get(group, ())
    hwnds: list[int] = []
    seen: set[int] = set()
    for hwnd, pid, title in list_windows():
        tl = title.lower()
        by_pid = pid in pids
        by_title = any(f in tl for f in fallbacks)
        is_game = any(g in tl for g in GAME_TITLE_HINTS)
        if group.startswith("client") and is_game and not by_pid:
            continue
        if group == "server" and is_game and not by_pid and not by_title:
            continue
        if not by_pid and not by_title:
            continue
        if is_game and not include_games and not by_pid:
            continue
        if hwnd in seen:
            continue
        seen.add(hwnd)
        hwnds.append(hwnd)
    return hwnds


def _grid_cells(n: int, region: tuple[int, int, int, int]) -> list[tuple[int, int, int, int]]:
    left, top, right, bottom = region
    rw = max(240, right - left)
    rh = max(180, bottom - top)
    if n <= 1:
        cols, rows = 1, 1
    elif n <= 2:
        cols, rows = 1, 2
    elif n <= 4:
        cols, rows = 2, 2
    elif n <= 6:
        cols, rows = 2, 3
    elif n <= 9:
        cols, rows = 3, 3
    else:
        cols, rows = 4, 3
    cells = []
    cell_w = rw // cols
    cell_h = rh // rows
    for i in range(min(n, cols * rows)):
        c = i % cols
        r = i // cols
        cells.append((left + c * cell_w, top + r * cell_h, cell_w, cell_h))
    return cells


def tile_hwnds(hwnds: list[int], region: tuple[int, int, int, int]) -> int:
    if not hwnds:
        return 0
    cells = _grid_cells(len(hwnds), region)
    n = 0
    for hwnd, (x, y, w, h) in zip(hwnds, cells):
        user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetWindowPos(hwnd, HWND_TOP, x, y, w, h, SWP_SHOWWINDOW)
        n += 1
    return n


def organize(group: str, dock: str | None = None) -> int:
    return tile_hwnds(collect_hwnds(group), region_for_group(group, dock=dock))


def dock_groups(groups: list[str], where: str) -> int:
    """Move ALL windows from groups onto one monitor and tile as one pack."""
    region = resolve_dock_region(where)
    hwnds: list[int] = []
    seen: set[int] = set()
    for g in groups:
        for h in collect_hwnds(g):
            if h not in seen:
                seen.add(h)
                hwnds.append(h)
    n = tile_hwnds(hwnds, region)
    print(
        "dock [%s] -> %s | %d window(s) | region=%s"
        % (",".join(groups), where, n, region),
        flush=True,
    )
    return n


def watch(
    group: str,
    seconds: float = 90.0,
    interval: float = 3.0,
    dock: str | None = None,
) -> int:
    deadline = time.time() + seconds
    last = -1
    while time.time() < deadline:
        if dock:
            if group == "all":
                n = dock_groups(["server", "client_a", "client_b"], dock)
            else:
                n = dock_groups([group], dock)
        else:
            n = organize(group)
        if n != last:
            print("watch %s -> %d" % (group, n), flush=True)
            last = n
        time.sleep(interval)
    return 0


def _norm_group(name: str) -> str:
    g = (name or "all").strip().lower()
    if g == "a":
        return "client_a"
    if g == "b":
        return "client_b"
    if g in ("hepsi", "consoles", "pack"):
        return "all"
    return g


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Organize/dock WoR windows as one pack (CMD+Python+Warband)"
    )
    ap.add_argument(
        "action",
        nargs="?",
        default="organize",
        choices=("organize", "register", "clear", "watch", "dock", "monitors"),
    )
    ap.add_argument("group", nargs="?", default="all")
    ap.add_argument(
        "where_or_pid",
        nargs="?",
        default="",
        help="dock: left|right|primary|monitor0 ; register: pid",
    )
    ap.add_argument("label", nargs="?", default="")
    ap.add_argument("--seconds", type=float, default=90.0)
    ap.add_argument("--dock", default="", help="force monitor for organize/watch")
    args = ap.parse_args()

    group = _norm_group(args.group)

    if args.action == "monitors":
        for i, m in enumerate(_monitor_rects()):
            tag = " (primary-ish)" if i == 0 else ""
            print("monitor%d%s  %s" % (i, tag, m))
        ordered = sorted(_monitor_rects(), key=lambda m: m[0])
        print("left  =", ordered[0])
        print("right =", ordered[-1])
        return 0

    if args.action == "clear":
        targets = ("server", "client_a", "client_b") if group == "all" else (group,)
        for g in targets:
            clear_group(g)
        print("cleared", group)
        return 0

    if args.action == "register":
        try:
            pid = int(args.where_or_pid or 0)
        except ValueError:
            pid = 0
        if group == "all" or not pid:
            print("usage: console_tile.py register <group> <pid> [label]")
            return 2
        register(group, pid, args.label)
        print("registered %s pid=%s (%s)" % (group, pid, args.label))
        return 0

    if args.action == "dock":
        where = (args.where_or_pid or "left").strip().lower() or "left"
        groups = (
            ["server", "client_a", "client_b"]
            if group == "all"
            else [group]
        )
        dock_groups(groups, where)
        return 0

    dock = (args.dock or "").strip() or None
    where = (args.where_or_pid or "").strip().lower()
    if where in ("left", "right", "primary", "l", "r", "sol", "sag", "sağ", "center", "orta") or (
        where.startswith("monitor")
    ):
        dock = where

    if args.action == "watch":
        if group == "all":
            deadline = time.time() + args.seconds
            while time.time() < deadline:
                if dock:
                    dock_groups(["server", "client_a", "client_b"], dock)
                else:
                    for g in ("server", "client_a", "client_b"):
                        organize(g)
                time.sleep(3.0)
            return 0
        return watch(group, args.seconds, dock=dock)

    time.sleep(0.2)
    if dock:
        groups = ["server", "client_a", "client_b"] if group == "all" else [group]
        dock_groups(groups, dock)
        return 0
    targets = ("server", "client_a", "client_b") if group == "all" else (group,)
    for g in targets:
        print("organize %s -> %d" % (g, organize(g)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
