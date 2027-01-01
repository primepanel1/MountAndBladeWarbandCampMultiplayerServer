"""The asset viewer: items, buildings, props, troops and animations in 3D.

    py -3 wor.py assets                our module
    py -3 wor.py assets --browser      in the web browser instead of its own window
    py -3 wor.py assets --module PATH  any other module folder

It only reads the game's files and answers this computer only.
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import threading
import webbrowser
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
DEV = HERE.parent.parent
sys.path[:0] = [str(HERE), str(DEV / "game")]

from catalog import Catalog  # noqa: E402
from install_paths import game_dir  # noqa: E402

OURS = "LitdumSrcA"
TITLE = "War Of Realms - Assets"
PAGES = {"": ("ui/index.html", "text/html"), "app.js": ("ui/app.js", "text/javascript"), "gl.js": ("ui/gl.js", "text/javascript"),
         "style.css": ("ui/style.css", "text/css"),
         "Cinzel.ttf": ("../../launcher_new/ui/fonts/Cinzel.ttf", "font/ttf"),
         "Manrope.ttf": ("../../launcher_new/ui/fonts/Manrope.ttf", "font/ttf")}
BLOCK = {b"DXT1": 8, b"DXT3": 16, b"DXT5": 16}


def modules(game: Path, extra: Path | None = None) -> dict:
    """Name -> folder; ours first."""
    found: dict = {}
    if extra:
        found[extra.name] = extra.resolve()
    for root in (DEV, game / "client_a", game / "server"):
        folder = root / "game" / "runtime" / "Modules" / OURS
        if (folder / "module.ini").is_file() and (folder / "Resource").is_dir():
            found.setdefault("War Of Realms", folder)
            break
    if (game / "Modules").is_dir():
        for folder in sorted((game / "Modules").iterdir()):
            if (folder / "module.ini").is_file() and (folder / "item_kinds1.txt").is_file():
                found.setdefault(folder.name, folder)
    return found


def dds(data: bytes, limit: int = 0) -> bytes:
    """Width, height, levels and bytes per block, then the blocks; no level over the limit."""
    if data[:4] != b"DDS " or data[84:88] not in BLOCK:
        raise ValueError("not a DXT texture")
    height, width = struct.unpack_from("<II", data, 12)
    levels, = struct.unpack_from("<I", data, 28)
    size, kind, at, kept, out = BLOCK[data[84:88]], data[84:88], 128, 0, []
    first = None
    for _ in range(max(1, levels)):
        n = max(1, (width + 3) // 4) * max(1, (height + 3) // 4) * size
        if at + n > len(data):
            break
        if not limit or max(width, height) <= limit or levels <= 1:
            first = first or (width, height)
            out.append(data[at:at + n])
            kept += 1
        at += n
        if width == height == 1:
            break
        width, height = max(1, width // 2), max(1, height // 2)
    if not first:
        return dds(data)
    return struct.pack("<III4s", *first, kept, kind) + b"".join(out)


class Viewer:
    def __init__(self, game: Path, extra: Path | None = None):
        self.game, self.modules = game, modules(game, extra)
        self.lock = threading.Lock()
        self.open = lru_cache(maxsize=2)(self._open)

    def _open(self, name: str) -> Catalog:
        return Catalog(self.modules[name], self.game)

    def catalog(self, name: str) -> Catalog:
        with self.lock:
            return self.open(name or next(iter(self.modules), ""))      # no module found: not found

    def answer(self, path: str, q: dict):
        """(type, bytes) for a page, or None."""
        if path in PAGES:
            file, kind = PAGES[path]
            return kind, (HERE / file).read_bytes()
        if path == "api/modules":
            return as_json(list(self.modules))
        c = self.catalog(q.get("m", ""))
        if path == "api/list":
            return as_json(c.overview())
        if path == "api/model":
            return as_json(c.model(q["kind"], q["id"], q.get("worn") == "1", int(q.get("skin", 0)), int(q.get("dice", 0))))
        if path == "api/skeleton":
            return as_json(c.skeleton(q["name"]))
        if path == "geometry":
            return "application/octet-stream", c.geometry(q["mesh"], int(q.get("frame", -1)), q.get("face", ""))
        if path == "motion":
            return "application/octet-stream", c.motion(q["name"], int(q["first"]), int(q["last"]))
        if path == "texture":
            return "application/octet-stream", dds(c.textures[q["name"]].read_bytes(), int(q.get("limit", 0)))
        return None


def as_json(what) -> tuple:
    return "application/json", json.dumps(what, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def serve(viewer: Viewer, port: int = 0) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:
            url = urlsplit(self.path)
            # Another site open in a browser must not read this through a name that points here.
            if self.headers.get("Host", "").rpartition(":")[0] not in ("127.0.0.1", "localhost"):
                return self.reply(403, "text/plain", b"this computer only")
            try:
                got = viewer.answer(url.path.strip("/"), {k: v[0] for k, v in parse_qs(url.query).items()})
            except (KeyError, IndexError):
                got = None
            except (OSError, ValueError, StopIteration, struct.error) as exc:
                return self.reply(500, "text/plain", ("%s: %s" % (type(exc).__name__, exc)).encode("utf-8"))
            self.reply(200, *got) if got else self.reply(404, "text/plain", b"not found")

        def reply(self, code: int, kind: str, body: bytes) -> None:
            self.send_response(code)
            self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text") else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def window(url: str) -> bool:
    """Its own window; False if Qt is not here."""
    try:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QColor, QIcon
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWidgets import QApplication, QFileDialog
    except ImportError:
        return False
    app = QApplication(sys.argv[:1])
    view = QWebEngineView()
    view.setWindowTitle(TITLE)
    view.setWindowIcon(QIcon(str(DEV / "launcher" / "launcher.ico")))
    view.page().setBackgroundColor(QColor("#EFE6D0"))

    def save(download) -> None:
        name, _ = QFileDialog.getSaveFileName(view, TITLE, str(Path.home() / "Pictures" / download.downloadFileName()), "PNG (*.png)")
        if name:
            download.setDownloadDirectory(str(Path(name).parent))
            download.setDownloadFileName(Path(name).name)
            download.accept()
    view.page().profile().downloadRequested.connect(save)
    view.resize(1500, 900)
    view.load(QUrl(url))
    view.show()
    app.exec()
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--module", type=Path)
    ap.add_argument("--browser", action="store_true")
    ap.add_argument("--serve", type=int, metavar="PORT", help="only answer on this port, open nothing")
    args = ap.parse_args()
    viewer = Viewer(game_dir(), args.module)
    if not viewer.modules:
        print("No module found. In a fresh clone run first: py -3 wor.py setup")
        return 1
    url = "http://127.0.0.1:%d/" % serve(viewer, args.serve or 0).server_address[1]
    if args.serve or args.browser or not window(url):
        print(TITLE, "-", url, "(Ctrl+C ends it)")
        if not args.serve:
            webbrowser.open(url)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
