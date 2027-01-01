"""One account for several servers: the main one's list, and its tickets."""
import json
import threading
import time

import pytest
from conftest import PASSWORD, free_port
from fake_player import log_in

import accounts
import controller
import link_server
import realm
import store
import wor_tls


def said(answer: str) -> dict:
    assert answer.startswith("WELCOME|"), answer
    return json.loads(answer.split("|", 1)[1])


def denied(answer: str) -> str:
    assert answer.startswith("DENIED|"), answer
    return answer.split("|")[1]


@pytest.fixture
def two(server, tmp_path, database, monkeypatch):
    """The main server (conftest's), and the gate of another one with its own accounts."""
    import psycopg
    from psycopg import conninfo

    main, other = realm.Realm(tmp_path / "main", "Calradia 1"), realm.Realm(tmp_path / "other")
    server.gate.servers = main
    with psycopg.connect(database, autocommit=True) as db:
        db.execute("CREATE SCHEMA other_server")
    db = store.Store(conninfo.make_conninfo(database, options="-csearch_path=other_server"))
    main.add(other.card(wor_tls.certificate_fingerprint(server.secrets)), "other.example.com", "Calradia 2")
    hub = link_server.LinkHub(controller.WorldState(), controller.log_ok, controller.log_err, db, players_simulate=True)
    stop, port = threading.Event(), free_port()
    link_server.start_link_server(hub, port, stop, wor_tls.server_context(server.secrets),
                                  link_server.Gate(db, "other", controller.log_ok, other))
    yield server, main, other, db, hub, port
    stop.set()
    db.close()
    with psycopg.connect(database, autocommit=True) as c:
        c.execute("DROP SCHEMA other_server CASCADE")


def test_a_player_goes_from_the_list_to_another_server(two):
    server, main, _other, db, hub, port = two
    me = said(log_in(server.link_port, mode="login", purpose="account", name="Anna", password=PASSWORD))
    assert [s["name"] for s in me["servers"]] == ["Calradia 1", "Calradia 2"] and me["plays"] is True
    assert "key" not in me["servers"][1] and me["servers"][1]["mark"] == wor_tls.certificate_fingerprint(server.secrets)
    there = me["servers"][1]["id"]
    got = said(log_in(server.link_port, mode="session", purpose="ticket", token=me["token"], server=there))
    who = said(log_in(port, mode="ticket", ticket=got["ticket"]))
    assert who["name"] == "Anna" and who["slot"] == 0 and who["fresh"] is True
    hub.player_state[0] = "1|2|77|"
    assert said(log_in(port, mode="session", token=who["token"]))["state"] == "1|2|77|"
    # his character here is not the one of the main server, and the next ticket finds him again
    assert not server.hub.player_state.get(0)
    again = said(log_in(server.link_port, mode="session", purpose="ticket", token=me["token"], server=there))["ticket"]
    assert said(log_in(port, mode="ticket", ticket=again))["slot"] == 0 and len(db.accounts()) == 1
    assert denied(log_in(port, mode="ticket", ticket=again)) == "ticket"          # only once
    # nobody gets in with the name alone
    for guess in ("", PASSWORD):
        assert denied(log_in(port, mode="login", name="Anna", password=guess)) == "wrong"


def test_an_account_needs_no_place_in_the_main_servers_world(two):
    server, _main, _other, _db, _hub, _port = two
    code = server.db.new_invite()
    me = said(log_in(server.link_port, mode="register", purpose="account", name="Clara", password=PASSWORD, invite=code))
    assert me["slot"] == -1 and me["plays"] is False and server.db.account("Clara")["slot"] is None
    assert "state" not in me and "Clara" in accounts.run(server.db, "list")
    assert said(log_in(server.link_port, mode="session", token=me["token"]))["slot"] == 2      # he plays there after all
    assert server.db.account("Clara")["slot"] == 2


def test_a_full_server_takes_nobody_else(two, monkeypatch):
    server, main, _other, _db, _hub, port = two
    monkeypatch.setattr(store, "PLAYER_SLOTS", (0, 1))
    me = said(log_in(server.link_port, mode="register", purpose="account", name="Clara", password=PASSWORD,
                     invite=server.db.new_invite()))
    assert denied(log_in(server.link_port, mode="session", token=me["token"])) == "full"
    for n in (11, 12):
        said(log_in(port, mode="ticket", ticket=main.ticket(main.listed()[1]["id"], n, "Player %d" % n)))
    assert denied(log_in(port, mode="ticket", ticket=main.ticket(main.listed()[1]["id"], 13, "Player 13"))) == "full"


def test_tickets_that_are_not_good(two, tmp_path, monkeypatch):
    server, main, other, db, _hub, port = two
    there = main.listed()[1]["id"]
    good = main.ticket(there, 5, "Anna")
    body, seal = good.split(".")
    stranger = realm.Realm(tmp_path / "stranger")
    stranger.add(realm.Realm(tmp_path / "third").card("0" * 64), "third.example.com", "x")
    bad = ["", ".", body, body + ".", body + "." + seal[:-2], body[:-2] + "." + seal, "x" * 3000, "\u0131." + seal,
           stranger.ticket(stranger.listed()[1]["id"], 5, "Anna")]
    with monkeypatch.context() as m:
        m.setattr(time, "time", lambda now=time.time: now() - 600)
        bad.append(main.ticket(there, 5, "Anna"))
    for ticket in bad:
        with pytest.raises(store.Denied):
            other.read(ticket)
    assert denied(log_in(port, mode="ticket", ticket=stranger.ticket(stranger.listed()[1]["id"], 5, "Anna"))) == "ticket"
    assert db.accounts() == [] and other.read(good) == (5, "Anna")
    # a server nobody has made a card for takes none at all
    assert denied(log_in(server.link_port, mode="ticket", ticket=good)) == "ticket"
    with pytest.raises(store.Denied):
        main.ticket("main", 5, "Anna")


def test_a_ban_counts_where_it_was_made(two):
    server, main, _other, db, _hub, port = two
    there = main.listed()[1]["id"]
    said(log_in(port, mode="ticket", ticket=main.ticket(there, 1, "Anna")))
    db.ban("Anna", "cheating")
    assert denied(log_in(port, mode="ticket", ticket=main.ticket(there, 1, "Anna"))) == "banned"
    assert log_in(server.link_port, mode="session", token=server.tokens[0]).startswith("WELCOME")
    server.db.ban("Boris", "x")
    assert denied(log_in(server.link_port, mode="session", purpose="ticket", token=server.tokens[1], server=there)) == "session"


def test_a_name_that_belongs_to_somebody_there(two):
    _server, main, _other, db, _hub, port = two
    db.register("anna", PASSWORD, db.new_invite())
    assert denied(log_in(port, mode="ticket", ticket=main.ticket(main.listed()[1]["id"], 1, "Anna"))) == "name_here"


def test_one_who_came_with_a_ticket_is_not_sent_on(two):
    server, main, other, _db, _hub, port = two
    other.add(realm.Realm(other.folder.parent / "third").card("0" * 64), "third.example.com", "x")
    who = said(log_in(port, mode="ticket", ticket=main.ticket(main.listed()[1]["id"], 1, "Anna")))
    assert denied(log_in(port, mode="session", purpose="ticket", token=who["token"], server=other.listed()[1]["id"])) == "bad_request"


def test_anybody_may_ask_how_full_it_is(server):
    server.join(0)
    got = said(log_in(server.link_port, mode="info", version="0.0.1"))
    assert got == {"players": 1, "max": 32, "version": link_server.VERSION}


def test_the_owner_keeps_the_list(database, tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "SECRETS_DIR", tmp_path / "main")
    db = store.Store(database)
    card = realm.Realm(tmp_path / "far").card("ab" * 32)
    assert realm.Realm(tmp_path / "far").card("ab" * 32) == card
    assert "play.example.com:28000" in accounts.run(db, "add-server", card, "play.example.com:28000 My big server")
    assert "My big server" in accounts.run(db, "servers") and card.split(".")[1] not in accounts.run(db, "servers")
    accounts.run(db, "add-server", card, "new.example.com Moved")            # the same server at a new address
    assert [s["name"] for s in realm.Realm(tmp_path / "main").listed()] == ["War Of Realms", "Moved"]
    for wrong in (("nonsense", "a.b x"), (card, ""), (card, "http://x/ x"), ("zz." + card.split(".")[1], "a.b x")):
        with pytest.raises(SystemExit):
            accounts.run(db, "add-server", *wrong)
    with pytest.raises(SystemExit):
        accounts.run(db, "remove-server", "nobody.example.com")
    assert "Moved" not in accounts.run(db, "remove-server", "new.example.com")
    db.close()


def test_a_database_from_before_there_were_members(database):
    import psycopg

    with psycopg.connect(database, autocommit=True) as db:
        db.execute("CREATE TABLE accounts(id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY, name TEXT NOT NULL,"
                   " name_key TEXT NOT NULL UNIQUE, salt BYTEA NOT NULL, hash BYTEA NOT NULL, slot INTEGER NOT NULL UNIQUE,"
                   " created DOUBLE PRECISION NOT NULL, last_login DOUBLE PRECISION, banned TEXT,"
                   " kicked_at DOUBLE PRECISION NOT NULL DEFAULT 0)")
        db.execute("INSERT INTO accounts(name, name_key, salt, hash, slot, created) VALUES('Old','old','','',0,1)")
    for _ in range(2):
        s = store.Store(database)
        assert s.account("Old")["slot"] == 0 and s.account("Old")["member"] is None
        s.close()


def test_the_launcher_goes_to_the_other_server(two, tmp_path, monkeypatch):
    """The client's side of it: no address, no code to compare, no second password."""
    import server_access as sa

    server, main, other, _db, hub, port = two
    for name in ("KNOWN_SERVERS", "SESSION_FILE", "MAIN_FILE"):
        monkeypatch.setattr(sa, name, tmp_path / (name.lower() + ".json"))
    monkeypatch.setattr(sa, "CONFIGS", (tmp_path / "launcher_server.json",))
    monkeypatch.setattr(sa, "_account_key", "")
    monkeypatch.setenv(sa.ENV_TOKEN, "")
    main.add(other.card(wor_tls.certificate_fingerprint(server.secrets)), "127.0.0.1:%d" % (port - 1), "Calradia 2")
    sa.trust_server("127.0.0.1", server.link_port, wor_tls.certificate_fingerprint(server.secrets))
    sa.account_login("127.0.0.1", server.link_port, "Anna", PASSWORD)
    here, there = sa.account()["servers"]
    hub.player_state[0] = "1|2|77|"
    assert sa.server_info(there)["max"] == 32
    assert sa.enter_server(there)["state"] == "1|2|77|"
    kept = json.loads((tmp_path / "launcher_server.json").read_text())
    assert (kept["controller_host"], kept["controller_port"]) == ("127.0.0.1", port - 1)     # the game goes there
    assert sa.main_address() == ("127.0.0.1", server.link_port)                             # the account stays here
    first = sa.session_token()
    assert sa.enter_server(here)["fresh"] is True and sa.session_token() != first
    sa.forget_account()
    with pytest.raises(sa.LoginError):
        sa.account()
    # another machine at the address on the list is not that server
    monkeypatch.setattr(sa, "_account_key", server.tokens[0])
    with pytest.raises(sa.LoginError) as no:
        sa.enter_server(dict(there, mark="ab" * 32))
    assert no.value.code == "changed"
