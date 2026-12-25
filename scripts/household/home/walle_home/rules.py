from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant, State, StateMachine

    from .things import Unit

MINUTE, HOUR = 60.0, 3600.0
DAY = 24 * HOUR
ONCE = float("inf")
FRIDGE, BATTERY, SILENT, DEAF = "fridge", "battery", "silent", "deaf"
NO_SIREN, DEAD_SIREN, JUDGED = "no siren", "dead siren", "judged"
DARK, BACK, RUNS = "without power", "with power again", "came back running"
STICK = "stick"
GONE = frozenset({"unavailable", "unknown"})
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
    DARK: 5 * MINUTE,
    BACK: 0.0,
    RUNS: MINUTE,
    STICK: 10 * MINUTE,
}
REPEATS = {
    FRIDGE: 30 * MINUTE,
    BATTERY: 3 * DAY,
    SILENT: DAY,
    DEAF: DAY,
    NO_SIREN: DAY,
    DEAD_SIREN: DAY,
    JUDGED: DAY,
    DARK: ONCE,
    BACK: ONCE,
    RUNS: ONCE,
    STICK: DAY,
}
NOT_AT_NIGHT = frozenset({BATTERY, SILENT, JUDGED})
MUTE_AT_NIGHT = frozenset({DEAF, NO_SIREN, DEAD_SIREN, DARK, RUNS, STICK})
MUTE = frozenset({BACK})
TO_BE_FOUND = frozenset({DARK, BACK, RUNS})
JUST_BACK, STEADY, OFF_FOR_LONG = 5 * MINUTE, 5 * MINUTE, 10 * MINUTE
LOW_BATTERY = 15.0
TEXTS = {
    FRIDGE: "{label} is open.",
    BATTERY: "The battery of {label} is low.",
    SILENT: "{label} has been silent for a day. Check its battery and its place.",
    DEAF: "I can no longer hear {label}. It would not warn you now.",
    NO_SIREN: "There is {label}, but no siren that I can reach. I cannot make noise.",
    DEAD_SIREN: "I can no longer reach {label}. It would not ring now.",
    JUDGED: "{label} still reports danger, and I ignore it. Repair or replace it.",
    DARK: "{label} must be on, but it is off or I cannot reach it. Look at it now.",
    BACK: "{label} is on again.",
    RUNS: (
        "{label} is on, and before that I could not see it. After a power cut a "
        "socket can come back switched on. Look whether it should run."
    ),
    STICK: "Nothing answers any more over {label}. Look whether it is plugged in.",
}
ZIGBEE, HUB = "the Zigbee stick", "a hub (Home Assistant shows which one)"
DEAFENED, MUTED = ". Deaf detectors: {deaf}", ". Its sirens cannot ring either"
WORDS = {
    "smoke": "SMOKE",
    "gas": "GAS",
    "carbon_monoxide": "CARBON MONOXIDE",
    "moisture": "WATER",
}
HOW = (
    "Use Reply on this message: quiet stops the noise for 10 minutes, "
    "over ends the alarm when somebody looked and all is well."
)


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

    def shown(self, place: str | None, hidden: str) -> str:
        """
        Args:
            place: says where a device is that walle must not see, without its name,
                or None when nobody told its room.
            hidden: the text for such a device when people need not find it now.

        Returns:
            The text for the chat, in which walle reads too.
        """
        if self.private and place and self.kind in TO_BE_FOUND:
            return TEXTS[self.kind].format(label=place)
        return hidden if self.private else self.text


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


def begun(
    unit: Unit, fridge: bool, states: StateMachine, now: float
) -> dict[str, float]:
    """
    Args:
        unit: the device.
        fridge: it hangs on the door of a fridge.
        states: what Home Assistant knows.
        now: the time.

    Returns:
        Since when its battery is low and since when the fridge is open.
    """
    found = {}
    battery = states.get(unit.battery) if unit.battery else None
    if battery is not None and battery_low(
        battery.state, unit.battery.startswith("binary_sensor.")
    ):
        found[BATTERY] = now
    doors = [
        states.get(unit.readings[kind]) for kind in OPENINGS & unit.readings.keys()
    ]
    since = [
        door.last_changed.timestamp()
        for door in doors
        if door is not None and door.state == "on"
    ]
    if fridge and since:
        found[FRIDGE] = min(since)
    return found


def _is(state: State | None, wanted: str) -> bool:
    return state is not None and state.state == wanted


class Sockets:
    def __init__(self, states: StateMachine, watch: Watch) -> None:
        """
        Args:
            states: what Home Assistant knows.
            watch: knows what the people were told.
        """
        self._states, self._watch = states, watch
        self.dark: dict[str, float] = {}
        self.away: dict[str, float] = {}
        self.back: dict[str, float] = {}
        self.runs: dict[str, float] = {}
        self.since: dict[str, float] = {}

    def times(self) -> list[dict[str, float]]:
        return [self.dark, self.away, self.back, self.runs, self.since]

    def changed(self, entity_id: str, before: str | None, now: float) -> None:
        """
        Args:
            entity_id: a socket or a lamp whose state is new.
            before: its state before, None when it is new.
            now: the time.
        """
        state = self._states.get(entity_id)
        if state is None or before is None:
            self.since.pop(entity_id, None)
        elif before != state.state:
            self.since[entity_id] = now
        if state is None or state.state in GONE:
            if before not in {None, *GONE}:
                self.away[entity_id] = now if before == "on" else now - MINUTE
        else:
            self._answers(entity_id, state, now)

    def _answers(self, entity_id: str, state: State, now: float) -> None:
        if entity_id in self.away and now - self.away.pop(entity_id) >= MINUTE:
            self.back[entity_id] = now
        came = entity_id in self.back and now - self.back[entity_id] < JUST_BACK
        if came and state.state == "on":
            self.runs.setdefault(entity_id, now)

    def _look(self, entity_id: str, now: float) -> tuple[State | None, float]:
        state = self._states.get(entity_id)
        if state is None:
            return None, 0
        if entity_id in self.since:
            return state, now - self.since[entity_id]
        return state, now - state.last_changed.timestamp()

    def came_on(
        self,
        units: list[Unit],
        never: set[str],
        name: Callable[[Unit], str],
        now: float,
    ) -> list[Fact]:
        """
        Args:
            units: every device.
            never: the keys of those that only a person may switch.
            name: gives the name and the room of a device.
            now: the time.

        Returns:
            Each one that came back switched on, until it was off for a while.
        """
        facts, before, self.runs = [], self.runs, {}
        for unit in units:
            if unit.key not in never or unit.switch not in before:
                continue
            state, age = self._look(unit.switch, now)
            told = (RUNS, unit.key) in self._watch.told
            if _is(state, "off") and not (told and age < OFF_FOR_LONG):
                continue
            since = self.runs[unit.switch] = before[unit.switch]
            if told or _is(state, "on"):
                facts.append(Fact(RUNS, unit.key, name(unit), since, True))
        return facts

    def kept_on(
        self, wanted: dict[str, str], units: list[Unit], hidden: set[str], now: float
    ) -> list[Fact]:
        """
        Args:
            wanted: name and room of each device that must be on, by its key.
            units: every device.
            hidden: the keys of those that walle must not see.
            now: the time.

        Returns:
            Each one that is off, out of reach or cannot be watched, and each one
            that is steadily on again after the people were told.
        """
        facts = []
        switches = {unit.key: unit.switch for unit in units if unit.switch}
        self.dark = {key: at for key, at in self.dark.items() if key in wanted}
        for key, label in wanted.items():
            state, age = (
                self._look(switches[key], now) if key in switches else (None, 0)
            )
            if (kind := self._kind(key, state, age, now)) is not None:
                since = self.dark[key] if kind == DARK else now
                private = key in hidden or state is None
                facts.append(Fact(kind, key, label, since, private))
        return facts

    def _kind(
        self, key: str, state: State | None, age: float, now: float
    ) -> str | None:
        told = (DARK, key) in self._watch.told
        on = _is(state, "on") and not state.attributes.get("assumed_state")
        if on and age >= STEADY:
            self.dark.pop(key, None)
            return BACK if told else None
        if on and not told:
            return None
        self.dark.setdefault(key, now)
        return DARK


@dataclass
class Watch:
    told: dict[tuple[str, str], float] = field(default_factory=dict)
    owed: set[tuple[str, str]] = field(default_factory=set)
    ruled: bool = True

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
        self.told = {
            name: at for name, at in self.told.items() if self._lasts(name, present)
        }
        self.owed &= present
        noise = bool(self.owed) and not quiet
        if not quiet:
            self.owed.clear()
        due = [fact for fact in facts if self._ripe(fact, now, quiet)]
        self.told |= {fact.name: now for fact in due}
        return due, self._loud(due, quiet) or noise

    def _lasts(self, name: tuple[str, str], present: set[tuple[str, str]]) -> bool:
        return name in present or (not self.ruled and name[0] in TO_BE_FOUND)

    def _loud(self, due: list[Fact], quiet: bool) -> bool:
        loud = [fact for fact in due if fact.kind not in MUTE]
        if not quiet:
            return bool(loud)
        held = {fact.name for fact in loud if fact.kind in MUTE_AT_NIGHT}
        self.owed |= held
        return len(held) < len(loud)

    def _ripe(self, fact: Fact, now: float, quiet: bool) -> bool:
        if quiet and fact.kind in NOT_AT_NIGHT:
            return False
        if now - fact.since < WAITS[fact.kind]:
            return False
        if fact.name not in self.told:
            return True
        return now - self.told[fact.name] >= REPEATS[fact.kind]


def polled(hass: HomeAssistant, entity_id: str) -> bool:
    """
    Args:
        hass: Home Assistant.
        entity_id: the lamp or socket.

    Returns:
        Whether Home Assistant writes its state again after each order, also when
        the device said nothing.
    """
    from homeassistant.helpers.entity_component import DATA_INSTANCES

    known = hass.data[DATA_INSTANCES] if DATA_INSTANCES in hass.data else {}
    domain = entity_id.partition(".")[0]
    entity = known[domain].get_entity(entity_id) if domain in known else None
    return entity is not None and entity.should_poll
