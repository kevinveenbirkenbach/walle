from homeassistant.components.siren import SirenEntity, SirenEntityFeature

from . import Virtual
from .const import SIRENS


class Siren(Virtual, SirenEntity):
    _attr_is_on = False
    _attr_supported_features = (
        SirenEntityFeature.TURN_ON
        | SirenEntityFeature.TURN_OFF
        | SirenEntityFeature.DURATION
        | SirenEntityFeature.VOLUME_SET
    )


async def async_setup_entry(_hass, _entry, add) -> None:
    add(Siren(key, name, "siren") for key, name in SIRENS.items())
