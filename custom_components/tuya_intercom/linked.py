"""Turn new built-in Tuya doorbell picture events into short pulses."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_call_later, async_track_state_change_event


def fresh_picture(old, new, now: datetime) -> bool:
    """Reject restored state, reconnects, attribute changes and stale timestamps."""
    if old is None or old.state == STATE_UNAVAILABLE or new is None:
        return False
    if old.state == new.state or new.attributes.get("event_type") != "triggered":
        return False
    try:
        stamp = datetime.fromisoformat(new.state)
        if old.state != STATE_UNKNOWN and stamp <= datetime.fromisoformat(old.state):
            return False
        return timedelta(0) <= now - stamp < timedelta(seconds=10)
    except (ValueError, TypeError):
        return False


class LinkedRingSensor(BinarySensorEntity):
    """No credentials, polling, image decoding or commands are required."""

    _attr_should_poll = False
    _attr_icon = "mdi:doorbell-video"
    _attr_is_on = False
    _attr_available = False

    def __init__(self, source: str, seconds: int, on_ring=None) -> None:
        self._source = source
        self._seconds = seconds
        self._on_ring = on_ring
        self._attr_unique_id = f"linked_ring_{source}"
        self._attr_name = "Tuya Intercom Ring"
        self._attr_extra_state_attributes = {"pulse_seconds": seconds}
        self._cancel = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        source_id = er.async_get(self.hass).async_get_entity_id(
            "event", "tuya", self._source
        )
        if not source_id:
            return
        self._attr_extra_state_attributes = {
            "source_entity": source_id,
            "pulse_seconds": self._seconds,
        }
        state = self.hass.states.get(source_id)
        self._attr_available = state is not None and state.state != STATE_UNAVAILABLE
        self.async_on_remove(
            async_track_state_change_event(self.hass, source_id, self._update)
        )
        self.async_on_remove(self._cancel_timer)

    @callback
    def _cancel_timer(self):
        if self._cancel:
            self._cancel()
            self._cancel = None

    @callback
    def _update(self, event):
        old, new = event.data["old_state"], event.data["new_state"]
        self._attr_available = new is not None and new.state != STATE_UNAVAILABLE
        pressed = False
        if not self._attr_available:
            self._cancel_timer()
            self._attr_is_on = False
        elif self.hass.is_running and fresh_picture(old, new, datetime.now(UTC)):
            pressed = True
            self._cancel_timer()
            self._attr_is_on = True
            self._cancel = async_call_later(self.hass, self._seconds, self._reset)
        self.async_write_ha_state()
        if pressed and self._on_ring:
            self._on_ring(self.hass, self.entity_id, new.entity_id)

    @callback
    def _reset(self, _now):
        self._cancel = None
        self._attr_is_on = False
        self.async_write_ha_state()
