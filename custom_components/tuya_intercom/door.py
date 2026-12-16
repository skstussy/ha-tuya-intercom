"""Linked doorbell controls, local snapshots and per-camera monitoring."""

import asyncio
import base64
from time import monotonic, time

import voluptuous as vol
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import camera, websocket_api
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.storage import Store

from .audio_model import SOUNDS
from .const import CONF_SOURCE, DOMAIN
from .monitor import Sentinel
from .popup import linked_device_id, paired_camera
from .storage import card_status, motion_update


def gallery_store(hass, entry):
    return Store(hass, 1, f"{DOMAIN}.gallery.{entry.entry_id}", private=True)


class Door:
    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.gallery = gallery_store(hass, entry)
        self.saved = []
        self.sentinel = Sentinel(self)
        self.capture = False
        self.photo_status = "Off"
        self.last_stamp = 0
        self.next_capture = 0
        self.capture_task = None
        self.listener = None
        self.device_id = None
        self.speaker = None
        self.silence_until = 0
        self.talk_until = 0
        self.talk_owner = None
        self.lock = asyncio.Lock()

    @property
    def source(self):
        return er.async_get(self.hass).async_get_entity_id(
            "event", "tuya", self.entry.data[CONF_SOURCE]
        )

    @property
    def camera(self):
        return (
            paired_camera(er.async_get(self.hass), self.source) if self.source else None
        )

    def resolve(self):
        entity = self.camera
        device_id = linked_device_id(self.hass, entity) if entity else None
        if device_id != self.device_id:
            if self.listener:
                self.listener()
                self.listener = None
            self.device_id = device_id
            if device_id:
                self.listener = async_dispatcher_connect(
                    self.hass, f"tuya_entry_update_{device_id}", self.on_update
                )
        if not device_id:
            return None
        source = er.async_get(self.hass).async_get(self.source)
        tuya = self.hass.config_entries.async_get_entry(source.config_entry_id)
        manager = getattr(getattr(tuya, "runtime_data", None), "manager", None)
        return manager.device_map.get(device_id) if manager else None

    async def setup(self):
        self.saved = (await self.gallery.async_load() or {}).get("images", [])[:20]
        self.entry.async_on_unload(
            self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self.close)
        )

    async def close(self, event=None):
        if self.listener:
            self.listener()
            self.listener = None
        self.capture = False
        if self.capture_task:
            await asyncio.gather(self.capture_task, return_exceptions=True)
        await self.sentinel.enable(False)

    @callback
    def on_update(self, changes=None, times=None):
        if (
            not self.capture
            or monotonic() < self.next_capture
            or (self.capture_task and not self.capture_task.done())
        ):
            return
        stamp = motion_update(changes, times, time() * 1000, self.last_stamp)
        if stamp and self.hass.is_running:
            self.last_stamp = stamp
            self.next_capture = monotonic() + 10
            self.capture_task = self.hass.async_create_task(self.snapshot())

    async def snapshot(self):
        target = self.camera
        try:
            result = await camera.async_get_image(
                self.hass, target, timeout=12, width=800
            )
            if not self.capture or target != self.camera:
                return
            if (
                not result.content.startswith(b"\xff\xd8")
                or len(result.content) > 512 * 1024
            ):
                raise ValueError
            photo = {
                "time": int(time()),
                "jpeg": base64.b64encode(result.content).decode("ascii"),
            }
            async with self.lock:
                if self.capture:
                    saved = [photo, *self.saved[:19]]
                    await self.gallery.async_save({"images": saved})
                    self.saved = saved
                    self.photo_status = "Saving motion snapshots"
        except Exception:  # noqa: BLE001 - camera providers can include signed URLs in failures
            self.photo_status = "Snapshot failed"

    def summary(self, user):
        device = self.resolve()
        monitor = self.sentinel
        speaker = self.speaker
        player = speaker.entity_id if speaker else None
        if player and not user.permissions.check_entity(player, POLICY_READ):
            player = None
        return {
            "storage": card_status(device),
            "speaker": player,
            "motion": bool(device and "movement_detect_pic" in device.status),
            "images": [image["time"] for image in self.saved],
            "saving": self.capture,
            "photo_status": self.photo_status,
            "sentinel": monitor.status,
            "monitoring": bool(monitor.task and not monitor.task.done()),
            "last": monitor.last,
            "admin": user.is_admin,
            "sounds": list(SOUNDS),
            "selected": monitor.sounds,
            "threshold": monitor.threshold,
        }


@websocket_api.websocket_command(
    {
        "type": "tuya_intercom/door",
        "camera": str,
        vol.Optional("action", default="status"): vol.In(
            ["status", "image", "capture", "clear", "monitor", "talk", "end"]
        ),
        vol.Optional("enabled"): bool,
        vol.Optional("timestamp"): int,
        vol.Optional("sounds"): [vol.In(SOUNDS)],
        vol.Optional("threshold"): vol.All(
            vol.Coerce(float), vol.Range(min=0.01, max=1)
        ),
    }
)
@websocket_api.async_response
async def door_command(hass, connection, msg):
    """Return images individually to authorized camera viewers, never via public paths."""
    entity = msg["camera"]
    user = connection.user
    check = user.permissions.check_entity
    door = next(
        (
            d
            for d in hass.data.get(DOMAIN, {}).values()
            if isinstance(d, Door) and d.camera == entity
        ),
        None,
    )
    if (
        not door
        or not check(entity, POLICY_READ)
        or not check(door.source, POLICY_READ)
    ):
        connection.send_error(msg["id"], "unavailable", "Linked camera unavailable")
        return
    action = msg.get("action", "status")
    if action == "image":
        image = next((p for p in door.saved if p["time"] == msg.get("timestamp")), None)
        connection.send_result(msg["id"], image)
        return
    if action in ("talk", "end"):
        if not check(entity, POLICY_CONTROL):
            connection.send_error(msg["id"], "unauthorized", "Camera control required")
            return
        if action == "talk":
            if door.talk_until > monotonic() and door.talk_owner is not connection:
                connection.send_error(msg["id"], "busy", "Talk in use")
                return
            door.talk_owner = connection
            door.talk_until = monotonic() + 12
            door.silence_until = door.talk_until + 2
            if door.speaker and door.speaker.playing:
                await door.speaker.async_media_stop()
        elif door.talk_owner is connection:
            door.talk_owner = None
            door.talk_until = 0
            door.silence_until = monotonic() + 2
        connection.send_result(msg["id"], True)
        return
    if action != "status" and not user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator required")
        return
    if action == "capture":
        device = door.resolve()
        door.capture = bool(
            msg.get("enabled") and device and "movement_detect_pic" in device.status
        )
        door.photo_status = "Waiting for motion" if door.capture else "Off"
    elif action == "clear":
        async with door.lock:
            await door.gallery.async_remove()
            door.saved = []
    elif action == "monitor":
        if msg.get("sounds"):
            door.sentinel.sounds = list(dict.fromkeys(msg["sounds"]))
        if "threshold" in msg:
            door.sentinel.threshold = msg["threshold"]
        await door.sentinel.enable(msg.get("enabled", False))
    connection.send_result(msg["id"], door.summary(user))
