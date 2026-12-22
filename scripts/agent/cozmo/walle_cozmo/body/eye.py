from __future__ import annotations

import io
import math
import queue
import time
from typing import Any

from pycozmo import event

from ..answers import Refused
from ..house import House
from .guard import Guard
from .robot import Robot

HEAD_ANGLE = math.radians(15.0)
SETTLE_PICTURES = 8
SECONDS = 6.0
QUALITY = 90


def look(robot: Robot, guard: Guard, house: House) -> bytes:
    """Args:
        robot: the connected robot.
        guard: what opens and closes its camera.
        house: what says whether the camera may be on.

    Returns:
        One picture as JPEG.

    Raises:
        Refused: the camera has to stay off, or sent no picture.
        Halted: the order was stopped.
    """
    _allowed(house)
    pictures: queue.SimpleQueue = queue.SimpleQueue()
    handler = robot.add_handler(event.EvtNewRawCameraImage, lambda _, image: pictures.put(image))
    try:
        robot.set_head_angle(HEAD_ANGLE)
        with guard.camera():
            robot.enable_camera(True, color=False)
            picture = _settled(pictures, guard, house)
    finally:
        robot.del_handler(event.EvtNewRawCameraImage, handler)
    _allowed(house)
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=QUALITY)
    return out.getvalue()


def _allowed(house: House) -> None:
    refusal = house.camera_refusal()
    if refusal:
        raise Refused(refusal)


def _settled(pictures: queue.SimpleQueue, guard: Guard, house: House) -> Any:
    deadline = time.monotonic() + SECONDS
    seen = 0
    while time.monotonic() < deadline:
        guard.check()
        _allowed(house)
        try:
            picture = pictures.get(timeout=0.1)
        except queue.Empty:
            continue
        seen += 1
        if seen >= SETTLE_PICTURES:
            return picture
    raise Refused("Cozmo sent no picture.")
