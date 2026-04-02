"""Data coordinator for Tuya Intercom."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DEFAULT_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class TuyaCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinate Tuya device polling."""

    def __init__(self, hass, api) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.api = api

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            devices = await self.hass.async_add_executor_job(self.api.get_devices)
            status_by_device: dict[str, list[dict[str, Any]]] = {}
            functions_by_device: dict[str, list[dict[str, Any]]] = {}
            for device in devices:
                device_id = device.get("id")
                if not device_id:
                    continue
                try:
                    status_by_device[device_id] = await self.hass.async_add_executor_job(
                        self.api.get_device_status, device_id
                    )
                except Exception as err:  # pragma: no cover - per-device fault tolerance
                    _LOGGER.debug("Status fetch failed for %s: %s", device_id, err)
                    status_by_device[device_id] = []
                try:
                    functions_by_device[device_id] = await self.hass.async_add_executor_job(
                        self.api.get_device_functions, device_id
                    )
                except Exception as err:  # pragma: no cover
                    _LOGGER.debug("Functions fetch failed for %s: %s", device_id, err)
                    functions_by_device[device_id] = []
            return {
                "devices": devices,
                "status": status_by_device,
                "functions": functions_by_device,
            }
        except Exception as err:
            raise UpdateFailed(f"Error communicating with Tuya API: {err}") from err
