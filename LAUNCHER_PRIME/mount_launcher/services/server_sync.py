"""Launcher ayarlarından runtime sunucu dosyalarını senkronize et."""

from __future__ import annotations

import json
import socket
from pathlib import Path

from mount_launcher.config import BASE_DIR, CONFIG_PATH

WARBAND_ROOT = BASE_DIR.parent
LIT_DIR = WARBAND_ROOT / "CampaignMP_Phase_Lityum"
P11_DIR = WARBAND_ROOT / "CampaignMP_Phase11"
RUNTIME_SERVER_PATH = LIT_DIR / "launcher_server.json"
LOCATION_MGR_CONFIG = P11_DIR / "location_manager_config.json"
CLIENT_CONFIG_PATH = WARBAND_ROOT / "client" / "config.json"
# Only exists inside a packaged bundle, where it is the file start_client.py
# mirrors into the launcher config on every start.
BUNDLE_CONFIG_PATH = WARBAND_ROOT / "config.json"

SERVER_DEFAULTS = {
    "controller_host": "127.0.0.1",
    "controller_port": 27100,
    "controller_alt_ports": "27100,8080",
    "battle_host": "127.0.0.1",
    "battle_port": 7248,
    "location_host": "127.0.0.1",
    "location_port": 7250,
    "ipc_host": "127.0.0.1",
    "ipc_port": 8765,
}

_LOCALHOST = frozenset({"127.0.0.1", "localhost", "::1", "0.0.0.0"})


def lan_ipv4() -> str:
    """WSE send_message_to_url often fails on 127.0.0.1 — use LAN IP even on same PC."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def resolve_server_host(host: str) -> str:
    host = (host or "127.0.0.1").strip()
    if host.lower() in _LOCALHOST:
        lan = lan_ipv4()
        if lan and lan not in _LOCALHOST:
            return lan
    return host


def merge_server_settings(cfg: dict) -> dict:
    out = dict(SERVER_DEFAULTS)
    for key in SERVER_DEFAULTS:
        if key in cfg and cfg[key] not in (None, ""):
            out[key] = cfg[key]
    for key in ("controller_host", "battle_host", "location_host", "ipc_host"):
        out[key] = resolve_server_host(str(out[key]))
    return out


def _parse_alt_ports(raw: str | int) -> list[int]:
    if isinstance(raw, int):
        return [raw]
    parts = []
    for chunk in str(raw or "").split(","):
        chunk = chunk.strip()
        if chunk.isdigit():
            parts.append(int(chunk))
    return parts


def controller_health_urls(cfg: dict) -> tuple[str, ...]:
    s = merge_server_settings(cfg)
    host = str(s["controller_host"]).strip() or "127.0.0.1"
    port = int(s["controller_port"])
    urls = []
    if port == 80:
        urls.append(f"http://{host}/health")
    urls.append(f"http://{host}:{port}/health")
    for alt in _parse_alt_ports(s["controller_alt_ports"]):
        if alt != port:
            urls.append(f"http://{host}:{alt}/health")
    # sırayı koru, tekrarları at
    seen: set[str] = set()
    ordered: list[str] = []
    for url in urls:
        if url not in seen:
            seen.add(url)
            ordered.append(url)
    return tuple(ordered)


POLL_PATH_SUFFIX = "/{reg1}/{reg2}/{reg3}/{reg4}/{reg5}/{reg6}/{reg7}"


def _poll_url_mapping(host: str, http_port: int, alt_ports: str) -> dict[str, str]:
    host = (host or "127.0.0.1").strip()
    suffix = POLL_PATH_SUFFIX
    alts = _parse_alt_ports(alt_ports)
    port_8080 = 8080 if 8080 in alts else (alts[0] if alts else 8080)
    port_27100 = 27100 if 27100 in alts else (alts[0] if alts else 27100)
    primary = int(http_port)
    if primary == 80:
        url_main = "http://%s/warband/poll%s" % (host, suffix)
    else:
        url_main = "http://%s:%d/warband/poll%s" % (host, primary, suffix)
    return {
        "str_rp_poll_url": url_main,
        "str_rp_poll_url_short": "http://%s/warband/poll" % host if primary == 80 else "http://%s:%d/warband/poll" % (host, primary),
        "str_rp_poll_url_loopback": "http://%s:%d/warband/poll%s" % (host, port_27100, suffix),
        "str_rp_poll_url_lan80": "http://%s/warband/poll%s" % (host, suffix),
        "str_rp_poll_url_lan8080": "http://%s:%d/warband/poll%s" % (host, port_8080, suffix),
        "str_rp_poll_url_lan27100": "http://%s:%d/warband/poll%s" % (host, port_27100, suffix),
        "str_rp_lord_url": ("http://%s/warband/lord%s" % (host, suffix) if primary == 80 else "http://%s:%d/warband/lord%s" % (host, primary, suffix)),
        "str_rp_duel_url": ("http://%s/warband/duel%s" % (host, suffix) if primary == 80 else "http://%s:%d/warband/duel%s" % (host, primary, suffix)),
        # Mirror the poll fallbacks: the duel endpoint has to be reachable on
        # whichever host/port the client ended up polling on.
        "str_rp_duel_url_short": "http://%s/warband/duel" % host if primary == 80 else "http://%s:%d/warband/duel" % (host, primary),
        "str_rp_duel_url_loopback": "http://%s:%d/warband/duel%s" % (host, port_27100, suffix),
        "str_rp_duel_url_lan80": "http://%s/warband/duel%s" % (host, suffix),
        "str_rp_duel_url_lan8080": "http://%s:%d/warband/duel%s" % (host, port_8080, suffix),
    }


def patch_client_poll_urls(mod_dirs: list[Path], cfg: dict | None = None) -> None:
    """Client mod strings.txt — controller_host ile poll URL güncelle."""
    if cfg is None:
        cfg = load_runtime_server()
    else:
        cfg = merge_server_settings(cfg)
    host = str(cfg.get("controller_host", "127.0.0.1"))
    port = int(cfg.get("controller_port", 27100))
    alts = str(cfg.get("controller_alt_ports", "27100,8080"))
    mapping = _poll_url_mapping(host, port, alts)
    for mod in mod_dirs:
        path = Path(mod) / "strings.txt"
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        seen: set[str] = set()
        out = []
        changed = False
        for line in lines:
            parts = line.split(" ", 1)
            key = parts[0] if parts else ""
            if key in mapping:
                seen.add(key)
                new_line = "%s %s" % (key, mapping[key])
                if new_line != line:
                    changed = True
                    line = new_line
            out.append(line)
        for key, val in mapping.items():
            if key not in seen:
                out.append("%s %s" % (key, val))
                changed = True
        if changed:
            path.write_text("\n".join(out) + "\n", encoding="utf-8")


def check_controller_reachable(cfg: dict, timeout: float = 2.0) -> tuple[bool, str]:
    """Launch öncesi controller health kontrolü."""
    import urllib.error
    import urllib.request

    for url in controller_health_urls(cfg):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                if resp.status == 200:
                    return True, url
        except (urllib.error.URLError, TimeoutError, OSError):
            continue
    host = str(merge_server_settings(cfg).get("controller_host", "127.0.0.1"))
    return False, host


def sync_runtime_configs(cfg: dict) -> None:
    """launcher_server.json ve location manager IPC/port ayarlarını güncelle."""
    s = merge_server_settings(cfg)
    payload = {
        "controller_host": str(s["controller_host"]),
        "controller_port": int(s["controller_port"]),
        "controller_alt_ports": str(s["controller_alt_ports"]),
        "battle_host": str(s["battle_host"]),
        "battle_port": int(s["battle_port"]),
        "location_host": str(s["location_host"]),
        "location_port": int(s["location_port"]),
        "ipc_host": str(s["ipc_host"]),
        "ipc_port": int(s["ipc_port"]),
    }
    LIT_DIR.mkdir(parents=True, exist_ok=True)
    RUNTIME_SERVER_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if LOCATION_MGR_CONFIG.is_file():
        try:
            mgr = json.loads(LOCATION_MGR_CONFIG.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            mgr = {}
        mgr["ipc_host"] = payload["ipc_host"]
        mgr["ipc_port"] = payload["ipc_port"]
        mgr["base_port"] = payload["location_port"]
        LOCATION_MGR_CONFIG.write_text(
            json.dumps(mgr, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    sync_bundle_config(cfg)


def sync_bundle_config(cfg: dict) -> None:
    """Write identity + server keys back to the bundle-root config.json.

    start_client.py mirrors that file into the launcher config on every start,
    so skipping this would let the next launch undo what was just saved here.
    """
    if not BUNDLE_CONFIG_PATH.is_file():
        return
    try:
        raw = json.loads(BUNDLE_CONFIG_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return
    if not isinstance(raw, dict):
        return
    s = merge_server_settings(cfg)
    for key in SERVER_DEFAULTS:
        raw[key] = s[key]
    try:
        raw["player_slot"] = 1 if int(cfg.get("player_slot", 0)) == 1 else 0
    except (TypeError, ValueError):
        raw["player_slot"] = 0
    name = str(cfg.get("player_name") or "").strip()
    if name:
        raw["player_name"] = name
    try:
        BUNDLE_CONFIG_PATH.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def load_runtime_server(path: Path | None = None) -> dict:
    """Oyun scriptleri için — launcher_server.json veya config.json."""
    path = path or RUNTIME_SERVER_PATH
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return {**SERVER_DEFAULTS, **raw}
        except (json.JSONDecodeError, OSError):
            pass
    if CONFIG_PATH.is_file():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            return merge_server_settings(raw)
        except (json.JSONDecodeError, OSError):
            pass
    if CLIENT_CONFIG_PATH.is_file():
        try:
            raw = json.loads(CLIENT_CONFIG_PATH.read_text(encoding="utf-8"))
            return merge_server_settings(raw)
        except (json.JSONDecodeError, OSError):
            pass
    return dict(SERVER_DEFAULTS)
