from __future__ import annotations

import time

from pycozmo import robot as body

from ..body import limits
from ..body.robot import Robot
from .wish import TOUCHED, Wish

PAUSE = 0.1
LIFT_MM = 5.0
HEAD_RADIANS = 0.12
HEAD_SPEED = 1.5
DOWN_SECONDS = 4.0
LOWEST, HIGHEST = body.MIN_LIFT_HEIGHT.mm, body.MAX_LIFT_HEIGHT.mm


class Arms:
    def __init__(self, robot: Robot) -> None:
        self._robot = robot
        self._next = 0.0

    def go(self, wish: Wish, free: bool) -> None:
        """Args:
            wish: how far the stick of the head and the buttons of the lift are pressed.
            free: whether the lift may leave its lowest place now.
        """
        now = time.monotonic()
        if now < self._next or max(abs(wish.head), abs(wish.lift)) < TOUCHED:
            return
        self._next = now + PAUSE
        if abs(wish.head) >= TOUCHED:
            angle = self._robot.head_angle.radians + wish.head * HEAD_RADIANS
            within = min(max(angle, body.MIN_HEAD_ANGLE.radians), body.MAX_HEAD_ANGLE.radians)
            self._robot.set_head_angle(within, max_speed=HEAD_SPEED)
        if abs(wish.lift) >= TOUCHED and (free or wish.lift < 0):
            self._lift(self._robot.lift_position.height.mm + wish.lift * LIFT_MM)

    def _lift(self, height: float) -> None:
        self._robot.set_lift_height(min(max(height, LOWEST), HIGHEST), max_speed=limits.LIFT_SPEED)

    def wait_until_down(self) -> bool:
        """Returns:
            True when the lift is down, False when it did not get there in time.

        Raises:
            Halted: Cozmo was told to stop meanwhile.
        """
        self._robot.lower_lift()
        deadline = time.monotonic() + DOWN_SECONDS
        while not self._robot.lift_is_down and time.monotonic() < deadline:
            self._robot.guard.check()
            time.sleep(PAUSE)
        return self._robot.lift_is_down
