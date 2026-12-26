from homeassistant.components.switch import SwitchEntity

from . import Virtual
from .const import SWITCHES


class Plug(Virtual, SwitchEntity):
    _attr_is_on = False


async def async_setup_entry(_hass, _entry, add) -> None:
    add(Plug(key, name, "switch") for key, name in SWITCHES.items())
