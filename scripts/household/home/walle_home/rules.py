from __future__ import annotations

from dataclasses import dataclass, field

MINUTE, HOUR = 60.0, 3600.0
DAY = 24 * HOUR
FRIDGE, BATTERY, SILENT, DEAF = "fridge", "battery", "silent", "deaf"
NO_SIREN, DEAD_SIREN, JUDGED = "no siren", "dead siren", "judged"
DANGERS = frozenset({"smoke", "gas", "carbon_monoxide", "moisture"})
OPENINGS = frozenset({"door", "window", "opening", "garage_door"})
WAITS = {
    FRIDGE: 3 * MINUTE,
    BATTERY: 0.0,
    SILENT: DAY,
    DEAF: 10 * MINUTE,
    NO_SIREN: 10 * MINUTE,
    DEAD_SIREN: 10 * MINUTE,
    JUDGED: DAY,
}
REPEATS = {
    FRIDGE: 30 * MINUTE,
    BATTERY: 3 * DAY,
    SILENT: DAY,
    DEAF: DAY,
    NO_SIREN: DAY,
    DEAD_SIREN: DAY,
    JUDGED: DAY,
}
NOT_AT_NIGHT = frozenset({BATTERY, SILENT, JUDGED})
MUTE_AT_NIGHT = frozenset({DEAF, NO_SIREN, DEAD_SIREN})
LOW_BATTERY = 15.0
TEXTS = {
    FRIDGE: "{label} is open.",
    BATTERY: "The battery of {label} is low.",
    SILENT: "{label} has been silent for a day. Check its battery and its place.",
    DEAF: "I can no longer hear {label}. It would not warn you now.",
    NO_SIREN: "There is {label}, but no siren that I can reach. I cannot make noise.",
    DEAD_SIREN: "I can no longer reach {label}. It would not ring now.",
    JUDGED: "{label} still reports danger, and I ignore it. Repair or replace it.",
}


def dangers(readings: dict[str, str]) -> set[str]:
    """
    Args:
        readings: the entity of each kind that a device measures.

    Returns:
        What it can raise an alarm for; the value of a soil or gas meter is no alarm.
    """
    return {
        kind
        for kind, entity_id in readings.items()
        if kind in DANGERS and entity_id.startswith("binary_sensor.")
    }


@dataclass(frozen=True)
class Fact:
    kind: str
    key: str
    label: str
    since: float
    private: bool

    @property
    def name(self) -> tuple[str, str]:
        return self.kind, self.key

    @property
    def text(self) -> str:
        return TEXTS[self.kind].format(label=self.label)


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
    owed: set[tuple[str, str]] = field(default_factory=set)

    def due(
        self, facts: list[Fact], now: float, quiet: bool
    ) -> tuple[list[Fact], bool]:
        """
        Args:
            facts: everything that is wrong right now, with the time it began.
            now: the time.
            quiet: the quiet hours run.

        Returns:
            What must be told now, and whether it makes noise. A thing that
            ended is forgotten; noise that the night held back comes after it.
        """
        present = {fact.name for fact in facts}
        self.told = {name: at for name, at in self.told.items() if name in present}
        self.owed &= present
        noise = bool(self.owed) and not quiet
        if not quiet:
            self.owed.clear()
        due = [fact for fact in facts if self._ripe(fact, now, quiet)]
        self.told |= {fact.name: now for fact in due}
        return due, self._loud(due, quiet) or noise

    def _loud(self, due: list[Fact], quiet: bool) -> bool:
        if not quiet:
            return bool(due)
        held = {fact.name for fact in due if fact.kind in MUTE_AT_NIGHT}
        self.owed |= held
        return len(held) < len(due)

    def _ripe(self, fact: Fact, now: float, quiet: bool) -> bool:
        if quiet and fact.kind in NOT_AT_NIGHT:
            return False
        if now - fact.since < WAITS[fact.kind]:
            return False
        if fact.name not in self.told:
            return True
        return now - self.told[fact.name] >= REPEATS[fact.kind]
