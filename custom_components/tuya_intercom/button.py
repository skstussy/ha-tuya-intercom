"""Button platform for Tuya Intercom."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .device_manager import ANSWER_CODES, HANGUP_CODES, is_camera_like


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator = data["coordinator"]
    api = data["api"]

    entities = []
    for device in coordinator.data.get("devices", []):
        if not is_camera_like(device):
            continue
        entities.append(TuyaAnswerButton(coordinator, api, device))
        entities.append(TuyaHangupButton(coordinator, api, device))
    async_add_entities(entities)


class _BaseCommandButton(CoordinatorEntity, ButtonEntity):
    _command_candidates: tuple[str, ...] = tuple()
    _label_suffix: str = ""

    def __init__(self, coordinator, api, device: dict) -> None:
        super().__init__(coordinator)
        self.api = api
        self.device = device
        self.device_id = device.get("id")
        self._attr_name = f"{device.get('name', 'Tuya Intercom')} {self._label_suffix}"
        self._attr_unique_id = f"tuya_intercom_{self._label_suffix.lower()}_{self.device_id}"

    def _resolve_command_code(self) -> str:
        functions = self.coordinator.data.get("functions", {}).get(self.device_id, [])
        available_codes = {item.get("code") for item in functions if item.get("code")}
        for candidate in self._command_candidates:
            if candidate in available_codes:
                return candidate
        return self._command_candidates[0]

    async def async_press(self) -> None:
        code = self._resolve_command_code()
        await self.hass.async_add_executor_job(
            self.api.send_commands,
            self.device_id,
            [{"code": code, "value": True}],
        )
        await self.coordinator.async_request_refresh()


class TuyaAnswerButton(_BaseCommandButton):
    _command_candidates = ANSWER_CODES
    _label_suffix = "Answer"


class TuyaHangupButton(_BaseCommandButton):
    _command_candidates = HANGUP_CODES
    _label_suffix = "Hangup"
