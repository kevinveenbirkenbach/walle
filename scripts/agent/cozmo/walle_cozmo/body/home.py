from __future__ import annotations

import math
import time
from collections.abc import Callable

from pycozmo import charger_handling as dock
from pycozmo import robot as body
from pycozmo.cube_handling import Cancelled

from ..answers import Halted, Refused
from ..house import House
from . import limits
from .guard import Guard
from .robot import Robot

RETREAT_MM = 50.0
MOVE_MM = 200.0
MOVE_RADIANS = math.radians(90.0)
SPOT_MM = 40.0


class Leash:
    def __init__(self, guard: Guard, house: House) -> None:
        self._guard = guard
        self._house = house

    def is_set(self) -> bool:
        return self._guard.halted.is_set() or bool(self._house.camera_refusal())

    def wait(self, seconds: float) -> bool:
        """Args:
            seconds: how long to pause.

        Returns:
            True as soon as the search for the charger has to end.
        """
        deadline = time.monotonic() + seconds
        while not self.is_set():
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            self._guard.halted.wait(min(left, 0.1))
        return True


class Home:
    def __init__(self, robot: Robot, guard: Guard, house: House) -> None:
        self._robot = robot
        self._guard = guard
        self._house = house
        self._start = robot.pose
        self._leash = Leash(guard, house)

    def go(self) -> str:
        """Returns:
            The sentence that says the robot is on its charger.

        Raises:
            Refused: it did not get there; the text says where it stands.
            Halted: the wheels were stopped.
        """
        if self._robot.on_charger:
            return "Cozmo already sits on its charger."
        self._see()
        self._robot.set_lift_height(body.MIN_LIFT_HEIGHT.mm)
        for attempt in range(1, limits.HOME_TRIES + 1):
            if self._try(self._attempt):
                return "Cozmo is back on its charger."
            if attempt < limits.HOME_TRIES:
                self._try(self._elsewhere)
        raise Refused(f"Cozmo did not get onto its charger in {limits.HOME_TRIES} tries. {self.whereabouts()}")

    def _try(self, step: Callable[[], bool]) -> bool:
        try:
            with self._robot.seeing():
                return step()
        except (Halted, Cancelled):
            with self._guard.without_cliff_stop():
                self._guard.recover()
                self._retreat()
            self._see()
            return False

    def _retreat(self) -> None:
        distance = min(RETREAT_MM, self._robot.motion.known_behind)
        if self._robot.edge and distance >= 1.0:
            self._robot.motion.back(distance)

    def _attempt(self) -> bool:
        robot, leash = self._robot, self._leash
        if robot.charger.pose is None and not dock.find_charger(robot, leash):
            return False
        if not dock.go_to_predock(robot, leash):
            robot.charger.forget()
            return False
        with self._guard.docking():
            docked = dock.back_onto_charger(robot, self._guard.halted)
        if docked:
            robot.charger.aim += dock.AIM_LEARNING * robot.charger.last_lateral
            return True
        self._aim_better()
        return False

    def _see(self) -> None:
        refusal = self._house.camera_refusal()
        if refusal:
            self._wait_in_front(refusal)

    def _aim_better(self) -> None:
        charger = self._robot.charger
        if charger.last_held == "left":
            charger.aim -= dock.AIM_STEP
        elif charger.last_held == "right":
            charger.aim += dock.AIM_STEP
        elif charger.last_end_offset is not None and abs(charger.last_end_offset) > dock.END_OFFSET_MIN:
            shift = dock.AIM_END_GAIN * charger.last_end_offset
            charger.aim -= max(-dock.AIM_END_MAX, min(dock.AIM_END_MAX, shift))

    def _elsewhere(self) -> bool:
        robot = self._robot
        pose = robot.charger.pose
        if pose is not None:
            along, _ = pose.in_its_frame(robot.pose.position.x, robot.pose.position.y)
            if along < dock.OUT_DISTANCE:
                robot.motion.forward(dock.OUT_DISTANCE - along)
            return True
        robot.motion.forward(MOVE_MM)
        robot.motion.turn(MOVE_RADIANS)
        return True

    def _wait_in_front(self, refusal: str) -> None:
        pose = self._robot.charger.pose
        if pose is None:
            raise Refused(f"{refusal} Without it Cozmo cannot find its charger. {self.whereabouts()}")
        spot = dock.predock_pose(pose)
        self._robot.go_to_pose(spot)
        raise Refused(f"{refusal} Cozmo waits in front of its charger. Please put it on.")

    def whereabouts(self) -> str:
        """Returns:
            The sentence that says where the robot stands.
        """
        here = self._robot.pose
        charger = self._robot.charger.pose
        if charger is not None:
            along, left = charger.in_its_frame(here.position.x, here.position.y)
            side = "left" if left >= 0 else "right"
            place = "in front of" if along >= 0 else "behind"
            return f"It stands {_cm(abs(along))} {place} its charger and {_cm(abs(left))} to the {side}."
        if here.origin_id != self._start.origin_id:
            return "It was lifted on the way and does not know where it stands."
        start = self._start.position
        distance = math.hypot(here.position.x - start.x, here.position.y - start.y)
        return f"It stands {_cm(distance)} from where it set off and does not see its charger."


def _cm(distance: float) -> str:
    return f"{round(distance / 10)} cm"
