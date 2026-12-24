from __future__ import annotations

import statistics
import time
from collections import deque

from . import limits
from .robot import Robot


class Battery:
    def __init__(self) -> None:
        self._readings: deque[tuple[float, float]] = deque()
        self._resting_until = 0.0

    def read(self, robot: Robot) -> None:
        """Args:
            robot: the connected robot; its voltage says nothing while it sits on the charger.
        """
        now = time.monotonic()
        if robot.on_charger:
            self._readings.clear()
            self._resting_until = 0.0
            return
        if robot.battery_voltage <= 0.0 or self._readings and now - self._readings[-1][0] < limits.BATTERY_PAUSE:
            return
        self._readings.append((now, robot.battery_voltage))
        while now - self._readings[0][0] > limits.BATTERY_WINDOW:
            self._readings.popleft()

    @property
    def low(self) -> bool:
        readings = tuple(self._readings)
        if len(readings) < limits.BATTERY_READINGS:
            return False
        return statistics.median(voltage for _, voltage in readings) <= limits.LOW_VOLTAGE

    @property
    def wants_home(self) -> bool:
        return self.low and time.monotonic() >= self._resting_until

    def rest(self) -> None:
        self._resting_until = time.monotonic() + limits.HOME_PAUSE
