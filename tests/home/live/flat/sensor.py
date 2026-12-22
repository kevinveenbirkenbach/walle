from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory

from . import Virtual
from .const import BATTERIES, CONTACTS


class Battery(Virtual, SensorEntity):
    _attr_device_class = "battery"
    _attr_native_unit_of_measurement = "%"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def show(self, state: str) -> None:
        self._attr_native_value = float(state)
        self.async_write_ha_state()


async def async_setup_entry(_hass, _entry, add) -> None:
    batteries = []
    for key, percent in BATTERIES.items():
        battery = Battery(key, CONTACTS[key][0], "battery")
        battery._attr_native_value = percent
        batteries.append(battery)
    add(batteries)
