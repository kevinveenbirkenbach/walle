from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass

from ..answers import Answer, Halted, Reason
from ..body.battery import Battery
from ..body.guard import Guard
from ..body.robot import Robot
from ..house import House
from .arms import Arms
from .explore import Explorer, anywhere
from .wheels import EDGE, Wheels
from .wish import NOTHING, Wish

BACK = Wish(-1.0, 0.0, 0.0, 0.0, False)
RETREAT_MM = 50.0
RETREAT_SECONDS = 3.0
TICK = 0.02
REST_AFTER_STOP = 1.0
FRESH = 0.35
GONE = 3.0
FLOOR = "floor"
ARMS_REST = frozenset({"quiet", "lifted", "tipped"})
LIFT_IS_UP = "Cozmo could not lower its lift, so it stays where it is."


@dataclass
class Halt:
    told: int
    begun: float
    let_go: bool

    def rests(self, reason: Reason) -> bool:
        return reason is Reason.ORDER and time.monotonic() < self.begun + REST_AFTER_STOP


def _lets_go(wish: Wish, told_to_stop: bool) -> bool:
    """Args:
        wish: what the driver holds.
        told_to_stop: whether an order to stop holds Cozmo; then the head and the lift have to be let go, too.

    Returns:
        Whether that counts as letting go.
    """
    return wish.neutral if told_to_stop else not wish.drives


class Ride:
    def __init__(self, robot: Robot, guard: Guard, house: House, battery: Battery) -> None:
        self.robot = robot
        self._guard = guard
        self._house = house
        self._battery = battery
        self._wheels = Wheels(robot, guard)
        self._arms = Arms(robot)
        self._placed_at = 0.0
        self._halt: Halt | None = None
        self._explorer: Explorer | None = None
        self.place = ""
        self.stopped = ""
        self.why = ""
        self.drives_home = False
        self._came_home = False

    @property
    def explores(self) -> float:
        """Returns:
            For how many seconds it still drives by itself, 0 when somebody holds the stick.
        """
        return self._explorer.seconds_left if self._explorer else 0.0

    def stand_on(self, place: str) -> None:
        self.place = place
        self._placed_at = time.monotonic()

    def explore(self, on: bool) -> None:
        if self.drives_home:
            return
        self._explorer = Explorer(anywhere, self.robot.motion.here) if on else None
        if not on:
            self._wheels.stand()

    def tick(self, wish: Wish, silence: float) -> None:
        """Args:
            wish: what the driver holds now.
            silence: for how many seconds the driver was not heard. Nothing rolls then, and a long one ends exploring.
        """
        self._ask_again_after_a_lift()
        if self.drives_home:
            return
        self._wheels.look()
        if wish.drives or silence > GONE:
            self._explorer = None
        told_to_stop = self._guard.reason is Reason.ORDER
        let_go = silence <= FRESH and _lets_go(wish, told_to_stop)
        halted = self._is_halted(let_go) or self._came_home_just_now(let_go)
        self.why = unfit = self._unfit()
        if self.why:
            self._explorer = None
        if halted or self.why:
            self._wheels.stand()
        else:
            self._move(wish, silence <= FRESH)
        self._move_arms(wish, told_to_stop, unfit)

    def _move_arms(self, wish: Wish, told_to_stop: bool, unfit: str) -> None:
        if not told_to_stop and unfit not in ARMS_REST:
            self._arms.go(wish, not self._guard.parked)

    def _ask_again_after_a_lift(self) -> None:
        if self.place and self.robot.last_lifted >= self._placed_at or self.robot.lifted:
            self.place = ""

    def _came_home_just_now(self, let_go: bool) -> bool:
        """Returns:
            True after a way home, until the driver has let go of the stick once; it would leave the charger again.
        """
        if let_go or self._explorer:
            self._came_home = False
        if self._came_home:
            self.stopped = "home"
        return self._came_home

    def _is_halted(self, let_go: bool) -> bool:
        """Returns:
            True after a stop, until the driver has let go of the stick once.
        """
        told, reason = self._guard.told, self._guard.reason
        if reason is None:
            self._halt = None
            return False
        self._wheels.drop()
        if self._halt is None or self._halt.told != told:
            self._halt = Halt(told, time.monotonic(), False)
        if self._explorer and self._explorer.goes_on(reason):
            self._guard.go_on(told)
            return True
        self._explorer = None
        self.stopped = reason.name.lower()
        self._halt.let_go = self._halt.let_go or let_go
        if self._halt.let_go and not self._halt.rests(reason):
            self._guard.go_on(told)
        return True

    def _unfit(self) -> str:
        reasons = {
            "quiet": self._house.quiet(),
            "lifted": self.robot.lifted,
            "tipped": self.robot.tipped,
            "low": self._battery.low,
            "place": not self.place,
        }
        return next((name for name, holds in reasons.items() if holds), "")

    def _move(self, wish: Wish, heard: bool) -> None:
        if self._explorer:
            wish = self._explored(self._explorer, heard)
        floor = self.place == FLOOR and not self._explorer
        self._guard.fast = wish.fast and floor
        try:
            self.why = self._wheels.go(wish, floor)
        except Halted:
            return
        if self._wheels.rolling:
            self.stopped = ""
        if self._explorer and self._is_at_its_end(self._explorer):
            self.explore(False)
            self.stopped = "stuck"

    def _is_at_its_end(self, explorer: Explorer) -> bool:
        if self.why == EDGE:
            return not explorer.goes_on(Reason.EDGE)
        return explorer.is_stuck(self.why)

    def _explored(self, explorer: Explorer, heard: bool) -> Wish:
        if not explorer.seconds_left:
            self.explore(False)
        return explorer.wish(self.robot.motion.here) if explorer.seconds_left and heard else NOTHING

    def begin_way_home(self, told: int) -> None:
        """Args:
            told: how often the guard had been told to stop when the driver asked; one more order to stop ends it.
        """
        self.drives_home = True
        self._explorer = None
        self._wheels.stand()
        self._guard.go_on(told)

    def _retreat(self) -> None:
        robot, begin, ends = self.robot, self.robot.motion.here, time.monotonic() + RETREAT_SECONDS
        if not robot.edge or self._guard.parked:
            return
        try:
            while time.monotonic() < ends:
                here = robot.motion.here
                self._wheels.look()
                gone = math.dist((begin.x, begin.y), (here.x, here.y))
                if gone >= RETREAT_MM or self._wheels.go(BACK, self.place == FLOOR):
                    return
                time.sleep(TICK)
        finally:
            self._wheels.stand()

    def way_home(self, go: Callable[[], Answer]) -> Answer:
        """Args:
            go: the order that drives home, for which the lift has to be down.

        Returns:
            Its answer.
        """
        try:
            if self._unfit() not in ARMS_REST:
                if not self._arms.wait_until_down():
                    return Answer(False, LIFT_IS_UP)
                self._retreat()
            return go()
        except Halted as halted:
            return Answer(False, str(halted))
        finally:
            self.robot.motion.pushed()
            self._came_home = True
            self.drives_home = False

    def end(self) -> None:
        self._explorer = None
        if not self.drives_home:
            self._wheels.stand()
