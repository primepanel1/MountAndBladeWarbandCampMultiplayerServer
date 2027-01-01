"""The client's way to the server: login, the encrypted link, the local door.

Only the net link (start_net_link.py) talks to the server. The game and the
other helpers ask it on 127.0.0.1 (local_url); it passes their requests on
over the link. The server decides from the login which player this is.

A password is never written to disk. "Remember me" keeps a session key in
session.json, encrypted for this Windows user; without it the key only lives
in the environment of the programs started from here.
"""
from __future__ import annotations

import base64
import json
import os
import re
import secrets
import socket
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

LIT = Path(__file__).resolve().parent
WARBAND = LIT.parent
P7 = WARBAND / "server/campaign"
if str(LIT) not in sys.path:
    sys.path.insert(0, str(LIT))
if str(P7 / "external_controller") not in sys.path:
    sys.path.append(str(P7 / "external_controller"))

import wor_tls  # noqa: E402
from wor_version import VERSION  # noqa: E402
from protocol import HOST_SLOT, PLAYER_SLOTS, letter  # noqa: E402,F401  (HOST_SLOT: start_net_link)
from launcher_server import load_launcher_server  # noqa: E402

PROTO = 3
SESSION_FILE = LIT / "session.json"
KNOWN_SERVERS = LIT / "known_servers.json"
SERVER_SECRETS = P7 / "secrets"
ENV_TOKEN = "WOR_SESSION_TOKEN"
CONFIGS = (WARBAND / "config.json", WARBAND / "launcher" / "config.json", LIT / "launcher_server.json")
HOST_KEYS = ("controller_host", "battle_host", "location_host")
COPY_FILE = LIT / "client_copy.txt"
MAIN_FILE = LIT / "main_server.json"       # where the player has his account, and his session there
DOOR_KEY = LIT / "local_door.key"
# What a client folder runs. Every player has the same files; which player he
# is comes from the server at login.
CAMPAIGN = "campaign_a"
MODULE = "LitdumSrcA"
URL_SUFFIX = "/{reg1}/{reg2}/{reg3}/{reg4}/{reg5}/{reg6}/{reg7}"


class LoginError(Exception):
    """The server said no. code: see store.Denied; "changed": another server
    answers at this address than the one we know; "unknown": nobody has said
    yet which server belongs there. seen: the fingerprint of the one that
    answered, for the last two."""

    def __init__(self, code: str, text: str, seen: str = "") -> None:
        super().__init__(text)
        self.code, self.seen = code, seen


def address(value) -> str:
    """A host name or IP address the server sent, "" for anything else."""
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9.-]{1,253}", value) else ""


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def client_copy() -> int:
    """0, or 1, 2 ... in another client folder on the same PC (a developer's:
    tools/setup_dev.py --clients). It keeps the copies out of each other's way."""
    try:
        return max(0, min(50, int(COPY_FILE.read_text(encoding="ascii"))))
    except (OSError, ValueError):
        return 0


def player_number() -> int:
    """The player this client was logged in as last."""
    try:
        n = int(load_launcher_server().get("player_slot") or 0)
    except (TypeError, ValueError):
        return 0
    return n if n in PLAYER_SLOTS else 0


def profile_names(prefix: str) -> list:
    """PlayerA, PlayerB ...: the names the game's own servers know players by."""
    return [prefix + letter(s).upper() for s in PLAYER_SLOTS]


def own_mutex(exe: Path) -> None:
    """Warband refuses to start twice under one mutex name: each copy of the
    client gets its own (WSE2 MutA0, WSE2 MutA1, ...)."""
    data = exe.read_bytes()
    new = re.sub(rb"(WSE2 Mut[A-Z])\d", lambda m: m.group(1) + b"%d" % (client_copy() % 10), data)
    if new != data:
        exe.write_bytes(new)


def server_address() -> tuple:
    cfg = load_launcher_server()
    try:
        port = int(cfg.get("controller_port") or 27100) + 1
    except (TypeError, ValueError):
        port = 27101
    return str(cfg.get("controller_host") or "127.0.0.1"), port


# ---- the session key on disk, readable for this Windows user only ----
def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    crypt, kernel = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_string_buffer(data, len(data))
    src, dst = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), Blob()
    call = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    if not call(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise OSError("the session key could not be %s" % ("stored" if protect else "read"))
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        kernel.LocalFree(dst.data)


def save_session(name: str, token: str, remember: bool) -> None:
    os.environ[ENV_TOKEN] = token
    data = {"name": name}
    if remember and os.name == "nt":
        data["key"] = base64.b64encode(_dpapi(token.encode("ascii"), True)).decode("ascii")
    _write_json(SESSION_FILE, data)


def session_token() -> str:
    if os.environ.get(ENV_TOKEN):
        return os.environ[ENV_TOKEN]
    try:
        return _dpapi(base64.b64decode(_read_json(SESSION_FILE)["key"]), False).decode("ascii")
    except (KeyError, OSError, ValueError):
        return ""


def last_name() -> str:
    return str(_read_json(SESSION_FILE).get("name") or "")


def forget_session() -> None:
    os.environ.pop(ENV_TOKEN, None)
    if SESSION_FILE.is_file():
        _write_json(SESSION_FILE, {"name": last_name()})


# ---- the account at the main server (external_controller/realm.py) ----
_account_key = ""             # of a player who does not want to be remembered


def main_address() -> tuple:
    data = _read_json(MAIN_FILE)
    host, port = address(data.get("host")), data.get("port")
    return (host, port) if host and isinstance(port, int) else server_address()


def account_name() -> str:
    return str(_read_json(MAIN_FILE).get("name") or last_name())


def account_token() -> str:
    if _account_key:
        return _account_key
    try:
        return _dpapi(base64.b64decode(_read_json(MAIN_FILE)["key"]), False).decode("ascii")
    except (KeyError, OSError, ValueError):
        return ""


def forget_account() -> None:
    global _account_key
    _account_key = ""
    data = _read_json(MAIN_FILE)
    if data.pop("key", None):
        _write_json(MAIN_FILE, data)
    forget_session()


def account_login(host: str, port: int, name: str, password: str, invite: str = "", remember: bool = False) -> dict:
    """Log in at the main server, or register there when there is an invite code."""
    global _account_key
    stream, who, _rest = connect(host, port, {
        "mode": "register" if invite else "login", "purpose": "account", "name": name, "password": password,
        "invite": invite, "remember": remember})
    stream.close()
    forget_session()
    data = {"host": host, "port": port, "name": who["name"]}
    _account_key = who["token"]
    if remember and os.name == "nt":
        data["key"] = base64.b64encode(_dpapi(_account_key.encode("ascii"), True)).decode("ascii")
    _write_json(MAIN_FILE, data)
    return who


def account() -> dict:
    """Who the player is at the main server, and its list of servers. LoginError
    when he must log in (again)."""
    token = account_token()
    if not token:
        raise LoginError("session", "log in first")
    stream, who, _rest = connect(*main_address(), {"mode": "session", "purpose": "account", "token": token})
    stream.close()
    return who


def place_of(server: dict) -> tuple:
    """(host, port) of a server on the main server's list; the main one's has no address."""
    if not server.get("address"):
        return main_address()
    host, _, port = str(server["address"]).partition(":")
    if not address(host) or (port and not (port.isdigit() and 0 < int(port) < 65535)):
        raise LoginError("no_server", "the server's address on the list is wrong")
    host, port = host, int(port or 27100) + 1
    # The list comes from a server we know, over an encrypted link: it says
    # which certificate belongs there, nobody has to compare a code.
    if _read_json(KNOWN_SERVERS).get("%s:%d" % (host, port)) != server.get("mark"):
        trust_server(host, port, str(server.get("mark")))
    return host, port


def server_info(server: dict) -> dict:
    """How full it is, without logging in, and how far away ("ms")."""
    host, port = place_of(server)
    stream, info, _rest = connect(host, port, {"mode": "info"}, timeout=3)
    stream.close()
    return info


def enter_server(server: dict) -> dict:
    """The player's character on this server: "state", and "fresh" while there
    is none. From here on the game belongs to this server."""
    host, port = place_of(server)
    if server.get("address"):
        stream, got, _rest = connect(*main_address(), {"mode": "session", "purpose": "ticket", "token": account_token(),
                                                       "server": server["id"]})
        stream.close()
        auth = {"mode": "ticket", "purpose": "login", "ticket": got["ticket"]}
    else:
        auth = {"mode": "session", "purpose": "login", "token": account_token()}
    stream, who, _rest = connect(host, port, auth)
    stream.close()
    save_session(who["name"], who["token"] or account_token(), True)
    use_server(host, port, int(who["slot"]))
    return who


# ---- the link ----
def clean_code(code: str) -> str:
    return re.sub(r"[^A-Z2-7]", "", code.upper())


def connect(host: str, port: int, auth: dict, timeout: float = 5.0) -> tuple:
    """(stream, welcome, bytes after the welcome). Nothing secret is sent
    before the server has shown the certificate we know. OSError: not
    reachable. LoginError: refused."""
    began = time.perf_counter()
    sock = socket.create_connection((host, port), timeout=timeout)
    ms = max(1, round((time.perf_counter() - began) * 1000))      # there and back once
    stream = wor_tls.TlsStream(sock, wor_tls.client_context(), server_side=False)
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        stream.handshake(timeout)
        seen = stream.peer_fingerprint()
        where = "%s:%d" % (host, port)
        known = _read_json(KNOWN_SERVERS)
        if auth.get("mode") == "host":
            expected = wor_tls.certificate_fingerprint(SERVER_SECRETS)
        else:
            expected = known.get(where, "")
        mark = clean_code(str(auth.get("invite", "")))[16:]
        if (expected and expected != seen) or (mark and mark != wor_tls.short_fingerprint(seen)):
            raise LoginError("changed", "%s is not the server it was before" % where, seen)
        if not expected and not mark:
            # Whoever answers would get the password. The player compares the
            # server's code with its owner first (login_dialog.py).
            raise LoginError("unknown", "%s is not a server we know, its code is %s" % (
                where, wor_tls.server_code(seen)), seen)
        sock.settimeout(20.0)
        stream.sendall(("AUTH|" + json.dumps(dict(auth, proto=PROTO, version=VERSION)) + "\n").encode("utf-8"))
        buf = b""
        while b"\n" not in buf:
            chunk = stream.recv()
            if chunk == b"":
                raise OSError("the server closed the connection")
            buf += chunk or b""
        raw, rest = buf.split(b"\n", 1)
        tag, _, body = raw.decode("utf-8", errors="replace").strip().partition("|")
        if tag != "WELCOME":
            code, _, text = body.partition("|")
            raise LoginError(code or "bad_request", text or "refused")
        if not expected:
            known[where] = seen
            _write_json(KNOWN_SERVERS, known)
        return stream, dict(json.loads(body), ms=ms), rest
    except BaseException:
        stream.close()
        raise


def trust_server(host: str, port: int, seen: str) -> None:
    """The player has compared the code: from now on it must be exactly this
    certificate, also for the very next connection."""
    known = _read_json(KNOWN_SERVERS)
    known["%s:%d" % (host, port)] = seen
    _write_json(KNOWN_SERVERS, known)


def login(host: str, port: int, name: str, password: str, invite: str = "", remember: bool = False) -> dict:
    """Log in, or register when there is an invite code. Keeps the session."""
    auth = {"mode": "register" if invite else "login", "purpose": "login", "name": name,
            "password": password, "invite": invite, "remember": remember}
    stream, who, _rest = connect(host, port, auth)
    stream.close()
    save_session(who["name"], who["token"], remember)
    use_server(host, port, int(who["slot"]))
    return who


def check_session() -> dict:
    """Who we are logged in as. LoginError when we must log in (again)."""
    token = session_token()
    if not token:
        raise LoginError("session", "log in first")
    host, port = server_address()
    stream, who, _rest = connect(host, port, {"mode": "session", "purpose": "login", "token": token})
    stream.close()
    use_server(host, port, int(who["slot"]))
    return who


def use_server(host: str, port: int, slot: int) -> None:
    """Every part of the client reads one of these files."""
    for path in CONFIGS:
        data = _read_json(path)
        if not data and path.name != "launcher_server.json":     # that one every helper reads
            continue
        new = dict(data, **{k: host for k in HOST_KEYS})
        new["controller_port"], new["player_slot"] = port - 1, slot
        if new != data:
            _write_json(path, new)


# ---- the local door: what the game and the other helpers use ----
def local_address(copy: int) -> tuple:
    """Warband only ever connects to port 80: an address with another port is
    skipped without a word. So every copy of the client on one PC, and the
    world host, gets a loopback address of its own (127.0.0.1, .2, ... .101)."""
    return "127.0.0.%d" % (int(copy) + 1), 80


def door_key() -> str:
    """What every address at the local door begins with. A web page can make
    this PC's browser ask 127.0.0.1 for something, but it cannot know this."""
    for _ in range(50):
        try:
            key = DOOR_KEY.read_text(encoding="ascii").strip()
            if re.fullmatch(r"[0-9a-f]{16}", key):
                return key
            DOOR_KEY.unlink()                 # not whole: made again
        except (OSError, ValueError):
            pass
        tmp = DOOR_KEY.with_name("%s.%d.%s" % (DOOR_KEY.name, os.getpid(), secrets.token_hex(4)))
        try:
            tmp.write_text(secrets.token_hex(8), encoding="ascii")
            os.rename(tmp, DOOR_KEY)          # on Windows this never replaces another program's key
        except OSError:
            tmp.unlink(missing_ok=True)
            time.sleep(0.02)
    raise OSError("%s can be neither read nor written" % DOOR_KEY)


def local_url(copy: int) -> str:
    if os.environ.get("WOR_LOCAL_URL"):      # controller.py --open-local
        return os.environ["WOR_LOCAL_URL"]
    host, port = local_address(copy)
    return "http://%s/%s" % (host if port == 80 else "%s:%d" % (host, port), door_key())


def ask(copy: int, path: str, body: bytes | None = None, timeout: float = 5.0) -> str | None:
    """A request to the server through the net link, None when it fails."""
    try:
        with urllib.request.urlopen(urllib.request.Request(local_url(copy) + path, data=body), timeout=timeout) as r:
            return r.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError, ValueError):
        return None


class Towns:
    """The location manager on the server, as far as a player may use it."""

    def __init__(self, copy: int, timeout: float = 90.0) -> None:
        self.copy, self.timeout = copy, timeout

    def request(self, msg: dict) -> dict:
        path = "/warband/location/" + "/".join([msg["cmd"]] + ([msg["mp_scene"]] if "mp_scene" in msg else []))
        text = ask(self.copy, path, timeout=self.timeout)
        if text is None:
            raise OSError("no connection to the server")
        return json.loads(text)

    def ensure(self, mp_scene: str) -> dict:
        return self.request({"cmd": "ensure", "mp_scene": mp_scene})

    def snapshot(self) -> dict:
        return self.request({"cmd": "snapshot"})


def patch_game_urls(module: Path, base: str) -> None:
    """Point the module's poll, duel and lord addresses at `base`."""
    path = module / "strings.txt"
    if not path.is_file():
        return
    out = []
    old = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    for line in old:
        m = re.match(r"str_rp_(poll|duel|lord)_url(_\w+)? ", line)
        if m:
            line = "%s%s/warband/%s%s" % (m.group(0), base, m.group(1), "" if m.group(2) == "_short" else URL_SUFFIX)
        out.append(line)
    if out != old:
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
