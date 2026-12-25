from __future__ import annotations

import contextlib
import time
from dataclasses import dataclass

from ..answers import Reason
from ..body import limits
from ..body.curve import Curve, Place
from ..body.guard import Guard
from ..body.robot import PathEnd, Robot
from .wish import Wish

SECONDS = 0.3
LEAD = 0.15
SPARE = 1.0
SLOWEST = 6.0
SLOWEST_TURN = 0.1
REPORT = 0.15

EDGE = "edge"
CHARGER = "charger"
UNKNOWN_GROUND = "ground"


@dataclass
class Sent:
    curve: Curve
    end: PathEnd
    at: float


def mixed(wish: Wish, fastest: float, on_the_spot: bool) -> tuple[float, float]:
    """Args:
        wish: where the stick points.
        fastest: how fast a track may run, in mm per second.
        on_the_spot: whether it may turn without rolling. After a flat way to an edge its middle stands about a
            centimetre from it, and a turn on the spot swings the back over the edge, where no sensor looks.

    Returns:
        The speed ahead and the turn that belong to it; both shrink together until no track is too fast.
    """
    ahead, turn = wish.ahead * fastest, wish.turn * limits.SEAT_TURN
    if abs(ahead) < SLOWEST:
        ahead = 0.0
    if abs(turn) < SLOWEST_TURN:
        turn = 0.0
    if ahead >= 0.0 and not on_the_spot:
        ahead = max(ahead, abs(turn) / limits.SEAT_TURN * fastest)
    share = max(1.0, (abs(ahead) + abs(turn) * limits.HALF_TRACK_MM) / fastest)
    return ahead / share, turn / share


class Wheels:
    def __init__(self, robot: Robot, guard: Guard) -> None:
        self._robot = robot
        self._guard = guard
        self._sent: list[Sent] = []
        self._blind = contextlib.ExitStack()
        self._backs = False
        self._leaves = False
        robot.motion.backs_up = False

    @property
    def rolling(self) -> bool:
        return bool(self._sent)

    def stand(self) -> None:
        if self._sent:
            self._guard.rest()
        self.drop()

    def drop(self) -> None:
        self._sent.clear()
        self._blind.close()
        self._leaves = self._robot.motion.backs_up = False

    def look(self) -> None:
        if self._robot.lifted:
            return
        motion = self._robot.motion
        if self._backs:
            motion.trail.went_back(motion.here)
        else:
            motion.trail.came(motion.here)

    def go(self, wish: Wish, floor: bool) -> str:
        """Args:
            wish: where the stick points.
            floor: whether Cozmo stands on the floor, where it may back up freely.

        Returns:
            Why the wheels stand still although the stick is held, or an empty text.

        Raises:
            Halted: the wheels were stopped, or did not get any further.
        """
        fastest = limits.SEAT_FAST_SPEED if self._guard.fast else limits.SEAT_SPEED
        ahead, turn = mixed(wish, fastest, floor or self._is_parked())
        if not ahead and not turn or self._reverses(ahead):
            self.stand()
            return ""
        return self._next(ahead, turn, floor) if self._is_ready() else ""

    def _is_ready(self) -> bool:
        return self._due() if self._sent else not self._robot.rolling

    def _is_parked(self) -> bool:
        return self._leaves or self._robot.on_charger or self._robot.on_ramp

    def _next(self, ahead: float, turn: float, floor: bool) -> str:
        if self._is_parked():
            return self._leave(ahead)
        if ahead < 0:
            return self._back(ahead, turn) if floor else self._rewind(-ahead)
        if self._robot.edge:
            self.stand()
            return EDGE
        if not ahead:
            self._robot.motion.forget_ground()
        self._see_or_not()
        self._backs = self._robot.motion.backs_up = False
        self._send(Curve(self._start(), ahead, turn, SECONDS))
        return ""

    def _reverses(self, ahead: float) -> bool:
        return bool(self._sent) and self._sent[-1].curve.ahead * ahead < 0

    def _due(self) -> bool:
        now = time.monotonic()
        last = self._sent[-1]
        for sent in self._sent:
            done = sent.end.done.is_set()
            if done and not sent.end.completed or now > sent.at + 2 * sent.curve.seconds + SPARE:
                self._stuck()
        if not last.end.done.is_set() and last.curve.seconds_left(self._robot.motion.here) > LEAD:
            return False
        return all(sent.end.done.is_set() for sent in self._sent[:-1])

    def _stuck(self) -> None:
        self._guard.halted.wait(REPORT)
        self._guard.check()
        self._guard.halt(Reason.BLOCKED)
        self._guard.check()

    def _leave(self, ahead: float) -> str:
        robot = self._robot
        if ahead <= 0:
            self.stand()
            return CHARGER
        if robot.on_charger and not self._sent:
            robot.charger.docked()
        charger, start = robot.charger.pose, self._start()
        if charger is None:
            self.stand()
            return CHARGER
        along, _ = charger.in_its_frame(start.x, start.y)
        left = limits.CLEAR_OF_RAMP_MM - along
        if left < 1.0:
            self._cleared()
            return ""
        if not self._leaves:
            self._leaves = True
            self._blind.enter_context(self._guard.without_cliff_stop())
        self._send(Curve(start, ahead, 0.0, min(SECONDS, left / ahead)))
        return ""

    def _cleared(self) -> None:
        if self._sent and not self._sent[-1].end.done.is_set():
            return
        self.drop()
        self._robot.motion.forget_ground()

    def _back(self, ahead: float, turn: float) -> str:
        self._backs = True
        self._robot.motion.forget_ground()
        self._see_or_not()
        self._send(Curve(self._start(), ahead, turn, SECONDS))
        return ""

    def _rewind(self, speed: float) -> str:
        motion = self._robot.motion
        self._backs = motion.backs_up = True
        way = motion.trail.way_back(self._start(), speed, SECONDS)
        if way is None:
            if not self.rolling or self._sent[-1].end.done.is_set():
                self.stand()
            return UNKNOWN_GROUND
        self._see_or_not()
        self._send(way)
        return ""

    def _see_or_not(self) -> None:
        if self._robot.edge and not self._guard.blind:
            self._blind.enter_context(self._guard.without_cliff_stop())
        elif not self._robot.edge:
            self._blind.close()

    def _start(self) -> Place:
        if not self._sent or self._sent[-1].end.done.is_set():
            return self._robot.motion.here
        return self._sent[-1].curve.end

    def _send(self, curve: Curve) -> None:
        event_id, end = self._robot.expect_path()
        if not self._guard.wheels:
            self._guard.roll()
        self._robot.motion.forget_lines()
        self._guard.curve(curve, event_id)
        self._sent = [*self._sent[-1:], Sent(curve, end, time.monotonic())]
