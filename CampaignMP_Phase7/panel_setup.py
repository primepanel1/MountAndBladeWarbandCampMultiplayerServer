"""python panel_setup.py: connects this server to a Pterodactyl panel.

Asks for the panel's address and an API key (panel, top right: your account,
API Credentials), tries them and keeps them in secrets/panel.json. The key is
not shown. Turn it on or off with "panel": true or false in config.json."""
from __future__ import annotations

import getpass
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "external_controller")]
import panel_api  # noqa: E402


def main() -> int:
    url = input("Panel address (http://...): ").strip().rstrip("/")
    key = getpass.getpass("API key (stays hidden while you paste it): ").strip()
    host = input("Address the players use for the game servers (empty: the panel's): ").strip()
    if not url.startswith(("http://", "https://")) or not key.startswith("ptlc_"):
        print("The address starts with http:// or https://, the key with ptlc_. Nothing was saved.")
        return 1
    try:
        servers = panel_api.Panel(url, key, host).servers()
    except (OSError, ValueError, KeyError) as exc:
        print("That did not work: %s. Nothing was saved." % exc)
        return 1
    from wor_tls import write_secret

    write_secret(panel_api.SETTINGS, json.dumps({"url": url, "key": key, "host": host}).encode("utf-8"))
    print("Saved. %d places and %d battle servers found." % (
        sum(s.kind == "location" for s in servers), sum(s.kind == "battle" for s in servers)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
