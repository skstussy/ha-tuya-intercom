"""Binary sensor platform for Tuya Intercom."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .device_manager import RING_CODES, is_camera_like


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    entities = []
    for device in coordinator.data.get("devices", []):
        if is_camera_like(device):
            entities.append(TuyaRingSensor(coordinator, device))
    async_add_entities(entities)


class TuyaRingSensor(CoordinatorEntity, BinarySensorEntity):
    """Simple ring/call binary sensor."""

    _attr_should_poll = False

    def __init__(self, coordinator, device: dict) -> None:
        super().__init__(coordinator)
        self.device = device
        self.device_id = device.get("id")
        self._attr_name = f"{device.get('name', 'Tuya Intercom')} Ring"
        self._attr_unique_id = f"tuya_intercom_ring_{self.device_id}"

    @property
    def is_on(self) -> bool:
        status_items = self.coordinator.data.get("status", {}).get(self.device_id, [])
        for item in status_items:
            code = item.get("code")
            if code in RING_CODES:
                value = item.get("value")
                if isinstance(value, bool):
                    return value
                if isinstance(value, str):
                    return value.lower() in {"true", "1", "on", "ringing", "active"}
                if isinstance(value, int):
                    return value != 0
        return False
