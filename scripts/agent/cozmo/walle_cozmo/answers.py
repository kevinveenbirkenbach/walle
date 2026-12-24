from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Reason(Enum):
    ORDER = "Cozmo was told to stop."
    EDGE = "Cozmo stopped, because it saw an edge in front of it."
    LIFTED = "Cozmo stopped, because somebody lifted it."
    TIPPED = "Cozmo stopped, because it tipped over."
    LOST = "Cozmo stopped, because the connection to it was lost."
    QUIET = "Cozmo stopped, because the quiet hours began."
    BLOCKED = "Cozmo stopped, because its wheels did not get it any further."
    PUSHED = "Cozmo stopped, because somebody pushed it."
    NO_CHARGER = "Cozmo stopped, because its charger is not where it was."
    LIMIT = "Cozmo stopped, because the order went over its limit."


class OrderFailed(Exception):
    pass


class Refused(OrderFailed):
    pass


class Halted(OrderFailed):
    def __init__(self, reason: Reason) -> None:
        super().__init__(reason.value)
        self.reason = reason


@dataclass(frozen=True)
class Answer:
    ok: bool
    sentence: str
    picture: bytes = b""
