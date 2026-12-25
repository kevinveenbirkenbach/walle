from __future__ import annotations

import io
import threading
from collections.abc import Callable

from PIL import Image
from pycozmo import event

from ..body.robot import Robot
from .shared import Latest

QUALITY = 75
WAIT = 0.1


def packed(picture: Image.Image) -> bytes:
    out = io.BytesIO()
    picture.convert("L").save(out, "JPEG", quality=QUALITY)
    return out.getvalue()


class View:
    def __init__(self, frames: Latest, why_dark: Callable[[], str], drives_home: Callable[[], bool]) -> None:
        """Args:
            frames: where the pictures go.
            why_dark: why there may be no picture now, or an empty text; asked before every picture.
            drives_home: whether the way home uses the camera itself.
        """
        self._frames = frames
        self._why_dark = why_dark
        self._drives_home = drives_home
        self._raw = Latest()
        self._seen = 0
        self._over = threading.Event()

    def end(self) -> None:
        self._over.set()

    def run(self, robot: Robot) -> None:
        handler = robot.add_handler(event.EvtNewRawCameraImage, lambda _, picture: self._raw.put(picture))
        try:
            while not self._over.is_set():
                if self._may_open():
                    self._watch(robot)
                else:
                    self._hand_on(robot)
        finally:
            robot.del_handler(event.EvtNewRawCameraImage, handler)
            self._raw.clear()
            self._frames.clear()

    def _may_open(self) -> bool:
        return not self._over.is_set() and not self._why_dark() and not self._drives_home()

    def _watch(self, robot: Robot) -> None:
        with robot.watched():
            if not self._may_open():
                return
            robot.enable_camera(True, color=False)
            self._hand_on(robot)
            while self._may_open() and robot.guard.camera_on:
                self._hand_on(robot)

    def _hand_on(self, robot: Robot) -> None:
        self._seen, picture = self._raw.next(self._seen, WAIT)
        if self._why_dark() or not robot.guard.camera_on:
            self._raw.clear()
            self._frames.clear()
        elif picture is not None:
            self._frames.put(packed(picture))
