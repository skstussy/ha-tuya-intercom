"""Doorbell press sensor."""

from homeassistant.components.binary_sensor import BinarySensorEntity

from .const import CONF_PULSE, CONF_SOURCE, DOMAIN
from .entity import TuyaEntity
from .linked import LinkedRingSensor
from .popup import async_show_camera


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    if CONF_SOURCE in entry.data:
        async_add_entities(
            [
                LinkedRingSensor(
                    entry.data[CONF_SOURCE], entry.data[CONF_PULSE], async_show_camera
                )
            ]
        )
        return
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        TuyaRingSensor(coordinator, key, "Ring") for key in coordinator.data
    )


class TuyaRingSensor(TuyaEntity, BinarySensorEntity):
    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.get(self.device_id, {}).get("ring")
