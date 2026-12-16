"""Common device identity and availability for the three platforms."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN


class TuyaEntity(CoordinatorEntity):
    def __init__(self, coordinator, device_id: str, kind: str) -> None:
        super().__init__(coordinator)
        self.device_id = device_id
        device = coordinator.data[device_id]
        self._attr_name = (
            device["name"] if kind == "Camera" else f"{device['name']} {kind}"
        )
        self._attr_unique_id = f"tuya_intercom_{kind.lower()}_{device_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_id)},
            name=device["name"],
            manufacturer="Tuya",
            model=device["model"],
        )

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.get(self.device_id, {}).get(
            "online", False
        )
