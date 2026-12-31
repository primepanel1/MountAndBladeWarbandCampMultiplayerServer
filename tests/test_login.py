"""Accounts and the encrypted link: who gets in, and as whom."""
import json
import os
import socket
import ssl
import threading

import pytest
from conftest import HOST, NAMES, PASSWORD
from fake_player import log_in, open_link, read_line, wait_for

import accounts
import controller
import link_server
import store
import wor_tls


def denied(answer: str) -> str:
    assert answer.startswith("DENIED|"), answer
    return answer.split("|")[1]


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setitem(store.SCRYPT, "n", 16)
    s = store.Store(tmp_path / "accounts.db")
    yield s
    s.close()


def test_password_login_gives_a_session_that_works(server):
    who = json.loads(log_in(server.link_port, mode="login", name="ANNA", password=PASSWORD).split("|", 1)[1])
    assert who["slot"] == 0 and who["name"] == "Anna"
    again = log_in(server.link_port, mode="session", token=who["token"])
    assert json.loads(again.split("|", 1)[1])["slot"] == 0
    assert 0 not in server.hub._conns                  # purpose "login" does not join the game


@pytest.mark.parametrize("auth,code", [
    ({"mode": "login", "name": "Anna", "password": "wrong password"}, "wrong"),
    ({"mode": "login", "name": "Nobody", "password": PASSWORD}, "wrong"),
    ({"mode": "session", "token": "made-up"}, "session"),
    ({"mode": "session"}, "session"),
    ({"mode": "host", "key": "guess"}, "wrong"),
    ({"mode": "host", "key": "gu\u0131ss"}, "wrong"),
    ({"mode": "register", "name": "Clara", "password": PASSWORD, "invite": "AAAA-BBBB-CCCC-DDDD"}, "bad_invite"),
    ({"mode": "admin"}, "bad_request"),
    ({"mode": "login", "name": "Anna", "password": PASSWORD, "proto": 1}, "old_client"),
    ({"mode": "login", "name": "Anna", "password": PASSWORD, "version": ""}, "old_client"),
    ({"mode": "login", "name": "Anna", "password": PASSWORD, "version": "0.4.9"}, "old_client"),
    ({"mode": "login", "name": "Anna", "password": PASSWORD, "version": "999.0.0"}, "old_server"),
    ({"mode": "session", "token": "made-up", "version": "x" * 500}, "old_client"),
])
def test_refused_logins(server, auth, code):
    assert denied(log_in(server.link_port, purpose="game", **auth)) == code
    assert not server.hub._conns


@pytest.mark.parametrize("line", ["HELLO|0|1", "ST|1|1|1|1|0|0", "EV|e1|PSAVE|1|2|999999|", "RQ|1|GET|/warband/battle/status|",
                                  "AUTH|", "AUTH|[]", "AUTH|\"x\"", "GET /warband/link/status HTTP/1.1", "x" * 9000])
def test_nothing_works_before_the_login(server, line):
    s = open_link(server.link_port)
    try:
        s.sendall((line + "\nEV|e2|PSAVE|1|2|3|\n").encode())
        answer, rest = read_line(s)
    except ConnectionError:
        answer, rest = "", b""
    finally:
        s.close()
    assert answer == "" or answer.startswith("DENIED|")
    assert b"\n" not in rest and not server.hub._conns and server.hub.player_state == {}


def test_a_client_without_tls_gets_nothing(server):
    with socket.create_connection(("127.0.0.1", server.link_port), timeout=5) as s:
        s.sendall(b"HELLO|0|1\n" * 20)
        got = b""
        try:
            while chunk := s.recv(4096):
                got += chunk
        except ConnectionError:
            pass
    assert b"WELCOME" not in got and b"|" not in got and not server.hub._conns


def test_the_link_is_aes_256_over_tls_1_3(server):
    s = open_link(server.link_port)
    assert s.cipher()[:2] == ("TLS_AES_256_GCM_SHA384", "TLSv1.3")
    assert s.peer_fingerprint() == wor_tls.certificate_fingerprint(server.secrets)
    s.close()
    old = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    old.check_hostname, old.verify_mode, old.maximum_version = False, ssl.CERT_NONE, ssl.TLSVersion.TLSv1_2
    with socket.create_connection(("127.0.0.1", server.link_port), timeout=5) as raw, pytest.raises(OSError):
        old.wrap_socket(raw)


def test_guessing_passwords_is_stopped(server):
    for _ in range(link_server.TRY_LIMITS["ip+name"]):
        assert denied(log_in(server.link_port, mode="login", name="Anna", password="guess guess")) == "wrong"
    # also the right password now; the other player and running sessions are not affected
    assert denied(log_in(server.link_port, mode="login", name="anna", password=PASSWORD)) == "wait"
    assert log_in(server.link_port, mode="login", name="Boris", password=PASSWORD).startswith("WELCOME")
    assert log_in(server.link_port, mode="session", token=server.tokens[0]).startswith("WELCOME")


def test_logging_in_often_is_not_guessing(server):
    for _ in range(30):
        assert log_in(server.link_port, mode="session", token=server.tokens[0]).startswith("WELCOME")


def test_nobody_can_write_for_the_other_player(server):
    a = server.join(0)
    a.event("PSAVE", "1|2|3|")
    for path in ("/warband/stacks/1", "/warband/poll/1/1000005/1000006/7", "/warband/duel/1/1000001/1000001/0"):
        a.ask(path, b"stack=11,5", "POST" if "stacks" in path else "GET")
    wait_for(lambda: server.hub.player_state, what="the state")
    assert list(server.hub.player_state) == [0]
    cache = link_server.STATE_FILE.parent / "battle_cache"
    assert (cache / "party_stacks_a.txt").is_file() and not (cache / "party_stacks_b.txt").exists()


@pytest.mark.parametrize("command,why,answer", [("kick", "kicked", "session"), ("ban", "banned", "session"),
                                                ("remove", "removed", "session"), ("password", "kicked", "session")])
def test_the_owner_puts_a_player_out(server, monkeypatch, command, why, answer):
    monkeypatch.setattr(link_server, "SHUT_OUT_CHECK_SEC", 0.1)
    a, b = server.join(0), server.join(1)
    accounts.run(server.db, command, "Anna", "cheating")
    a.wait_line("BYE", lambda s: s == "BYE|" + why)
    wait_for(lambda: 0 not in server.hub._conns, what="the connection to end")
    assert denied(log_in(server.link_port, mode="session", token=server.tokens[0])) == answer
    assert 1 in server.hub._conns and not b.got("BYE")
    if command == "ban":
        assert denied(log_in(server.link_port, mode="login", name="Anna", password=PASSWORD)) == "banned"
        accounts.run(server.db, "unban", "Anna")
    if command in ("ban", "kick"):
        assert log_in(server.link_port, mode="login", name="Anna", password=PASSWORD).startswith("WELCOME")


def test_only_the_world_host_gets_the_host_slot(server):
    server.join(HOST)
    wait_for(lambda: HOST in server.hub._conns, what="the host")
    with pytest.raises(store.Denied):
        server.gate.enter('AUTH|{"proto":3,"mode":"host","key":"host-key"}', "203.0.113.5")


def test_invites(db):
    code = db.new_invite("SERVERMARK42")
    with pytest.raises(store.Denied, match="8 characters"):
        db.register("Anna", "short", code)
    for bad in ("", "a", "|x|", "a" * 40, "<b>Anna</b>"):
        with pytest.raises(store.Denied) as err:
            db.register(bad, PASSWORD, code)
        assert err.value.code == "bad_name"
    assert db.register("Anna", PASSWORD, code.lower())["slot"] == 0
    codes = [db.new_invite() for _ in range(8)]
    for name, invite, why in (("Boris", code, "bad_invite"), ("ANNA", codes[0], "name_taken")):
        with pytest.raises(store.Denied) as err:
            db.register(name, PASSWORD, invite)
        assert err.value.code == why
    assert db.register("Boris", PASSWORD, codes[0])["slot"] == 1     # a failed try does not use it up
    for i in range(1, 7):
        db.register("Player %d" % i, PASSWORD, codes[i])
    with pytest.raises(store.Denied) as err:
        db.register("Clara", PASSWORD, codes[7])
    assert err.value.code == "full"


def test_an_old_invite_and_an_old_session_end(db, monkeypatch):
    code = db.new_invite()
    acc = db.register("Anna", PASSWORD, db.new_invite())
    token = db.new_session(acc["id"], remember=False)
    now = store.time.time()
    monkeypatch.setattr(store.time, "time", lambda: now + 2 * 86400)
    with pytest.raises(store.Denied):
        db.check_session(token)
    monkeypatch.setattr(store.time, "time", lambda: now + 31 * 86400)
    with pytest.raises(store.Denied) as err:
        db.register("Boris", PASSWORD, code)
    assert err.value.code == "bad_invite"


def test_the_database_holds_no_secret_in_the_clear(db):
    code = db.new_invite()
    token = db.new_session(db.register("Anna", PASSWORD, code)["id"])
    db._db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    raw = db.path.read_bytes()
    for secret in (PASSWORD, token, code, code.replace("-", "")):
        assert secret.encode() not in raw


def test_the_real_password_hash_is_slow():
    # n is set in the module text: the fixtures above lower it for speed
    assert store.SCRYPT["n"] >= 2 ** 15 and store.SCRYPT["r"] >= 8


# ---- the client's side ----
@pytest.fixture
def client(server, tmp_path, monkeypatch):
    import server_access as sa

    for name in ("KNOWN_SERVERS", "SESSION_FILE"):
        monkeypatch.setattr(sa, name, tmp_path / (name.lower() + ".json"))
    monkeypatch.setattr(sa, "CONFIGS", (tmp_path / "config.json",))
    (tmp_path / "config.json").write_text('{"player_slot": 0, "player_name": "x"}')
    monkeypatch.setattr(sa, "server_address", lambda: ("127.0.0.1", server.link_port))
    monkeypatch.setenv(sa.ENV_TOKEN, "")
    sa.trust_server("127.0.0.1", server.link_port, wor_tls.certificate_fingerprint(server.secrets))
    return sa


def test_client_login_sets_the_character(server, client, tmp_path):
    who = client.login("127.0.0.1", server.link_port, "Boris", PASSWORD, remember=False)
    cfg = json.loads((tmp_path / "config.json").read_text())
    assert who["slot"] == cfg["player_slot"] == 1 and cfg["controller_port"] == server.link_port - 1
    assert cfg["player_name"] == "x" and client.check_session()["name"] == "Boris"
    for f in tmp_path.glob("*.json"):
        assert PASSWORD not in f.read_text() and who["token"] not in f.read_text()
    client.forget_session()
    with pytest.raises(client.LoginError) as err:
        client.check_session()
    assert err.value.code == "session" and client.last_name() == "Boris"


@pytest.mark.skipif(os.name != "nt", reason="uses the Windows key store")
def test_remembered_session_survives_a_restart(server, client, monkeypatch):
    who = client.login("127.0.0.1", server.link_port, "Anna", PASSWORD, remember=True)
    monkeypatch.setenv(client.ENV_TOKEN, "")
    assert client.session_token() == who["token"]
    assert who["token"] not in client.SESSION_FILE.read_text()


def test_another_server_at_the_known_address_learns_nothing(server, client, tmp_path):
    where = "127.0.0.1:%d" % server.link_port
    client.KNOWN_SERVERS.write_text(json.dumps({where: "00" * 32}))
    tries = dict(server.gate._tries)
    with pytest.raises(client.LoginError) as err:
        client.login("127.0.0.1", server.link_port, "Anna", PASSWORD)
    assert err.value.code == "changed" and server.gate._tries == tries       # no login line arrived
    client.trust_server("127.0.0.1", server.link_port, err.value.seen)
    assert client.login("127.0.0.1", server.link_port, "Anna", PASSWORD)["slot"] == 0


def test_a_server_nobody_vouched_for_learns_nothing(server, client, monkeypatch):
    """The first login from a new PC, without an invite code."""
    client.KNOWN_SERVERS.unlink()
    real, sent = wor_tls.TlsStream.sendall, []
    monkeypatch.setattr(wor_tls.TlsStream, "sendall", lambda s, data: sent.append(data) or real(s, data))
    monkeypatch.setenv(client.ENV_TOKEN, server.tokens[0])
    for go in (lambda: client.login("127.0.0.1", server.link_port, "Anna", PASSWORD), client.check_session,
               lambda: client.login("127.0.0.1", server.link_port, "Clara", PASSWORD, "AAAA-BBBB-CCCC-DDDD")):
        with pytest.raises(client.LoginError) as err:
            go()
        assert err.value.code == "unknown" and err.value.seen == wor_tls.certificate_fingerprint(server.secrets)
    assert sent == [] and not client.KNOWN_SERVERS.exists()


def test_the_owner_can_tell_the_servers_code(server, monkeypatch):
    monkeypatch.setattr(accounts, "SECRETS_DIR", server.secrets)
    assert accounts.run(server.db, "invite").endswith("-" + accounts.run(server.db, "code"))


def test_the_invite_code_names_the_server(server, client):
    accounts.run(server.db, "remove", "Anna")
    client.KNOWN_SERVERS.unlink()
    good = server.db.new_invite(wor_tls.short_fingerprint(wor_tls.certificate_fingerprint(server.secrets)))
    wrong = server.db.new_invite("A" * 12)
    with pytest.raises(client.LoginError) as err:
        client.login("127.0.0.1", server.link_port, "Clara", PASSWORD, wrong)
    assert err.value.code == "changed"
    assert client.login("127.0.0.1", server.link_port, "Clara", PASSWORD, good)["slot"] == 0


def test_owner_tool_lists(server):
    assert all(n in accounts.run(server.db, "list") for n in NAMES)
    server.db.note(0, "reject", "too much gold")
    assert "too much gold" in accounts.run(server.db, "audit")


def test_a_first_line_sent_together_with_the_handshake_is_read(secrets_dir):
    """Both may arrive in one packet; the login used to hang then."""
    a, b = socket.socketpair()
    client, srv = (wor_tls.TlsStream(a, wor_tls.client_context(), False),
                   wor_tls.TlsStream(b, wor_tls.server_context(secrets_dir), True))
    got = []

    def serve():
        srv.handshake(5)
        got.append(srv.recv())

    class Held:                                         # the last flight waits for the first line
        def __init__(self, sock):
            self.sock, self.n, self.kept = sock, 0, b""

        def sendall(self, data):
            self.n += 1
            if self.n == 2:
                self.kept = data
            else:
                self.sock.sendall(self.kept + data)

        def __getattr__(self, name):
            return getattr(self.sock, name)

    client.sock = Held(a)
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    client.handshake(5)
    client.sendall(b"AUTH|now\n")
    t.join(5)
    a.close()
    b.close()
    assert got == [b"AUTH|now\n"]


def test_a_new_server_writes_invite_codes_once(db, tmp_path, monkeypatch):
    monkeypatch.setattr(controller, "SECRETS_DIR", tmp_path)
    controller.offer_invites(db, "ABCDEFGH2345")
    text = (tmp_path / "INVITE_CODES.txt").read_text()
    codes = [ln for ln in text.splitlines() if ln.count("-") == 6]
    controller.offer_invites(db, "ABCDEFGH2345")                      # the next start
    assert (tmp_path / "INVITE_CODES.txt").read_text() == text and db.open_invites() == 8
    assert [db.register(n, PASSWORD, c)["slot"] for n, c in zip(NAMES, codes)] == [0, 1]
    (tmp_path / "INVITE_CODES.txt").unlink()
    controller.offer_invites(db, "ABCDEFGH2345")
    assert not (tmp_path / "INVITE_CODES.txt").exists()


# ---- the login window ----
@pytest.fixture
def window(server, client, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PyQt5.QtWidgets")
    app = widgets.QApplication.instance() or widgets.QApplication([])
    import login_dialog

    def use(name, password, invite="", code=""):
        w = login_dialog.LoginDialog(None, code)
        w.server.setText("127.0.0.1:%d" % (server.link_port - 1))
        w.name.setText(name)
        w.password.setText(password)
        w.remember.setChecked(False)
        if invite:
            w.new_player.setChecked(True)
            w.again.setText(password)
            w.invite.setText(invite)
        w.go.click()
        if w._call is not None:
            w._call.wait(10000)
        app.processEvents()
        return w

    return use


def test_login_window(server, client, window):
    assert window("Anna", PASSWORD).who["slot"] == 0
    assert client.check_session()["name"] == "Anna"
    bad = window("Anna", "not this one")
    assert bad.who is None and "yanlış" in bad.error.text() and bad.go.isEnabled()
    assert window("", "").error.text() and window("", "")._call is None


def test_login_window_registers_a_new_player(server, window):
    accounts.run(server.db, "remove", "Boris")
    w = window("Clara", PASSWORD, server.db.new_invite())
    assert w.who["slot"] == 1 and server.db.account("Clara")


def test_login_window_asks_before_the_first_password(server, client, window):
    client.KNOWN_SERVERS.unlink()
    w = window("Anna", PASSWORD)
    code = wor_tls.server_code(wor_tls.certificate_fingerprint(server.secrets))
    assert w.who is None and not w.trust.isHidden() and code in w.error.text() and not client.KNOWN_SERVERS.exists()
    w.server.setText("localhost:%d" % (server.link_port - 1))          # the box was about the other address
    w.trust.setChecked(True)
    w.go.click()
    w._call.wait(10000)
    pytest.importorskip("PyQt5.QtWidgets").QApplication.instance().processEvents()
    assert w.who is None and not w.trust.isChecked() and not client.KNOWN_SERVERS.exists()
    w.trust.setChecked(True)
    w.go.click()
    w._call.wait(10000)
    pytest.importorskip("PyQt5.QtWidgets").QApplication.instance().processEvents()
    assert w.who["slot"] == 0


def test_login_window_warns_about_a_changed_server(server, client, window):
    client.KNOWN_SERVERS.write_text(json.dumps({"127.0.0.1:%d" % server.link_port: "00" * 32}))
    w = window("Anna", PASSWORD)
    assert w.who is None and not w.trust.isHidden() and "kimliği" in w.error.text()
    w.trust.setChecked(True)
    w.go.click()
    w._call.wait(10000)
    pytest.importorskip("PyQt5.QtWidgets").QApplication.instance().processEvents()
    assert w.who["slot"] == 0
