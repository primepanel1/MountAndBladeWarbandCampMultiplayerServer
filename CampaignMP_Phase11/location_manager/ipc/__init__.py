from __future__ import annotations

import hmac
import os
import secrets
import socket
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from .protocol import decode_line, encode

if TYPE_CHECKING:
    from ..manager import LocationManager


P7 = Path(__file__).resolve().parents[3] / "CampaignMP_Phase7"
KEY_FILE = P7 / "secrets" / "location_manager.key"     # new at every start; only this server's programs read it


def new_key() -> str:
    folder = str(P7 / "external_controller")
    if folder not in sys.path:
        sys.path.append(folder)
    from wor_tls import write_secret

    key = secrets.token_urlsafe(32)
    write_secret(KEY_FILE, key.encode("ascii"))
    return key


class ManagerIpcServer:
    """One JSON object a line. Every one must carry the key, and the first one
    that is wrong ends the connection: a web page can send lines here too, as
    the text of a form, after the lines of its HTTP request."""

    def __init__(self, manager: LocationManager, host: str = "127.0.0.1", port: int = 8765) -> None:
        self.manager = manager
        self.host = host
        self.port = int(port)
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._key = ""

    def start(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # On Windows REUSEADDR would let a second program listen here too.
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE if os.name == "nt"
                              else socket.SO_REUSEADDR, 1)
        self._sock.bind((self.host, self.port))
        self._key = new_key()                    # not before: another manager may be running
        self._sock.listen(16)
        self._sock.settimeout(1.0)
        self._stop.clear()
        self._thread = threading.Thread(target=self._accept_loop, name="loc-mgr-ipc", daemon=True)
        self._thread.start()
        self.manager.log("IPC listen %s:%d" % (self.host, self.port))

    def stop(self) -> None:
        self._stop.set()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread:
            self._thread.join(timeout=3)

    def _accept_loop(self) -> None:
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                conn, _addr = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn: socket.socket) -> None:
        buf = b""
        try:
            conn.settimeout(30.0)
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf += chunk
                if len(buf) > 65536:
                    return
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        req = decode_line(line.decode("utf-8", errors="replace"))
                        if not self._key or not hmac.compare_digest(
                                str(req.pop("key", "")).encode("utf-8", "replace"), self._key.encode("ascii")):
                            raise ValueError("wrong key")
                    except (ValueError, AttributeError, TypeError, RecursionError):
                        self.manager.log("IPC request without the key refused")
                        conn.sendall(encode({"ok": False, "error": "refused"}))
                        return
                    try:
                        resp = self._dispatch(req)
                    except Exception as exc:
                        resp = {"ok": False, "error": str(exc)}
                    conn.sendall(encode(resp))
                    if req.get("cmd") == "shutdown":
                        return
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _dispatch(self, req: dict) -> dict:
        cmd = req.get("cmd")
        mgr = self.manager
        if cmd == "ping":
            return {"ok": True, "pong": True}
        if cmd == "snapshot":
            return {"ok": True, "data": mgr.snapshot()}
        if cmd == "start":
            st = mgr.start_location(req["key"])
            return {"ok": True, "location": st.to_dict()}
        if cmd == "stop":
            st = mgr.stop_location(req["key"])
            return {"ok": True, "location": st.to_dict()}
        if cmd == "restart":
            st = mgr.restart_location(req["key"])
            return {"ok": True, "location": st.to_dict()}
        if cmd == "ensure":
            st = mgr.ensure_ready(req["mp_scene"], int(req.get("instance_id") or 1),
                                  who=req.get("who"), keep=req.get("keep") or ())
            where = dict(st.to_dict(), password=mgr.backend.join_password(st.mp_scene))
            host = getattr(mgr.backend, "host", "")
            if host:
                where["host"] = host           # not on this PC
            return {"ok": True, "location": where}
        if cmd == "tidy":
            return {"ok": True, "keys": mgr.tidy(req.get("keep") or ())}
        if cmd == "start_category":
            return {"ok": True, "keys": mgr.start_category(req["category"])}
        if cmd == "stop_category":
            return {"ok": True, "keys": mgr.stop_category(req["category"])}
        if cmd == "start_all":
            return {"ok": True, "keys": mgr.start_all()}
        if cmd == "stop_all":
            return {"ok": True, "keys": mgr.stop_all()}
        if cmd == "prewarm":
            return {"ok": True, "keys": mgr.prewarm()}
        if cmd == "shutdown":
            threading.Thread(target=mgr.shutdown, daemon=True).start()
            return {"ok": True, "shutdown": True}
        return {"ok": False, "error": "unknown cmd %s" % cmd}


class ManagerIpcClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 8765, timeout: float = 60.0) -> None:
        self.host = host
        self.port = int(port)
        self.timeout = timeout

    def request(self, msg: dict) -> dict:
        msg = dict(msg, key=KEY_FILE.read_text(encoding="ascii"))
        with socket.create_connection((self.host, self.port), timeout=self.timeout) as sock:
            sock.sendall(encode(msg))
            buf = b""
            while b"\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf += chunk
            line = buf.split(b"\n", 1)[0].decode("utf-8", errors="replace")
            return decode_line(line) if line else {"ok": False, "error": "empty"}

    def ensure(self, mp_scene: str, instance_id: int = 1) -> dict:
        return self.request({"cmd": "ensure", "mp_scene": mp_scene, "instance_id": instance_id})

    def snapshot(self) -> dict:
        return self.request({"cmd": "snapshot"})
