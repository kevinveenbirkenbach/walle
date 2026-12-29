from __future__ import annotations

import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from scripts.household.screen import config as settings
from scripts.household.screen import control as controls
from scripts.household.screen import projector, service

DEAD = ("inactive", "failed")
TICK = 1.0
GRACE_SECONDS = 5
SYSTEMCTL_SECONDS = 30
TRIES = 5
PAUSE = 10
ONCE_MORE = 60


@dataclass(frozen=True)
class System:
    connected: Callable[[str], str]
    start: Callable[[str], bool]
    stop: Callable[[str], bool]
    alive: Callable[[str], bool]
    cec: Callable[[str, str], bool]


def _log(text: str) -> None:
    sys.stdout.write(f"{text}\n")
    sys.stdout.flush()


class Director:
    def __init__(self, config: settings.Config, system: System, clock: Callable[[], float]) -> None:
        """Args:
            config: the settings of the screen.
            system: looks for the projector, starts, stops and asks units, and sends HDMI-CEC messages.
            clock: answers the time in seconds.
        """
        self.config = config
        self.system = system
        self.clock = clock
        self.unit = ""
        self.unit_since = 0.0
        self.left: set[str] = set()
        self.kiosk = False
        self.kiosk_next = 0.0
        self.wish = (False, 0.0)
        self.message = ""
        self.tries = 0
        self.wait = 0

    def _control(self) -> controls.Control:
        try:
            return controls.read(self.config.run_dir)
        except controls.ControlError as error:
            _log(f"{error}; the control file starts again with the face")
            return controls.reset(self.config.run_dir, self.clock())

    def _face(self, text: str, unit: str) -> None:
        now = self.clock()

        def change(control: controls.Control) -> controls.Control:
            if control.run != unit:
                return control
            return controls.fallen(control, text, now, now + self.config.card_seconds)

        controls.update(self.config.run_dir, change)

    def _stopped(self, unit: str) -> bool:
        self.system.stop(unit)
        if self.system.alive(unit):
            _log(f"{unit} did not stop and still holds the screen; nothing else starts until it has")
            return False
        return True

    def _kiosk(self, wanted: bool) -> bool:
        alive = self.system.alive(self.config.kiosk_unit)
        if alive:
            self.kiosk_next = 0.0
        if wanted and not alive and self.clock() >= self.kiosk_next:
            _log("the kiosk starts")
            self.system.start(self.config.kiosk_unit)
            self.kiosk_next = self.clock() + ONCE_MORE
        elif not wanted and (alive or self.kiosk):
            _log("the kiosk stops")
            if not self._stopped(self.config.kiosk_unit):
                return False
            self.kiosk_next = 0.0
        self.kiosk = wanted
        return True

    def _release(self) -> bool:
        if self.unit:
            _log(f"{self.unit} gives the screen back")
            if not self._stopped(self.unit):
                return False
            self.unit = ""
        return True

    def _clear(self) -> bool:
        self.left = {unit for unit in self.left if not self._stopped(unit)}
        return not self.left

    def _take(self, unit: str) -> None:
        _log(f"{unit} takes the screen")
        if self.system.start(unit):
            self.unit, self.unit_since = unit, self.clock()
        else:
            self._face("That program did not start.", unit)

    def _native(self, control: controls.Control) -> None:
        unit = control.run
        if unit not in self.config.run_units:
            _log("a unit that is not in SCREEN_RUN_UNITS was asked for; the face stays")
            self._face("That program may not take the screen.", unit)
        elif unit != self.unit:
            if self._release() and self._kiosk(False):
                self._take(unit)
        elif self.clock() - self.unit_since >= GRACE_SECONDS and not self.system.alive(unit):
            _log(f"{unit} ended; the face comes back")
            if self._stopped(unit):
                self._face("", unit)
                self.unit = ""

    def _wished(self, control: controls.Control) -> tuple[bool, float]:
        off = control.show == "off" and not controls.live(control, self.clock())
        silent = not control.asked or (control.card and not control.alarm)
        return off, self.wish[1] if silent else control.asked

    def _power(self, control: controls.Control, plugged: bool) -> None:
        wish = self._wished(control)
        if wish != self.wish:
            self.wish, self.message = wish, "standby" if wish[0] else "wake"
            self.tries, self.wait = TRIES, 0
        if self.message == "standby" and not plugged:
            self.message = ""
        if self.message and self.wait == 0:
            self._send()
        elif self.wait:
            self.wait -= 1

    def _send(self) -> None:
        heard = self.system.cec(self.config.cec_device, self.message)
        self.tries, self.wait = self.tries - 1, PAUSE
        if heard or not self.tries:
            _log(f"projector {self.message}: {'acknowledged' if heard else f'no HDMI-CEC answer after {TRIES} tries'}")
            self.message = ""

    def sweep(self) -> None:
        """Raises:
            ControlError: the control file cannot be read or written.
            OSError: the control file cannot be written.
        """
        control = self._control()
        self.wish = (False, control.asked)
        for unit in self.config.run_units:
            if not self.system.alive(unit):
                continue
            if unit == control.run:
                self.unit, self.unit_since = unit, self.clock()
            else:
                _log(f"{unit} still holds the screen from an earlier start; it stops")
                self.left.add(unit)
        self._clear()

    def close(self) -> None:
        self._clear()
        self._release()
        self.system.stop(self.config.kiosk_unit)

    def _unplugged(self, control: controls.Control) -> None:
        self._clear()
        self._release()
        self._kiosk(False)
        if control.run:
            self._face("", control.run)

    def step(self) -> None:
        try:
            control = self._control()
            plugged = bool(self.system.connected(self.config.connector))
            self._power(control, plugged)
            if not plugged:
                self._unplugged(control)
            elif control.run:
                if self._clear():
                    self._native(control)
            elif self._clear() and self._release():
                self._kiosk(True)
        except (controls.ControlError, OSError) as error:
            _log(f"{error}; the next round tries again")


def holds(status: str) -> bool:
    """Args:
        status: the word systemctl is-active printed for a unit, empty when it printed none.

    Returns:
        Whether the unit may still hold the screen. Only a unit that systemd calls inactive or failed does not.
    """
    return status not in DEAD


def _systemctl(*arguments: str) -> tuple[bool, str]:
    try:
        done = subprocess.run(["systemctl", *arguments], capture_output=True, text=True, timeout=SYSTEMCTL_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        _log(f"systemctl {' '.join(arguments)} took longer than {SYSTEMCTL_SECONDS} seconds")
        return False, ""
    return done.returncode == 0, done.stdout.strip()


def _system() -> System:
    return System(
        connected=projector.connected,
        start=lambda unit: _systemctl("start", "--no-block", unit)[0],
        stop=lambda unit: _systemctl("stop", unit)[0],
        alive=lambda unit: holds(_systemctl("is-active", unit)[1]),
        cec=projector.cec,
    )


def _loop(config: settings.Config, stop: threading.Event) -> None:
    director = Director(config, _system(), time.time)
    try:
        director.sweep()
        while not stop.is_set():
            director.step()
            stop.wait(TICK)
    finally:
        director.close()


def main() -> int:
    """Returns:
        0 after a stop signal, 1 after an error; walle-screen.service starts the director again.
    """
    return service.run("director", _loop)


if __name__ == "__main__":
    sys.exit(main())
