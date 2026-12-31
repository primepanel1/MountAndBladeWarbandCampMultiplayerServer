"""Encrypted link between a client and the server: TLS 1.3, AES-256-GCM.

The server makes its own certificate on its first start. There is no outside
authority to vouch for it, so a client only talks to a server whose certificate
fingerprint it knows. A new player has the start of it in his invite code;
anybody else compares the server's code with the owner once. After that the
client remembers the whole fingerprint and refuses any other one.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import os
import socket
import ssl
import threading
import time
from pathlib import Path

CERT_FILE, KEY_FILE = "tls_cert.pem", "tls_key.pem"


def write_secret(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def ensure_certificate(folder: Path) -> None:
    cert_path, key_path = folder / CERT_FILE, folder / KEY_FILE
    if cert_path.is_file() and key_path.is_file():
        return
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "War Of Realms server")])
    now = datetime.datetime(2026, 1, 1)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=365 * 50))
            .sign(key, hashes.SHA256()))
    write_secret(key_path, key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    write_secret(cert_path, cert.public_bytes(serialization.Encoding.PEM))


def server_context(folder: Path) -> ssl.SSLContext:
    ensure_certificate(folder)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(str(folder / CERT_FILE), str(folder / KEY_FILE))
    return ctx


def client_context() -> ssl.SSLContext:
    # No authority to check against: the caller compares the fingerprint.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def fingerprint(der: bytes) -> str:
    return hashlib.sha256(der).hexdigest()


def certificate_fingerprint(folder: Path) -> str:
    pem = (folder / CERT_FILE).read_text(encoding="ascii")
    return fingerprint(ssl.PEM_cert_to_DER_cert(pem))


def short_fingerprint(fp: str) -> str:
    """The 60 bits of it that go into an invite code."""
    return base64.b32encode(bytes.fromhex(fp)).decode("ascii")[:12]


def server_code(fp: str) -> str:
    """The same, for people to compare: the last three groups of every invite
    code of this server."""
    short = short_fingerprint(fp)
    return "-".join(short[i:i + 4] for i in range(0, 12, 4))


class TlsStream:
    """TLS over a socket that one thread reads while others write.

    ssl.SSLSocket must not be read and written at the same moment by two
    threads, so the TLS state lives in memory behind a lock and only the
    waiting on the socket happens outside it.
    """

    def __init__(self, sock: socket.socket, ctx: ssl.SSLContext, server_side: bool) -> None:
        self.sock = sock
        self._in, self._out = ssl.MemoryBIO(), ssl.MemoryBIO()
        self._tls = ctx.wrap_bio(self._in, self._out, server_side=server_side)
        self._tls_lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._early = False

    def handshake(self, timeout: float) -> None:
        end = time.monotonic() + timeout
        while True:
            try:
                self._tls.do_handshake()
                done = True
            except ssl.SSLWantReadError:
                done = False
            out = self._out.read()
            left = end - time.monotonic()
            if left <= 0:
                raise socket.timeout("handshake")
            self.sock.settimeout(left)
            if out:
                self.sock.sendall(out)
            if done:
                # The other side's first line may have come in with the last
                # part of the handshake: look before waiting for more.
                self._early = True
                return
            chunk = self.sock.recv(16384)
            if not chunk:
                raise ConnectionError("closed during the handshake")
            self._in.write(chunk)

    def peer_fingerprint(self) -> str:
        return fingerprint(self._tls.getpeercert(True) or b"")

    def cipher(self) -> tuple:
        return self._tls.cipher()

    def sendall(self, data: bytes) -> None:
        with self._send_lock:
            with self._tls_lock:
                self._tls.write(data)
                out = self._out.read()
            self.sock.sendall(out)

    def recv(self) -> bytes | None:
        """Decrypted bytes; b"" when the other side closed; None when what
        came in was not yet a whole record."""
        raw = b"" if self._early else self.sock.recv(65536)
        if not raw and not self._early:
            return b""
        self._early = False
        got = []
        with self._tls_lock:
            self._in.write(raw)
            while True:
                try:
                    chunk = self._tls.read(65536)
                except ssl.SSLWantReadError:
                    break
                except ssl.SSLZeroReturnError:
                    chunk = b""
                if not chunk:
                    return b"".join(got)
                got.append(chunk)
        return b"".join(got) or None

    def close(self) -> None:
        # shutdown first: it also wakes a thread that is waiting in recv
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
