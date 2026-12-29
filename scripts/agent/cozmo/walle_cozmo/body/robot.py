from __future__ import annotations

import math
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from pycozmo import MIN_LIFT_HEIGHT, Client, event
from pycozmo import protocol_encoder as wire
from pycozmo.charger_handling import RAMP_TILT
from pycozmo.robot import RobotStatusFlag as Flag
from pycozmo.util import Angle, Distance, Pose

from .. import faces
from ..answers import Reason
from ..settings import Settings
from . import limits
from .backing import Backing
from .guard import Guard
from .motion import Motion, wrap


class PathEnd:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.completed = False


class Robot(Client):
    def __init__(self, settings: Settings, guard: Guard) -> None:
        super().__init__(robot_addr=(settings.robot_host, settings.robot_port), enable_procedural_face=False)
        self.guard = guard
        self.motion = Motion(self, guard)
        self._backing = Backing(self, guard)
        self.ready = threading.Event()
        self.lost = threading.Event()
        self.audio_done = threading.Event()
        self.last_report = 0.0
        self.last_lifted = 0.0
        self._face = faces.NEUTRAL
        self._tipped = 0
        self._held_origin: int | None = None
        self._watched = self.sees = False
        self._lift_was = self._lift_next = 0.0
        self._lift_tries = 0
        self._paths: dict[int, PathEnd] = {}
        guard.attach(self.conn.send)
        self.conn.send = guard.send
        self.conn.send_thread.ACK_TIMEOUT = self.conn.send_thread.MAX_ACK_TIMEOUT = limits.RESEND

    def start(self) -> None:
        super().start()
        self.add_handler(event.EvtRobotReady, lambda *_: self.ready.set())
        self.add_handler(event.EvtConnectionLost, lambda *_: self.lost.set())
        self.add_handler(event.EvtAudioCompleted, lambda *_: self.audio_done.set())
        self.add_handler(event.EvtRobotStateUpdated, self._on_report)
        self.add_handler(event.EvtRobotPickedUpChange, self._on_lifted)
        self.add_handler(wire.PathFollowingEvent, self._on_path)
        self.add_handler(wire.RobotDelocalized, self._on_pushed)
        self.add_handler(wire.RobotPoked, lambda *_: self.motion.pushed())

    def close(self) -> None:
        self.disconnect()
        time.sleep(0.05)
        self.stop()

    def show(self, face: str) -> None:
        """Args:
            face: the name of the face that stays on the screen.
        """
        self._face = face
        if self.sees:
            self.display_image(faces.draw(faces.CAMERA))
        else:
            self.display_image(faces.draw_watched(face) if self._watched else faces.draw(face))

    def cancel_anim(self) -> None:
        super().cancel_anim()
        self.show(self._face)

    @contextmanager
    def seeing(self) -> Iterator[None]:
        try:
            with self.guard.camera():
                self.sees = True
                self.show(self._face)
                yield
        finally:
            self.sees = False
            self.show(self._face)

    @contextmanager
    def watched(self) -> Iterator[None]:
        try:
            with self.guard.camera():
                self._watched = True
                self.show(self._face)
                yield
        finally:
            self._watched = False
            self.show(self._face)

    @property
    def lift_is_down(self) -> bool:
        return self.lift_position.height.mm <= MIN_LIFT_HEIGHT.mm + limits.LIFT_DOWN_MM

    def lower_lift(self) -> None:
        if not self.lift_is_down:
            self.set_lift_height(MIN_LIFT_HEIGHT.mm, max_speed=limits.LIFT_SPEED)

    def settle_lift(self) -> None:
        now, height = time.monotonic(), self.lift_position.height.mm
        if self.guard.seated or abs(height - self._lift_was) > limits.LIFT_STEP_MM:
            self._lift_tries = 0
        waits = self.guard.seated or self.guard.lift_rests or now < self._lift_next
        if self.lift_is_down or waits or self._lift_tries >= limits.LIFT_TRIES:
            return
        self._lift_was, self._lift_next = height, now + limits.LIFT_REST
        self._lift_tries += 1
        self.lower_lift()

    @contextmanager
    def docking(self) -> Iterator[None]:
        with self.guard.docking():
            try:
                yield
            finally:
                self._backing.cancel()

    def stop_all_motors(self) -> None:
        self._backing.cancel()
        super().stop_all_motors()

    @property
    def on_charger(self) -> bool:
        return bool(self.robot_status & Flag.IS_ON_CHARGER)

    @property
    def lifted(self) -> bool:
        in_hand = bool(self.robot_status & (Flag.IS_PICKED_UP | Flag.IS_FALLING))
        return in_hand or self.pose.origin_id == self._held_origin

    @property
    def leaning(self) -> bool:
        return abs(math.degrees(math.atan2(self.accel.x, self.accel.z))) > RAMP_TILT

    @property
    def on_ramp(self) -> bool:
        pose = self.charger.pose
        if pose is None or self.on_charger or not self.leaning:
            return False
        along, left = pose.in_its_frame(self.pose.position.x, self.pose.position.y)
        askew = abs(wrap(self.pose.rotation.angle_z.radians - pose.angle))
        return 0.0 <= along <= limits.RAMP_MM and abs(left) <= limits.RAMP_SIDE_MM and askew <= limits.RAMP_RADIANS

    @property
    def edge(self) -> bool:
        return bool(self.robot_status & Flag.CLIFF_DETECTED)

    @property
    def tipped(self) -> bool:
        return self._tipped >= limits.TIPPED_REPORTS

    @property
    def rolling(self) -> bool:
        return bool(self.robot_status & Flag.ARE_WHEELS_MOVING)

    @property
    def silent(self) -> bool:
        return time.monotonic() - self.last_report > limits.LINK_SILENCE

    def _on_report(self, *_: Any) -> None:
        self.last_report = time.monotonic()
        if self.robot_status & Flag.IS_PICKED_UP:
            self._held_origin = self.pose.origin_id
        strength = math.sqrt(self.accel.x**2 + self.accel.y**2 + self.accel.z**2)
        upright = strength == 0.0 or self.accel.z / strength >= limits.TIPPED_COSINE
        self._tipped = 0 if upright else self._tipped + 1
        self.guard.parked = self.on_charger or self.on_ramp
        self.guard.lift_height = self.lift_position.height.mm
        danger = self._danger()
        if danger and self.guard.wheels:
            self.guard.halt(danger)
        self._backing.go_on()

    def _danger(self) -> Reason | None:
        if self.lifted:
            return Reason.LIFTED
        if self.tipped:
            return Reason.TIPPED
        return Reason.EDGE if self.edge and not self.guard.blind and not self.on_charger else None

    def _on_lifted(self, _: Any, lifted: bool) -> None:
        self.motion.forget_ground()
        if lifted:
            self.last_lifted = time.monotonic()

    def _on_pushed(self, *_: Any) -> None:
        self.motion.pushed()
        if not self.leaning:
            self.charger.forget()

    def _on_path(self, _: Any, packet: wire.PathFollowingEvent) -> None:
        end = self._paths.get(packet.event_id)
        if end is None or packet.event_type == wire.PathEventType.PATH_STARTED:
            return
        end.completed = packet.event_type == wire.PathEventType.PATH_COMPLETED
        end.done.set()

    def _process_completed_image(self) -> None:
        if self.guard.camera_on and self._partial_image_encoding == wire.ImageEncoding.JPEGMinimizedGray:
            super()._process_completed_image()
        self._latest_image = None

    def expect_path(self) -> tuple[int, PathEnd]:
        """Returns:
            The number of the next path and what tells its end.
        """
        self._path_event_id = self._path_event_id % 0xFFFF + 1
        end = PathEnd()
        self._paths = {**dict(list(self._paths.items())[-1:]), self._path_event_id: end}
        return self._path_event_id, end

    def wait_for_path(self, end: PathEnd, seconds: float, poll: float) -> bool:
        """Args:
            end: what tells the end of the path.
            seconds: how long the path may take.
            poll: how often to look for a stop, in seconds.

        Returns:
            True once the robot reports that it got to the end.
        """
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not self.guard.halted.is_set():
            if end.done.wait(poll):
                return end.completed
        return False

    def wait_for_report(self, poll: float) -> None:
        """Args:
            poll: how often to look whether the robot said since now where it stands, in seconds.
        """
        now = time.monotonic()
        while self.last_report <= now and not self.silent and not self.guard.halted.is_set():
            self.guard.halted.wait(poll)

    def turn_in_place(self, angle: Angle, *_: Any, **__: Any) -> bool:
        self.motion.turn(angle.radians)
        return True

    def go_to_pose(self, pose: Pose, *_: Any, **__: Any) -> bool:
        self.motion.go_to(pose.position.x, pose.position.y, pose.rotation.angle_z.radians)
        return True

    def drive_straight(self, distance: Distance, speed: float, wait: bool) -> bool:
        if wait:
            self.motion.drive(distance.mm)
            return True
        self._backing.begin(distance.mm, speed)
        return True
