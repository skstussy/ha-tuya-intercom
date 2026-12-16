"""Tuya live view and snapshots for Home Assistant."""

import asyncio
import logging

from homeassistant.components import ffmpeg
from homeassistant.components.camera import Camera, CameraEntityFeature

from .api import TuyaAPIError
from .const import DOMAIN
from .entity import TuyaEntity
from .stream_manager import stream_url

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(TuyaIntercomCamera(coordinator, key) for key in coordinator.data)


class TuyaIntercomCamera(TuyaEntity, Camera):
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coordinator, device_id: str) -> None:
        super().__init__(coordinator, device_id, "Camera")
        Camera.__init__(self)
        self._allocation_lock = asyncio.Lock()

    async def stream_source(self) -> str | None:
        device = self.coordinator.data.get(self.device_id)
        if not device or not device["online"]:
            return None
        try:
            response = await self.hass.async_add_executor_job(
                self.coordinator.api.allocate_stream, self.device_id, device["uid"]
            )
            return stream_url(response)
        except TuyaAPIError as err:
            _LOGGER.warning("Tuya stream allocation failed (%s)", err)
            return None

    async def async_create_stream(self):
        """Reallocate a single-use source when a previous viewer has disconnected."""
        async with self._allocation_lock:
            current = self.stream
            if current is None:
                return await super().async_create_stream()
            if not current.outputs() or not current.available:
                source = await self.stream_source()
                if not source:
                    return None
                current.update_source(source)
            return current

    async def async_camera_image(self, width=None, height=None) -> bytes | None:
        if self.stream and self.stream.available and self.stream.outputs():
            return await self.stream.async_get_image(width=width, height=height)
        if source := await self.stream_source():
            return await ffmpeg.async_get_image(
                self.hass, source, width=width, height=height
            )
        return None
