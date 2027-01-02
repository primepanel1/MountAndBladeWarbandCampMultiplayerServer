"""The server's own PostgreSQL: made, started and stopped by itself, taken over from SQLite, saved and put back."""
import shutil
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import psycopg
import pytest
from conftest import CTRL, DEV, PASSWORD
from fake_player import wait_for

import accounts
import pg_server
import store

# As version 0.10 made it.
OLD_SCHEMA = """
CREATE TABLE accounts(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE,
  salt BLOB NOT NULL, hash BLOB NOT NULL, slot INTEGER NOT NULL UNIQUE,
  created REAL NOT NULL, last_login REAL, banned TEXT, kicked_at REAL NOT NULL DEFAULT 0);
CREATE TABLE invites(code_hash TEXT PRIMARY KEY, created REAL NOT NULL, used_by TEXT, used_at REAL);
CREATE TABLE sessions(
  token_hash TEXT PRIMARY KEY, account INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  created REAL NOT NULL, expires REAL NOT NULL);
CREATE TABLE players(slot INTEGER PRIMARY KEY, state TEXT NOT NULL, saved REAL NOT NULL);
CREATE TABLE quests(slot INTEGER PRIMARY KEY, state TEXT NOT NULL, saved REAL NOT NULL);
CREATE TABLE world(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE trades(
  id INTEGER PRIMARY KEY, at REAL NOT NULL, a INTEGER NOT NULL, b INTEGER NOT NULL,
  a_gave TEXT NOT NULL, b_gave TEXT NOT NULL);
CREATE TABLE alliances(
  a INTEGER NOT NULL, b INTEGER NOT NULL, state TEXT NOT NULL, who INTEGER NOT NULL, hour INTEGER NOT NULL,
  PRIMARY KEY(a, b));
CREATE TABLE audit(id INTEGER PRIMARY KEY, at REAL NOT NULL, slot INTEGER, kind TEXT NOT NULL, detail TEXT NOT NULL);
"""


@pytest.fixture
def cheap(monkeypatch):
    monkeypatch.setitem(store.SCRYPT, "n", 16)


@pytest.fixture
def db(database, cheap):
    s = store.Store(database)
    yield s
    s.close()


@pytest.fixture
def campaign(tmp_path, monkeypatch, cheap):
    """A server's folder; a blank in its name, as in Program Files."""
    folder = tmp_path / "my server" / "campaign"
    (folder / "secrets").mkdir(parents=True)
    monkeypatch.delenv("WOR_DB", raising=False)
    monkeypatch.setattr(store, "PHASE7_ROOT", folder)
    real = pg_server.ensure
    monkeypatch.setattr(pg_server, "ensure", lambda: real(folder / "pgdata", folder / "secrets" / "database.key", idle=2))
    yield folder
    assert pg_server.stop(folder / "pgdata")


def old_database(path, db):
    """The rows of db in an SQLite file of version 0.10."""
    with sqlite3.connect(path) as old:
        old.executescript(OLD_SCHEMA)
        for table, rows in db.rows().items():
            for row in rows:
                row.pop("member", None)         # newer than that
                old.execute("INSERT INTO %s VALUES(%s)" % (table, ",".join("?" * len(row))), list(row.values()))
    old.close()


def used(db):
    token = db.new_session(db.register("Çağrı", PASSWORD, db.new_invite())["id"])
    db.register("Boris", PASSWORD, db.new_invite())
    db.new_invite()
    db.save_player(0, "0|0|100|11:20:0")
    db.save_quests(0, "q3,1")
    db.save_world({"world_hours": 77, "table_NP": "lord|ı"})
    db.swap(0, 1, "gold", "horse", lambda n: {0: "a%d" % n, 1: "b%d" % n})
    db.set_alliance(0, 1, "allied", 0, 5)
    db.ban("Boris", "cheating")
    db.note(0, "reject", "too much gold")
    return token


def test_it_starts_alone_takes_the_old_one_over_saves_puts_back_and_stops(campaign, db, capsys, monkeypatch):
    token = used(db)
    old_database(campaign / "wor.db", db)
    before = (campaign / "wor.db").read_bytes()

    own = store.Store()
    assert own.rows() == db.rows() and "taken over" in capsys.readouterr().out
    assert own.check_session(token)["name"] == "Çağrı" and own.check_password("çağrı", PASSWORD)
    assert own.register("Clara", PASSWORD, own.new_invite())["id"] == 3        # the numbers go on
    own.note(1, "reject", "again")
    # Only this PC, and not without the password.
    port, key = own._db.info.port, (campaign / "secrets" / "database.key").read_text()
    assert own._one("SHOW listen_addresses") == {"listen_addresses": "127.0.0.1"} and len(key) > 30
    for wrong in ("", "wor", key + "x"):
        with pytest.raises(psycopg.OperationalError):
            psycopg.connect(host="127.0.0.1", port=port, user="wor", dbname="wor", password=wrong)

    # A second program (accounts.bat) while the server runs: it may save, not put back.
    monkeypatch.setattr(accounts, "BACKUPS", campaign / "backups")
    second = store.Store()
    assert "saved" in accounts.run(second, "backup")
    file, = (campaign / "backups").glob("wor-*.dump")
    assert key.encode() not in file.read_bytes()
    with pytest.raises(pg_server.DatabaseError):
        accounts.run(second, "restore", str(file))
    second.close()

    # The database goes down under the server: the next call finds it again.
    saved = own.rows()
    assert pg_server.stop(campaign / "pgdata")
    own.save_player(5, "after")
    assert own.load_players()[5] == "after"
    accounts.run(own, "restore", str(file))
    assert own.rows() == saved
    assert len(list((campaign / "backups").glob("before-restore-*.dump"))) == 1

    own.close()
    wait_for(lambda: not (campaign / "pgdata" / "postmaster.pid").exists(), timeout=20, what="it stops when nobody uses it")
    again = store.Store()               # and does not take the old one over again
    assert again.rows() == saved and (campaign / "wor.db").read_bytes() == before
    again.close()


def test_it_stops_after_a_server_that_was_killed(campaign):
    code = ("import sys, time; sys.path.insert(0, sys.argv[1]); import psycopg, pg_server; from pathlib import Path;"
            "c = psycopg.connect(pg_server.ensure(Path(sys.argv[2]), Path(sys.argv[3]), idle=2));"
            "print('up', flush=True); time.sleep(60)")
    server = subprocess.Popen([sys.executable, "-c", code, str(CTRL), str(campaign / "pgdata"),
                               str(campaign / "secrets" / "database.key")], stdout=subprocess.PIPE)
    assert server.stdout.readline().strip() == b"up"
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(server.pid)], capture_output=True)
    server.wait(10)         # taskkill also complains when a child of it was just gone by itself
    server.stdout.close()
    wait_for(lambda: not (campaign / "pgdata" / "postmaster.pid").exists(), timeout=20, what="the database to stop")


def test_a_first_start_that_was_broken_off(campaign):
    data, key = campaign / "pgdata", campaign / "secrets" / "database.key"
    (campaign / "pgdata.new").mkdir()
    (campaign / "pgdata.new" / "half").write_text("x")
    pg_server._create(data, key, "")
    pg_server._start(data, key)                 # closed here: no database in it, nobody to stop it
    db = store.Store()
    db.save_world({"a": 1})
    db.close()
    wait_for(lambda: not (data / "postmaster.pid").exists(), timeout=20, what="the database to stop")


@pytest.mark.parametrize("short_names", [True, False])
def test_a_folder_with_letters_windows_does_not_know(tmp_path, monkeypatch, short_names):
    home = tmp_path / "Oyunlar\u0131m \u0418\u0433\u0440\u044b" / "pgsql"     # no code page has both
    shutil.copytree(Path(pg_server.program("postgres")).parent.parent, home)
    monkeypatch.setenv("WOR_PGSQL", str(home / "bin"))
    monkeypatch.setenv("ProgramData", str(tmp_path / "ProgramData"))
    if not short_names:
        monkeypatch.setattr(pg_server, "_short", lambda p: p)
    assert pg_server.program("postgres").isascii()
    data = home.parent / "campaign" / "pgdata"
    url = pg_server.ensure(data, data.parent / "secrets" / "database.key", idle=2)
    db = store.Store(url)
    db.save_world({"a": "\u0131"})
    copy = home.parent / "backup \u0131\u0418.dump"
    pg_server.backup(url, copy)
    db.save_world({"a": "b"})
    pg_server.restore(url, copy)
    assert db.load_world() == {"a": "\u0131"}
    db.close()
    assert pg_server.stop(data)

    def gone():             # its last process lets go of the files a moment after pg_ctl says it has stopped
        shutil.rmtree(home, ignore_errors=True)
        return not home.exists()
    wait_for(gone, timeout=30, what="the files of PostgreSQL to be free")


def test_an_old_database_that_cannot_be_read_changes_nothing(db, tmp_path):
    (tmp_path / "wor.db").write_bytes(b"not a database, " * 100)
    with pytest.raises(sqlite3.DatabaseError):
        db.take_over(tmp_path / "wor.db")
    assert db.empty()


def test_another_postgresql_can_be_chosen(database, tmp_path, monkeypatch):
    monkeypatch.delenv("WOR_DB", raising=False)
    monkeypatch.setattr(store, "PHASE7_ROOT", tmp_path)
    monkeypatch.setattr(pg_server, "ensure", lambda: pytest.fail("the own one is not needed"))
    (tmp_path / "secrets").mkdir()
    (tmp_path / "secrets" / "database_url.txt").write_text(database + "\n", encoding="utf-8")
    db = store.Store()
    db.save_world({"a": 1})
    db.close()
    monkeypatch.setenv("WOR_DB", database)
    db = store.Store()
    assert db.load_world() == {"a": "1"}
    db.close()


def test_what_fails_in_the_middle_leaves_nothing(db):
    def broken(number):
        db.save_player(0, "half")
        raise ValueError

    with pytest.raises(ValueError):
        db.swap(0, 1, "x", "y", broken)
    assert db.load_players() == {} and db.rows()["trades"] == []
    db.save_player(0, "fine")
    assert db.load_players() == {0: "fine"}


def test_zero_characters_do_not_stop_a_report(db):
    db.save_player(0, "a\0b")
    db.note(0, "re\0ject", "\0")
    assert db.load_players() == {0: "ab"} and db.account("An\0na") is None


def test_two_programs_cannot_give_one_place_twice(database, db):
    """accounts.bat and the server, or two logins: each gets a place of its own."""
    codes = [db.new_invite() for _ in range(8)]
    stores = [store.Store(database) for _ in codes]
    failed = []

    def join(n):
        try:
            stores[n].register("Player %d" % n, PASSWORD, codes[n])
        except Exception as exc:  # noqa: BLE001
            failed.append(exc)

    threads = [threading.Thread(target=join, args=(n,)) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    [s.close() for s in stores]
    assert not failed and [a["slot"] for a in db.accounts()] == list(range(8))


def test_only_the_tested_postgresql_is_unpacked(tmp_path, monkeypatch):
    sys.path.append(str(DEV / "tools"))
    import get_postgres

    (tmp_path / "other.zip").write_bytes(b"PK")
    with pytest.raises(SystemExit):
        get_postgres.unpack(tmp_path / "other.zip", tmp_path / "pgsql")
    assert not (tmp_path / "pgsql").exists()
    keep = get_postgres.KEEP.fullmatch
    assert keep("pgsql/bin/postgres.exe") and keep("pgsql/share/timezone/Europe/Istanbul")
    assert not keep("pgsql/pgAdmin 4/runtime/pgAdmin4.exe") and not keep("pgsql/bin/stackbuilder.exe")
