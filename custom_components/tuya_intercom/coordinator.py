"""Fetch only the selected cameras and keep capabilities between updates."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import TuyaAPIError
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN
from .device_manager import cameras, ring_state

_LOGGER = logging.getLogger(__name__)


class TuyaCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass, api) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.api = api

    async def _async_update_data(self) -> dict:
        run = self.hass.async_add_executor_job
        try:
            devices = await run(cameras, self.api)
        except TuyaAPIError as err:
            raise UpdateFailed(str(err)) from err

        updated = {}
        for device in devices:
            key = device["id"]
            previous = (self.data or {}).get(key, {})
            functions = previous.get("functions")
            if functions is None:
                try:
                    functions = await run(self.api.get_device_functions, key)
                except TuyaAPIError as err:
                    _LOGGER.debug("Tuya command list unavailable (%s)", err)
                    functions = []

            online = device.get("online") is not False
            items = device.get("status")
            if online and not items:
                try:
                    items = await run(self.api.get_device_status, key)
                except TuyaAPIError as err:
                    _LOGGER.debug("Tuya status unavailable (%s)", err)
            status = None
            if online and isinstance(items, list):
                status = {
                    i["code"]: i.get("value")
                    for i in items
                    if isinstance(i, dict) and isinstance(i.get("code"), str)
                }
            updated[key] = {
                "name": device.get("name") or "Tuya Intercom",
                "category": device.get("category"),
                "model": device.get("model") or device.get("product_name"),
                "uid": device.get("uid"),
                "online": online,
                "functions": functions,
                "status": status,
                "ring": ring_state(status, previous.get("status"))
                if status is not None
                else None,
            }
        return updated
