import json
from pathlib import Path

from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN

PLATFORMS = ["binary_sensor", "light", "lock", "sensor", "siren", "switch"]
PULLED = Path("/config/flat-pulled")
STATES = Path("/config/flat-states.json")
ORDERS = Path("/config/flat-orders")


class Virtual:
    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, key: str, name: str, part: str) -> None:
        self._attr_unique_id = f"{key}-{part}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, key)}, name=name)
        self.key = f"{key}-{part}"
        self.broken = False

    async def async_added_to_hass(self) -> None:
        self.hass.data[DOMAIN][self.key] = self
        states = await self.hass.async_add_executor_job(_states)
        if self.key in states:
            self._attr_is_on = states[self.key] == "on"

    def show(self, state: str) -> None:
        self._attr_is_on = state == "on"
        self._attr_available = state != "unavailable"
        self.async_write_ha_state()

    async def ordered(self, action: str) -> None:
        await self.hass.async_add_executor_job(_note, f"{self.key} {action}\n")

    async def async_turn_on(self, **_values: object) -> None:
        await self.ordered("on")
        if not self.broken:
            self.show("on")

    async def async_turn_off(self, **_values: object) -> None:
        await self.ordered("off")
        if not self.broken:
            self.show("off")


def _states() -> dict[str, str]:
    return json.loads(STATES.read_text()) if STATES.exists() else {}


def _note(line: str) -> None:
    with ORDERS.open("a") as orders:
        orders.write(line)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    hass.data[DOMAIN] = {}

    async def show(call: ServiceCall) -> None:
        hass.data[DOMAIN][call.data["key"]].show(call.data["state"])

    async def cut(call: ServiceCall) -> None:
        hass.data[DOMAIN][call.data["key"]].broken = call.data["broken"]

    hass.services.async_register(DOMAIN, "show", show)
    hass.services.async_register(DOMAIN, "cut", cut)
    hass.async_create_task(
        hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT})
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if await hass.async_add_executor_job(PULLED.exists):
        raise ConfigEntryNotReady("the stick is gone")
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
