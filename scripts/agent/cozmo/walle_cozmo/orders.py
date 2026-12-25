from __future__ import annotations

import io
import math
import re
import threading
import time
from collections.abc import Callable

from pycozmo import audio

from . import faces, voice
from .answers import Answer, Halted, OrderFailed, Reason, Refused
from .body import eye, limits, stick
from .body.battery import Battery
from .body.guard import Guard
from .body.home import Home
from .body.robot import Robot
from .house import House
from .settings import Settings

SILENT = "Cozmo is awake, but it does not answer right now."
LOW = "The battery of Cozmo is low, so it only drives to its charger."
WHOLE = re.compile(r"[+-]?[0-9]{1,6}")
STILL_SECONDS = 1.0
STOPPING_SECONDS = 0.15
SOUND_SPARE = 5.0
REPLY_SECONDS = 2.0
UNHEARD = "Cozmo did not finish the message."
DRIVER = "a driver"


class Orders:
    def __init__(self, settings: Settings, key: str, house: House, guard: Guard) -> None:
        self._settings = settings
        self._key = key
        self._house = house
        self._guard = guard
        self._desk = threading.RLock()
        self._running = ""
        self._begun = threading.local()
        self.battery = Battery()
        self.robot: Robot | None = None
        self._long: dict[str, Callable[[Robot, str], Answer]] = {
            "look": self._look,
            "say": self._say,
            "sound": self._sound,
            "face": self._show,
            "drive": self._drive,
            "turn": self._turn,
            "go-home": self._go_home,
        }

    @property
    def looks(self) -> bool:
        """Returns:
            True while somebody gets one picture from look.
        """
        return self._running == "look"

    def handle(self, command: str, argument: str) -> Answer:
        """Args:
            command: what to do.
            argument: the text, name or number that belongs to it, or an empty text.

        Returns:
            Whether it worked, one sentence, and the picture of look.
        """
        if command == "status":
            return self._status()
        if command == "stop":
            return self._stop()
        if command not in self._long:
            return Answer(False, f"Cozmo knows no order named {command}.")
        return self._claim(command) or self.carry_out(command, argument)

    def _claim(self, command: str) -> Answer | None:
        with self._desk:
            if self._running:
                return Answer(False, f"Cozmo is busy with {self._running}. Ask again in a moment, or say stop.")
            robot = self.robot
            if robot is None:
                return Answer(False, stick.absence())
            if robot.silent:
                return Answer(False, SILENT)
            self._running = command
            self._begun.told = self._guard.told
            self._guard.begin()
        return None

    def take_seat(self) -> Answer | None:
        """Returns:
            Why nobody can drive now, or None when the seat is taken and every other order gets busy.
        """
        return self._claim(DRIVER)

    def free_seat(self) -> None:
        with self._desk:
            if self._running == DRIVER:
                self._running = ""

    def claim_way_home(self) -> bool:
        """Returns:
            True when the battery sends Cozmo home now; carry_out has to follow then.
        """
        with self._desk:
            if not self.battery.wants_home or self._claim("go-home"):
                return False
            self.battery.rest()
            return True

    def carry_out(self, command: str, argument: str) -> Answer:
        """Args:
            command: the order that was claimed.
            argument: what belongs to it, or an empty text.

        Returns:
            Whether it worked, one sentence, and the picture of look.
        """
        try:
            return self._do(command, argument)
        finally:
            with self._desk:
                self._running = ""

    def errand(self, command: str, argument: str, told: int) -> Answer:
        """Args:
            command: what the driver in the seat wants besides driving.
            argument: what belongs to it, or an empty text.
            told: how often the guard had been told to stop when the driver asked for it.

        Returns:
            Whether it worked, and one sentence.
        """
        self._begun.told = told
        return self._do(command, argument)

    def _do(self, command: str, argument: str) -> Answer:
        robot = self.robot
        try:
            return self._long[command](robot, argument) if robot else Answer(False, stick.absence())
        except OrderFailed as failure:
            return Answer(False, str(failure))

    def _status(self) -> Answer:
        robot = self.robot
        if robot is None:
            return Answer(False, stick.absence())
        if robot.silent:
            return Answer(False, SILENT)
        place = "sits on its charger" if robot.on_charger else "stands off its charger"
        if robot.lifted:
            place = "is in somebody's hands"
        elif robot.tipped:
            place = "has tipped over"
        parts = [f"Cozmo is awake and {place}", f"its battery has {robot.battery_voltage:.2f} V"]
        if self.battery.low:
            parts.append("that is low")
        parts.append(f"it is busy with {self._running}" if self._running else "it is free")
        if robot.last_lifted:
            parts.append(f"somebody lifted it {round(time.monotonic() - robot.last_lifted)} seconds ago")
        return Answer(True, ", ".join(parts) + ".")

    def _stop(self) -> Answer:
        with self._desk:
            self._guard.halt(Reason.ORDER)
            self.battery.rest()
        robot = self.robot
        if robot is None:
            return Answer(True, "There is no connection to Cozmo, so walle moves nothing.")
        robot.cancel_anim()
        begin = time.monotonic()
        while time.monotonic() < begin + STILL_SECONDS:
            reported = robot.last_report > begin + STOPPING_SECONDS
            if reported and not robot.rolling and self._running in ("", DRIVER):
                return Answer(True, "Cozmo stands still.")
            time.sleep(0.02)
        if robot.silent:
            return Answer(False, "Cozmo does not answer right now. Its last short path ends by itself.")
        if robot.rolling:
            return Answer(False, "Cozmo was told to stop, but it still reports turning wheels.")
        return Answer(True, "Cozmo stands still.")

    def _look(self, robot: Robot, argument: str) -> Answer:
        _nothing("look", argument)
        return Answer(True, "Cozmo took one picture and kept none.", eye.look(robot, self._guard, self._house))

    def _say(self, robot: Robot, argument: str) -> Answer:
        if not argument.strip():
            raise Refused('say needs the text, for example: walle-cozmo say "Dinner is ready".')
        if len(argument) > voice.MAX_TEXT:
            raise Refused(f"Cozmo says at most {voice.MAX_TEXT} characters at once.")
        self._not_quiet("stays silent")
        self._play(robot, voice.fetch(self._settings, self._key, argument))
        return Answer(True, "Cozmo said it.")

    def _sound(self, robot: Robot, argument: str) -> Answer:
        _nothing("sound", argument)
        self._not_quiet("stays silent")
        self._play(robot, voice.chirp())
        return Answer(True, "Cozmo made its sound.")

    def _go_on(self) -> None:
        if self._guard.told != self._begun.told:
            raise Halted(Reason.ORDER)

    def _play(self, robot: Robot, sound: bytes) -> None:
        packets = audio.load_wav(io.BytesIO(voice.to_robot(sound)))
        self._go_on()
        self._not_quiet("stays silent")
        robot.audio_done.clear()
        robot.anim_controller.play_audio(packets)
        deadline = time.monotonic() + len(packets) * voice.FRAME_SAMPLES / voice.RATE + SOUND_SPARE
        while not robot.audio_done.wait(0.05):
            self._go_on()
            if time.monotonic() > deadline or robot.lost.is_set():
                robot.cancel_anim()
                raise Refused(UNHEARD)
        self._go_on()
        self._still_there(robot)

    @staticmethod
    def _still_there(robot: Robot) -> None:
        sent = time.monotonic()
        while robot.last_report < sent:
            if time.monotonic() > sent + REPLY_SECONDS:
                raise Refused(UNHEARD)
            time.sleep(0.02)

    def _show(self, robot: Robot, argument: str) -> Answer:
        if argument not in faces.FACES:
            raise Refused(f"face needs one of these names: {', '.join(faces.FACES)}.")
        robot.show(argument)
        self._still_there(robot)
        return Answer(True, f"Cozmo shows the face {argument}.")

    def _drive(self, robot: Robot, argument: str) -> Answer:
        distance = _number("drive", "millimetres", argument, limits.MAX_ORDER_MM)
        self._fit_to_drive(robot)
        parked = robot.on_charger or robot.on_ramp
        if parked and distance < limits.MIN_LEAVE_MM:
            raise Refused(f"Cozmo sits on its charger. It needs at least {limits.MIN_LEAVE_MM} mm ahead to get off.")
        if distance > 0 and robot.edge and not parked:
            raise Refused("Cozmo sees an edge in front of it. Drive back first, or lift it to the middle of the table.")
        known = math.floor(robot.motion.known_behind)
        if -distance > known:
            raise Refused(f"Cozmo cannot see an edge behind it. It backs up over known ground only: {known} mm now.")
        with self._guard.driving(abs(distance), 0.0):
            robot.motion.drive(distance)
        return Answer(True, f"Cozmo drove {abs(distance)} mm {'ahead' if distance > 0 else 'back'}.")

    def _turn(self, robot: Robot, argument: str) -> Answer:
        degrees = _number("turn", "degrees", argument, limits.MAX_ORDER_DEGREES)
        self._fit_to_drive(robot)
        if robot.on_charger or robot.on_ramp:
            raise Refused(f"Cozmo sits on its charger. Drive at least {limits.MIN_LEAVE_MM} mm ahead first.")
        if robot.edge:
            raise Refused("Cozmo sees an edge in front of it. Drive back first, or lift it to the middle of the table.")
        with self._guard.driving(0.0, math.radians(abs(degrees))):
            robot.motion.turn(math.radians(degrees))
        return Answer(True, f"Cozmo turned {abs(degrees)} degrees to the {'left' if degrees > 0 else 'right'}.")

    def _go_home(self, robot: Robot, argument: str) -> Answer:
        _nothing("go-home", argument)
        if not robot.on_charger:
            self._upright(robot)
        self.battery.rest()
        with self._guard.driving(limits.HOME_MM, limits.HOME_RADIANS):
            return Answer(True, Home(robot, self._guard, self._house).go())

    def _fit_to_drive(self, robot: Robot) -> None:
        self._upright(robot)
        if self.battery.low:
            raise Refused(LOW)

    def _upright(self, robot: Robot) -> None:
        self._not_quiet("does not drive")
        if robot.lifted:
            raise Refused("Somebody holds Cozmo, so it does not drive.")
        if robot.tipped:
            raise Refused("Cozmo has tipped over. Please put it on its wheels.")

    def _not_quiet(self, what: str) -> None:
        reason = self._house.quiet()
        if reason:
            raise Refused(f"{reason}, so Cozmo {what}.")


def _nothing(command: str, argument: str) -> None:
    if argument:
        raise Refused(f"{command} takes nothing after it.")


def _number(command: str, unit: str, argument: str, most: int) -> int:
    if not WHOLE.fullmatch(argument):
        raise Refused(f"{command} needs a whole number of {unit}, for example: walle-cozmo {command} 90.")
    value = int(argument)
    if value == 0:
        raise Refused(f"{command} needs a number other than 0.")
    if abs(value) > most:
        raise Refused(f"{command} takes at most {most} {unit} per order.")
    return value
