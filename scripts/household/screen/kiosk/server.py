from __future__ import annotations

import json
import os
import select
import threading
import time
from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import BinaryIO
from urllib.parse import unquote, urlsplit

from scripts.household.screen import control as controls
from scripts.household.screen import files
from scripts.household.screen import state as states
from scripts.household.screen.config import Config
from scripts.household.screen.kiosk import caller, photos
from scripts.household.screen.kiosk.frame import Framer

HOST = "127.0.0.1"
KINDS = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
TICK = 0.25
BEAT = 15.0
BLOCK = 65536
PRIVATE = ("/events", "/photos.json")
PHOTO = "/photo/"


class Site:
    def __init__(self, framer: Framer, who: Callable[[tuple[str, int], str, int], int | None]) -> None:
        """Args:
            framer: decides what the page draws, and holds the settings and the clock.
            who: answers the user who owns the caller's end of a connection to this host and port, or None.
        """
        self.framer = framer
        self.who = who
        self.config = framer.config
        self.clock = framer.clock
        self.lock = threading.Lock()
        self.closing = threading.Event()
        self.viewers = 0
        self.joined = 0.0

    def frame(self) -> dict[str, object]:
        """Returns:
            What the page draws now; the face without a card while the control file cannot be read.
        """
        try:
            control = controls.read(self.config.run_dir)
        except controls.ControlError:
            control = controls.first(self.clock())
        with self.lock:
            return self.framer.frame(control, states.read(self.config.state_file))

    def knows(self, peer: tuple[str, int]) -> bool:
        """Args:
            peer: address and port a request comes from.

        Returns:
            True when the caller is the user this page server runs as, which is the kiosk's own browser.
        """
        return self.who(peer, HOST, self.config.port) == os.getuid()

    def join(self, step: int) -> None:
        """Args:
            step: 1 when a page starts to listen, -1 when it stops.
        """
        with self.lock:
            self.viewers += step
            if step > 0:
                self.joined = self.clock()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        path = unquote(urlsplit(self.path).path)
        site = self.server.site
        if self.headers.get("Host") != f"{HOST}:{self.server.server_address[1]}":
            self.send_error(HTTPStatus.FORBIDDEN)
        elif path == "/health":
            self._json({"viewers": site.viewers, "joined": site.joined})
        elif path == "/pictures":
            self._json({"count": len(_pictures(site.config.photos_dir))})
        elif path in PRIVATE or path.startswith(PHOTO):
            self._private(site, path)
        else:
            self._file(site.config.page_dir, path.removeprefix("/") if path != "/" else "index.html", KINDS)

    def _private(self, site: Site, path: str) -> None:
        if not site.knows(self.client_address):
            self.send_error(HTTPStatus.FORBIDDEN)
        elif path == "/events":
            self._events(site)
        elif site.frame()["show"] != "photos":
            self.send_error(HTTPStatus.NOT_FOUND)
        elif path == "/photos.json":
            self._json(_pictures(site.config.photos_dir))
        else:
            self._file(site.config.photos_dir, path.removeprefix(PHOTO), photos.KINDS)

    def _head(self, kind: str, length: int) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        if length >= 0:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def _json(self, data: object) -> None:
        body = json.dumps(data).encode("utf-8")
        self._head("application/json", len(body))
        self.wfile.write(body)

    def _file(self, folder: Path, name: str, kinds: dict[str, str]) -> None:
        target = folder / name
        try:
            if "/" in name or name.startswith(".") or target.suffix.lower() not in kinds:
                raise FileNotFoundError(name)
            source = os.fdopen(files.plain(target), "rb")
        except (OSError, ValueError):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        with source:
            size = os.fstat(source.fileno()).st_size
            if size > photos.LIMIT:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self._head(kinds[target.suffix.lower()], size)
            self._copy(source, size)

    def _copy(self, source: BinaryIO, size: int) -> None:
        left = size
        while left > 0:
            block = source.read(min(BLOCK, left))
            if not block:
                self.close_connection = True
                return
            self.wfile.write(block)
            left -= len(block)

    def _events(self, site: Site) -> None:
        self._head("text/event-stream", -1)
        self.close_connection = True
        site.join(1)
        try:
            self._stream(site)
        except OSError:
            return
        finally:
            site.join(-1)

    def _stream(self, site: Site) -> None:
        sent, beat = "", time.monotonic()
        while not site.closing.is_set():
            body = json.dumps(site.frame(), sort_keys=True)
            if body != sent:
                self.wfile.write(f"data: {body}\n\n".encode())
                sent, beat = body, time.monotonic()
            elif time.monotonic() - beat >= BEAT:
                self.wfile.write(b": beat\n\n")
                beat = time.monotonic()
            self.wfile.flush()
            if self._gone():
                return

    def _gone(self) -> bool:
        ready, _, _ = select.select([self.connection], [], [], TICK)
        return bool(ready) and not self.connection.recv(4096)


def _pictures(folder: Path) -> list[dict[str, str]]:
    try:
        return photos.listing(folder)
    except OSError:
        return []


def serve(config: Config, clock: Callable[[], float]) -> ThreadingHTTPServer:
    """Args:
        config: the settings of the screen.
        clock: answers the time in seconds.

    Returns:
        The page server, bound to the loopback port of the settings and already answering in its own thread.

    Raises:
        OSError: the port is taken.
    """
    server = ThreadingHTTPServer((HOST, config.port), Handler)
    server.daemon_threads = True
    server.site = Site(Framer(config, clock), caller.uid)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def close(server: ThreadingHTTPServer) -> None:
    """Args:
        server: a page server that serve started.
    """
    server.site.closing.set()
    server.shutdown()
    server.server_close()
