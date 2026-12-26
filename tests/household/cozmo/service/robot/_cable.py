from __future__ import annotations

import select
import socket
import threading

from pycozmo import protocol_encoder as wire
from pycozmo.frame import Frame


def _stops(data: bytes) -> bool:
    return any(isinstance(packet, wire.StopAllMotors) for packet in Frame.from_bytes(data).pkts)


class Cable:
    def __init__(self, robot: tuple[str, int]) -> None:
        self._robot = robot
        self._front = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._front.bind(("127.0.0.1", 0))
        self._back = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._back.bind(("127.0.0.1", 0))
        self._caller: tuple[str, int] | None = None
        self.knocks = 0
        self.lose = 0
        self._quit = threading.Event()
        self.plugged = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    @property
    def address(self) -> tuple[str, int]:
        return self._front.getsockname()

    def close(self) -> None:
        self._quit.set()
        self._thread.join()
        self._front.close()
        self._back.close()

    def _run(self) -> None:
        while not self._quit.is_set():
            for ready in select.select([self._front, self._back], [], [], 0.05)[0]:
                data, sender = ready.recvfrom(4096)
                if ready is self._front:
                    self._caller = sender
                if not self.plugged.is_set():
                    self.knocks += ready is self._front
                    continue
                if ready is self._front:
                    if self.lose and _stops(data):
                        self.lose -= 1
                        continue
                    self._back.sendto(data, self._robot)
                elif self._caller:
                    self._front.sendto(data, self._caller)
