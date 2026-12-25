from __future__ import annotations

import contextlib
import socket
import threading
import time


class Latest:
    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._number = 0
        self._thing: object = None

    def put(self, thing: object) -> None:
        with self._changed:
            self._number += 1
            self._thing = thing
            self._changed.notify_all()

    def clear(self) -> None:
        with self._changed:
            if self._thing is not None:
                self.put(None)

    def next(self, seen: int, seconds: float) -> tuple[int, object]:
        """Args:
            seen: the number of the last thing the caller got, 0 at first.
            seconds: how long to wait for a newer one.

        Returns:
            Its number and the thing, or None when there is no newer one.
        """
        with self._changed:
            newer = self._changed.wait_for(lambda: self._number != seen and self._thing is not None, seconds)
            return self._number, self._thing if newer else None


class Guests:
    def __init__(self, places: int) -> None:
        self._places = places
        self._lock = threading.Lock()
        self._waiting: dict[socket.socket, float] = {}
        self._busy: set[socket.socket] = set()

    @property
    def crowded(self) -> bool:
        return 2 * (len(self._waiting) + len(self._busy)) > self._places

    def let_in(self, guest: socket.socket) -> bool:
        """Args:
            guest: a new connection.

        Returns:
            False when every place is taken by somebody who is being served.
        """
        with self._lock:
            if len(self._waiting) + len(self._busy) >= self._places:
                if not self._waiting:
                    return False
                oldest = min(self._waiting, key=self._waiting.get)
                del self._waiting[oldest]
                with contextlib.suppress(OSError):
                    oldest.shutdown(socket.SHUT_RDWR)
            self._waiting[guest] = time.monotonic()
            return True

    def works(self, guest: socket.socket) -> bool:
        """Args:
            guest: a connection whose request has arrived.

        Returns:
            False when it had to go meanwhile.
        """
        with self._lock:
            if self._waiting.pop(guest, None) is None:
                return False
            self._busy.add(guest)
            return True

    def waits(self, guest: socket.socket) -> None:
        with self._lock:
            self._busy.discard(guest)
            self._waiting[guest] = time.monotonic()

    def goes(self, guest: socket.socket) -> None:
        with self._lock:
            self._waiting.pop(guest, None)
            self._busy.discard(guest)
