#!/usr/bin/env python3
"""The server owner's tool for players and their accounts.

    accounts.bat list                    accounts, who is banned
    accounts.bat invite                  a new invite code for one player
    accounts.bat code                    this server's code, for a player whose
                                         game asks whether it is the right one
    accounts.bat kick NAME               end his connection; he must log in again
    accounts.bat ban NAME [REASON]       and unban NAME
    accounts.bat password NAME           a new password for a player who forgot his
    accounts.bat remove NAME             delete the account; the character stays
    accounts.bat audit                   what the server refused or found odd

Several servers, one account (realm.py). One of them is the main server: players
log in there and pick a server from its list.
    accounts.bat card                    on a server that joins: its card, a secret
    accounts.bat add-server CARD ADDRESS NAME
                                         on the main server: put it on the list
    accounts.bat servers                 the list; remove-server ADDRESS

Works while the server runs; a kick or ban takes about two seconds.
"""
from __future__ import annotations

import argparse
import secrets
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import realm  # noqa: E402
import wor_tls  # noqa: E402
from protocol import PLAYER_SLOTS, letter  # noqa: E402
from pg_server import DatabaseError  # noqa: E402
from store import Store  # noqa: E402

SECRETS_DIR = HERE.parent / "secrets"
BACKUPS = HERE.parent / "backups"


def when(t) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else "never"


def run(db: Store, command: str, name: str = "", reason: str = "") -> str:
    if command == "list":
        rows = ["character %s  %-24s last login %s%s" % (
            letter(a["slot"]).upper() if a["slot"] is not None else "-", a["name"], when(a["last_login"]),
            "  BANNED: %s" % (a["banned"] or "-") if a["banned"] is not None else "") for a in db.accounts()]
        return "\n".join(rows + ["%d unused invite code(s)" % db.open_invites()])
    if command == "invite":
        wor_tls.ensure_certificate(SECRETS_DIR)
        return db.new_invite(wor_tls.short_fingerprint(wor_tls.certificate_fingerprint(SECRETS_DIR)))
    if command == "code":
        wor_tls.ensure_certificate(SECRETS_DIR)
        return wor_tls.server_code(wor_tls.certificate_fingerprint(SECRETS_DIR))
    if command == "card":
        wor_tls.ensure_certificate(SECRETS_DIR)
        return realm.Realm(SECRETS_DIR).card(wor_tls.certificate_fingerprint(SECRETS_DIR))
    if command in ("servers", "add-server", "remove-server"):
        servers = realm.Realm(SECRETS_DIR)
        if command == "add-server":
            try:
                servers.add(name, *(reason.split(" ", 1) + [""])[:2])
            except ValueError as exc:
                raise SystemExit(str(exc)) from None
        elif command == "remove-server" and not servers.remove(name):
            raise SystemExit("no server at %r" % name)
        return "\n".join("%-28s %s" % (s["address"] or "(this one)", s["name"]) for s in servers.listed())
    if command == "backup":
        file = Path(name) if name else BACKUPS / time.strftime("wor-%Y%m%d-%H%M%S.dump")
        db.backup(file.resolve())
        return "saved: %s" % file.resolve()
    if command == "restore":
        if not Path(name).is_file():
            raise SystemExit("no such file: %r" % name)
        db.must_be_alone()
        kept = BACKUPS / time.strftime("before-restore-%Y%m%d-%H%M%S.dump")
        db.backup(kept)
        db.restore(Path(name).resolve())
        return "put back: %s\nwhat was there before: %s" % (name, kept)
    if command == "audit":
        return "\n".join("%s  %s  %-7s %s" % (when(r["at"]), letter(r["slot"]).upper() if r["slot"] in PLAYER_SLOTS else "-",
                                              r["kind"], r["detail"]) for r in reversed(db.notes())) or "nothing"
    if not db.account(name):
        raise SystemExit("no account %r" % name)
    if command == "password":
        password = secrets.token_urlsafe(9)
        db.set_password(name, password)
        return "new password for %s: %s" % (name, password)
    if command == "ban":
        db.ban(name, reason)
    else:
        {"kick": db.kick, "unban": db.unban, "remove": db.remove}[command](name)
    db.note(None, "owner", "%s %s %s" % (command, name, reason))
    return "done"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("list", "invite", "code", "kick", "ban", "unban", "password", "remove", "audit",
                                        "backup", "restore", "card", "servers", "add-server", "remove-server"))
    ap.add_argument("name", nargs="?", default="")
    ap.add_argument("reason", nargs="*")
    args = ap.parse_args()
    try:
        print(run(Store(), args.command, args.name, " ".join(args.reason)))
    except DatabaseError as exc:
        raise SystemExit(str(exc)) from None
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
