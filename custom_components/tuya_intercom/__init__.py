"""Set up Tuya Intercom from Home Assistant's UI."""

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError

from .answer import mailbox_store
from .api import TuyaAPI, TuyaAPIError
from .const import CONF_SOURCE, DOMAIN, PLATFORMS
from .coordinator import TuyaCoordinator
from .door import Door, door_command, gallery_store, listen, live_signal, phone_store, sentinel_store
from .media_player import ClipView
from .popup import async_setup_popup
from .recordings import folder, remove_files

LINKED = ["binary_sensor", "media_player"]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Install the dashboard module and subscription once per HA process."""
    await async_setup_popup(hass)
    websocket_api.async_register_command(hass, door_command)
    websocket_api.async_register_command(hass, listen)
    websocket_api.async_register_command(hass, live_signal)
    hass.http.register_view(ClipView)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if CONF_SOURCE in entry.data:
        door = Door(hass, entry)
        hass.data.setdefault(DOMAIN, {})[entry.entry_id] = door
        await door.setup()
        await hass.config_entries.async_forward_entry_setups(entry, LINKED)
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
        if await hass.config_entries.async_unload_platforms(entry, LINKED):
            await hass.data[DOMAIN].pop(entry.entry_id).close()
            return True
        return False
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id, None)
        return True
    return False


async def async_remove_entry(hass, entry):
    if CONF_SOURCE in entry.data:
        await gallery_store(hass, entry).async_remove()
        await phone_store(hass, entry).async_remove()
        await sentinel_store(hass, entry).async_remove()
        await mailbox_store(hass, entry).async_remove()
        await hass.async_add_executor_job(remove_files, folder(hass, entry))
