from __future__ import annotations

import socket

from .. import post
from . import wish
from .seat import Seat

HEARTBEAT = 0.25
BUFFER = 65536


class Door:
    def __init__(self, seat: Seat) -> None:
        self._seat = seat
        self.talks = {"seat": self._drive, "watch": self._watch, "state": self._tell}

    def _tell(self, connection: socket.socket) -> None:
        post.send_line(connection, self._seat.state(connection), b"")

    def _drive(self, connection: socket.socket) -> None:
        seat = self._seat
        refusal = seat.take(connection)
        if refusal:
            post.send_line(connection, {**seat.state(connection), "refused": refusal.sentence}, b"")
            return
        try:
            self._tell(connection)
            for line in post.lines(connection, lambda: not seat.is_held_by(connection)):
                self._hear(connection, line)
        finally:
            seat.leave(connection)

    def _hear(self, connection: socket.socket, line: bytes) -> None:
        try:
            self._seat.hear(connection, wish.read(wish.loads(line)))
        except wish.WrongMessage as error:
            self._seat.hear(connection, wish.STOP)
            post.send_line(connection, {**self._seat.state(connection), "wrong": str(error)}, b"")
            return
        self._tell(connection)

    def _watch(self, connection: socket.socket) -> None:
        seat, seen = self._seat, 0
        connection.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, BUFFER)
        with seat.watched():
            while True:
                seen, picture = seat.frames.next(seen, HEARTBEAT)
                dark = seat.why_dark()
                body = b"" if dark or picture is None else picture
                post.send_line(connection, {"picture": len(body), "dark": dark}, body)
