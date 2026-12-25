from __future__ import annotations

import math
import threading
import time
from dataclasses import replace
from itertools import pairwise

from . import limits
from .curve import STRAIGHT, Curve, Place, wrap

STEP = 2.0
SHORTEST = 1.0
ASIDE = 5.0
SAME_HEADING = math.radians(3.0)
JUMP = 10.0
MOST = limits.MAX_BACK_MM - STEP


def _far(one: Place, other: Place) -> float:
    return math.dist((one.x, one.y), (other.x, other.y))


def _gap(one: Place, other: Place) -> float:
    """Returns:
        How far a track rolls from one place to the other, in mm.
    """
    return _far(one, other) + limits.HALF_TRACK_MM * abs(wrap(other.heading - one.heading))


class Trail:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._steps: list[tuple[Place, float]] = []

    def clear(self) -> None:
        with self._lock:
            self._steps.clear()

    def came(self, here: Place) -> None:
        """Args:
            here: where Cozmo stands now, on a way that is not a way back.
        """
        now = time.monotonic()
        with self._lock:
            if not self._steps or _gap(self._steps[-1][0], here) >= STEP:
                self._cut_loop(here)
                self._steps.append((here, now))
            while self._steps and (self._steps[0][1] < now - limits.GROUND_SECONDS or self._length() > MOST):
                self._steps.pop(0)

    def _cut_loop(self, here: Place) -> None:
        for at, (place, _) in enumerate(self._steps):
            if _gap(place, here) < STEP:
                del self._steps[at:]
                return

    def _length(self) -> float:
        places = [place for place, _ in self._steps]
        return sum(_far(one, other) for one, other in pairwise(places))

    def straight_behind(self, here: Place) -> float:
        """Args:
            here: where Cozmo stands now.

        Returns:
            How many mm straight behind it Cozmo has rolled over without a bend.
        """
        oldest, known = time.monotonic() - limits.GROUND_SECONDS, 0.0
        ahead_x, ahead_y = math.cos(here.heading), math.sin(here.heading)
        with self._lock:
            steps = self._steps[::-1]
        for place, at in steps:
            x, y = here.x - place.x, here.y - place.y
            bent = abs(wrap(place.heading - here.heading)) > SAME_HEADING
            if at < oldest or bent or abs(y * ahead_x - x * ahead_y) > ASIDE:
                break
            known = max(known, x * ahead_x + y * ahead_y)
        return known

    def went_back(self, here: Place) -> None:
        """Args:
            here: where Cozmo stands now, on the way back; what lies ahead of it is no way back any more.
        """
        with self._lock:
            del self._steps[self._nearest(here) + 1 :]

    def _nearest(self, here: Place) -> int:
        gaps = [_gap(place, here) for place, _ in self._steps]
        return max(range(len(gaps)), key=lambda at: (-gaps[at], at)) if gaps else 0

    def way_back(self, start: Place, speed: float, seconds: float) -> Curve | None:
        """Args:
            start: where the way back goes on.
            speed: how fast the faster track runs, in mm per second.
            seconds: about how long the curve may last.

        Returns:
            The next short curve back the way it came, or None when it knows no more ground.
        """
        now, best, reach = time.monotonic(), None, speed * seconds
        with self._lock:
            behind = self._steps[: self._nearest(start)]
        for place, at in reversed(behind):
            gap = _gap(start, place)
            if at < now - limits.GROUND_SECONDS or gap > reach + (0.0 if best else JUMP):
                break
            curve = self._curve(start, place, speed)
            if curve and _gap(curve.end, place) <= ASIDE:
                best = curve
        return best and replace(best, seconds=min(best.seconds, seconds))

    @staticmethod
    def _curve(start: Place, target: Place, speed: float) -> Curve | None:
        """Returns:
            The curve that rolls back to the target, or None when Cozmo stands there already.
        """
        sweep, length = wrap(target.heading - start.heading), _far(start, target)
        if length + limits.HALF_TRACK_MM * abs(sweep) < SHORTEST:
            return None
        if abs(sweep) > STRAIGHT:
            length *= sweep / 2 / math.sin(sweep / 2)
        lasts = max((length + limits.HALF_TRACK_MM * abs(sweep)) / speed, abs(sweep) / limits.SEAT_TURN)
        return Curve(start, -length / lasts, sweep / lasts, lasts)
