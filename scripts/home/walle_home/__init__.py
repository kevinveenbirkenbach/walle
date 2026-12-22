from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

DOMAIN = "walle_home"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    view = await hass.async_add_import_executor_job(import_module, f"{__name__}.view")
    hass.http.register_view(view.WalleView())
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    home = await hass.async_add_import_executor_job(import_module, f"{__name__}.home")
    hass.data[DOMAIN] = entry.runtime_data = home.Home(hass)
    await entry.runtime_data.start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    del hass.data[DOMAIN]
    await entry.runtime_data.stop()
    return True
