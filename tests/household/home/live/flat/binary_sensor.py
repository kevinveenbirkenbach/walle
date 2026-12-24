from homeassistant.components.binary_sensor import BinarySensorEntity

from . import Virtual
from .const import CONTACTS


class Contact(Virtual, BinarySensorEntity):
    _attr_is_on = False


async def async_setup_entry(_hass, _entry, add) -> None:
    contacts = []
    for key, (name, kind) in CONTACTS.items():
        contact = Contact(key, name, "contact")
        contact._attr_device_class = kind
        contacts.append(contact)
    add(contacts)
