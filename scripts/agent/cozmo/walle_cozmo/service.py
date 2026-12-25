from __future__ import annotations

import contextlib
import logging
import os
import pwd
import signal
import socket
import struct
import sys
import threading
from pathlib import Path

from . import faces, post
from .answers import Answer, Reason
from .body.guard import Guard
from .body.robot import Robot
from .body.stick import joined
from .house import House
from .orders import Orders
from .seat.door import Door
from .seat.seat import Seat
from .seat.shared import Guests
from .settings import Settings, SettingsError, load

LOG = logging.getLogger("walle_cozmo")
WAKE_SECONDS = 5.0
SLEEP_SECONDS = 60
LOOK_SECONDS = 1.0
TICK = 0.05
CALLER_SECONDS = 5.0
DOOR_SECONDS = 0.5
MAX_CALLERS = 40
MAX_AT_THE_DOOR = 1024
CREDENTIAL = "speech-key"


class Service:
    def __init__(self, settings: Settings, key: str, listener: socket.socket) -> None:
        self._settings = settings
        self._listener = listener
        self._house = House(settings)
        self._guard = Guard(self._house)
        self._quit = threading.Event()
        self._callers = {0, os.getuid()} | {pwd.getpwnam(name).pw_uid for name in settings.callers}
        self.orders = Orders(settings, key, self._house, self._guard)
        self.seat = Seat(settings, self.orders, self._guard, self._house)
        self._door = Door(self.seat)
        self._guests = Guests(MAX_CALLERS)

    def run(self) -> None:
        door = threading.Thread(target=self._listen, daemon=True, name="listen")
        door.start()
        LOG.info("waiting for Cozmo to wake up")
        while not self._quit.is_set():
            self._meet()
        self._listener.shutdown(socket.SHUT_RDWR)
        door.join()
        self._listener.close()

    def quit(self) -> None:
        self._guard.halt(Reason.ORDER)
        self._quit.set()

    def _meet(self) -> None:
        library = logging.getLogger("pycozmo")
        library.setLevel(logging.CRITICAL)
        robot = Robot(self._settings, self._guard)
        robot.start()
        try:
            robot.connect()
            if self._wakes(robot):
                library.setLevel(logging.WARNING)
                self._stay(robot)
                return
        finally:
            self.orders.robot = None
            library.setLevel(logging.CRITICAL)
            robot.close()
        self._rest()

    def _rest(self) -> None:
        for _ in range(SLEEP_SECONDS):
            if joined() or self._quit.wait(LOOK_SECONDS):
                return

    def _wakes(self, robot: Robot) -> bool:
        return robot.ready.wait(WAKE_SECONDS) and not self._quit.is_set()

    def _stay(self, robot: Robot) -> None:
        LOG.info("Cozmo is awake")
        robot.enable_stop_on_cliff(True)
        self._guard.close_camera()
        robot.show(faces.NEUTRAL)
        self.orders.robot = robot
        while not self._quit.wait(TICK) and not robot.lost.is_set():
            self._watch(robot)
        LOG.info("Cozmo is gone")

    def _watch(self, robot: Robot) -> None:
        robot.settle_lift()
        if self._guard.wheels and robot.silent:
            self._guard.halt(Reason.LOST)
        if self._guard.wheels:
            self._guard.keep_quiet_hours()
        if self._guard.camera_on and self._house.camera_refusal():
            self._guard.close_camera()
        self._watch_battery(robot)

    def _watch_battery(self, robot: Robot) -> None:
        battery = self.orders.battery
        battery.read(robot)
        if not robot.lifted and not self._house.quiet() and self.orders.claim_way_home():
            threading.Thread(target=self._go_home, daemon=True, name="low-battery").start()

    def _go_home(self) -> None:
        answer = self.orders.carry_out("go-home", "")
        LOG.info("low battery: %s", answer.sentence)

    def _listen(self) -> None:
        while True:
            try:
                connection, _ = self._listener.accept()
            except OSError as error:
                if self._quit.wait(DOOR_SECONDS):
                    return
                LOG.warning("a caller could not come in: %s", error.strerror)
                continue
            if not self._may_order(connection):
                self._send_away(connection, "This user may give Cozmo no orders.")
            elif not self._guests.let_in(connection):
                self._send_away(connection, "Too many call Cozmo at once. Try again in a moment.")
            else:
                threading.Thread(target=self._serve, args=(connection,), daemon=True, name="caller").start()

    @staticmethod
    def _send_away(connection: socket.socket, sentence: str) -> None:
        with connection, contextlib.suppress(OSError):
            connection.setblocking(False)
            post.send_answer(connection, Answer(False, sentence))

    def _serve(self, connection: socket.socket) -> None:
        try:
            self._talk(connection)
        finally:
            self._guests.goes(connection)

    def _talk(self, connection: socket.socket) -> None:
        with connection:
            connection.settimeout(CALLER_SECONDS)
            try:
                command, argument = post.read_order(connection)
                if not self._guests.works(connection):
                    return
                if command in self._door.talks:
                    self._door.talks[command](connection)
                    return
                answer = self.orders.handle(command, argument)
                LOG.info("%s: %s", command[:20], "done" if answer.ok else "refused or failed")
                post.send_answer(connection, answer)
            except (OSError, ValueError, RecursionError):
                LOG.info("a caller went away or sent no order")

    def _may_order(self, connection: socket.socket) -> bool:
        size = struct.calcsize("3i")
        _, uid, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, size))
        return uid in self._callers


def open_socket(path: Path) -> socket.socket:
    """Args:
        path: where callers find the service; who may order is checked per caller.

    Returns:
        The listening socket.
    """
    path.unlink(missing_ok=True)
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listener.bind(str(path))
    path.chmod(0o666)
    listener.listen(MAX_AT_THE_DOOR)
    return listener


def read_key() -> str:
    """Returns:
        The key of the speech gateway.

    Raises:
        SettingsError: the unit handed over no key.
    """
    folder = os.environ.get("CREDENTIALS_DIRECTORY")
    if not folder:
        raise SettingsError(f"CREDENTIALS_DIRECTORY is not set; name the folder that holds the file {CREDENTIAL}")
    path = Path(folder) / CREDENTIAL
    try:
        key = path.read_text(encoding="ascii").strip()
    except (OSError, ValueError) as error:
        raise SettingsError(f"{path} cannot be read") from error
    if not key:
        raise SettingsError(f"{path} is empty")
    return key


def main(argv: list[str]) -> int:
    """Args:
        argv: the settings file and the path of the socket.

    Returns:
        0 after an ordinary end, 1 when something is missing.
    """
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    if len(argv) != 2:
        LOG.error("usage: python -m walle_cozmo.service <settings file> <socket>")
        return 1
    try:
        settings, key = load(Path(argv[0])), read_key()
        service = Service(settings, key, open_socket(Path(argv[1])))
    except (SettingsError, OSError) as error:
        LOG.error("%s", error)
        return 1
    except KeyError as error:
        LOG.error("%s: callers names an unknown user: %s", argv[0], error)
        return 1
    signal.signal(signal.SIGTERM, lambda *_: service.quit())
    signal.signal(signal.SIGINT, lambda *_: service.quit())
    service.run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
