"""Game servers that run in a Pterodactyl panel instead of on this PC.

Off unless config.json next to start_server.bat says "panel": true and
secrets/panel.json (made by panel_setup.py) knows the panel and a key for it.
A server belongs to the game when it has the variable WOR_KIND: "location"
for the place WOR_MAP, or "battle". It is ready when the panel calls it
"running": that is when the game has opened its map.
"""
from __future__ import annotations

import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / "CampaignMP_Phase7" / "secrets" / "panel.json"
READY_FILE = "game/ready.txt"          # the server's start.sh: the round it is open for


class PanelError(OSError):
    def __init__(self, text: str, code: int = 0) -> None:
        super().__init__(text)
        self.code = code


@dataclass
class Server:
    id: str
    name: str
    kind: str
    scene: str
    port: int
    password: str


def enabled() -> bool:
    try:
        return json.loads((ROOT / "config.json").read_text(encoding="utf-8")).get("panel") is True
    except (OSError, ValueError, AttributeError):
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None                    # the key goes to the panel and nowhere else


class Panel:
    def __init__(self, url: str = "", key: str = "", host: str = "") -> None:
        if not url:
            saved = json.loads(SETTINGS.read_text(encoding="utf-8"))
            url, key, host = saved["url"], saved["key"], saved.get("host") or ""
        self.url, self._key = url.rstrip("/"), key
        # where the players' games find the servers
        self.host = host or urllib.parse.urlsplit(self.url).hostname or ""
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect).open

    def ask(self, method: str, path: str, body=None, raw: bytes | None = None, timeout: float = 15.0) -> bytes:
        data = raw if raw is not None else json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.url + "/api/client" + path, data=data, method=method, headers={
            "Authorization": "Bearer " + self._key, "Accept": "application/json",
            "Content-Type": "application/json" if raw is None else "text/plain"})
        for attempt in range(3):
            try:
                with self._open(req, timeout=timeout) as answer:
                    return answer.read()
            except urllib.error.HTTPError as exc:
                exc.close()
                if exc.code in (429, 502, 504) and attempt < 2:     # asked too often, or its daemon is busy
                    time.sleep(1.0 + 2 * attempt)
                    continue
                raise PanelError("the panel answered %d" % exc.code, exc.code) from None
            except OSError as exc:
                raise PanelError("the panel does not answer: %s" % exc) from None
        raise PanelError("the panel does not answer")

    def servers(self) -> list:
        out, page, pages = [], 1, 1
        while page <= pages:
            got = json.loads(self.ask("GET", "?per_page=100&page=%d" % page, timeout=60.0))
            for row in got["data"]:
                a = row["attributes"]
                rel = a.get("relationships") or {}
                env = {v["attributes"]["env_variable"]: v["attributes"].get("server_value")
                       for v in (rel.get("variables") or {}).get("data") or []}
                ports = [p["attributes"]["port"] for p in (rel.get("allocations") or {}).get("data") or []
                         if p["attributes"].get("is_default")]
                if env.get("WOR_KIND") in ("battle", "location") and ports:
                    out.append(Server(a["identifier"], a["name"], env["WOR_KIND"], env.get("WOR_MAP") or "",
                                      int(ports[0]), env.get("WOR_PASS") or ""))
            pages, page = int(got["meta"]["pagination"]["total_pages"]), page + 1
        return sorted(out, key=lambda s: s.port)

    def state(self, server: Server) -> str:
        """running, starting, stopping or offline."""
        got = json.loads(self.ask("GET", "/servers/%s/resources" % server.id))
        return str(got["attributes"]["current_state"])

    def power(self, server: Server, signal: str) -> None:
        self.ask("POST", "/servers/%s/power" % server.id, {"signal": signal})

    def read(self, server: Server, path: str) -> str | None:
        """A file of the server, None while there is none."""
        try:
            return self.ask("GET", "/servers/%s/files/contents?file=%s" % (
                server.id, urllib.parse.quote(path, safe=""))).decode("utf-8", "replace").replace("\r\n", "\n")
        except PanelError as exc:
            if exc.code in (404, 500):
                return None
            raise

    def write(self, server: Server, path: str, data: bytes) -> None:
        self.ask("POST", "/servers/%s/files/write?file=%s" % (server.id, urllib.parse.quote(path, safe="")), raw=data)

    def delete(self, server: Server, folder: str, names: list) -> None:
        self.ask("POST", "/servers/%s/files/delete" % server.id, {"root": "/" + folder, "files": names})

    def learn_password(self, server: Server) -> None:
        """The one the server runs with: a change made in the panel counts
        only from its next start."""
        text = self.read(server, "game/server.txt") or ""
        server.password = next((ln.split(None, 1)[1].strip() for ln in text.splitlines()
                                if ln.startswith("set_pass ")), server.password)

    def new_password(self, server: Server) -> None:
        """For its next start. Whoever knew the old one stays outside then."""
        password = secrets.token_hex(8)
        self.ask("PUT", "/servers/%s/startup/variable" % server.id, {"key": "WOR_PASS", "value": password})
        server.password = password

    def wait_running(self, server: Server, timeout: float) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if self.state(server) == "running":
                return True
            time.sleep(1.0)
        return False
