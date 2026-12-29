from __future__ import annotations

import math
import time
from collections.abc import Callable
from functools import partial
from typing import Any

from ..answers import Reason
from . import limits
from .curve import Place, wrap
from .guard import Guard
from .trail import Trail

CLOSE_MM = 4.0
CLOSE_RADIANS = math.radians(1.0)
SAME_HEADING = math.radians(3.0)
ASIDE_MM = 5.0
BEHIND = math.radians(165.0)
POLL = 0.02
SPARE_SECONDS = 3.0
REPORT_SECONDS = 0.15


class Motion:
    def __init__(self, robot: Any, guard: Guard) -> None:
        self._robot = robot
        self._guard = guard
        self._trail: list[tuple[int, float, float, float]] = []
        self.backs_up = False
        self.trail = Trail()

    @property
    def known_behind(self) -> float:
        x, y = self._place()
        ahead_x, ahead_y = math.cos(self._heading()), math.sin(self._heading())
        oldest = time.monotonic() - limits.GROUND_SECONDS
        known = self.trail.straight_behind(self.here)
        for origin, was_x, was_y, at in tuple(self._trail):
            aside = abs((y - was_y) * ahead_x - (x - was_x) * ahead_y)
            if origin == self._robot.pose.origin_id and at >= oldest and aside <= ASIDE_MM:
                known = max(known, (x - was_x) * ahead_x + (y - was_y) * ahead_y)
        return min(known, limits.MAX_BACK_MM)

    def forget_lines(self) -> None:
        self._trail.clear()

    def forget_ground(self) -> None:
        self._trail.clear()
        self.trail.clear()

    def pushed(self) -> None:
        self.forget_ground()
        if self.backs_up:
            self._guard.halt(Reason.PUSHED)

    def _remember(self, x: float, y: float) -> None:
        self._trail.append((self._robot.pose.origin_id, x, y, time.monotonic()))

    @property
    def here(self) -> Place:
        return Place(*self._place(), self._heading())

    def _place(self) -> tuple[float, float]:
        position = self._robot.pose.position
        return position.x, position.y

    def _heading(self) -> float:
        return self._robot.pose.rotation.angle_z.radians

    def drive(self, distance: float) -> None:
        """Args:
            distance: mm ahead, or back when negative.

        Raises:
            Halted: the wheels were stopped on the way.
        """
        if distance < 0:
            self.back(-distance)
            return
        if self._robot.on_charger or self._robot.on_ramp:
            distance -= self.leave_charger()
        self.forward(distance)

    def forward(self, distance: float) -> None:
        heading = self._heading()
        x, y = self._place()
        self.line_to(x + distance * math.cos(heading), y + distance * math.sin(heading))

    def line_to(self, x: float, y: float) -> None:
        """Args:
            x: where to drive to, in mm.
            y: where to drive to, in mm.

        Raises:
            Halted: the wheels were stopped on the way.
        """
        start = self._place()
        total = math.dist(start, (x, y))
        if total < 1.0:
            return
        ahead = ((x - start[0]) / total, (y - start[1]) / total)
        for step in range(1, math.ceil(total / limits.STEP_MM) + 1):
            gone = min(total, step * limits.STEP_MM)
            self._remember(*self._place())
            self._line((start[0] + ahead[0] * gone, start[1] + ahead[1] * gone), limits.MAX_SPEED)

    def back(self, distance: float) -> None:
        """Args:
            distance: mm to back up over ground the robot has just driven over.

        Raises:
            Halted: the wheels were stopped on the way, or the ground behind is not known.
        """
        known = self.known_behind
        if distance > known + 1.0:
            self._guard.halt(Reason.LIMIT)
            self._guard.check()
        ahead_x, ahead_y = math.cos(self._heading()), math.sin(self._heading())
        x, y = self._place()
        self.forget_ground()
        self._remember(x - known * ahead_x, y - known * ahead_y)
        self.backs_up = True
        try:
            with self._guard.without_cliff_stop():
                self._line((x - distance * ahead_x, y - distance * ahead_y), -limits.MAX_SPEED)
        finally:
            self.backs_up = False

    def leave_charger(self) -> float:
        """Returns:
            How many mm the robot drove to get clear of the ramp of its charger.

        Raises:
            Halted: the wheels were stopped on the way, or an edge is where the ground should be.
        """
        heading = self._heading()
        x, y = self._place()
        if self._robot.on_charger:
            self._robot.charger.docked()
        along, _ = self._robot.charger.pose.in_its_frame(x, y)
        way = limits.CLEAR_OF_RAMP_MM - along
        with self._guard.without_cliff_stop():
            self._line((x + way * math.cos(heading), y + way * math.sin(heading)), limits.MAX_SPEED)
        self.forget_ground()
        if self._robot.edge:
            self._guard.halt(Reason.EDGE)
        self._guard.check()
        return way

    def turn(self, angle: float) -> None:
        """Args:
            angle: radians to turn, to the left when positive.

        Raises:
            Halted: the wheels were stopped on the way.
        """
        if abs(angle) < CLOSE_RADIANS:
            return
        if abs(angle) > SAME_HEADING:
            self.forget_ground()
        target = self._heading() + angle
        steps = math.ceil(abs(angle) / limits.STEP_RADIANS - 1e-6)
        for step in range(1, steps + 1):
            left = wrap(target - angle * (steps - step) / steps - self._heading())
            heading = self._heading() + left
            send = partial(self._guard.point_turn, self._place(), heading, left)
            self._path(send, abs(left) / limits.TURN_SPEED)
        self._robot.wait_for_report(POLL)
        self._guard.check()

    def go_to(self, x: float, y: float, heading: float) -> None:
        """Args:
            x: where to stand, in mm.
            y: where to stand, in mm.
            heading: where to face then, in radians.

        Raises:
            Halted: the wheels were stopped on the way.
        """
        here = self._place()
        distance = math.dist(here, (x, y))
        if distance >= CLOSE_MM:
            bearing = wrap(math.atan2(y - here[1], x - here[0]) - self._heading())
            if abs(bearing) >= BEHIND and distance <= self.known_behind:
                self.back(distance)
            else:
                self.turn(bearing)
                self.line_to(x, y)
        self.turn(wrap(heading - self._heading()))

    def _line(self, end: tuple[float, float], speed: float) -> None:
        start = self._place()
        self._path(partial(self._guard.line, start, end, speed), math.dist(start, end) / abs(speed))

    def _path(self, send: Callable[[int], None], seconds: float) -> None:
        self._guard.keep_quiet_hours()
        self._guard.check()
        event_id, ended = self._robot.expect_path()
        send(event_id)
        if not self._robot.wait_for_path(ended, 2 * seconds + SPARE_SECONDS, POLL):
            self._guard.halted.wait(REPORT_SECONDS)
            self._guard.check()
            self._guard.halt(Reason.BLOCKED)
        self._guard.check()
