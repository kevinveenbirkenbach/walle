from __future__ import annotations

import logging
import math
import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial

from ..answers import Answer, Reason
from ..body.guard import Guard
from ..body.robot import Robot
from ..house import CAMERA_REFUSED, House
from ..orders import Orders
from ..settings import Settings
from . import actions
from .ride import FRESH, Ride
from .shared import Latest
from .view import View
from .wish import NOTHING, Message, Wish

LOG = logging.getLogger("walle_cozmo.seat")
TICK = 0.02
MS = 1000
LATE_MS = 1000
FREE_SECONDS = 30.0
FIRST_SECONDS = 5.0
FACE = "face"
ENDED_BY_A_STOP = frozenset({"do", "say", "explore"})
MAX_VIEWERS = 8
BROKEN = Answer(False, "Cozmo broke off, because its program made a mistake. The log of the service says which.")


def now_ms() -> int:
    return int(time.monotonic() * MS)


class Seat:
    def __init__(self, settings: Settings, orders: Orders, guard: Guard, house: House) -> None:
        self._settings = settings
        self._orders = orders
        self._guard = guard
        self._house = house
        self._lock = threading.RLock()
        self._holder: object = None
        self._ride: Ride | None = None
        self._view: View | None = None
        self._wish: Wish = NOTHING
        self._wish_at = self._touched = 0.0
        self._wants_camera = True
        self._late = self._drives_home = self._heard = False
        self._errand: threading.Thread | None = None
        self._errand_told = 0
        self._done = {"number": 0, "name": "", "ok": True, "sentence": ""}
        self.frames = Latest()
        self._viewers = 0

    def take(self, holder: object) -> Answer | None:
        """Args:
            holder: who sits down; any object that is this driver alone.

        Returns:
            Why the seat cannot be taken, or None.
        """
        with self._lock:
            refusal = self._orders.take_seat()
            if refusal:
                return refusal
            self._holder = holder
            self._touched = self._wish_at = time.monotonic()
            self._wish, self._wants_camera, self._late, self._heard = NOTHING, True, False, False
            self._guard.seated = True
        threading.Thread(target=self._hold, args=(holder,), daemon=True, name="seat").start()
        LOG.info("a driver took the seat")
        return None

    def is_held_by(self, holder: object) -> bool:
        return self._holder is holder

    def leave(self, holder: object) -> None:
        with self._lock:
            if self._holder is not holder:
                return
            self._holder = None
            try:
                if not self._drives_home:
                    self._stop()
                    self._errand = None
                self._leave_ride()
            finally:
                if not self._drives_home:
                    self._get_up()
        LOG.info("the seat is free")

    def _get_up(self) -> None:
        self._guard.seated = self._guard.fast = False
        self._orders.free_seat()

    def hear(self, holder: object, message: Message) -> None:
        """Args:
            holder: who sends it.
            message: what the driver wants; without the seat it moves nothing.
        """
        with self._lock:
            if self._holder is not holder:
                return
            self._heard = True
            told = self._guard.told
            self._late = not 0 <= now_ms() - message.seen <= LATE_MS or self._is_overtaken(message)
            if message.kind == "stop":
                self._stop()
            elif message.kind == "leave":
                self.leave(holder)
            elif not self._late:
                self._do(message, told)

    def _is_overtaken(self, message: Message) -> bool:
        return message.kind in ENDED_BY_A_STOP and message.seen < int(self._guard.told_at * MS)

    def _do(self, message: Message, told: int) -> None:
        now = time.monotonic()
        if message.kind == "wish":
            self._wish, self._wish_at = message.value, now
            if not message.value.neutral and not self._orders.battery.low:
                self._touched = now
            return
        self._touched = now
        if message.kind == "camera":
            self._wants_camera = message.value
        elif message.kind == "say":
            self._begin_errand("say", "say", message.value, told)
        elif message.kind == "do":
            action = actions.BY_NAME[message.value]
            self._begin_errand(action.name, action.order, action.argument, told)
        elif self._ride:
            self._change_ride(self._ride, message)

    def _change_ride(self, ride: Ride, message: Message) -> None:
        if message.kind == "explore":
            self._hold_still()
            ride.explore(message.value)
        elif message.seen >= MS * ride.robot.last_lifted:
            self._hold_still()
            ride.stand_on(message.value)

    def _hold_still(self) -> None:
        self._wish, self._wish_at = NOTHING, time.monotonic() - 2 * FRESH

    def _stop(self) -> None:
        self._hold_still()
        self._guard.halt(Reason.ORDER)
        robot = self._orders.robot
        if robot:
            robot.cancel_anim()

    def _begin_errand(self, name: str, order: str, argument: str, told: int) -> None:
        if order == FACE and self._ride:
            self._ride.robot.show(argument)
            return
        goes_home = order == actions.HOME and self._ride is not None
        if self._is_busy() and not (goes_home and self._hangs_after_a_stop(told)):
            self._note(name, Answer(False, "Cozmo is still busy with the last thing."))
            return
        run = partial(self._orders.errand, order, argument, told)
        if goes_home:
            self._ride.begin_way_home(told)
            self._drives_home = True
            run = partial(self._ride.way_home, run)
        self._errand_told = told
        self._errand = threading.Thread(
            target=self._run_errand, args=(name, run, goes_home, self._holder), daemon=True, name="errand"
        )
        self._errand.start()

    def _hangs_after_a_stop(self, told: int) -> bool:
        return not self._drives_home and self._errand_told != told

    def _run_errand(self, name: str, run: Callable[[], Answer], goes_home: bool, driver: object) -> None:
        answer = BROKEN
        try:
            answer = run()
        finally:
            with self._lock:
                if self._holder is driver:
                    self._note(name, answer)
                if goes_home:
                    self._drives_home = False
                    if self._holder is None:
                        self._get_up()

    def _note(self, name: str, answer: Answer) -> None:
        number = self._done["number"] + 1
        self._done = {"number": number, "name": name, "ok": answer.ok, "sentence": answer.sentence}

    def _is_busy(self) -> bool:
        return self._errand is not None and self._errand.is_alive()

    def _hold(self, holder: object) -> None:
        try:
            while self._holder is holder:
                with self._lock:
                    if self._holder is holder:
                        self._tick(holder)
                time.sleep(TICK)
        finally:
            self.leave(holder)

    def _tick(self, holder: object) -> None:
        now, robot = time.monotonic(), self._orders.robot
        if self._is_busy() or self._ride and self._ride.explores:
            self._touched = now
        if now - self._touched > self._patience():
            self.leave(holder)
            return
        if self._ride and self._ride.robot is not robot:
            self._leave_ride()
        if robot is None:
            return
        if self._ride is None:
            self._begin_ride(robot)
        silence = now - self._wish_at
        self._ride.tick(self._wish if silence <= FRESH else NOTHING, silence)

    def _patience(self) -> float:
        return FREE_SECONDS if self._heard else min(FIRST_SECONDS, FREE_SECONDS)

    def _begin_ride(self, robot: Robot) -> None:
        self._ride = Ride(robot, self._guard, self._house, self._orders.battery)
        self._view = View(self.frames, self.why_dark, lambda: bool(self._ride and self._ride.drives_home))
        threading.Thread(target=self._view.run, args=(robot,), daemon=True, name="view").start()

    def _leave_ride(self) -> None:
        if self._ride is None:
            return
        self._view.end()
        self._ride.end()
        self._ride = self._view = None

    @contextmanager
    def watched(self) -> Iterator[None]:
        """Raises:
            BlockingIOError: too many watch already.
        """
        with self._lock:
            if self._viewers >= MAX_VIEWERS:
                raise BlockingIOError("too many watch already")
            self._viewers += 1
        try:
            yield
        finally:
            with self._lock:
                self._viewers -= 1

    def why_dark(self) -> str:
        """Returns:
            Why there is no picture, as one word for the page, or an empty text while there may be one.
        """
        shown = self._holder is not None and self._wants_camera
        if not shown and (use := self._unseen_use()):
            return use
        if self._holder is None:
            return "free"
        if self._orders.robot is None:
            return "asleep"
        if not self._wants_camera:
            return "off"
        refusal = self._house.camera_refusal()
        if refusal:
            return self._word_for(refusal)
        return "" if self._viewers else "nobody"

    def _unseen_use(self) -> str:
        """Returns:
            What the camera is on for while nobody drives with it, as one word for the page, or an empty text.
        """
        robot = self._orders.robot
        if not (robot and robot.sees and self._guard.camera_on):
            return ""
        return "look" if self._orders.looks else "searching"

    def _word_for(self, refusal: str) -> str:
        if os.path.lexists(self._settings.mute_file):
            return "muted"
        return next((state for state, sentence in CAMERA_REFUSED.items() if sentence == refusal), "unknown")

    def state(self, holder: object) -> dict[str, object]:
        """Args:
            holder: who asks.

        Returns:
            What the page shows, in words and numbers.
        """
        with self._lock:
            seat = "free" if self._holder is None else "yours" if self._holder is holder else "taken"
            robot = self._orders.robot
            state = {"tick": now_ms(), "seat": seat, "camera": self.why_dark(), "robot": self._robot_word(robot)}
            state["quiet"] = self._house.quiet()
            if robot:
                state |= self._body(robot)
            if self._ride:
                state |= self._drive()
            if seat == "yours":
                left = FREE_SECONDS - (time.monotonic() - self._touched)
                state |= {"done": self._done, "frees_in": max(0, math.ceil(left)), "late": self._late}
            return state

    @staticmethod
    def _robot_word(robot: Robot | None) -> str:
        if robot is None:
            return "asleep"
        return "silent" if robot.silent else "awake"

    def _body(self, robot: Robot) -> dict[str, object]:
        return {
            "battery": round(robot.battery_voltage, 2),
            "low": self._orders.battery.low,
            "charger": robot.on_charger,
            "lifted": robot.lifted,
            "edge": robot.edge and not robot.on_charger,
        }

    def _drive(self) -> dict[str, object]:
        ride = self._ride
        return {
            "place": ride.place,
            "why": ride.why,
            "stopped": ride.stopped,
            "explores": math.ceil(ride.explores),
            "home": ride.drives_home,
            "busy": self._is_busy(),
        }
