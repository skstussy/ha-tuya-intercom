"""Camera platform for Tuya Intercom."""

from __future__ import annotations

import logging

from homeassistant.components.camera import Camera
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .device_manager import is_camera_like
from .stream_manager import StreamManager

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator = data["coordinator"]
    stream_manager = StreamManager(data["api"])

    entities = []
    for device in coordinator.data.get("devices", []):
        if is_camera_like(device):
            entities.append(TuyaIntercomCamera(coordinator, device, stream_manager))

    async_add_entities(entities)


class TuyaIntercomCamera(CoordinatorEntity, Camera):
    """Representation of a Tuya intercom camera."""

    _attr_should_poll = False

    def __init__(self, coordinator, device: dict, stream_manager: StreamManager) -> None:
        super().__init__(coordinator)
        self.device = device
        self.stream_manager = stream_manager
        self.device_id = device.get("id")
        self._attr_name = device.get("name", f"Tuya Camera {self.device_id}")
        self._attr_unique_id = f"tuya_intercom_camera_{self.device_id}"

    @property
    def available(self) -> bool:
        return self.device_id in self.coordinator.data.get("status", {})

    async def stream_source(self) -> str | None:
        try:
            return await self.hass.async_add_executor_job(
                self.stream_manager.get_stream_url,
                self.device_id,
            )
        except Exception as err:  # pragma: no cover - stream availability is device-specific
            _LOGGER.error("Unable to fetch stream for %s: %s", self.device_id, err)
            return None
