from __future__ import annotations

import math
import threading
from collections import deque
from dataclasses import dataclass, field

SENSOR_AHEAD = 30.0
TRACK = 45.0
STOPPING = 500.0
DOCKED = 10.0
AXIS = 15.5
LIP = (65.0, 90.0)
REAR = 45.0
BALANCE = 20.0


def wrap(angle: float) -> float:
    return math.atan2(math.sin(angle), math.cos(angle))


@dataclass(frozen=True)
class Charger:
    x: float
    y: float
    angle: float

    def seen_from(self, x: float, y: float) -> tuple[float, float]:
        ahead, left = x - self.x, y - self.y
        c, s = math.cos(self.angle), math.sin(self.angle)
        return ahead * c + left * s, -ahead * s + left * c - AXIS

    def dock(self) -> tuple[float, float, float]:
        c, s = math.cos(self.angle), math.sin(self.angle)
        return self.x + DOCKED * c - AXIS * s, self.y + DOCKED * s + AXIS * c, self.angle


@dataclass
class Step:
    event_id: int
    x: float
    y: float
    heading: float | None
    speed: float


@dataclass
class World:
    size: tuple[float, float]
    charger: Charger
    firmware_stops_at_edge: bool = True
    charger_hidden: bool = False
    x: float = 0.0
    y: float = 0.0
    heading: float = 0.0
    speed: float = 0.0
    spin: float = 0.0
    lifted: bool = False
    tipped: bool = False
    stop_on_edge: bool = False
    held: bool = False
    travelled: float = 0.0
    turned: float = 0.0
    fell: bool = False
    fastest: float = 0.0
    lock: threading.RLock = field(default_factory=threading.RLock)
    path: deque[Step] = field(default_factory=deque)
    ended: list[tuple[int, bool]] = field(default_factory=list)

    def sit_on_charger(self) -> None:
        with self.lock:
            self.x, self.y, self.heading = self.charger.dock()

    def place(self, x: float, y: float, degrees: float) -> None:
        with self.lock:
            self.x, self.y, self.heading = x, y, math.radians(degrees)

    @property
    def rolling(self) -> bool:
        return self.speed != 0.0 or self.spin != 0.0

    @property
    def on_charger(self) -> bool:
        along, left = self.charger.seen_from(self.x, self.y)
        straight = abs(wrap(self.heading - self.charger.angle)) < math.radians(12)
        return not self.lifted and abs(along - DOCKED) <= 2.0 and abs(left) < 12.0 and straight

    @property
    def tilted(self) -> bool:
        along, left = self.charger.seen_from(self.x, self.y)
        straight = abs(wrap(self.heading - self.charger.angle)) < math.radians(30)
        return not self.lifted and 0.0 < along < LIP[1] + REAR and abs(left) < TRACK and straight

    def balanced(self) -> bool:
        return self._on_table(self.x - BALANCE * math.cos(self.heading), self.y - BALANCE * math.sin(self.heading))

    def _on_table(self, x: float, y: float) -> bool:
        return 0.0 <= x <= self.size[0] and 0.0 <= y <= self.size[1]

    @property
    def edge(self) -> bool:
        x = self.x + SENSOR_AHEAD * math.cos(self.heading)
        y = self.y + SENSOR_AHEAD * math.sin(self.heading)
        along, left = self.charger.seen_from(x, y)
        lip = LIP[0] <= along <= LIP[1] and abs(left) < 30.0
        return self.lifted or lip or not self._on_table(x, y)

    def follow(self, step: Step) -> None:
        with self.lock:
            self.path.append(step)

    def stop(self) -> None:
        with self.lock:
            while self.path:
                self.ended.append((self.path.popleft().event_id, False))

    def tick(self, seconds: float) -> None:
        with self.lock:
            if self.firmware_stops_at_edge and self.stop_on_edge and self.edge and self.path:
                self.stop()
            if self.path:
                self._go(self.path[0], seconds)
            else:
                self._brake(seconds)
            self.fastest = max(self.fastest, abs(self.speed))
            if not self.lifted and not (self._on_table(self.x, self.y) and self.balanced()):
                self.fell = True

    def _brake(self, seconds: float) -> None:
        slower = STOPPING * seconds
        self.speed = math.copysign(max(0.0, abs(self.speed) - slower), self.speed) + 0.0
        self.spin = math.copysign(max(0.0, abs(self.spin) - slower * 2 / TRACK), self.spin) + 0.0
        self._move(self.speed * seconds, self.spin * seconds)

    def _go(self, step: Step, seconds: float) -> None:
        if step.heading is None:
            left = math.hypot(step.x - self.x, step.y - self.y)
            self.speed, self.spin = step.speed, 0.0
            passed = (step.x - self.x) * math.cos(self.heading) + (step.y - self.y) * math.sin(self.heading)
            if left <= abs(step.speed) * seconds or passed * step.speed <= 0:
                self._finish()
                return
            aim = (
                math.atan2(step.y - self.y, step.x - self.x)
                if step.speed > 0
                else math.atan2(self.y - step.y, self.x - step.x)
            )
            self._move(step.speed * seconds, max(-0.02, min(0.02, wrap(aim - self.heading))))
            return
        left = wrap(step.heading - self.heading)
        self.speed, self.spin = 0.0, math.copysign(step.speed, left)
        if abs(left) <= step.speed * seconds:
            self.turned += abs(left)
            self.heading = wrap(step.heading)
            self._finish()
            return
        self._move(0.0, self.spin * seconds)

    def _finish(self) -> None:
        self.ended.append((self.path.popleft().event_id, True))
        self.speed = self.spin = 0.0

    def _move(self, distance: float, angle: float) -> None:
        if self.held:
            return
        self.heading = wrap(self.heading + angle)
        x = self.x + distance * math.cos(self.heading)
        y = self.y + distance * math.sin(self.heading)
        along, left = self.charger.seen_from(x, y)
        if DOCKED - REAR < along < DOCKED and abs(left) < 45.0 and distance < 0:
            return
        self.x, self.y = x, y
        self.travelled += abs(distance)
        self.turned += abs(angle)
