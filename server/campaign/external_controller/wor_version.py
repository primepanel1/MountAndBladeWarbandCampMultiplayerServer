"""The release this copy is, and whether it can play with another one.

Raise VERSION with every release. A client and a server fit together when the
first two numbers are the same: raise the second one whenever the modules, the
link or the rules between them change, the third one for everything else.
"""
from __future__ import annotations

VERSION = "0.11.0"
RELEASES_URL = "https://github.com/smmpanelscripts1/MountAndBladeWarbandCampMultiplayerServer/releases/latest"


def _pair(version: str) -> tuple:
    try:
        major, minor = str(version).split(".")[:2]
        return int(major), int(minor)
    except ValueError:
        return 0, 0            # from before there were versions


def misfit(client: str, server: str = VERSION) -> str:
    """"" when they fit, else which side is too old: old_client, old_server."""
    a, b = _pair(client), _pair(server)
    return "" if a == b else "old_client" if a < b else "old_server"
