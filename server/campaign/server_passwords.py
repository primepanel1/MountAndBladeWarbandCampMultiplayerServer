"""Passwords for the game's own dedicated servers. None is written in the repo:
the config templates say __ADMIN_PASS__ and every start puts new ones in."""
from __future__ import annotations

import secrets
from pathlib import Path


def new_password() -> str:
    return secrets.token_hex(8)


def fill(text: str, join: str = "") -> str:
    """A server config with a new admin password and, if given, the password
    players need to join."""
    lines = [ln for ln in text.splitlines() if ln.split(" ", 1)[0] not in ("set_pass", "set_pass_admin")]
    head = ["set_pass_admin " + new_password()] + (["set_pass " + join] if join else [])
    return "\n".join(head + lines) + "\n"


def join_password(config: Path) -> str:
    """The join password a config file was written with, or ""."""
    try:
        text = config.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return next((ln.split(None, 1)[1].strip() for ln in text.splitlines() if ln.startswith("set_pass ")), "")
