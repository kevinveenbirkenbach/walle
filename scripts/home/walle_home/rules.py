from __future__ import annotations

from dataclasses import dataclass, field

MINUTE, HOUR = 60.0, 3600.0
DAY = 24 * HOUR
FRIDGE, BATTERY, SILENT, DEAF = "fridge", "battery", "silent", "deaf"
NO_SIREN = "no siren"
WAITS = {
    FRIDGE: 3 * MINUTE,
    BATTERY: 0.0,
    SILENT: DAY,
    DEAF: 10 * MINUTE,
    NO_SIREN: 10 * MINUTE,
}
REPEATS = {
    FRIDGE: 30 * MINUTE,
    BATTERY: 3 * DAY,
    SILENT: DAY,
    DEAF: DAY,
    NO_SIREN: DAY,
}
NOT_AT_NIGHT = frozenset({BATTERY, SILENT})
LOW_BATTERY = 15.0
TEXTS = {
    FRIDGE: "{label} is open.",
    BATTERY: "The battery of {label} is low.",
    SILENT: "{label} has been silent for a day. Check its battery and its place.",
    DEAF: "I can no longer hear {label}. It would not warn you now.",
    NO_SIREN: "There is {label}, but no siren that I can reach. I cannot make noise.",
}


@dataclass(frozen=True)
class Fact:
    kind: str
    key: str
    label: str
    since: float


def quiet_now(clock: str, quiet: tuple[str, str]) -> bool:
    """
    Args:
        clock: the local time as HH:MM.
        quiet: begin and end of the quiet hours as HH:MM.

    Returns:
        Whether the clock lies in the quiet hours, across midnight too.
    """
    begin, end = quiet
    if begin <= end:
        return begin <= clock < end
    return clock >= begin or clock < end


def battery_low(state: str, binary: bool) -> bool:
    """
    Args:
        state: the state of a battery entity.
        binary: it only knows on for low and off for good.

    Returns:
        Whether the battery is low; an unknown state is not low.
    """
    if binary:
        return state == "on"
    try:
        return float(state) <= LOW_BATTERY
    except ValueError:
        return False


@dataclass
class Watch:
    told: dict[tuple[str, str], float] = field(default_factory=dict)

    def due(self, facts: list[Fact], now: float, quiet: bool) -> list[str]:
        """
        Args:
            facts: everything that is wrong right now, with the time it began.
            now: the time.
            quiet: the quiet hours run.

        Returns:
            What must be told now; a thing that ended is forgotten.
        """
        present = {(fact.kind, fact.key) for fact in facts}
        self.told = {key: at for key, at in self.told.items() if key in present}
        due = []
        for fact in facts:
            key = (fact.kind, fact.key)
            told = self.told.get(key)
            if quiet and fact.kind in NOT_AT_NIGHT:
                continue
            if now - fact.since < WAITS[fact.kind]:
                continue
            if told is not None and now - told < REPEATS[fact.kind]:
                continue
            self.told[key] = now
            due.append(TEXTS[fact.kind].format(label=fact.label))
        return due
