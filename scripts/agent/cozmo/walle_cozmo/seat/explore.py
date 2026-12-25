from __future__ import annotations

import math
import random
import time
from collections.abc import Callable

from ..answers import Reason
from ..body.curve import Place, wrap
from .wheels import UNKNOWN_GROUND
from .wish import Wish

MINUTES = 5.0
AHEAD, SLOW = 0.8, 0.6
ROUND = 0.4
BENDS = 0.5
FREE_MM = 100.0
CLOSE = math.radians(8.0)
BACK_SECONDS = 1.9
TURN_SECONDS = 12.0
STUCK_SECONDS = 1.0
LEGS_MM = (250.0, 700.0)
AWAY = (math.radians(100.0), math.radians(170.0))
BEND = math.radians(75.0)
ROUNDS = 6

Goal = Callable[[Place], float]


def anywhere(_: Place) -> float:
    """Args:
        _: where Cozmo stands.

    Returns:
        How far to turn before the next way, in radians. Another goal, such as one of walle, takes this place.
    """
    return random.uniform(-BEND, BEND)


class Explorer:
    def __init__(self, goal: Goal, here: Place) -> None:
        self._goal = goal
        self._ends_at = time.monotonic() + MINUTES * 60
        self._until = self._stuck_since = 0.0
        self._heading = 0.0
        self._side = random.choice((-1.0, 1.0))
        self._rounds = 0
        self._begin_leg(here)

    @property
    def seconds_left(self) -> float:
        return max(0.0, self._ends_at - time.monotonic())

    def goes_on(self, reason: Reason) -> bool:
        """Args:
            reason: why the wheels were stopped.

        Returns:
            True when it goes on in another direction, False when the ride is over.
        """
        if reason is not Reason.EDGE:
            return False
        if self._leg == self._turn:
            self._side = -self._side
        self._rounds += 1
        self._until = time.monotonic() + BACK_SECONDS
        self._leg = self._back
        return self._rounds <= ROUNDS

    def is_stuck(self, why: str) -> bool:
        """Args:
            why: why the wheels stand still, or an empty text.

        Returns:
            True when it has not got any further for a while.
        """
        now = time.monotonic()
        if not why or why == UNKNOWN_GROUND:
            self._stuck_since = 0.0
            self._until = 0.0 if why else self._until
            return False
        self._stuck_since = self._stuck_since or now
        return now - self._stuck_since > STUCK_SECONDS

    def wish(self, here: Place) -> Wish:
        """Args:
            here: where Cozmo stands.

        Returns:
            Where it wants to go now.
        """
        wish = self._leg(here)
        while wish is None:
            wish = self._leg(here)
        return wish

    def _begin_leg(self, here: Place) -> None:
        self._from, self._far = here, random.uniform(*LEGS_MM)
        self._leg: Callable[[Place], Wish | None] = self._ahead

    def _turn_by(self, here: Place, angle: float) -> None:
        self._heading, self._side = wrap(here.heading + angle), math.copysign(1.0, angle)
        self._until = time.monotonic() + TURN_SECONDS
        self._leg = self._turn

    def _ahead(self, here: Place) -> Wish | None:
        gone = math.dist((here.x, here.y), (self._from.x, self._from.y))
        self._rounds = 0 if gone > FREE_MM else self._rounds
        if gone < self._far:
            return Wish(AHEAD, 0.0, 0.0, 0.0, False)
        self._turn_by(here, self._goal(here))
        return None

    def _turn(self, here: Place) -> Wish | None:
        if abs(wrap(self._heading - here.heading)) > CLOSE and time.monotonic() < self._until:
            return Wish(ROUND, self._side * BENDS, 0.0, 0.0, False)
        self._begin_leg(here)
        return None

    def _back(self, here: Place) -> Wish | None:
        if time.monotonic() < self._until:
            return Wish(-SLOW, 0.0, 0.0, 0.0, False)
        self._turn_by(here, self._side * random.uniform(*AWAY))
        return None
