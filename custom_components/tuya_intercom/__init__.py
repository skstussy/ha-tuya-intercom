"""Set up Tuya Intercom from Home Assistant's UI."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError

from .api import TuyaAPI, TuyaAPIError
from .const import CONF_SOURCE, DOMAIN, PLATFORMS
from .coordinator import TuyaCoordinator
from .popup import async_setup_popup


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Install the dashboard module and subscription once per HA process."""
    await async_setup_popup(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if CONF_SOURCE in entry.data:
        await hass.config_entries.async_forward_entry_setups(entry, ["binary_sensor"])
        return True
    try:
        api = TuyaAPI(**entry.data)
    except TuyaAPIError as err:
        raise ConfigEntryError(str(err)) from err

    coordinator = TuyaCoordinator(hass, api)
    await coordinator.async_config_entry_first_refresh()
    if not coordinator.data:
        raise ConfigEntryError(
            "No cameras found. Check Tuya account linking or set a Device ID."
        )
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if CONF_SOURCE in entry.data:
        return await hass.config_entries.async_unload_platforms(
            entry, ["binary_sensor"]
        )
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id, None)
        return True
    return False
