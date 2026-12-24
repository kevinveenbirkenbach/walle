from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory

from . import Virtual
from .const import BATTERIES, CONTACTS, METERS, SWITCHES


class Battery(Virtual, SensorEntity):
    _attr_device_class = "battery"
    _attr_native_unit_of_measurement = "%"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def show(self, state: str) -> None:
        self._attr_native_value = float(state)
        self.async_write_ha_state()


class Meter(Battery):
    _attr_device_class = "power"
    _attr_native_unit_of_measurement = "W"
    _attr_entity_category = None


async def async_setup_entry(_hass, _entry, add) -> None:
    batteries = []
    for key, percent in BATTERIES.items():
        battery = Battery(key, CONTACTS[key][0], "battery")
        battery._attr_native_value = percent
        batteries.append(battery)
    meters = []
    for key, watts in METERS.items():
        meter = Meter(key, SWITCHES[key], "power")
        meter._attr_native_value = watts
        meters.append(meter)
    add([*batteries, *meters])
