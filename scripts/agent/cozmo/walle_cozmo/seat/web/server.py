from __future__ import annotations

import base64
import contextlib
import hmac
import http.client
import http.server
import json
import logging
import socket
import sys
import threading
from http import HTTPStatus
from typing import BinaryIO

from .. import actions, wish
from ..shared import Guests
from . import gate
from .document import Document
from .settings import WebSettings
from .talk import Driver, Service

LOG = logging.getLogger("walle_cozmo.web")
MAX_CONNECTIONS = 40
MAX_VIEWERS = 8
MAX_HEAD = 16384
PATIENCE = 15.0
NO_PICTURE_SECONDS = 5.0
SEND_BUFFER = 32768
BOUNDARY = b"--picture\r\n"
BLANK = base64.b64decode("R0lGODlhAQABAIAAAAAAAAAAACH5BAAAAAAALAAAAAABAAEAAAICRAEAOw==")
FULL = b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), gamepad=(self), screen-wake-lock=(self)",
    "Referrer-Policy": "same-origin",
    "X-Accel-Buffering": "no",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, settings: WebSettings, service: Service, document: Document) -> None:
        self.address_family = socket.AF_INET6 if ":" in settings.address else socket.AF_INET
        super().__init__((settings.address, settings.port), Desk)
        self.hosts = settings.hosts
        self.service = service
        self.document = document
        self.guests = Guests(MAX_CONNECTIONS)
        self.viewers = threading.BoundedSemaphore(MAX_VIEWERS)
        self._seat = threading.Lock()
        self._driver: Driver | None = None

    def server_bind(self) -> None:
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()

    def process_request(self, request: socket.socket, client_address: object) -> None:
        if self.guests.let_in(request):
            super().process_request(request, client_address)
            return
        request.setblocking(False)
        with contextlib.suppress(OSError):
            request.send(FULL)
        self.shutdown_request(request)

    def shutdown_request(self, request: socket.socket) -> None:
        self.guests.goes(request)
        super().shutdown_request(request)

    def handle_error(self, request: object, client_address: object) -> None:
        error = sys.exception()
        if not isinstance(error, OSError):
            LOG.error(
                "a request failed with %s; check that the Cozmo service runs in the same version, then restart both",
                type(error).__name__,
            )

    def sit_down(self) -> Driver | dict[str, object]:
        """Returns:
            The new driver, or the state that says why the seat is not free.

        Raises:
            OSError: the service does not answer.
        """
        with self._seat:
            driver = self.service.driver()
            if driver.first["seat"] != "yours":
                driver.close()
                return driver.first
            if self._driver:
                self._driver.close()
            self._driver = driver
            return driver

    def driver_with(self, key: str) -> Driver | None:
        driver = self._driver
        same = driver and hmac.compare_digest(driver.key.encode("latin-1"), key.encode("latin-1"))
        return driver if same else None

    def lose(self, driver: Driver) -> None:
        with self._seat:
            if self._driver is driver:
                self._driver = None
        driver.close()


class Letter:
    def __init__(self, stream: BinaryIO) -> None:
        self._stream = stream
        self._left = MAX_HEAD

    def begins(self) -> None:
        self._left = MAX_HEAD

    def readline(self, limit: int) -> bytes:
        line = self._stream.readline(min(limit, self._left + 1))
        self._left -= len(line)
        if self._left < 0:
            raise http.client.HTTPException(f"the headers are longer than {MAX_HEAD} bytes")
        return line

    def read(self, size: int) -> bytes:
        return self._stream.read(size)

    def close(self) -> None:
        self._stream.close()


class Desk(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = PATIENCE
    disable_nagle_algorithm = True
    server: Server

    def version_string(self) -> str:
        return "cozmo"

    def log_message(self, *_: object) -> None:
        return

    def _begin_work(self) -> None:
        if not self.server.guests.works(self.connection):
            raise ConnectionAbortedError("this connection waited longest and had to go")
        if self.server.guests.crowded:
            self.close_connection = True

    def setup(self) -> None:
        super().setup()
        self.rfile = Letter(self.rfile)

    def handle_one_request(self) -> None:
        self.rfile.begins()
        try:
            super().handle_one_request()
        except http.client.HTTPException:
            self.close_connection = True
        if not self.close_connection:
            self.server.guests.waits(self.connection)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        self.close_connection = True
        self._answer(code, {"error": "request", "why": explain or message or HTTPStatus(code).phrase})

    def _head(self, status: int, kind: str, own: dict[str, str]) -> None:
        self.send_response(status)
        for name, value in {**HEADERS, "Content-Type": kind, **own}.items():
            self.send_header(name, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()

    def _send(self, status: int, kind: str, body: bytes, own: dict[str, str]) -> None:
        self._head(status, kind, {"Content-Length": str(len(body)), **own})
        self.wfile.write(body)

    def _answer(self, status: int, answer: object) -> None:
        self._send(status, "application/json; charset=utf-8", json.dumps(answer).encode("utf-8"), {})

    def _refuse(self, refusal: gate.Refused) -> None:
        self.close_connection = True
        self._answer(refusal.status, {"error": "refused", "why": str(refusal)})

    def do_GET(self) -> None:
        pages = {"/": self._page, "/state": self._state, "/actions": self._actions, "/picture": self._picture}
        path = self.path.partition("?")[0]
        page = pages.get(path)
        try:
            gate.check_reading(self.headers, self.server.hosts, path == "/")
            if page is None:
                raise gate.Refused(HTTPStatus.NOT_FOUND, "there is nothing here")
            self._begin_work()
            page()
        except gate.Refused as refusal:
            self._refuse(refusal)

    def do_POST(self) -> None:
        deeds = {"/seat": self._sit_down, "/wish": self._wish, "/stop": self._stop}
        deed = deeds.get(self.path)
        try:
            length = gate.check_acting(self.headers, self.server.hosts)
            if deed is None:
                raise gate.Refused(HTTPStatus.NOT_FOUND, "there is nothing here")
            body = self.rfile.read(length)
            if len(body) < length:
                raise gate.Refused(HTTPStatus.BAD_REQUEST, "the body ended too early")
            self._begin_work()
            deed(body)
        except gate.Refused as refusal:
            self._refuse(refusal)

    def _page(self) -> None:
        document = self.server.document
        policy = {"Content-Security-Policy": document.policy}
        self._send(HTTPStatus.OK, "text/html; charset=utf-8", document.body, policy)

    def _actions(self) -> None:
        self._answer(HTTPStatus.OK, actions.listed())

    def _state(self) -> None:
        try:
            self._answer(HTTPStatus.OK, self.server.service.state())
        except (OSError, ValueError):
            self._no_service()

    def _no_service(self) -> None:
        self._answer(HTTPStatus.BAD_GATEWAY, {"error": "service", "why": "the service of Cozmo does not answer"})

    def _sit_down(self, _: bytes) -> None:
        try:
            driver = self.server.sit_down()
        except (OSError, ValueError):
            self._no_service()
            return
        if isinstance(driver, Driver):
            self._answer(HTTPStatus.OK, {**driver.first, "key": driver.key})
        else:
            self._answer(HTTPStatus.CONFLICT, driver)

    def _wish(self, body: bytes) -> None:
        driver = self.server.driver_with(self.headers[gate.OWN_HEADER].strip())
        if driver is None:
            self._answer(HTTPStatus.GONE, {"error": "seat", "why": "somebody else may drive, or nobody"})
            return
        try:
            state = self._tell(driver, body)
        except (OSError, ValueError):
            self.server.lose(driver)
            self._answer(HTTPStatus.GONE, {"error": "seat", "why": "the seat is free again"})
            return
        self._answer(HTTPStatus.BAD_REQUEST if "wrong" in state else HTTPStatus.OK, state)

    @staticmethod
    def _tell(driver: Driver, body: bytes) -> dict[str, object]:
        try:
            message = wish.loads(body)
            json.dumps(message, ensure_ascii=False).encode("utf-8")
        except (wish.WrongMessage, ValueError, RecursionError):
            message = {}
        return driver.tell(message)

    def _stop(self, _: bytes) -> None:
        try:
            answer = self.server.service.stop()
        except (OSError, ValueError):
            self._no_service()
            return
        self._answer(HTTPStatus.OK, {"ok": answer.ok, "sentence": answer.sentence})

    def _picture(self) -> None:
        if not self.server.viewers.acquire(blocking=False):
            self._answer(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "viewers", "why": "too many watch already"})
            return
        try:
            with self.server.service.pictures.watched() as frames:
                self.close_connection = True
                self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, SEND_BUFFER)
                self._head(HTTPStatus.OK, "multipart/x-mixed-replace; boundary=picture", {})
                self.wfile.write(BOUNDARY)
                self._show(frames)
        except (ConnectionRefusedError, FileNotFoundError):
            self._no_service()
        finally:
            self.server.viewers.release()

    def _show(self, frames: object) -> None:
        seen, picture = 0, None
        while True:
            seen, picture = frames.next(seen, NO_PICTURE_SECONDS)
            if not picture:
                break
            self._part(b"image/jpeg", picture)
        self._part(b"image/gif", BLANK)

    def _part(self, kind: bytes, picture: bytes) -> None:
        head = b"Content-Type: %b\r\nContent-Length: %d\r\n\r\n" % (kind, len(picture))
        self.wfile.write(head + picture + b"\r\n" + BOUNDARY)
