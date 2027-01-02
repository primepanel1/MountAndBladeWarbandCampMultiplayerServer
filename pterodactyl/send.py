#!/usr/bin/env python3
"""Brings the game servers of this PC to the machine with the panel.

    py -3 pterodactyl/send.py name@machine

Over SSH, with your key. It sends this folder and, of the server bundle, what a
town and a battle server need (about 900 MB the first time, afterwards only what
changed), into ~/wor-pterodactyl. There, sudo bash setup.sh takes it into use.

The files are the game's: the image made of them is for your own machine only."""
from __future__ import annotations

import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEV = HERE.parent
SERVER = DEV.parent / "server"
FOLDER = "wor-pterodactyl"

PARTS = {"battle": ("server/battle/runtime", "LitdumBattle"), "location": ("server/towns/runtime", "LocationMP")}
# The servers' settings. The ones in the runtime folders are copies of the last game on this PC, maybe of an old version.
SETTINGS = {"battle": "game/LitdumBattle.txt", "location": "server/towns/LocationMP.txt"}
# A server neither shows nor plays anything, and nothing of past games or of this PC goes along.
NO_FOLDERS = {"music", "sounds", "textures", "textureshd", "directx", "logs", "loc_logs", "dumps", "appdata", "phase8battle"}
NO_FILES = re.compile(r"mb_warband_wse2(_p\w+)?\.exe|wse2_launcher\.exe|.*rgl_log\.txt|battle_(result|now)\.txt|(connect|join)_pass\.txt"
                      r"|native_(cmd|out)\.txt|helpers.*|\w+_pids\.txt|poc_status\.txt|LocationMP_\w+\.txt", re.I)
MINE = ["setup.sh", "stack.sh", "admin.sh", "remove.sh", "fill.php", "egg-wor-battle.json", "egg-wor-location.json",
        "image/Dockerfile", "image/start.sh", "image/wor_sleep.c", "image/example_battle.txt"]

KIND = {"town_center": "Şehir Merkezi", "keep": "Kale", "tavern": "Taverna", "store": "Pazar", "arena": "Arena", "prison": "Zindan",
        "walls": "Surlar", "alley": "Ara Sokak", "castle_exterior": "Avlu", "castle_interior": "Salon", "castle_prison": "Zindan",
        "village": "Köy"}
SPECIAL = {"zendar_center": "Zendar - Şehir Merkezi", "zendar_arena": "Zendar - Arena", "zendar_merchant": "Zendar - Pazar",
           "the_happy_boar": "Zendar - Taverna (Happy Boar)"}


def game_files(kind: str, server: Path = SERVER) -> dict:
    """{path in the image's folder: file here}"""
    folder, module = PARTS[kind]
    root, out = server / folder, {}
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        parts = [p.lower() for p in rel.parts]
        if not path.is_file() or NO_FOLDERS & set(parts[:-1]) or NO_FILES.fullmatch(rel.name):
            continue
        if parts[0] == "modules" and parts[1] not in (module.lower(), "native"):
            continue
        out["image/%s/%s" % (kind, rel.as_posix())] = path
    settings = server / SETTINGS[kind]
    out["image/%s/%s" % (kind, settings.name)] = settings
    return out


def places(registry: list, parties: str) -> tuple:
    """(places.json, places.txt): every place with the name the players see on
    the map, which comes from the game's own parties.txt; and what a server
    must know of its place."""
    names, rows, lines, seen, order = {}, [], [], set(), list(KIND)
    for line in parties.splitlines():
        f = line.split()
        if len(f) > 17 and f[0] == "1" and re.fullmatch(r"p_(town|castle|village)_\d+", f[3]):
            names[f[3][2:]] = f[4].replace("_", " ")
    for e in registry:
        scene, kind, place = e.get("mp_scene"), e.get("location_kind"), e.get("location_id")
        if not scene or scene in seen:
            continue
        seen.add(scene)
        lines.append("%s|%s|%s|%s" % (scene, place, kind, e.get("spawn_profile") or "default"))
        if scene in SPECIAL:
            name, sort = SPECIAL[scene], (3, 0, 0)
        else:
            which, n = place.split("_")
            name = "%s - %s" % (re.sub(r" Castle$", " Kalesi", names[place]), KIND[kind])
            sort = (("town", "castle", "village").index(which), int(n), order.index(kind))
        rows.append((sort, {"scene": scene, "name": name}))
    rows = [row for _sort, row in sorted(rows, key=lambda r: r[0])]
    return rows, "\n".join(lines) + "\n"


def collect(server: Path = SERVER) -> dict:
    """{path there: its bytes, or the file here}"""
    out: dict = {**game_files("battle", server), **game_files("location", server)}
    rows, text = places(json.loads((DEV / "server/towns/location_registry.json").read_text(encoding="utf-8")),
                        (server / "server/campaign/runtime/Modules/LitdumSrcW/parties.txt").read_text(encoding="utf-8", errors="replace"))
    out["places.json"] = (json.dumps(rows, ensure_ascii=False, indent=0) + "\n").encode("utf-8")
    out["image/places.txt"] = text.encode("ascii")
    for name in MINE:
        out[name] = (HERE / name).read_bytes().replace(b"\r\n", b"\n")
    for path in (HERE / "petocharts").rglob("*"):           # the add-on for charts, if you put it there
        rel = path.relative_to(HERE)
        if path.is_file() and ".git" not in rel.parts:
            out[rel.as_posix()] = path
    return out


def data(what) -> bytes:
    return what if isinstance(what, bytes) else what.read_bytes()


LOOK = r"""
import hashlib, os
os.makedirs(os.path.expanduser("~/%(f)s"), exist_ok=True); os.chdir(os.path.expanduser("~/%(f)s"))
for d, _, names in os.walk("."):
    for n in names:
        p = os.path.join(d, n)
        print(hashlib.sha1(open(p, "rb").read()).hexdigest(), p[2:])
"""
TAKE = r"""
import os, sys, tarfile
os.chdir(os.path.expanduser("~/%(f)s"))
with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as t:
    for m in t:
        if m.name == ".gone":
            for p in t.extractfile(m).read().decode().splitlines():
                os.remove(p)
        else:
            t.extract(m, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
"""


def ssh(target: str, program: str, **kw):
    code = program % {"f": FOLDER}
    return subprocess.Popen(["ssh", "-o", "BatchMode=yes", target, "python3 -c '%s'" % code.replace("'", "'\\''")],
                            stdout=subprocess.PIPE, **kw)


def send(target: str) -> int:
    files = collect()
    look = ssh(target, LOOK)
    there = dict(reversed(ln.split(" ", 1)) for ln in look.communicate()[0].decode("utf-8").splitlines())
    if look.returncode:
        print("no way in at %s: it needs your SSH key and python3" % target)
        return 1
    new = [n for n in sorted(files) if there.get(n) != hashlib.sha1(data(files[n])).hexdigest()]
    gone = sorted(set(there) - set(files))
    if new or gone:
        take = ssh(target, TAKE, stdin=subprocess.PIPE)
        size = 0
        with tarfile.open(fileobj=take.stdin, mode="w|") as tar:
            for name, body in [(".gone", "\n".join(gone).encode("utf-8"))] + [(n, data(files[n])) for n in new]:
                info = tarfile.TarInfo(name)
                info.size, info.mode = len(body), 0o755
                size += len(body)
                tar.addfile(info, io.BytesIO(body))
        take.stdin.close()
        if take.wait():
            print("it did not all arrive, run it again")
            return 1
        print("%d files sent (%.0f MB), %d old ones taken away" % (len(new), size / 1e6, len(gone)))
    else:
        print("nothing changed, %d files are there" % len(files))
    print("Now, on that machine:  sudo bash ~/%s/setup.sh" % FOLDER)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    sys.exit(send(sys.argv[1]))
