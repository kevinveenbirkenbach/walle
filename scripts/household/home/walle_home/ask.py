from __future__ import annotations

import logging
import math
import secrets
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry
from homeassistant.util.unit_conversion import PowerConverter

from . import policy as rulebook
from . import rules
from . import things as devices

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, State
    from homeassistant.helpers.entity_registry import RegistryEntry

    from .home import Home

VALID_SECONDS = 5 * 60
REST_SECONDS = 10 * 60
KEEP_SECONDS = 60 * 60
MOST_OPEN = 3
MOST_UNANSWERED = 6
YES = frozenset({"yes", "ja"})
NO = frozenset({"no", "nein"})
WAITING, SWITCHING = "waiting", "switching"
COLD = "Say yes only when it is switched off and its fan stands still. "
HOT = (
    "it still draws power, so it may be hot. Switch it off at the device, wait until "
    "its fan stands still, and only then cut its socket"
)
_LOGGER = logging.getLogger(__name__)


@dataclass
class Request:
    number: str
    line: str
    key: str
    room: str
    name: str
    action: str
    until: float
    answer: dict[str, Any]

    def open(self, now: float) -> bool:
        return self.answer["result"] == WAITING and now < self.until


class Asks:
    def __init__(self, home: Home) -> None:
        """
        Args:
            home: gives the policy, the chat and Home Assistant.
        """
        self._home = home
        self._requests: dict[str, Request] = {}
        self._rest: dict[str, float] = {}

    def _open(self, now: float) -> list[Request]:
        self._requests = {
            number: request
            for number, request in self._requests.items()
            if now - request.until < KEEP_SECONDS
        }
        return [request for request in self._requests.values() if request.open(now)]

    def _unanswered(self, now: float) -> int:
        return sum(
            request.answer["result"] == WAITING and now >= request.until
            for request in self._requests.values()
        )

    def ask(self, thing: devices.Thing, action: str) -> dict[str, Any]:
        """
        Args:
            thing: the device on ask.
            action: on or off.

        Returns:
            waiting with the number of the request, or refused with a reason.
        """
        now = time.time()
        why = self._not_now(thing, now) or self._hot(thing, action)
        if why is not None:
            return _refused(why)
        until = now + VALID_SECONDS
        first = COLD if thing.cools and action == "off" else ""
        request = Request(
            number=secrets.token_hex(4),
            line=self._home.chat.say(
                f"walle wants to switch {action}: {thing.name} ({thing.room}). {first}"
                "Use Reply on this message and write yes or no. "
                "After 5 minutes it counts as no.",
                until,
            ),
            key=thing.unit.key,
            room=thing.room,
            name=thing.name,
            action=action,
            until=until,
            answer={"result": WAITING},
        )
        self._requests[request.number] = request
        self._rest[request.key] = until + REST_SECONDS
        return {"result": WAITING, "request": request.number}

    def _not_now(self, thing: devices.Thing, now: float) -> str | None:
        if self._home.chat is None:
            return "no chat is set up in which a resident could say yes"
        opened = self._open(now)
        for request in opened:
            if request.key == thing.unit.key:
                return "a question about this device is already open"
        if len(opened) >= MOST_OPEN:
            return "too many questions are open"
        if thing.unit.key in self._rest and now < self._rest[thing.unit.key]:
            return "the residents were asked a few minutes ago"
        if self._unanswered(now) >= MOST_UNANSWERED:
            return "nobody has answered for a while"
        return None

    def _hot(self, thing: devices.Thing, action: str) -> str | None:
        entry = self._home.entry(thing.unit.key)
        if action != "off" or entry is None or entry.standby is None:
            return None
        watts = _watts(self._home.hass, thing.unit)
        return HOT if watts is not None and watts > entry.standby else None

    def check(self, number: str) -> dict[str, Any]:
        """
        Args:
            number: the number of a request.

        Returns:
            waiting, switching, done, failed, no, expired or unknown request.
        """
        request = self._requests.get(number)
        if request is None:
            return {"result": "unknown request"}
        if request.answer["result"] == WAITING and time.time() >= request.until:
            return {"result": "expired"}
        return request.answer

    async def heard(self, sender: str, word: str, line: str | None) -> None:
        """
        Args:
            sender: the Matrix ID that wrote it.
            word: the message in small letters.
            line: the message of the home that it replies to, or None.
        """
        policy, opened = self._home.policy, self._open(time.time())
        if word not in YES | NO or policy is None or policy.chat is None:
            return
        if sender not in policy.chat.residents:
            _LOGGER.warning("an answer came from somebody who is no resident")
            return
        for request in opened:
            if request.line == line:
                await self._answered(request, word in YES)
                return
        if line is not None:
            self._say("This question is closed.")
        elif opened:
            self._say("Use Reply on my question, so that I know what you mean.")

    async def _answered(self, request: Request, yes: bool) -> None:
        place = f"{request.name} ({request.room})"
        if not yes:
            request.answer = {"result": "no"}
            self._rest[request.key] = time.time() + REST_SECONDS
            self._say(f"{place} stays as it is.")
            return
        self._rest.pop(request.key, None)
        request.answer = {"result": SWITCHING}
        thing = self._home.find_key(request.key)
        if thing is None or not self._home.may_ask(thing):
            request.answer = _refused("the rule of this device has changed")
        elif (hot := self._hot(thing, request.action)) is not None:
            request.answer = _refused(hot)
        else:
            request.answer = await devices.switch(
                self._home.hass, thing.unit.switch, request.action
            )
        answer = request.answer
        if answer["result"] == "done":
            self._say(f"{place} is {answer['state']}.")
        elif answer["result"] in ("sent", "failed"):
            self._say(f"{place}: {answer['reason']}.")
        else:
            self._say(f"{place} was not switched: {answer['reason']}.")

    def _say(self, text: str) -> None:
        if self._home.chat is not None:
            self._home.chat.say(text, time.time() + VALID_SECONDS)


def _refused(reason: str) -> dict[str, Any]:
    return {"result": "refused", "reason": reason}


def _watts(hass: HomeAssistant, unit: devices.Unit) -> float | None:
    """
    Args:
        hass: Home Assistant.
        unit: the socket.

    Returns:
        The highest power that it measures now, None when it measures none or when
        several switches share the reading.
    """
    if sum(one.device_id == unit.device_id for one in devices.units(hass)) != 1:
        return None
    found = []
    for entity in entity_registry.async_entries_for_device(
        entity_registry.async_get(hass), unit.device_id
    ):
        state = hass.states.get(entity.entity_id)
        kind = entity.device_class or entity.original_device_class
        if entity.domain != "sensor" or kind != "power" or state is None:
            continue
        measure = state.attributes.get("unit_of_measurement")
        try:
            watts = PowerConverter.convert(float(state.state), measure, "W")
        except (ValueError, HomeAssistantError):
            continue
        if math.isfinite(watts):
            found.append(watts)
    return max(found, default=None)


def may_switch(policy: rulebook.Policy, thing: devices.Thing) -> bool:
    """
    Args:
        policy: the owner's policy.
        thing: the device.

    Returns:
        Whether it can be switched at all: not forbidden and its stage is on.
    """
    return (
        thing.unit.switch is not None
        and thing.rule != rulebook.NEVER
        and rulebook.switched_on(policy, thing.unit.kind)
    )


class Way:
    def __init__(self, platform: str) -> None:
        """
        Args:
            platform: the integration of this stick or hub.
        """
        self._platform = platform
        self.lost: set[str] = set()
        self._size = 0
        self._deaf: set[str] = set()
        self._mute: set[str] = set()

    def hang(self, entity: RegistryEntry, gone: bool, detects: bool) -> None:
        """
        Args:
            entity: it answers over this stick or hub.
            gone: whether it is out of reach now.
            detects: whether it raises an alarm.
        """
        self._size += 1
        if gone:
            self.lost.add(entity.entity_id)
        device = entity.device_id or entity.entity_id
        if detects:
            self._deaf.add(device)
        elif entity.domain == "siren":
            self._mute.add(device)

    @property
    def dead(self) -> bool:
        return len(self.lost) == self._size

    @property
    def shared(self) -> bool:
        return bool(self._deaf) and len(self._deaf | self._mute) > 1

    @property
    def label(self) -> str:
        name = rules.ZIGBEE if self._platform == "zha" else rules.HUB
        muted = rules.MUTED if self._mute else ""
        return name + rules.DEAFENED.format(deaf=len(self._deaf)) + muted


class Sticks:
    def __init__(self) -> None:
        self._ill: set[str] = set()
        self._lost: set[str] = set()
        self.dead: dict[str, float] = {}
        self.cut: dict[str, float] = {}
        self.paused: dict[str, float] = {}

    def times(self) -> list[dict[str, float]]:
        return [self.dead, self.cut]

    def look(self, ways: dict[str, Way], now: float) -> None:
        """
        Args:
            ways: every stick and hub that matters.
            now: the time. What is gone together with its stick is cut from now on,
                and what was gone before it is not.
        """
        lost = set().union(*(way.lost for way in ways.values()))
        down = set().union(*(way.lost for way in ways.values() if way.dead))
        self._ill = (self._ill & down) | (self._lost & (lost - down))
        self._lost, cut = lost, down - self._ill
        self.dead = {
            key: self.dead[key] if key in self.dead else now
            for key, way in ways.items()
            if way.dead
        }
        self.cut = {one: at for one, at in self.cut.items() if one in lost}
        self.paused = {one: now - self.cut[one] for one in cut & self.cut.keys()}
        self.cut |= dict.fromkeys(cut, now)

    def since(self, state: State) -> float:
        """
        Args:
            state: of an entity that is gone.

        Returns:
            Since when it is gone by itself and not together with its stick.
        """
        key = state.entity_id
        return self.cut[key] if key in self.cut else state.last_changed.timestamp()


def ways(hass: HomeAssistant, units: list[devices.Unit]) -> dict[str, Way]:
    """
    Args:
        hass: Home Assistant.
        units: every device.

    Returns:
        Each stick or hub on which a detector and at least one more detector or
        siren hang.
    """
    detectors = {
        unit.readings[kind] for unit in units for kind in rules.dangers(unit.readings)
    }
    found: dict[str, Way] = {}
    for one in entity_registry.async_get(hass).entities.values():
        state = hass.states.get(one.entity_id)
        if state is not None and one.config_entry_id is not None:
            way = found.setdefault(one.config_entry_id, Way(one.platform))
            way.hang(one, state.state in rules.GONE, one.entity_id in detectors)
    return {key: way for key, way in found.items() if way.shared}


def last_heard(hass: HomeAssistant, unit: devices.Unit) -> float | None:
    """
    Args:
        hass: Home Assistant.
        unit: the device.

    Returns:
        When the device itself last sent something, None if never.
    """
    platform, _, address = unit.key.partition(":")
    if platform == "zha":
        return _zigbee_last_seen(hass, address)
    entities = [*unit.readings.values(), *unit.watched, unit.battery]
    states = [hass.states.get(entity) for entity in entities if entity]
    return max(
        (
            state.last_reported.timestamp()
            for state in states
            if state is not None and state.state not in rules.GONE
        ),
        default=None,
    )


def _zigbee_last_seen(hass: HomeAssistant, address: str) -> float | None:
    from homeassistant.components.zha.helpers import get_zha_gateway

    try:
        paired = get_zha_gateway(hass).devices
    except (KeyError, ValueError):
        return None
    for ieee, device in paired.items():
        if str(ieee) == address:
            return device.last_seen
    return None
