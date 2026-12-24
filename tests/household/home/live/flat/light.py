from homeassistant.components.light import ColorMode, LightEntity

from . import Virtual
from .const import LIGHTS


class Lamp(Virtual, LightEntity):
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}
    _attr_is_on = False


async def async_setup_entry(_hass, _entry, add) -> None:
    add(Lamp(key, name, "light") for key, name in LIGHTS.items())
