from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry, entity_registry

from . import policy as rulebook
from .rules import DANGERS

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

FORBIDDEN = frozenset({"lock", "alarm_control_panel", "climate", "water_heater"})
KINDS = {"light": rulebook.LAMP, "switch": rulebook.SOCKET}
NO_ROOM = "new"
OTHER = "other"
GONE = frozenset({STATE_UNAVAILABLE, STATE_UNKNOWN})
ANSWER_SECONDS = 10
SETTLE_SECONDS = 5
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Unit:
    key: str
    label: str
    kind: str
    forbidden: bool
    switch: str | None
    readings: dict[str, str]
    battery: str | None
    device_id: str | None


@dataclass(frozen=True)
class Thing:
    unit: Unit
    room: str
    name: str
    rule: str


def _device_key(device: device_registry.DeviceEntry) -> str:
    return ":".join(str(part) for part in sorted(device.identifiers)[0])


def _class_of(entity: entity_registry.RegistryEntry) -> str | None:
    return entity.device_class or entity.original_device_class


def _readings(entities: list[entity_registry.RegistryEntry]) -> dict[str, str]:
    return {
        _class_of(entity): entity.entity_id
        for entity in entities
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


def _units_of(
    label: str, key: str | None, entities: list[entity_registry.RegistryEntry]
) -> list[Unit]:
    main = [entity for entity in entities if entity.entity_category is None]
    domains = {entity.domain for entity in main}
    readings, battery = _readings(entities), _battery(entities)
    danger = bool(DANGERS & readings.keys())
    device = entities[0].device_id
    switches = [entity for entity in main if entity.domain in KINDS]
    own = key or f"{entities[0].platform}:{entities[0].unique_id}"
    if danger:
        return [
            Unit(own, label, rulebook.SENSOR, False, None, readings, battery, device)
        ]
    if "siren" in domains or FORBIDDEN & domains:
        return [Unit(own, label, OTHER, True, None, {}, battery, device)]
    if not switches and readings:
        return [
            Unit(own, label, rulebook.SENSOR, False, None, readings, battery, device)
        ]
    single = key is not None and len(switches) == 1
    return [
        Unit(
            key=own if single else f"{entity.platform}:{entity.unique_id}",
            label=label if single else f"{label} {entity.name or entity.original_name}",
            kind=KINDS[entity.domain],
            forbidden=False,
            switch=entity.entity_id,
            readings={},
            battery=battery,
            device_id=device,
        )
        for entity in switches
    ]


def units(hass: HomeAssistant) -> list[Unit]:
    """
    Args:
        hass: Home Assistant.

    Returns:
        Every device that can be switched or read, or that must stay hidden.
    """
    devices = device_registry.async_get(hass)
    groups: dict[str, list[entity_registry.RegistryEntry]] = defaultdict(list)
    for entity in entity_registry.async_get(hass).entities.values():
        if entity.disabled_by is None:
            groups[entity.device_id or entity.entity_id].append(entity)
    found: list[Unit] = []
    for group in groups.values():
        entities = sorted(group, key=lambda entity: entity.unique_id)
        device = devices.async_get(entities[0].device_id or "")
        if device and device.entry_type is device_registry.DeviceEntryType.SERVICE:
            continue
        key = _device_key(device) if device and device.identifiers else None
        label = device and (device.name_by_user or device.name)
        found += _units_of(label or entities[0].original_name or OTHER, key, entities)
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
    for unit in units(hass):
        entry = policy.devices.get(unit.key)
        name = entry.name if entry else f"{unit.label} ({unit.key[-5:]})"
        rule = rulebook.rule_for(unit.kind, unit.forbidden, entry)
        if entry is None and rulebook.sounds_hot(unit.kind, unit.label):
            rule = rulebook.NEVER
        result.append(
            Thing(
                unit=unit,
                room=entry.room if entry else NO_ROOM,
                name=name,
                rule=rule,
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


async def _settled(hass: HomeAssistant, entity_id: str, wanted: str) -> bool:
    for _ in range(SETTLE_SECONDS * 10):
        state = hass.states.get(entity_id)
        if state is not None and state.state == wanted:
            return True
        await asyncio.sleep(0.1)
    return False


async def switch(hass: HomeAssistant, entity_id: str, action: str) -> dict[str, Any]:
    """
    Args:
        hass: Home Assistant.
        entity_id: the lamp or socket.
        action: on or off.

    Returns:
        The result and the state that the device itself reported afterwards.
    """
    target = {"entity_id": entity_id}
    domain = entity_id.partition(".")[0]
    try:
        async with asyncio.timeout(ANSWER_SECONDS):
            await hass.services.async_call(
                domain, f"turn_{action}", target, blocking=True
            )
            await hass.services.async_call(
                "homeassistant", "update_entity", target, blocking=True
            )
        answered = True
    except (HomeAssistantError, TimeoutError) as err:
        _LOGGER.warning("%s did not answer: %s", entity_id, err)
        answered = False
    settled = await _settled(hass, entity_id, action)
    state = hass.states.get(entity_id)
    if state is not None and state.attributes.get("assumed_state"):
        return {
            "result": "sent",
            "state": "unknown",
            "reason": "this device does not report whether it switched",
        }
    if answered and settled:
        return {"result": "done", "state": action}
    return {
        "result": "failed",
        "state": state_of(hass, entity_id),
        "reason": "the device did not confirm it",
    }


def last_heard(hass: HomeAssistant, unit: Unit) -> float | None:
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
    entities = [*unit.readings.values(), unit.battery]
    states = [hass.states.get(entity) for entity in entities if entity]
    return max(
        (
            state.last_reported.timestamp()
            for state in states
            if state is not None and state.state not in GONE
        ),
        default=None,
    )


def _zigbee_last_seen(hass: HomeAssistant, address: str) -> float | None:
    from homeassistant.components.zha.helpers import get_zha_gateway  # noqa: PLC0415

    try:
        devices = get_zha_gateway(hass).devices
    except (KeyError, ValueError):
        return None
    for ieee, device in devices.items():
        if str(ieee) == address:
            return device.last_seen
    return None
