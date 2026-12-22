from __future__ import annotations

import math
import threading
import time
from typing import Any

from pycozmo.charger_handling import RAMP_TILT

from ..answers import Halted, Reason
from . import limits
from .guard import Guard

REST_SECONDS = 0.15


class Backing:
    def __init__(self, robot: Any, guard: Guard) -> None:
        self._robot = robot
        self._guard = guard
        self._lock = threading.Lock()
        self._left = 0.0
        self._speed = 0.0
        self._pieces = 0
        self._ended_at = 0.0
        self._end: Any = None

    def begin(self, distance: float, speed: float) -> None:
        """Args:
            distance: mm to drive in all, negative for backwards; it goes in pieces, each with its own end.
            speed: mm per second.

        Raises:
            Halted: the wheels were stopped.
        """
        with self._lock:
            self._left, self._speed, self._pieces = distance, speed, 0
            self._send()

    def cancel(self) -> None:
        with self._lock:
            self._left = 0.0

    def go_on(self) -> None:
        with self._lock:
            if self._left and self._end.done.is_set():
                self._wait_or_send()

    def _wait_or_send(self) -> None:
        now = time.monotonic()
        if not self._end.completed or self._guard.halted.is_set():
            self._left = 0.0
            return
        if not self._ended_at:
            self._ended_at = now
            return
        if now - self._ended_at < REST_SECONDS:
            return
        if self._pieces == 1 and not self._tilted():
            self._left = 0.0
            self._robot.charger.forget()
            self._guard.halt(Reason.NO_CHARGER)
            return
        try:
            self._send()
        except Halted:
            self._left = 0.0

    def _tilted(self) -> bool:
        accel = self._robot.accel
        return abs(math.degrees(math.atan2(accel.x, accel.z))) > RAMP_TILT

    def _send(self) -> None:
        piece = math.copysign(min(abs(self._left), limits.STEP_MM), self._left)
        self._left -= piece
        self._pieces += 1
        self._ended_at = 0.0
        pose = self._robot.pose
        x, y, heading = pose.position.x, pose.position.y, pose.rotation.angle_z.radians
        event_id, self._end = self._robot.expect_path()
        end = (x + piece * math.cos(heading), y + piece * math.sin(heading))
        self._guard.line((x, y), end, math.copysign(self._speed, piece), event_id)
