"""The server's own PostgreSQL: nobody has to install or start one.

ensure() makes the database on the first start, starts it when it is not
running and tells how to connect. It listens on 127.0.0.1 only and wants the
password in secrets/database.key. It stops by itself when nobody has used it
for a few seconds, so closing the server's window is enough.

    py -3 pg_server.py stop      stop it now
"""
from __future__ import annotations

import contextlib
import getpass
import hashlib
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import psycopg
from psycopg import conninfo
from psycopg.rows import tuple_row

HERE = Path(__file__).resolve().parent
CAMPAIGN = HERE.parent
ROOT = CAMPAIGN.parent.parent
DATA = CAMPAIGN / "pgdata"
PORT = 27105                    # the first choice; a second server on this PC takes any free one
IDLE_SEC = 10
START_SEC = 60
WATCHER = "wor-watcher"
USER = DATABASE = "wor"
EXE = ".exe" if os.name == "nt" else ""
HIDDEN = {"creationflags": 0x08000000} if os.name == "nt" else {"start_new_session": True}
SETTINGS = """
# --- War Of Realms ---
listen_addresses = '127.0.0.1'
unix_socket_directories = ''
max_connections = 40
shared_buffers = 64MB
min_wal_size = 80MB
max_wal_size = 256MB
log_checkpoints = off
logging_collector = on
log_filename = 'postgresql-%a.log'
log_truncate_on_rotation = on
log_rotation_age = 1d
log_rotation_size = 0
"""


class DatabaseError(RuntimeError):
    """The database could not be started; the text says what to do."""


def program(name: str) -> str:
    places = [os.environ.get("WOR_PGSQL"), ROOT / "engine" / "pgsql" / "bin", os.environ.get("PGBIN")]
    for folder in places:
        if folder and (Path(folder) / (name + EXE)).is_file():
            return str(plain(Path(folder).parent) / Path(folder).name / (name + EXE))
    found = shutil.which(name)
    if not found:
        raise DatabaseError("PostgreSQL is missing (engine/pgsql). Get it with: py -3 tools/get_postgres.py")
    return found


def _short(folder: Path) -> Path:
    import ctypes

    name = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(folder), name, len(name))
    return Path(name.value) if 0 < n < len(name) else folder


def plain(folder: Path) -> Path:
    """The same folder by a name without letters like \u015f: PostgreSQL's programs
    only understand those of this Windows' own language, and not all of them."""
    if os.name != "nt" or str(folder).isascii():
        return folder
    import _winapi

    short = _short(folder)
    if str(short).isascii():
        return short
    # This disk has no short names: a link to it.
    link = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "WarOfRealms" / (
        "pgsql-" + hashlib.sha256(str(folder).encode("utf-8")).hexdigest()[:16])
    if not link.exists():
        link.parent.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):          # one that leads nowhere any more
            os.rmdir(link)
        _winapi.CreateJunction(str(folder), str(link))
    if not os.path.samefile(link, folder):
        raise DatabaseError("%s leads somewhere else: delete it" % link)
    return link


def _arg(path: Path) -> str:
    """A file or folder of ours, as PostgreSQL's programs can be told."""
    return str(plain(path.parent) / path.name)


def _call(args: list, log: Path) -> int:
    """No pipes: the database would inherit them and the call never end."""
    with log.open("ab") as out:
        return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=out, stderr=out, **HIDDEN).returncode


def _tail(log: Path) -> str:
    try:
        return "\n".join(log.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-8:])
    except OSError:
        return ""


@contextlib.contextmanager
def _alone(data: Path):
    """One program at a time makes, starts or stops it."""
    data.parent.mkdir(parents=True, exist_ok=True)
    with open(data.with_name(data.name + ".lock"), "a+b") as f:
        end = time.monotonic() + 2 * START_SEC
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > end:
                    raise DatabaseError("another program has been starting the database for too long") from None
                time.sleep(0.1)
        yield                   # closing the file, or the end of the program, lets go


def _create(data: Path, key: Path, settings: str) -> None:
    from wor_tls import write_secret

    if not key.is_file():
        write_secret(key, secrets.token_urlsafe(32).encode("ascii"))
    new, log = data.with_name(data.name + ".new"), data.with_name(data.name + ".log")
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    if os.name == "nt":         # PostgreSQL gives up elevated rights: the user needs his own here
        subprocess.run(["icacls", str(new), "/grant", getpass.getuser() + ":(OI)(CI)F"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **HIDDEN)
    if _call([program("initdb"), "-D", _arg(new), "-U", USER, "-E", "UTF8", "--locale=C", "-A", "scram-sha-256",
              "--pwfile", _arg(key), "--no-instructions"], log):
        raise DatabaseError("the database could not be made:\n" + _tail(log))
    with (new / "postgresql.conf").open("a", encoding="utf-8") as f:
        f.write(SETTINGS + settings)
    new.replace(data)


def _url(data: Path, key: Path, name: str = DATABASE) -> str:
    """How to reach the running one: PostgreSQL writes its port into this file."""
    port = (data / "postmaster.pid").read_text(encoding="utf-8", errors="replace").splitlines()[3]
    return conninfo.make_conninfo("", host="127.0.0.1", port=int(port), user=USER, dbname=name, sslmode="disable",
                                  password=key.read_text(encoding="ascii").strip(), connect_timeout=5)


def _running(data: Path, key: Path) -> str:
    try:
        url = _url(data, key, "postgres")
        psycopg.connect(url).close()
        return url
    except (OSError, IndexError, ValueError, psycopg.OperationalError):
        return ""


def _free_port() -> int:
    for port in (PORT, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                pass
    raise DatabaseError("no free port")


def _start(data: Path, key: Path) -> str:
    log = data.with_name(data.name + ".log")
    made = (data / "PG_VERSION").read_text(encoding="ascii").strip()
    have = re.search(r"(\d+)\.", subprocess.run([program("postgres"), "--version"], capture_output=True, text=True,
                                                stdin=subprocess.DEVNULL, **HIDDEN).stdout)
    if not have or have.group(1) != made:
        raise DatabaseError("%s was made by PostgreSQL %s, but engine/pgsql is %s" % (
            data, made, have.group(1) if have else "broken"))
    for _ in range(3):          # somebody may take the port in between
        log.write_bytes(b"")
        rc = _call([program("pg_ctl"), "start", "-w", "-t", str(START_SEC), "-D", _arg(data),
                    "-o", "-p %d" % _free_port()], log)
        url = "" if rc else _running(data, key)
        if url:
            return url
    raise DatabaseError("the database did not start:\n" + _tail(log))


def ensure(data: Path = DATA, key: Path = CAMPAIGN / "secrets" / "database.key", settings: str = "",
           idle: float = IDLE_SEC) -> str:
    """A running database: how to connect to it."""
    with _alone(data):
        if not (data / "PG_VERSION").is_file():
            _create(data, key, settings)
        elif not key.is_file():
            raise DatabaseError("%s is missing: without it nobody gets into the database" % key)
        # Each step for itself: whoever did the one before may have been closed right after it.
        with psycopg.connect(_running(data, key) or _start(data, key), autocommit=True) as db:
            if not db.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DATABASE,)).fetchone():
                db.execute("CREATE DATABASE " + DATABASE)
            if not db.execute("SELECT 1 FROM pg_stat_activity WHERE application_name=%s", (WATCHER,)).fetchone():
                _python("watch", str(data), str(key), str(idle)).wait()
        return _url(data, key)


def _python(*args: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, str(Path(__file__).resolve()), *args], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=str(HERE), **HIDDEN)


def users(db) -> int:
    """Who else is connected, on any database of it."""
    return db.cursor(row_factory=tuple_row).execute("SELECT count(*) FROM pg_stat_activity WHERE backend_type='client backend'"
                      " AND pid<>pg_backend_pid() AND application_name<>%s", (WATCHER,)).fetchone()[0]


def stop(data: Path = DATA) -> bool:
    if not (data / "postmaster.pid").is_file():
        return True
    return _call([program("pg_ctl"), "stop", "-m", "fast", "-w", "-D", _arg(data)],
                 data.with_name(data.name + ".log")) == 0


def watch(data: Path, key: Path, idle: float) -> None:
    last = time.monotonic()
    with psycopg.connect(_url(data, key, "postgres"), autocommit=True, application_name=WATCHER) as db:
        while True:
            if users(db):
                last = time.monotonic()
            elif time.monotonic() - last > idle:
                with _alone(data):          # nobody may start to use it now
                    if not users(db):
                        stop(data)
                        return
            time.sleep(min(1.0, idle / 4))


# ---- copies for the owner ----
def _tool(name: str, url: str, *args: str, **files) -> None:
    """files: stdin or stdout, opened here, whatever their names are.
    The password goes through the environment: a command line can be read by others."""
    parts = conninfo.conninfo_to_dict(url)
    env = dict(os.environ, PGPASSWORD=str(parts.pop("password", "") or ""))
    run = subprocess.run([program(name), "-d", conninfo.make_conninfo("", **parts), *args], env=env,
                         stderr=subprocess.PIPE, **{"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, **files}, **HIDDEN)
    if run.returncode:
        raise DatabaseError("%s: %s" % (name, run.stderr.decode("utf-8", errors="replace").strip()))


def backup(url: str, file: Path) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_name(file.name + ".part")
    with part.open("wb") as out:
        _tool("pg_dump", url, "-Fc", stdout=out)
    part.replace(file)


def restore(url: str, file: Path) -> None:
    """All of it or nothing."""
    with file.open("rb") as copy:
        _tool("pg_restore", url, "--clean", "--if-exists", "--no-owner", "--single-transaction", stdin=copy)


if __name__ == "__main__":
    if sys.argv[1:2] == ["watch"]:          # a child of nobody: it outlives a server that is killed with its children
        _python("watching", *sys.argv[2:])
    elif sys.argv[1:2] == ["watching"]:
        with contextlib.suppress(psycopg.OperationalError, OSError):      # stopped by somebody else
            watch(Path(sys.argv[2]), Path(sys.argv[3]), float(sys.argv[4]))
    elif sys.argv[1:] == ["stop"]:
        raise SystemExit(0 if stop() else 1)
    else:
        print(__doc__)
