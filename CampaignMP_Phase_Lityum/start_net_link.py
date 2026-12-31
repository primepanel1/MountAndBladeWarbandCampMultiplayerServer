#!/usr/bin/env python3
"""Client net link sidecar: encrypted connection to the server, file bridge to Lua.

It logs in with the session key the login window left (server_access.py). On
127.0.0.1 it also answers what the game and the other helpers used to ask the
server over HTTP, and passes it on over the link.

The game's Lua has no sockets (no ffi, no loadlib), so it talks through two
files in the campaign module's lua folder:

  link_out.txt   written by Lua each tick:   seq / ST|... / EV|... / EA|... / END
  link_in.txt    written here, read by Lua:  seq / ME|... / O|... (one per player)
                                             / EV|... / ACK|... / END

Both files hold the whole current picture and end with END, so a half-written
read is detected and skipped. Reliability of events lives at the two ends (Lua
and the server resend until acked); this process only forwards.
"""
from __future__ import annotations

import base64
import hmac
import os
import queue
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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

import server_access  # noqa: E402
from phase7_clients import pid_alive, read_pids  # noqa: E402
from wor_layout import campaign_lua_dirs  # noqa: E402

HOST_KEY, HOST_MODULE = "world_host", "LitdumSrcW"      # server machine, start_world_host.py
OUT_FILE = "link_out.txt"
IN_FILE = "link_in.txt"
LOOP_SEC = 0.03
HB_SEC = 1.0
RECONNECT_SEC = 2.0
REFUSED_RETRY_SEC = 30.0
REQUEST_SEC = 8.0
TOWN_SEC = 90.0               # a town server may have to start first
ACK_KEEP_SEC = 15.0
EVENT_KEEP_SEC = 30.0
EVENT_FORWARD_SEC = 1.0
STALE_OUT_SEC = 3.0
NPC_FORWARD_SEC = {"NP": 0.25, "NQ": 0.3, "NC": 1.0, "NL": 1.0, "NF": 1.0, "NT": 1.0}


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
    if sys.argv[1:2] == [str(server_access.HOST_SLOT)]:
        return server_access.HOST_SLOT
    return server_access.player_number()


def lua_dirs(slot: int) -> list[Path]:
    module = HOST_MODULE if slot == server_access.HOST_SLOT else server_access.MODULE
    return [d for d in campaign_lua_dirs(module) if d.is_dir()]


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


class Requests:
    """Local HTTP requests on their way over the link. HTTP threads ask(),
    the main loop sends what is in .out and hands the answers to done()."""

    def __init__(self) -> None:
        self.out: queue.SimpleQueue = queue.SimpleQueue()
        self._waiting: dict = {}
        self._lock = threading.Lock()
        self._n = 0
        self.online = False

    def ask(self, method: str, path: str, body: bytes) -> tuple:
        if not self.online or "|" in path:
            return 503, b""
        answer: queue.Queue = queue.Queue(1)
        with self._lock:
            self._n += 1
            rid = "r%d" % self._n
            self._waiting[rid] = answer
        self.out.put("RQ|%s|%s|%s|%s" % (rid, method, path, base64.b64encode(body).decode("ascii")))
        try:
            return answer.get(timeout=TOWN_SEC if "/location/" in path else REQUEST_SEC)
        except queue.Empty:
            return 504, b""
        finally:
            with self._lock:
                self._waiting.pop(rid, None)

    def done(self, rid: str, status: int, body: bytes) -> None:
        with self._lock:
            answer = self._waiting.pop(rid, None)
        if answer is not None:
            answer.put((status, body))


def start_local_door(copy: int, requests: Requests) -> None:
    address = server_access.local_address(copy)
    secret = server_access.door_key()
    last: dict = {}         # kind of request -> last answer, to log changes only

    class Handler(BaseHTTPRequestHandler):
        def _pass_on(self) -> None:
            # Only programs on this PC, no web page in a browser: it says so in
            # one of these headers, and it does not know the key.
            page = [h for h in ("Origin", "Referer", "Sec-Fetch-Site", "Sec-Fetch-Mode") if h in self.headers]
            _, key, path = (self.path.split("/", 2) + ["", ""])[:3]
            path = "/" + path
            if (page or (self.headers.get("Host") or address[0]).split(":")[0] != address[0]
                    or not hmac.compare_digest(key.encode("utf-8", "replace"), secret.encode("ascii"))):
                log("local request refused: Host %r, %s" % (
                    self.headers.get("Host"), "from a web page (%s)" % ", ".join(page) if page else "wrong key"))
                self.send_error(403)
                return
            size = min(max(0, int(self.headers.get("Content-Length") or 0)), 65536)
            status, body = requests.ask(self.command, path, self.rfile.read(size) if size else b"")
            kind = "/".join(path.split("/")[:4 if "/location/" in path else 3])
            if last.get(kind) != status:
                last[kind] = status
                log("%s -> %d%s" % (kind, status, "" if status == 200 else "  (%s)" % path[:120]))
            if status != 200 and path.split("/")[2:3] in (["poll"], ["duel"], ["lord"]):
                status, body = 200, b"0"      # the game takes this as "nothing new"
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = _pass_on

        def log_message(self, *_args) -> None:
            pass

        def log_error(self, text, *args) -> None:
            log("local request: " + text % args)

    class Door(ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = False      # on Windows it would share the port

    def serve() -> None:
        told = False
        while True:
            try:
                Door(address, Handler).serve_forever()
            except OSError as exc:
                if not told:
                    log("%s:%d is taken by another program: %s" % (*address, exc))
                    told = True
                time.sleep(2.0)

    threading.Thread(target=serve, daemon=True).start()


class Link:
    def __init__(self, slot: int, host: str, port: int) -> None:
        self.slot = slot
        self.host = host
        self.port = port
        self.stream = None
        self.buf = b""
        self.next_try = 0.0
        self.ended = ""       # the server ended it for good: do not come back

    def connected(self) -> bool:
        return self.stream is not None

    def _auth(self) -> dict:
        if self.slot == server_access.HOST_SLOT:
            key = (server_access.SERVER_SECRETS / "world_host.key").read_text(encoding="ascii")
            return {"mode": "host", "purpose": "game", "key": key}
        return {"mode": "session", "purpose": "game", "token": server_access.session_token()}

    def ensure(self) -> None:
        if self.stream is not None or self.ended or time.time() < self.next_try:
            return
        self.next_try = time.time() + RECONNECT_SEC
        try:
            stream, who, self.buf = server_access.connect(self.host, self.port, self._auth(), timeout=3.0)
        except server_access.LoginError as exc:
            log("login refused: %s" % exc)
            self.next_try = time.time() + REFUSED_RETRY_SEC
            return
        except OSError as exc:
            if int(time.time()) % 20 < RECONNECT_SEC:
                log("connect failed: %s" % exc)
            return
        if int(who["slot"]) != self.slot:
            stream.close()
            self.ended = "another account logged in here (%s)" % who["name"]
            log("stopped: %s - close the game and start it again" % self.ended)
            return
        stream.sock.settimeout(0.0)
        self.stream = stream
        log("connected to %s:%d as %s" % (self.host, self.port, who["name"]))

    def drop(self, why: str) -> None:
        if self.stream is not None:
            self.stream.close()
            self.stream = None
            log("link down: %s" % why)

    def send(self, lines: list[str]) -> None:
        if self.stream is None or not lines:
            return
        data = ("\n".join(lines) + "\n").encode("utf-8", errors="replace")
        try:
            self.stream.sock.settimeout(2.0)
            self.stream.sendall(data)
            self.stream.sock.settimeout(0.0)
        except (OSError, ValueError) as exc:
            self.drop("send: %s" % exc)

    def recv_lines(self) -> list[str]:
        if self.stream is None:
            return []
        out: list[str] = []
        if b"\n" not in self.buf:
            try:
                chunk = self.stream.recv()
            except BlockingIOError:
                return []
            except (OSError, ValueError) as exc:
                self.drop("recv: %s" % exc)
                return []
            if chunk == b"":
                self.drop("closed by server")
                return []
            self.buf += chunk or b""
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
    host, port = server_access.server_address()
    if slot == server_access.HOST_SLOT:
        host = "127.0.0.1"
    is_host = slot == server_access.HOST_SLOT
    camp_key = HOST_KEY if is_host else server_access.CAMPAIGN
    log("net link slot=%d (%s) -> %s:%d" % (slot, camp_key, host, port))
    link = Link(slot, host, port)
    requests = Requests()
    # The world host is no player: its game's requests are answered with
    # "nothing new" here (a Requests that never goes online).
    start_local_door(slot if is_host else server_access.client_copy(), Requests() if is_host else requests)

    last_hb = 0.0
    last_out_seq = ""
    forwarded: dict[str, float] = {}     # client event id -> last forward time
    me_line = ""
    others: dict[str, str] = {}          # player number -> his O line
    own_line = ""
    clk_line = ""
    npc_in_line = {"NP": "", "NQ": "", "NC": "", "NL": "", "NF": "", "NT": ""}
    npc_base: dict = {}  # tag -> (epoch, {key: row}) for ND deltas
    npc_out_line = {"NP": "", "NQ": "", "NC": "", "NL": "", "NF": "", "NT": ""}
    npc_out_at = {"NP": 0.0, "NQ": 0.0, "NC": 0.0, "NL": 0.0, "NF": 0.0, "NT": 0.0}
    npc_latest = {"NP": "", "NQ": "", "NC": "", "NL": "", "NF": "", "NT": ""}
    npc_seen_at = {"NP": 0.0, "NQ": 0.0, "NC": 0.0, "NL": 0.0, "NF": 0.0, "NT": 0.0}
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
        requests.online = link.connected()
        while not requests.out.empty():
            link.send([requests.out.get()])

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
                who = ln.split("|", 2)[1]
                if ln != others.get(who):
                    others[who] = ln
                    in_dirty = True
            elif tag == "ME":
                if ln != me_line:
                    me_line = ln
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
            elif tag == "RS":
                f = ln.split("|", 3)
                if len(f) == 4 and f[2].isdigit():
                    requests.done(f[1], int(f[2]), base64.b64decode(f[3]))
            elif tag == "BYE":
                link.ended = ln[4:]
                link.drop("the server ended it: %s" % link.ended)
            elif tag == "ACK":
                eid = ln.split("|")[1] if "|" in ln else ""
                if eid not in acks:
                    in_dirty = True
                acks[eid] = now

        if in_dirty and dirs and now - last_in_write >= 0.03:
            in_seq += 1
            body = [str(in_seq), "L|%d" % (1 if link.connected() else 0)]
            if me_line:
                body.append(me_line)
            body.extend(others.values())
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
