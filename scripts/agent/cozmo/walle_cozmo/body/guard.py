from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from pycozmo import lights
from pycozmo import protocol_encoder as wire
from pycozmo import robot as body

from ..answers import Halted, Reason
from ..house import House
from . import limits
from .curve import Curve

LOG = logging.getLogger("walle_cozmo.guard")

HARMLESS = frozenset(
    {
        wire.Ping,
        wire.Disconnect,
        wire.Enable,
        wire.SetOrigin,
        wire.SyncTime,
        wire.EnableAnimationState,
        wire.SetRobotVolume,
        wire.StopAllMotors,
        wire.OutputSilence,
        wire.DisplayImage,
        wire.EndAnimation,
        wire.EnableColorImages,
        wire.LightStateCenter,
    }
)
RECOVERABLE = frozenset({Reason.EDGE, Reason.BLOCKED, Reason.NO_CHARGER, Reason.PUSHED})
SLACK_MM = 10.0
SLACK_RADIANS = 0.2
SLACK = 1.1
ROUNDING = 1e-3


class Guard:
    def __init__(self, house: House) -> None:
        self._house = house
        self._lock = threading.RLock()
        self._lens = threading.Lock()
        self._out: Callable[[wire.Packet], None] | None = None
        self._reason: Reason | None = None
        self._left_mm = 0.0
        self._left_radians = 0.0
        self._docking = False
        self._blind_allowed = False
        self._camera_wanted = False
        self._ordered = False
        self.told = 0
        self.told_at = 0.0
        self.seated = self.fast = False
        self.parked = False
        self.lift_height = body.MIN_LIFT_HEIGHT.mm
        self.halted = threading.Event()
        self.wheels = False
        self.blind = False
        self.camera_on = False
        self._checks = {
            wire.OutputAudio: self._sound,
            wire.EnableCamera: self._camera,
            wire.EnableStopOnCliff: self._cliff_stop,
            wire.NvStorageOp: self._storage,
            wire.SetLiftHeight: self._lift,
            wire.SetHeadAngle: self._head,
        }

    def attach(self, out: Callable[[wire.Packet], None]) -> None:
        """Args:
            out: what puts a packet on the way to the robot.
        """
        with self._lock:
            self._out = out
            self.wheels = self.blind = self.camera_on = False
            self._docking = self._blind_allowed = self._camera_wanted = False

    def send(self, packet: wire.Packet) -> None:
        """Args:
            packet: a packet on its way to the robot; one that is not allowed is dropped.
        """
        with self._lock:
            kind = type(packet)
            if kind in self._checks:
                packet = self._checks[kind](packet)
            elif kind not in HARMLESS:
                packet = None
            if packet is None:
                LOG.warning("dropped a %s packet", kind.__name__)
                return
            self._put(packet)

    def _put(self, packet: wire.Packet) -> None:
        if self._out is not None:
            self._out(packet)

    def _sound(self, packet: wire.OutputAudio) -> wire.Packet:
        return wire.OutputSilence() if self._house.quiet() else packet

    def _camera(self, packet: wire.EnableCamera) -> wire.Packet | None:
        if packet.image_send_mode == wire.ImageSendMode.Off:
            self.camera_on = False
            self._light(lights.off_light)
            return packet
        if not self._camera_wanted or self._house.camera_refusal():
            return None
        self.camera_on = True
        self._light(lights.red_light)
        return packet

    def _light(self, light: wire.LightState) -> None:
        self._put(wire.LightStateCenter(states=(light, light, light)))

    def _cliff_stop(self, packet: wire.EnableStopOnCliff) -> wire.Packet | None:
        if not packet.enable and not self._blind_allowed:
            return None
        self.blind = not packet.enable
        return packet

    @staticmethod
    def _storage(packet: wire.NvStorageOp) -> wire.Packet | None:
        calibration = packet.tag == wire.NvEntryTag.NVEntry_CameraCalib
        return packet if calibration and packet.op == wire.NvOperation.NVOP_READ else None

    @property
    def lift_rests(self) -> bool:
        """Returns:
            True after an order to stop: until the driver goes on, or for a few seconds while nobody sits in the seat.
        """
        if self.seated:
            return self.reason is Reason.ORDER
        return time.monotonic() < self.told_at + limits.LIFT_REST

    def _lift(self, packet: wire.SetLiftHeight) -> wire.Packet | None:
        if self.lift_rests:
            return None
        lowest, highest = body.MIN_LIFT_HEIGHT.mm, body.MAX_LIFT_HEIGHT.mm
        if not packet.height_mm <= lowest:
            step = abs(packet.height_mm - self.lift_height) <= limits.LIFT_STEP_MM + SLACK
            if self._arm_stays_down() or not (packet.height_mm <= highest and step):
                return None
        wanted = packet.max_speed_rad_per_sec
        return wire.SetLiftHeight(
            height_mm=packet.height_mm,
            max_speed_rad_per_sec=wanted if 0.0 < wanted <= limits.LIFT_SPEED else limits.LIFT_SPEED,
            accel_rad_per_sec2=packet.accel_rad_per_sec2,
        )

    def _arm_stays_down(self) -> bool:
        return not self.seated or self.parked or self._ordered or self._docking

    @staticmethod
    def _head(packet: wire.SetHeadAngle) -> wire.Packet | None:
        within = body.MIN_HEAD_ANGLE.radians <= packet.angle_rad <= body.MAX_HEAD_ANGLE.radians
        return packet if within else None

    def begin(self) -> None:
        with self._lock:
            self._reason = None
            self.halted.clear()

    def go_on(self, told: int) -> None:
        """Args:
            told: how often the guard had been told to stop until now; one more order to stop holds the wheels.
        """
        with self._lock:
            if self.told == told:
                self.begin()

    def halt(self, reason: Reason) -> None:
        """Args:
            reason: why the wheels stop; an order to stop outranks every other reason.
        """
        with self._lock:
            if self._reason is None or reason is Reason.ORDER:
                self._reason = reason
            if reason is Reason.ORDER:
                self.told_at = time.monotonic()
                self.told += 1
            self.wheels = False
            self.halted.set()
            self._put(wire.StopAllMotors())

    def check(self) -> None:
        """Raises:
            Halted: the running order was stopped.
        """
        with self._lock:
            if self.halted.is_set():
                raise Halted(self._reason)

    def recover(self) -> None:
        """Raises:
            Halted: the order was stopped for a reason that ends it.
        """
        with self._lock:
            if self.halted.is_set() and self._reason not in RECOVERABLE:
                raise Halted(self._reason)
            self.begin()
            self.wheels = True

    @property
    def reason(self) -> Reason | None:
        """Returns:
            Why the wheels were stopped, or None while nothing speaks against driving.
        """
        with self._lock:
            return self._reason if self.halted.is_set() else None

    def roll(self) -> None:
        """Raises:
            Halted: the wheels were stopped since the last begin.
        """
        with self._lock:
            self.check()
            self.wheels = True

    def rest(self) -> None:
        with self._lock:
            self.wheels = False
            self._put(wire.StopAllMotors())

    @contextmanager
    def driving(self, most_mm: float, most_radians: float) -> Iterator[None]:
        """Args:
            most_mm: how far the order may drive in all.
            most_radians: how far the order may turn in all.

        Raises:
            Halted: the order was stopped before it began.
        """
        with self._lock:
            self.check()
            self._left_mm = most_mm * SLACK + SLACK_MM
            self._left_radians = most_radians * SLACK + SLACK_RADIANS
            self.wheels = self._ordered = True
        try:
            yield
        finally:
            with self._lock:
                self._ordered = False
                self.rest()

    @contextmanager
    def without_cliff_stop(self) -> Iterator[None]:
        with self._lock:
            self._blind_allowed = True
            self.send(wire.EnableStopOnCliff(enable=False))
        try:
            yield
        finally:
            with self._lock:
                self.send(wire.EnableStopOnCliff(enable=True))
                self._blind_allowed = False

    def keep_quiet_hours(self) -> None:
        if self._house.quiet() and not self._docking:
            self.halt(Reason.QUIET)

    @contextmanager
    def docking(self) -> Iterator[None]:
        """Raises:
            Halted: the order was stopped, or the quiet hours are here before the docking began.
        """
        with self._lock:
            self.keep_quiet_hours()
            self.check()
            self._docking = self._blind_allowed = True
        try:
            yield
        finally:
            with self._lock:
                self.send(wire.EnableStopOnCliff(enable=True))
                self._docking = self._blind_allowed = False

    @contextmanager
    def camera(self) -> Iterator[None]:
        with self._lens:
            with self._lock:
                self._camera_wanted = True
            try:
                yield
            finally:
                with self._lock:
                    self._camera_wanted = False
                    self.close_camera()

    def close_camera(self) -> None:
        self.send(wire.EnableCamera(image_send_mode=wire.ImageSendMode.Off))

    def line(self, start: tuple[float, float], end: tuple[float, float], speed: float, event_id: int) -> None:
        """Args:
            start: where the robot is, in mm.
            end: where it drives to, in mm.
            speed: mm per second, negative for backwards.
            event_id: the number the robot reports the end of the path with.

        Raises:
            Halted: the order was stopped, or the path is over a limit.
        """
        length = math.dist(start, end)
        with self._lock:
            self._left_mm -= length
            self._allow(length <= limits.STEP_MM + SLACK_MM and self._left_mm >= 0)
            self._path(
                wire.AppendPathSegLine(
                    from_x=start[0],
                    from_y=start[1],
                    to_x=end[0],
                    to_y=end[1],
                    speed_mmps=math.copysign(min(abs(speed), limits.MAX_SPEED), speed),
                    accel_mmps2=body.PATH_ACCEL,
                    decel_mmps2=body.PATH_DECEL,
                ),
                event_id,
            )

    def point_turn(self, place: tuple[float, float], heading: float, angle: float, event_id: int) -> None:
        """Args:
            place: where the robot is, in mm.
            heading: the heading it turns to, in radians.
            angle: how far that is, in radians.
            event_id: the number the robot reports the end of the path with.

        Raises:
            Halted: the order was stopped, or the turn is over a limit.
        """
        with self._lock:
            self._left_radians -= abs(angle)
            self._allow(abs(angle) <= limits.STEP_RADIANS + SLACK_RADIANS and self._left_radians >= 0)
            self._path(
                wire.AppendPathSegPointTurn(
                    x=place[0],
                    y=place[1],
                    angle_rad=heading,
                    angle_tolerance_rad=body.POINT_TURN_TOLERANCE,
                    speed_mmps=limits.TURN_SPEED,
                    accel_mmps2=body.POINT_TURN_ACCEL,
                    decel_mmps2=body.POINT_TURN_ACCEL,
                ),
                event_id,
            )

    def curve(self, curve: Curve, event_id: int) -> None:
        """Args:
            curve: the next short curve of the driver in the seat.
            event_id: the number the robot reports the end of the path with.

        Raises:
            Halted: the wheels were stopped, or the curve is over a limit.
        """
        with self._lock:
            fastest = limits.SEAT_FAST_SPEED if self.fast else limits.SEAT_SPEED
            short = 0.0 < curve.seconds <= limits.CURVE_SECONDS
            slow = curve.wheel_speed <= fastest + ROUNDING and abs(curve.turn) <= limits.SEAT_TURN + ROUNDING
            self._allow(self.seated and short and slow)
            self._path(curve.segment(), event_id)

    def _allow(self, within: bool) -> None:
        if not within:
            self.halt(Reason.LIMIT)
        self.check()
        if not self.wheels:
            self.halt(Reason.LIMIT)
            self.check()

    def _path(self, segment: wire.Packet, event_id: int) -> None:
        self._put(segment)
        self._put(wire.ExecutePath(event_id=event_id))
