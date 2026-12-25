from __future__ import annotations

import math
from dataclasses import dataclass

from pycozmo import protocol_encoder as wire
from pycozmo import robot as body

from . import limits

STRAIGHT = 1e-3


def wrap(angle: float) -> float:
    return math.atan2(math.sin(angle), math.cos(angle))


@dataclass(frozen=True)
class Place:
    x: float
    y: float
    heading: float


@dataclass(frozen=True)
class Curve:
    start: Place
    ahead: float
    turn: float
    seconds: float

    @property
    def wheel_speed(self) -> float:
        """Returns:
            How fast the faster of the two tracks runs, in mm per second.
        """
        return abs(self.ahead) + abs(self.turn) * limits.HALF_TRACK_MM

    @property
    def sweep(self) -> float:
        return self.turn * self.seconds

    @property
    def end(self) -> Place:
        x, y, heading = self.start.x, self.start.y, self.start.heading
        chord = self.ahead * self.seconds
        if abs(self.sweep) > STRAIGHT:
            chord = 2 * self.ahead / self.turn * math.sin(self.sweep / 2)
        way = heading + self.sweep / 2
        return Place(x + chord * math.cos(way), y + chord * math.sin(way), wrap(heading + self.sweep))

    def seconds_left(self, here: Place) -> float:
        """Args:
            here: where the robot is now.

        Returns:
            How long it still needs to the end of the curve.
        """
        end = self.end
        far = abs(wrap(end.heading - here.heading)) / abs(self.turn) if abs(self.sweep) > STRAIGHT else 0.0
        if self.ahead:
            far = max(far, math.dist((here.x, here.y), (end.x, end.y)) / abs(self.ahead))
        return far

    def segment(self) -> wire.Packet:
        """Returns:
            The path segment that drives this curve: a turn on the spot, a line or an arc.
        """
        if not self.ahead:
            return self._point_turn()
        return self._arc() if abs(self.sweep) > STRAIGHT else self._line()

    def _point_turn(self) -> wire.Packet:
        return wire.AppendPathSegPointTurn(
            x=self.start.x,
            y=self.start.y,
            angle_rad=self.end.heading,
            angle_tolerance_rad=body.POINT_TURN_TOLERANCE,
            speed_mmps=abs(self.turn),
            accel_mmps2=body.POINT_TURN_ACCEL,
            decel_mmps2=body.POINT_TURN_ACCEL,
        )

    def _line(self) -> wire.Packet:
        return wire.AppendPathSegLine(
            from_x=self.start.x,
            from_y=self.start.y,
            to_x=self.end.x,
            to_y=self.end.y,
            speed_mmps=self.ahead,
            accel_mmps2=body.PATH_ACCEL,
            decel_mmps2=body.PATH_DECEL,
        )

    def _arc(self) -> wire.Packet:
        radius = self.ahead / self.turn
        center_x = self.start.x - radius * math.sin(self.start.heading)
        center_y = self.start.y + radius * math.cos(self.start.heading)
        return wire.AppendPathSegArc(
            center_x=center_x,
            center_y=center_y,
            radius_mm=abs(radius),
            start_angle_rad=math.atan2(self.start.y - center_y, self.start.x - center_x),
            sweep_rad=self.sweep,
            speed_mmps=self.ahead,
            accel_mmps2=body.PATH_ACCEL,
            decel_mmps2=body.PATH_DECEL,
        )
