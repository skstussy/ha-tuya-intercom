"""Create only actions the device exposes as Boolean commands."""

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from .api import TuyaAPIError
from .const import DOMAIN
from .device_manager import ANSWER_CODES, HANGUP_CODES, command_code
from .entity import TuyaEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    buttons = []
    for key, device in coordinator.data.items():
        for label, candidates in (("Answer", ANSWER_CODES), ("Hangup", HANGUP_CODES)):
            if code := command_code(device["functions"], candidates):
                buttons.append(TuyaCommandButton(coordinator, key, label, code))
    async_add_entities(buttons)


class TuyaCommandButton(TuyaEntity, ButtonEntity):
    def __init__(self, coordinator, device_id, label, code):
        super().__init__(coordinator, device_id, label)
        self.code = code

    async def async_press(self) -> None:
        if not self.available:
            raise HomeAssistantError("Doorbell unavailable")
        try:
            await self.hass.async_add_executor_job(
                self.coordinator.api.send_commands,
                self.device_id,
                [{"code": self.code, "value": True}],
            )
        except TuyaAPIError as err:
            raise HomeAssistantError(str(err)) from err
        await self.coordinator.async_request_refresh()
