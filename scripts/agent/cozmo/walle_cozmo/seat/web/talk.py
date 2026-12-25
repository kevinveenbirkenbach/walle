from __future__ import annotations

import contextlib
import json
import secrets
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

from ... import post
from ...answers import Answer
from ..shared import Latest

SECONDS = 3.0
STOP_SECONDS = 10.0
SAME_STATE = 0.2
DARK = b""


class Gone(OSError):
    pass


def _open(path: Path, seconds: float) -> socket.socket:
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        connection.settimeout(seconds)
        connection.connect(str(path))
    except OSError:
        connection.close()
        raise
    return connection


class Driver:
    def __init__(self, path: Path) -> None:
        self.key = secrets.token_urlsafe(24)
        self._lock = threading.Lock()
        self._connection = _open(path, SECONDS)
        self._answers = self._connection.makefile("rb")
        post.send_order(self._connection, "seat", "")
        self.first = self._hear()
        if "seat" not in self.first:
            self.close()
            raise Gone("the service does not let this user in")

    def _hear(self) -> dict[str, object]:
        line = self._answers.readline(post.MAX_LINE)
        if not line.endswith(b"\n"):
            raise Gone("the service ended the talk")
        return json.loads(line)

    def tell(self, message: dict[str, object]) -> dict[str, object]:
        """Args:
            message: what the page sent; the service checks it.

        Returns:
            The state after it.

        Raises:
            ValueError: the message cannot be sent at all.
            OSError: the seat is lost.
        """
        line = json.dumps(message, ensure_ascii=False).encode("utf-8")
        with self._lock:
            self._connection.sendall(line + b"\n")
            return self._hear()

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self._connection.shutdown(socket.SHUT_RDWR)
        self._answers.close()
        self._connection.close()


class Pictures:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._viewers = 0
        self._connection: socket.socket | None = None
        self.frames = Latest()

    @contextlib.contextmanager
    def watched(self) -> Iterator[Latest]:
        """Raises:
            OSError: the service does not answer.
        """
        with self._lock:
            if not self._viewers:
                self._begin()
            self._viewers += 1
            frames = self.frames
        try:
            yield frames
        finally:
            with self._lock:
                self._viewers -= 1
                if not self._viewers:
                    self._end()

    def _begin(self) -> None:
        connection = _open(self._path, SECONDS)
        post.send_order(connection, "watch", "")
        self._connection, self.frames = connection, Latest()
        threading.Thread(target=self._read, args=(connection, self.frames), daemon=True, name="pictures").start()

    def _end(self) -> None:
        with contextlib.suppress(OSError):
            self._connection.shutdown(socket.SHUT_RDWR)
        self._connection = None
        self.frames.clear()

    @staticmethod
    def _read(connection: socket.socket, frames: Latest) -> None:
        try:
            with connection, connection.makefile("rb") as stream:
                while line := stream.readline(post.MAX_LINE):
                    head = json.loads(line)
                    picture = stream.read(head["picture"])
                    if picture or head["dark"]:
                        frames.put(picture)
        except (OSError, ValueError):
            return
        finally:
            frames.put(DARK)


class Service:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._state: dict[str, object] = {}
        self._state_until = 0.0
        self.pictures = Pictures(path)

    def driver(self) -> Driver:
        return Driver(self._path)

    def state(self) -> dict[str, object]:
        """Returns:
            What everybody may know. All who ask within a moment get the same answer.

        Raises:
            OSError: the service does not answer.
        """
        with self._lock:
            if time.monotonic() > self._state_until:
                with _open(self._path, SECONDS) as connection, connection.makefile("rb") as answers:
                    post.send_order(connection, "state", "")
                    state = json.loads(answers.readline(post.MAX_LINE))
                if "seat" not in state:
                    raise Gone("the service does not let this user in")
                self._state = state
                self._state_until = time.monotonic() + SAME_STATE
            return self._state

    def stop(self) -> Answer:
        """Returns:
            How the stop went, in one sentence.

        Raises:
            OSError: the service does not answer.
        """
        with _open(self._path, STOP_SECONDS) as connection:
            post.send_order(connection, "stop", "")
            return post.read_answer(connection)
