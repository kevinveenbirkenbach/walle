from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.helpers import device_registry, entity_registry

from . import policy as rulebook
from .rules import GONE, dangers, polled

if TYPE_CHECKING:
    from datetime import datetime

    from homeassistant.core import HomeAssistant

FORBIDDEN = frozenset({"lock", "alarm_control_panel", "climate", "water_heater"})
MOVES = frozenset({"cover", "valve"})
KINDS = {"light": rulebook.LAMP, "switch": rulebook.SOCKET}
HELPERS = frozenset({"group", "template", "switch_as_x"})
NO_ROOM = "new"
OTHER = "other"
NAMELESS, SOMETHING = "a sensor", "a device"
ANSWER_SECONDS = 10
SETTLE_SECONDS = 5
REWRITE_SECONDS = 0.5
BLIND = "this device does not report whether it switched"
SILENT = "it has not answered, so I do not know whether it switched"
STUBBORN = "it answered, but it did not switch"
_TOLD: set[str] = set()
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Unit:
    key: str
    label: str
    maker: str
    kind: str
    forbidden: bool
    switch: str | None
    readings: dict[str, str]
    battery: str | None
    device_id: str | None
    aliases: tuple[str, ...]
    watched: tuple[str, ...]


@dataclass(frozen=True)
class Thing:
    unit: Unit
    room: str
    name: str
    rule: str
    cools: bool

    def waits(self, action: str) -> bool:
        """
        Args:
            action: on or off.

        Returns:
            Whether a resident has to say yes first, also before the fan of a
            projector or a printer loses its power.
        """
        return self.rule != rulebook.ALONE or (self.cools and action == "off")


def _device_key(device: device_registry.DeviceEntry) -> str:
    return _joined(min(device.identifiers, key=_texts))


def _texts(identifier: tuple[object, ...]) -> tuple[str, ...]:
    return tuple(str(part) for part in identifier)


def _joined(identifier: tuple[object, ...]) -> str:
    return ":".join(_texts(identifier))


def _class_of(entity: entity_registry.RegistryEntry) -> str | None:
    return entity.device_class or entity.original_device_class


def _readings(entities: list[entity_registry.RegistryEntry]) -> dict[str, str]:
    alarms_last = sorted(entities, key=lambda entity: entity.domain != "sensor")
    return {
        _class_of(entity): entity.entity_id
        for entity in alarms_last
        if entity.domain in ("sensor", "binary_sensor")
        and entity.entity_category is None
        and _class_of(entity)
    }


def _battery(entities: list[entity_registry.RegistryEntry]) -> str | None:
    found = [
        entity.entity_id
        for entity in entities
        if entity.domain in ("sensor", "binary_sensor")
        and _class_of(entity) == "battery"
    ]
    return min(found, default=None)


def _own(entity: entity_registry.RegistryEntry) -> str:
    return f"{entity.platform}:{entity.unique_id}"


def _switches(
    entities: list[entity_registry.RegistryEntry],
) -> list[entity_registry.RegistryEntry]:
    return [
        entity
        for entity in entities
        if entity.domain in KINDS and entity.entity_category is None
    ]


def _has(
    entities: list[entity_registry.RegistryEntry], domains: frozenset[str]
) -> bool:
    return any(
        entity.entity_category is None and entity.domain in domains
        for entity in entities
    )


def _maker(name: str, plain: str, switch: entity_registry.RegistryEntry) -> str:
    """
    Args:
        name: what the maker calls the device.
        plain: the name that is judged first.
        switch: its lamp or socket.

    Returns:
        The plain name when it already names something dangerous, else every
        name together, so that no further name lifts a ban.
    """
    if rulebook.sounds(KINDS[switch.domain], plain):
        return plain
    return " ".join(filter(None, (name, switch.name, switch.original_name)))


def _half(
    whole: Unit, names: tuple[str, str], switch: entity_registry.RegistryEntry
) -> Unit:
    own = switch.name or switch.original_name
    return replace(
        whole,
        key=_own(switch),
        label=f"{names[0]} {own}",
        maker=_maker(names[1], f"{names[1]} {own}", switch),
        kind=KINDS[switch.domain],
        switch=switch.entity_id,
        readings={},
    )


def _switched(
    whole: Unit,
    names: tuple[str, str],
    key: str | None,
    switches: list[entity_registry.RegistryEntry],
) -> list[Unit]:
    if key is None or len(switches) > 1:
        return [_half(whole, names, one) for one in switches]
    [one] = switches
    maker = _maker(names[1], names[1], one)
    kind, only = KINDS[one.domain], one.entity_id
    return [replace(whole, maker=maker, kind=kind, switch=only, readings={})]


def _units_of(
    names: tuple[str, str],
    key: str | None,
    entities: list[entity_registry.RegistryEntry],
    aliases: tuple[str, ...],
) -> list[Unit]:
    whole = Unit(
        key=key or _own(entities[0]),
        label=names[0],
        maker=names[1],
        kind=rulebook.SENSOR,
        forbidden=False,
        switch=None,
        readings=_readings(entities),
        battery=_battery(entities),
        device_id=entities[0].device_id,
        aliases=aliases,
        watched=(),
    )
    if dangers(whole.readings):
        return [whole]
    switches, moves = _switches(entities), _has(entities, MOVES)
    unseen = replace(whole, kind=OTHER, forbidden=True, readings={})
    if _has(entities, FORBIDDEN | {"siren"}):
        return [unseen]
    if moves and not switches:
        return [replace(unseen, watched=tuple(sorted(whole.readings.values())))]
    whole = replace(whole, forbidden=moves)
    if switches:
        return _switched(whole, names, key, switches)
    return [whole] if whole.readings else []


def _aliases(
    device: device_registry.DeviceEntry | None,
    entities: list[entity_registry.RegistryEntry],
) -> tuple[str, ...]:
    halves = {_own(entity) for entity in entities if entity.domain in KINDS}
    wholes = {_joined(one) for one in device.identifiers} if device else set()
    return tuple(sorted(halves | wholes))


def _switches_others(
    hass: HomeAssistant, entity: entity_registry.RegistryEntry
) -> bool:
    if entity.domain not in KINDS:
        return False
    state = hass.states.get(entity.entity_id)
    members = state is not None and ATTR_ENTITY_ID in state.attributes
    return (
        entity.device_id is None
        or entity.platform in HELPERS
        or "zha_group" in str(entity.unique_id)
        or members
    )


def _names(
    device: device_registry.DeviceEntry | None, first: entity_registry.RegistryEntry
) -> tuple[str, str]:
    maker = str(first.original_name or OTHER)
    if device is None:
        return maker, maker
    maker = str(device.name or maker)
    return str(device.name_by_user or maker), maker


def _units_in(
    group: list[entity_registry.RegistryEntry],
    device: device_registry.DeviceEntry | None,
) -> list[Unit]:
    there = [entity for entity in group if entity.disabled_by is None]
    if not there:
        return []
    entities = sorted(there, key=lambda entity: str(entity.unique_id))
    aliases = _aliases(device, group)
    if device is None:
        return _units_of(_names(None, entities[0]), None, entities, aliases)
    if device.entry_type is device_registry.DeviceEntryType.SERVICE:
        return []
    key = _device_key(device) if device.identifiers else None
    return _units_of(_names(device, entities[0]), key, entities, aliases)


def _unreadable(entity: entity_registry.RegistryEntry) -> Unit:
    return Unit(
        key=entity.entity_id,
        label=entity.entity_id,
        maker=entity.entity_id,
        kind=OTHER,
        forbidden=True,
        switch=None,
        readings={},
        battery=None,
        device_id=entity.device_id,
        aliases=(),
        watched=(),
    )


def units(hass: HomeAssistant) -> list[Unit]:
    """
    Args:
        hass: Home Assistant.

    Returns:
        Every device that can be switched or read, or that must stay hidden. One
        that cannot be understood stays hidden and does not break the list.
    """
    devices = device_registry.async_get(hass)
    groups: dict[str, list[entity_registry.RegistryEntry]] = defaultdict(list)
    for entity in entity_registry.async_get(hass).entities.values():
        if not _switches_others(hass, entity):
            groups[entity.device_id or entity.entity_id].append(entity)
    found: list[Unit] = []
    for group in groups.values():
        first = group[0]
        try:
            device = devices.async_get(first.device_id) if first.device_id else None
            found += _units_in(group, device)
        except Exception:
            if first.entity_id not in _TOLD:
                _TOLD.add(first.entity_id)
                _LOGGER.exception("the device of %s cannot be read", first.entity_id)
            found.append(_unreadable(first))
    return found


def things(hass: HomeAssistant, policy: rulebook.Policy) -> list[Thing]:
    """
    Args:
        hass: Home Assistant.
        policy: the owner's policy.

    Returns:
        Every device with its room, its name and its rule.
    """
    result = []
    found = units(hass)
    lost = policy.devices.keys() - {unit.key for unit in found}
    for unit in found:
        entry = policy.devices.get(unit.key)
        name = entry.name if entry else f"{unit.label} ({unit.key[-5:]})"
        rule = rulebook.rule_for(
            unit.kind, unit.forbidden, unit.label, unit.maker, entry
        )
        if entry is None and not lost.isdisjoint(unit.aliases):
            rule = rulebook.NEVER
        result.append(
            Thing(
                unit=unit,
                room=entry.room if entry else NO_ROOM,
                name=name,
                rule=rule,
                cools=rulebook.cools(f"{name} {entry.plugged_in if entry else ''}")
                or (entry is not None and entry.standby is not None),
            )
        )
    return result


def state_of(hass: HomeAssistant, entity_id: str) -> str:
    """
    Args:
        hass: Home Assistant.
        entity_id: the entity.

    Returns:
        Its state with its unit, or "not reachable".
    """
    state = hass.states.get(entity_id)
    if state is None or state.state in GONE:
        return "not reachable"
    measure = state.attributes.get("unit_of_measurement")
    return f"{state.state} {measure}" if measure else state.state


def _word(hass: HomeAssistant, entity_id: str) -> tuple[str, datetime] | None:
    state = hass.states.get(entity_id)
    if state is None or state.state in GONE:
        return None
    own = state.last_changed if polled(hass, entity_id) else state.last_reported
    return state.state, own


def _answer(hass: HomeAssistant, entity_id: str, echoes: list[Any]) -> str | None:
    """
    Returns:
        The state the device reported itself, or None. Home Assistant writes the
        same state again when an entry of its registry changes; that is no report.
    """
    word = _word(hass, entity_id)
    if word is None or word in echoes:
        return None
    entry = entity_registry.async_get(hass).async_get(entity_id)
    if entry is not None and echoes[0] is not None and word[0] == echoes[0][0]:
        age = (word[1] - entry.modified_at).total_seconds()
        if 0 <= age < REWRITE_SECONDS:
            return None
    return word[0]


async def _echoes(hass: HomeAssistant, entity_id: str, action: str) -> list[Any] | None:
    """
    Returns:
        What it shows after the order without having answered, or None when the
        order did not get out.
    """
    target = {"entity_id": entity_id}
    domain = entity_id.partition(".")[0]
    before, spoke = _word(hass, entity_id), None
    try:
        async with asyncio.timeout(ANSWER_SECONDS):
            await hass.services.async_call(
                domain, f"turn_{action}", target, blocking=True
            )
            spoke = _answer(hass, entity_id, [before]) is not None
            await hass.services.async_call(
                "homeassistant", "update_entity", target, blocking=True
            )
    except Exception as err:
        _LOGGER.warning("%s did not answer: %s", entity_id, type(err).__name__)
    if spoke is None:
        return None
    after = _word(hass, entity_id)
    if spoke or before is None or after is None:
        return [before]
    return [before, (before[0], after[1])]


async def _settled(
    hass: HomeAssistant, entity_id: str, wanted: str, echoes: list[Any]
) -> bool | None:
    said = None
    for _ in range(SETTLE_SECONDS * 10):
        if (answer := _answer(hass, entity_id, echoes)) is not None:
            said = answer == wanted
        if said:
            break
        await asyncio.sleep(0.1)
    return said


def _why(sent: bool, assumed: bool, said: bool | None) -> str:
    if sent and assumed:
        return BLIND
    return SILENT if said is None else STUBBORN


async def switch(hass: HomeAssistant, entity_id: str, action: str) -> dict[str, Any]:
    """
    Args:
        hass: Home Assistant.
        entity_id: the lamp or socket.
        action: on or off.

    Returns:
        done only when the device itself reported it after the order.
    """
    echoes, said = await _echoes(hass, entity_id, action), None
    state = hass.states.get(entity_id)
    assumed = state is not None and bool(state.attributes.get("assumed_state"))
    sent = echoes is not None
    if sent and not assumed:
        said = await _settled(hass, entity_id, action, echoes)
    if said:
        return {"result": "done", "state": action}
    shown = state_of(hass, entity_id)
    if shown == action or (assumed and shown in ("on", "off")):
        shown = "unknown"
    return {
        "result": "sent" if sent and shown == "unknown" else "failed",
        "state": shown,
        "reason": _why(sent, assumed, said),
    }
