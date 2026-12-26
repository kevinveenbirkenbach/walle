from homeassistant.components.lock import LockEntity

from . import Virtual
from .const import LOCKS


class Lock(Virtual, LockEntity):
    _attr_is_locked = True


async def async_setup_entry(_hass, _entry, add) -> None:
    add(Lock(key, name, "lock") for key, name in LOCKS.items())
