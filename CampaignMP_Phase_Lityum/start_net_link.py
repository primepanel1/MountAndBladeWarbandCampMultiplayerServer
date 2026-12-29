#!/usr/bin/env python3
"""Client net link sidecar: persistent TCP to the controller, file bridge to Lua.

The game's Lua has no sockets (no ffi, no loadlib), so it talks through two
files in the campaign module's lua folder:

  link_out.txt   written by Lua each tick:   seq / ST|... / EV|... / EA|... / END
  link_in.txt    written here, read by Lua:  seq / O|... / EV|... / ACK|... / END

Both files hold the whole current picture and end with END, so a half-written
read is detected and skipped. Reliability of events lives at the two ends (Lua
and the server resend until acked); this process only forwards.
"""
from __future__ import annotations

import os
import socket
import sys
import time
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P7 = WARBAND / "CampaignMP_Phase7"
LOG = LIT / "net_link.log"
STOP = LIT / "net_link_stop.txt"

if str(P7) not in sys.path:
    sys.path.insert(0, str(P7))
if str(LIT) not in sys.path:
    sys.path.insert(0, str(LIT))

from launcher_server import load_launcher_server  # noqa: E402
from phase7_clients import pid_alive, read_pids  # noqa: E402
from wor_layout import campaign_lua_dirs  # noqa: E402

SLOT_META = {
    0: ("campaign_a", ("LitdumSrc", "LitdumSrcA")),
    1: ("campaign_b", ("LitdumSrcB",)),
    2: ("world_host", ("LitdumSrcW",)),  # server machine, start_world_host.py
}
OUT_FILE = "link_out.txt"
IN_FILE = "link_in.txt"
LOOP_SEC = 0.03
HB_SEC = 1.0
RECONNECT_SEC = 2.0
ACK_KEEP_SEC = 15.0
EVENT_KEEP_SEC = 30.0
EVENT_FORWARD_SEC = 1.0
STALE_OUT_SEC = 3.0
NPC_FORWARD_SEC = {"NP": 0.25, "NQ": 0.3, "NC": 1.0, "NL": 1.0, "NF": 1.0}


def log(msg: str) -> None:
    line = time.strftime("%H:%M:%S ") + msg
    try:
        print(line, flush=True)
    except (OSError, ValueError, AttributeError):
        pass
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def resolve_slot() -> int:
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        n = int(sys.argv[1])
        return n if n in SLOT_META else 0
    cfg = load_launcher_server()
    try:
        return 1 if int(cfg.get("player_slot", 0)) == 1 else 0
    except (TypeError, ValueError):
        return 0


def lua_dirs(slot: int) -> list[Path]:
    dirs: list[Path] = []
    for mod in SLOT_META[slot][1]:
        for d in campaign_lua_dirs(mod):
            if d.is_dir() and d not in dirs:
                dirs.append(d)
    return dirs


def read_complete(path: Path) -> list[str] | None:
    """Lines of a bridge file, or None when missing or caught mid-write."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2 or lines[-1] != "END":
        return None
    return lines[:-1]


def write_atomic(path: Path, text: str) -> bool:
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False  # Lua had it open; the next loop retries


class Link:
    def __init__(self, slot: int, host: str, port: int) -> None:
        self.slot = slot
        self.host = host
        self.port = port
        self.sock: socket.socket | None = None
        self.buf = b""
        self.last_try = 0.0

    def connected(self) -> bool:
        return self.sock is not None

    def ensure(self) -> None:
        if self.sock is not None or time.time() - self.last_try < RECONNECT_SEC:
            return
        self.last_try = time.time()
        try:
            s = socket.create_connection((self.host, self.port), timeout=2.0)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.setblocking(False)
            self.sock = s
            self.buf = b""
            self.send(["HELLO|%d|1" % self.slot])
            log("connected to %s:%d" % (self.host, self.port))
        except OSError as exc:
            self.sock = None
            if int(self.last_try) % 20 < RECONNECT_SEC:
                log("connect failed: %s" % exc)

    def drop(self, why: str) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None
            log("link down: %s" % why)

    def send(self, lines: list[str]) -> None:
        if self.sock is None or not lines:
            return
        data = ("\n".join(lines) + "\n").encode("utf-8", errors="replace")
        try:
            self.sock.setblocking(True)
            self.sock.settimeout(2.0)
            self.sock.sendall(data)
            self.sock.setblocking(False)
        except OSError as exc:
            self.drop("send: %s" % exc)

    def recv_lines(self) -> list[str]:
        if self.sock is None:
            return []
        try:
            chunk = self.sock.recv(65536)
        except BlockingIOError:
            return []
        except OSError as exc:
            self.drop("recv: %s" % exc)
            return []
        if not chunk:
            self.drop("closed by server")
            return []
        self.buf += chunk
        out = []
        while b"\n" in self.buf:
            raw, self.buf = self.buf.split(b"\n", 1)
            line = raw.decode("utf-8", errors="replace").strip()
            if line:
                out.append(line)
        return out


def main() -> int:
    if STOP.is_file():
        STOP.unlink()
    slot = resolve_slot()
    cfg = load_launcher_server()
    host = str(cfg.get("controller_host") or "127.0.0.1")
    try:
        port = int(cfg.get("controller_port") or 27100) + 1
    except (TypeError, ValueError):
        port = 27101
    camp_key = SLOT_META[slot][0]
    log("net link slot=%d (%s) -> %s:%d" % (slot, camp_key, host, port))
    link = Link(slot, host, port)

    last_hb = 0.0
    last_out_seq = ""
    forwarded: dict[str, float] = {}     # client event id -> last forward time
    other_line = ""
    own_line = ""
    clk_line = ""
    npc_in_line = {"NP": "", "NQ": "", "NC": "", "NL": "", "NF": ""}
    npc_base: dict = {}  # tag -> (epoch, {key: row}) for ND deltas
    npc_out_line = {"NP": "", "NQ": "", "NC": "", "NL": "", "NF": ""}
    npc_out_at = {"NP": 0.0, "NQ": 0.0, "NC": 0.0, "NL": 0.0, "NF": 0.0}
    npc_latest = {"NP": "", "NQ": "", "NC": "", "NL": "", "NF": ""}
    npc_seen_at = {"NP": 0.0, "NQ": 0.0, "NC": 0.0, "NL": 0.0, "NF": 0.0}
    server_events: dict[str, tuple[str, float]] = {}   # id -> (line, last seen)
    acks: dict[str, float] = {}
    in_seq = 0
    in_dirty = True
    last_in_write = 0.0
    out_mtime = 0.0

    while True:
        if STOP.is_file():
            link.drop("stop requested")
            return 0
        now = time.time()
        dirs = lua_dirs(slot)
        link.ensure()

        # Lua -> server
        newest: Path | None = None
        newest_m = 0.0
        for d in dirs:
            p = d / OUT_FILE
            try:
                m = p.stat().st_mtime
            except OSError:
                continue
            if m > newest_m:
                newest, newest_m = p, m
        # A file left by the previous run is not this game's state: forwarding
        # it made the server count a still-loading client as live and hand it
        # the NPC world (11.12.2026). Lua rewrites the file ten times a second.
        if newest is not None and now - newest_m > STALE_OUT_SEC:
            newest = None
        if newest is not None:
            out_mtime = newest_m
            lines = read_complete(newest)
            if lines:
                seq, body = lines[0], lines[1:]
                send: list[str] = []
                for ln in body:
                    tag = ln.split("|", 1)[0]
                    if tag == "ST":
                        if seq != last_out_seq:
                            send.append(ln)
                    elif tag in npc_latest:
                        # Whole NPC table from an owning client. Lua writes the
                        # big one only once per rebuild, so keep the newest.
                        if ln != npc_latest[tag]:
                            npc_latest[tag] = ln
                            npc_seen_at[tag] = newest_m
                    elif tag == "EV":
                        eid = ln.split("|")[1] if "|" in ln else ""
                        if now - forwarded.get(eid, 0.0) >= EVENT_FORWARD_SEC:
                            forwarded[eid] = now
                            send.append(ln)
                    elif tag == "EA":
                        eid = ln.split("|")[1] if "|" in ln else ""
                        if eid in server_events:
                            del server_events[eid]
                            in_dirty = True
                        if now - forwarded.get("a" + eid, 0.0) >= EVENT_FORWARD_SEC:
                            forwarded["a" + eid] = now
                            send.append(ln)
                last_out_seq = seq
                link.send(send)

        # NPC tables: only when changed, and no faster than the server relays.
        for tag, ln in npc_latest.items():
            if ln and ln != npc_out_line[tag] and now - npc_out_at[tag] >= NPC_FORWARD_SEC[tag] and link.connected():
                npc_out_line[tag] = ln
                npc_out_at[tag] = now
                # Add the time the table waited here to its age field.
                f = ln.split("|", 3)
                if len(f) == 4:
                    held = max(0, int((time.time() - npc_seen_at[tag]) * 1000))
                    link.send(["%s|%s|%d|%s" % (f[0], f[1], int(f[2] or 0) + held, f[3])])

        # heartbeat
        if now - last_hb >= HB_SEC:
            last_hb = now
            pids = read_pids()
            camp_pid = int(pids.get(camp_key) or 0)
            alive = 1 if camp_pid and pid_alive(camp_pid) else 0
            lua_age = int((now - out_mtime) * 1000) if out_mtime else 999999
            link.send(["HB|%d|%d" % (min(lua_age, 999999), alive)])
            for k in [k for k, t in forwarded.items() if now - t > 60.0]:
                del forwarded[k]
            for k in [k for k, t in acks.items() if now - t > ACK_KEEP_SEC]:
                del acks[k]
                in_dirty = True
            for k in [k for k, (_l, t) in server_events.items() if now - t > EVENT_KEEP_SEC]:
                del server_events[k]
                in_dirty = True

        # server -> Lua
        for ln in link.recv_lines():
            tag = ln.split("|", 1)[0]
            if tag == "O":
                if ln != other_line:
                    other_line = ln
                    in_dirty = True
            elif tag == "OWN":
                if ln != own_line:
                    own_line = ln
                    in_dirty = True
            elif tag == "CLK":
                if ln != clk_line:
                    clk_line = ln
                    in_dirty = True
            elif tag in npc_in_line:
                # full table: also the base the deltas build on
                f = ln.split("|", 3)
                if len(f) == 4:
                    npc_base[tag] = (f[1], {r.split(",", 1)[0]: r for r in f[3].split(";") if r})
                if ln != npc_in_line[tag]:
                    npc_in_line[tag] = ln
                    in_dirty = True
            elif tag == "ND":
                # ND|tag|epoch|age|rows_after|row;row|key,key -> full line for Lua
                f = ln.split("|", 6)
                if len(f) == 7 and f[1] in npc_in_line:
                    t2, epoch = f[1], f[2]
                    base = npc_base.get(t2)
                    if base is None or base[0] != epoch:
                        link.send(["RESYNC|%s" % t2])
                        continue
                    rows = base[1]
                    bad = False
                    for r in f[5].split(";") if f[5] else ():
                        if "~" in r:
                            # field patch: key~i=value~j=value
                            key, *sets = r.split("~")
                            old = rows.get(key)
                            if old is None:
                                bad = True
                                break
                            fields = old.split(",")
                            for s in sets:
                                i, _, v = s.partition("=")
                                if not i.isdigit() or int(i) >= len(fields):
                                    bad = True
                                    break
                                fields[int(i)] = v
                            rows[key] = ",".join(fields)
                        else:
                            rows[r.split(",", 1)[0]] = r
                    if bad:
                        npc_base.pop(t2, None)
                        link.send(["RESYNC|%s" % t2])
                        continue
                    for k in f[6].split(",") if f[6] else ():
                        rows.pop(k, None)
                    if len(rows) != int(f[4] or -1):
                        npc_base.pop(t2, None)
                        link.send(["RESYNC|%s" % t2])
                        continue
                    full = "%s|%s|%s|%s" % (t2, epoch, f[3], ";".join(rows.values()))
                    if full != npc_in_line[t2]:
                        npc_in_line[t2] = full
                        in_dirty = True
            elif tag == "EV":
                eid = ln.split("|")[1] if "|" in ln else ""
                if eid not in server_events:
                    in_dirty = True
                server_events[eid] = (ln, now)
            elif tag == "ACK":
                eid = ln.split("|")[1] if "|" in ln else ""
                if eid not in acks:
                    in_dirty = True
                acks[eid] = now

        if in_dirty and dirs and now - last_in_write >= 0.03:
            in_seq += 1
            body = [str(in_seq), "L|%d" % (1 if link.connected() else 0)]
            if other_line:
                body.append(other_line)
            if own_line:
                body.append(own_line)
            if clk_line:
                body.append(clk_line)
            body.extend(v for v in npc_in_line.values() if v)
            body.extend(line for line, _t in server_events.values())
            body.extend("ACK|%s" % eid for eid in acks)
            body.append("END")
            text = "\n".join(body) + "\n"
            ok = True
            for d in dirs:
                ok = write_atomic(d / IN_FILE, text) and ok
            if ok:
                in_dirty = False
                last_in_write = now

        time.sleep(LOOP_SEC)


if __name__ == "__main__":
    raise SystemExit(main())
