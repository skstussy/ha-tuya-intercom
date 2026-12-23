"""Linked doorbell controls, local snapshots and per-camera monitoring."""

import asyncio
import base64
from time import monotonic, time
from urllib.parse import urljoin

import voluptuous as vol
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import camera, websocket_api
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.storage import Store

from . import direct_audio, direct_live
from .answer import Attendant
from .audio_model import SOUNDS
from .call_check import CallCheck
from .const import CONF_SOURCE, DOMAIN
from .feedback import Feedback
from .incoming import relay
from .monitor import Sentinel
from .phone import PhoneAlerts
from .popup import PICKUP, bridge_server, discover, linked_device_id, paired_camera
from .recordings import Recordings, inventory
from .sd_access import failure_code
from .storage import card_status, control_entities, motion_update

MAX_JPEG = 512 * 1024
AUDIO_IDLE_SECONDS = 120


async def stream_snapshot(hass, device_id):
    """Use the paired local bridge when the native Tuya image endpoint fails."""
    server = bridge_server(hass)
    if not server or not device_id:
        return None
    alias, _ = await discover(hass, device_id)
    if not alias or bridge_server(hass) != server:
        return None
    async with asyncio.timeout(13):
        async with async_get_clientsession(hass).get(
            urljoin(server, "api/frame.jpeg"),
            params={"src": alias, "width": "800", "timeout": "10s"},
            allow_redirects=False,
        ) as response:
            if response.status != 200 or response.content_type != "image/jpeg":
                return None
            jpeg = bytearray()
            async for block in response.content.iter_chunked(65536):
                if len(jpeg) + len(block) > MAX_JPEG:
                    return None
                jpeg.extend(block)
            return bytes(jpeg) if jpeg.startswith(b"\xff\xd8") else None


def gallery_store(hass, entry):
    return Store(hass, 1, f"{DOMAIN}.gallery.{entry.entry_id}", private=True)


def phone_store(hass, entry):
    return Store(hass, 1, f"{DOMAIN}.phone.{entry.entry_id}", private=True)


def sentinel_store(hass, entry):
    return Store(hass, 1, f"{DOMAIN}.sentinel.{entry.entry_id}", private=True)


class Door:
    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.gallery = gallery_store(hass, entry)
        self.saved = []
        self.sentinel = Sentinel(self, sentinel_store(hass, entry))
        self.video = Recordings(self)
        self.attendant = Attendant(self)
        self.capture = False
        self.photo_status = "Off"
        self.last_stamp = 0
        self.next_capture = 0
        self.capture_task = None
        self.audio_task = None
        self.renew_audio = None
        self.live_signal = None
        self.direct_audio = False
        self.next_audio = 0
        self.listener = None
        self.device_id = None
        self.speaker = None
        self.silence_until = 0
        self.talk_until = 0
        self.talk_owner = None
        self.latest_ring = None
        self.call_check = CallCheck(self)
        self.feedback = Feedback(self)
        self.phone = PhoneAlerts(hass, phone_store(hass, entry))
        self.cast_owner = None
        self.cast_until = 0
        self.lock = asyncio.Lock()

    def sd_blocker(self) -> str | None:
        """Identify which operation owns the camera, including teardown."""
        if self.call_check.running and self.call_check.native:
            return "sd_call_check"
        if self.direct_audio and self.audio_task and not self.audio_task.done():
            if self.audio_task.cancelling():
                return "sd_audio_closing"
            return "sd_audio_active"
        if self.video.task:
            if self.video.stop.is_set() or self.video.status == "Saving":
                return "sd_clip_saving"
            return "sd_clip_active"
        if self.video.sd_pending:
            if self.video.cancel.is_set() or self.video.sd_pending.done():
                return "sd_read_closing"
            return "sd_read_active"
        return None

    @property
    def source(self):
        return er.async_get(self.hass).async_get_entity_id(
            "event", "tuya", self.entry.data[CONF_SOURCE]
        )

    def new_ring(self, sensor, source, camera, ring):
        self.sentinel.pause("Incoming call", 30)
        self.latest_ring = (sensor, source, camera, ring, monotonic() + 60)
        self.feedback.ring(ring)
        self.phone.ring(ring)
        self.call_check.note("HA ring")

    def pickup(self, owner, ring):
        """Acknowledge this press only on HA dashboards after the mic goes live."""
        if (
            not self.latest_ring
            or self.talk_owner is not owner
            or self.talk_until <= monotonic()
        ):
            return False
        sensor, source, camera, token, expires = self.latest_ring
        if (
            ring != token
            or monotonic() >= expires
            or self.source != source
            or self.camera != camera
        ):
            return False
        self.latest_ring = None
        self.call_check.note("HA Talk microphone on")
        self.phone.picked_up(token)
        async_dispatcher_send(self.hass, PICKUP, sensor, source, camera, token, True)
        return True

    @property
    def camera(self):
        return (
            paired_camera(er.async_get(self.hass), self.source) if self.source else None
        )

    def resolve(self):
        entity = self.camera
        device_id = linked_device_id(self.hass, entity) if entity else None
        if device_id != self.device_id:
            self.feedback.reset()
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
        self.video.files = await self.hass.async_add_executor_job(
            inventory, self.video.root
        )
        await self.attendant.setup()
        await self.phone.setup()
        await self.sentinel.restore()
        stored = await self.gallery.async_load() or {}
        self.saved = stored.get("images", [])[:20]
        self.capture = stored.get("capture") is True
        if self.capture:
            self.photo_status = "Waiting for motion"
            self.resolve()
        self.entry.async_on_unload(
            self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self.close)
        )

    async def close(self, event=None):
        await self.sentinel.enable(False)
        self.feedback.reset()
        await self.phone.close()
        await self.call_check.stop()
        await self.video.close()
        if self.audio_task:
            self.audio_task.cancel()
            await asyncio.gather(self.audio_task, return_exceptions=True)
        await self.attendant.close()
        if self.listener:
            self.listener()
            self.listener = None
        if self.capture_task:
            await asyncio.gather(self.capture_task, return_exceptions=True)
        self.capture = False

    @callback
    def on_update(self, changes=None, times=None):
        self.call_check.reports(changes)
        stamp = motion_update(changes, times, time() * 1000, self.last_stamp)
        if not stamp or not self.hass.is_running:
            return
        # The latest report can explain a missing photo even if saving is off.
        self.last_stamp = stamp
        if (
            not self.capture
            or monotonic() < self.next_capture
            or (self.capture_task and not self.capture_task.done())
        ):
            return
        self.next_capture = monotonic() + 10
        self.photo_status = "Taking motion photo…"
        self.capture_task = self.hass.async_create_task(self.snapshot())

    async def snapshot(self, manual=False):
        target = self.camera
        device_id = self.device_id
        try:
            content = None
            if device_id:
                try:
                    content = await stream_snapshot(self.hass, device_id)
                except Exception:  # noqa: BLE001 - never log signed source details
                    content = None
            if not content:
                result = await camera.async_get_image(
                    self.hass, target, timeout=12, width=800
                )
                content = result.content
            if target != self.camera or device_id != self.device_id:
                return
            if not content.startswith(b"\xff\xd8") or len(content) > MAX_JPEG:
                raise ValueError
            photo = {
                "time": int(time()),
                "jpeg": base64.b64encode(content).decode("ascii"),
            }
            async with self.lock:
                if self.capture or manual:
                    saved = [photo, *self.saved[:19]]
                    await self.gallery.async_save(
                        {"images": saved, "capture": self.capture}
                    )
                    self.saved = saved
                    self.photo_status = (
                        "Photo saved" if manual else "Saving motion snapshots"
                    )
        except Exception:  # noqa: BLE001 - camera providers can include signed URLs in failures
            self.photo_status = "Snapshot failed"

    def summary(self, user):
        device = self.resolve()
        incoming = None
        if self.latest_ring:
            sensor, source, camera_id, token, expires = self.latest_ring
            remaining = expires - 30 - monotonic()
            if (
                remaining > 0
                and camera_id == self.camera
                and source == self.source
                and all(
                    user.permissions.check_entity(item, POLICY_READ)
                    for item in (sensor, source, camera_id)
                )
            ):
                incoming = {"sensor": sensor, "ring": token, "remaining": remaining}
        monitor = self.sentinel
        speaker = self.speaker
        player = speaker.entity_id if speaker else None
        if player and not user.permissions.check_entity(player, POLICY_READ):
            player = None
        registry = er.async_get(self.hass)
        controls = (
            control_entities(
                registry,
                registry.async_get(self.source) if self.source else None,
                self.device_id,
                lambda entity: user.permissions.check_entity(entity, POLICY_READ),
            )
            if device
            else {}
        )
        return {
            "storage": card_status(device),
            "clips": self.video.files if user.is_admin else [],
            "sd_linked": bool(self.entry.data.get("sd")),
            "call_check": self.call_check.summary() if user.is_admin else None,
            "feedback": self.feedback.summary() if user.is_admin else None,
            "phone": self.phone.summary() if user.is_admin else None,
            "incoming": incoming,
            "recording": self.video.status if user.is_admin else "",
            "controls": controls,
            "writable": [
                key
                for key, entity in controls.items()
                if device.online
                and user.permissions.check_entity(entity, POLICY_CONTROL)
            ],
            "speaker": player,
            "motion": bool(device and "movement_detect_pic" in device.status),
            "last_motion": int(self.last_stamp / 1000) or None,
            "images": [image["time"] for image in self.saved],
            "saving": self.capture,
            "photo_status": self.photo_status,
            "sentinel": monitor.status,
            "analysis": monitor.summary() if user.is_admin else None,
            "audio_hint": monitor.hint,
            # Keep Stop available if the model failed to load. Only an explicit
            # stop clears the saved preference for the next HA restart.
            "monitoring": monitor.task is not None,
            "last": monitor.last,
            "admin": user.is_admin,
            "answer": self.attendant.summary() if user.is_admin else None,
            "sounds": list(SOUNDS),
            "selected": monitor.sounds,
            "threshold": monitor.threshold,
        }


@callback
@websocket_api.websocket_command(
    {
        "type": "tuya_intercom/listen",
        "camera": str,
        vol.Optional("direct"): bool,
        vol.Optional("live"): bool,
        vol.Optional("renewable"): bool,
    }
)
def listen(hass, connection, msg):
    """One media session per door. Check the link and permissions throughout."""
    entity = msg["camera"]
    key = msg["id"]
    doors = hass.data.get(DOMAIN, {})
    door = next(
        (d for d in doors.values() if isinstance(d, Door) and d.camera == entity), None
    )
    if not door or not (source := door.source):
        connection.send_error(key, "unavailable", "Linked camera unavailable")
        return
    check = connection.user.permissions.check_entity
    live = msg.get("live", False)
    direct = live or msg.get("direct", False)
    data = door.video.sd_cache or door.entry.data.get("sd")

    def permitted():
        return (
            (not direct or (connection.user.is_admin and bool(data)))
            and (not live or data is (door.video.sd_cache or door.entry.data.get("sd")))
            and check(entity, POLICY_READ)
            and check(source, POLICY_READ)
            and check(entity, POLICY_CONTROL)
        )

    if not permitted() or not door.resolve() or not (device_id := door.device_id):
        connection.send_error(key, "unavailable", "Linked camera unavailable")
        return
    entry = er.async_get(hass).async_get(source)
    tuya = hass.config_entries.async_get_entry(entry.config_entry_id)
    manager = tuya.runtime_data.manager
    if direct and (
        device_id not in data.get("device_local_keys", {})
        or door.video.sd_pending
        or (live and (door.video.task or door.talk_until > monotonic()
                      or door.cast_until > monotonic()))
        or (door.call_check.native and door.call_check.running)
    ):
        connection.send_error(key, "busy", "Direct audio unavailable")
        return
    if (
        door.audio_task and not door.audio_task.done()
    ) or monotonic() < door.next_audio:
        connection.send_error(key, "busy", "Audio check in progress")
        return

    def allowed():
        return (
            connection.subscriptions.get(key) is cancel
            and permitted()
            and doors.get(door.entry.entry_id) is door
            and door.camera == entity
            and door.source == source
            and door.device_id == device_id
            and getattr(tuya.runtime_data, "manager", None) is manager
            and linked_device_id(hass, entity) == device_id
        )

    def send(data):
        if "pcm" in data:
            door.video.audio_frame(connection, base64.b64decode(data["pcm"]))
        connection.send_message(websocket_api.event_message(key, data))

    async def run():
        owner = asyncio.current_task()
        loop = asyncio.get_running_loop()
        session = None

        def signal(client, subscription, kind, value):
            if (
                client is not connection or key != subscription
                or owner is not door.audio_task or owner.cancelling()
                or not session or not allowed()
            ):
                return False
            session.submit(kind, value)
            return True

        def renew(client, subscription):
            if (
                client is not connection
                or subscription != key
                or owner is not door.audio_task
                or owner.cancelling()
                or timeout.expired()
                or not allowed()
            ):
                return False
            timeout.reschedule(loop.time() + AUDIO_IDLE_SECONDS)
            return True

        try:
            async with asyncio.timeout(AUDIO_IDLE_SECONDS) as timeout:
                await door.sentinel.yield_to("Live audio")
                if not allowed():
                    return
                if live or msg.get("renewable"):
                    door.renew_audio = renew
                    send({"state": "listening_session", "subscription": key})
                if live:
                    session = direct_live.LiveSession(device_id)
                    door.live_signal = signal
                    try:
                        await session.run(hass, data, allowed, send)
                    except Exception:  # Never disclose signed API responses or SDP.
                        if allowed():
                            send({"state": "failed", "stage": session.stage})
                    else:
                        if connection.subscriptions.get(key) is cancel:
                            send({"state": "ended"})
                elif direct:
                    await direct_audio.relay(hass, data, device_id, allowed, send)
                else:
                    await relay(hass, manager, device_id, allowed, send)
        except TimeoutError:
            if allowed():
                send({"state": "ended"})
        finally:
            if door.live_signal is signal:
                door.live_signal = None
            if door.renew_audio is renew:
                door.renew_audio = None
            if door.audio_task is asyncio.current_task():
                door.audio_task = None
                door.direct_audio = False

    door.next_audio = monotonic() + 8
    connection.send_result(key)

    # Install the subscription first, including on HA versions that start tasks eagerly.
    def cancel():
        if not task.done() and not task.cancelling():
            task.cancel()

    connection.subscriptions[key] = cancel
    door.direct_audio = direct
    task = hass.async_create_background_task(run(), "Tuya Intercom incoming audio")
    door.audio_task = task

    def finished(completed):
        if door.audio_task is completed:
            door.audio_task = None
            door.direct_audio = False

    task.add_done_callback(finished)


@callback
@websocket_api.websocket_command(
    {
        "type": "tuya_intercom/live_signal",
        "camera": str,
        "subscription": vol.All(int, vol.Range(min=1)),
        "kind": vol.In(("offer", "candidate")),
        "value": vol.All(str, vol.Length(min=1, max=16384)),
    }
)
def live_signal(hass, connection, msg):
    """Allow signaling only from the owner of the active camera subscription."""
    if connection.user.is_admin:
        for door in hass.data.get(DOMAIN, {}).values():
            if not isinstance(door, Door) or not door.live_signal or door.camera != msg["camera"]:
                continue
            try:
                accepted = door.live_signal(
                    connection, msg["subscription"], msg["kind"], msg["value"]
                )
            except (ValueError, asyncio.QueueFull):
                break
            if accepted:
                connection.send_result(msg["id"], True)
                return
    connection.send_error(msg["id"], "unavailable", "Live session unavailable")


@websocket_api.websocket_command(
    {
        "type": "tuya_intercom/door",
        "camera": str,
        vol.Optional("action", default="status"): vol.In(
            [
                "status",
                "image",
                "capture",
                "snapshot",
                "clear",
                "monitor",
                "view",
                "talk",
                "keep_audio",
                "pickup",
                "call_check",
                "check_pickup",
                "phone",
                "arm_pickup",
                "call_status",
                "end",
                "answer",
                "test_voice",
                "voice_volume",
                "browser_voice",
                "cast",
                "end_cast",
                "mail",
                "delete_mail",
                "record",
                "record_status",
                "record_stop",
                "bridge_status",
                "sd",
                "sd_progress",
                "clip",
                "delete_clip",
            ]
        ),
        vol.Optional("enabled"): bool,
        vol.Optional("subscription"): vol.All(int, vol.Range(min=1)),
        vol.Optional("native"): bool,
        vol.Optional("target"): vol.All(str, vol.Length(max=200)),
        vol.Optional("phone_mode"): vol.In(("rings", "voicemail", "both")),
        vol.Optional("path"): vol.All(str, vol.Length(max=180)),
        vol.Optional("ring"): vol.All(str, vol.Length(min=24, max=24)),
        vol.Optional("timestamp"): int,
        vol.Optional("clip"): vol.All(str, vol.Length(max=40)),
        vol.Optional("offset"): vol.All(int, vol.Range(min=0, max=33554432)),
        vol.Optional("day"): vol.All(str, vol.Length(max=10)),
        vol.Optional("month"): vol.All(str, vol.Length(min=7, max=7)),
        vol.Optional("start"): int,
        vol.Optional("end"): int,
        vol.Optional("position"): int,
        vol.Optional("seconds"): vol.In((10, 60)),
        vol.Optional("pipeline"): vol.All(str, vol.Length(max=128)),
        vol.Optional("voice_percent"): vol.All(int, vol.Range(min=1, max=100)),
        vol.Optional("message"): vol.All(str, vol.Length(max=180)),
        vol.Optional("chime"): bool,
        vol.Optional("delivery"): vol.All(str, vol.Length(max=160)),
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
    if action == "view":
        # Refreshed by visible players only. Expires even if the browser disappears.
        if check(entity, POLICY_CONTROL):
            await door.sentinel.yield_to("Live view", 16)
        connection.send_result(msg["id"], True)
        return
    if action == "keep_audio":
        renew = door.renew_audio
        connection.send_result(
            msg["id"], bool(renew and renew(connection, msg.get("subscription")))
        )
        return

    def can_test():
        device = door.device_id
        return (
            user.is_admin
            and check(entity, POLICY_CONTROL)
            and check(entity, POLICY_READ)
            and check(door.source, POLICY_READ)
            and entity == door.camera
            and bool(device)
            and device == linked_device_id(hass, entity)
            and device in (door.entry.data.get("sd") or {}).get("device_local_keys", {})
            and hass.data.get(DOMAIN, {}).get(door.entry.entry_id) is door
            and not door.video.closed
        )

    if action == "image":
        image = next((p for p in door.saved if p["time"] == msg.get("timestamp")), None)
        connection.send_result(msg["id"], image)
        return
    if action in ("talk", "end", "pickup"):
        if not check(entity, POLICY_CONTROL):
            connection.send_error(msg["id"], "unauthorized", "Camera control required")
            return
        if action == "pickup":
            token = msg.get("ring")
            accepted = door.pickup(connection, token)
            connection.send_result(msg["id"], accepted)
            if accepted:
                await door.feedback.pickup(connection, token, can_test)
            return
        if action == "talk":
            if door.cast_until > monotonic():
                connection.send_error(msg["id"], "busy", "Announcement in progress")
                return
            if door.talk_until > monotonic() and door.talk_owner is not connection:
                connection.send_error(msg["id"], "busy", "Talk in use")
                return
            door.talk_owner = connection
            door.talk_until = monotonic() + 12
            door.silence_until = door.talk_until + 2
            door.sentinel.pause("Talk")
            await door.attendant.interrupt()
            if door.speaker and door.speaker.playing:
                await door.speaker.async_media_stop()
            await door.sentinel.yield_to("Talk")
        elif door.talk_owner is connection:
            door.feedback.cancel.set()
            door.call_check.note("HA Talk released")
            door.talk_owner = None
            door.talk_until = 0
            door.silence_until = monotonic() + 2
        connection.send_result(msg["id"], True)
        return
    if action != "status" and not user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator required")
        return
    if action == "phone":
        if not check(entity, POLICY_CONTROL) or "target" not in msg:
            connection.send_error(msg["id"], "unauthorized", "Camera control required")
            return
        try:
            await door.phone.configure(
                msg["target"], msg.get("path", ""), msg.get("phone_mode", "rings")
            )
        except ValueError:
            connection.send_error(
                msg["id"], "unavailable", "Phone or dashboard unavailable"
            )
            return
        connection.send_result(msg["id"], door.summary(user))
        return
    if action in ("check_pickup", "arm_pickup", "call_status"):
        try:
            if not door.resolve() or not can_test():
                raise ValueError
            if action == "check_pickup":
                await door.feedback.check(can_test)
            elif action == "call_status":
                await door.feedback.read_status(can_test)
            else:
                door.feedback.arm(msg.get("enabled", False))
            if not can_test():
                raise ValueError
        except ValueError:
            connection.send_error(
                msg["id"], "unavailable", "Tuya call check unavailable"
            )
            return
        connection.send_result(msg["id"], door.summary(user))
        return
    if action == "call_check":
        if msg.get("enabled"):
            source = door.source
            device = linked_device_id(hass, entity)
            native = msg.get("native", False)

            def authorized():
                return (
                    user.is_admin
                    and check(entity, POLICY_CONTROL)
                    and check(entity, POLICY_READ)
                    and check(source, POLICY_READ)
                    and source == door.source
                    and entity == door.camera
                    and bool(device)
                    and device == door.device_id
                    and linked_device_id(hass, entity) == device
                    and hass.data.get(DOMAIN, {}).get(door.entry.entry_id) is door
                    and not door.video.closed
                )

            try:
                if not door.resolve() or (
                    native
                    and (
                        device
                        not in (door.entry.data.get("sd") or {}).get(
                            "device_local_keys", {}
                        )
                        or door.video.sd_pending
                        or door.direct_audio
                    )
                ):
                    raise ValueError
                await door.sentinel.yield_to("Call check")
                if not authorized():
                    raise ValueError
                door.call_check.start(native, authorized)
            except ValueError:
                connection.send_error(
                    msg["id"], "unavailable", "Call check unavailable"
                )
                return
        else:
            await door.call_check.stop()
        connection.send_result(msg["id"], door.summary(user))
        return
    if action == "bridge_status":
        state = {"state": "unknown"}
        if (
            door.audio_task
            and door.audio_task.cancelling()
            and not door.audio_task.done()
        ):
            state["audio_closing"] = True
        device = linked_device_id(hass, entity)
        if device and check(entity, POLICY_CONTROL):
            await discover(hass, device, status=state)
        if (
            not user.is_admin
            or not door.speaker
            or not check(door.speaker.entity_id, POLICY_CONTROL)
        ):
            state.pop("speaker_packets", None)
        connection.send_result(msg["id"], state)
        return
    if action in (
        "record",
        "record_status",
        "record_stop",
        "sd",
        "sd_progress",
        "clip",
        "delete_clip",
    ):
        source = door.source
        device_id = door.device_id or linked_device_id(hass, entity)

        def allowed():
            return (
                user.is_admin
                and check(entity, POLICY_CONTROL)
                and check(entity, POLICY_READ)
                and check(source, POLICY_READ)
                and source == door.source
                and entity == door.camera
                and bool(device_id)
                and device_id == door.device_id
                and not door.video.closed
            )

        try:
            if not door.resolve() or not allowed():
                raise ValueError
            if action in ("sd", "record"):
                await door.sentinel.yield_to(
                    "SD playback" if action == "sd" else "Recording"
                )
                if not allowed():
                    raise ValueError
            if action == "sd" and (blocker := door.sd_blocker()):
                connection.send_error(msg["id"], blocker, "SD session busy")
                return
            result = await door.video.handle(connection, msg, allowed)
            if not allowed():
                raise ValueError
        except Exception as err:  # noqa: BLE001 - return only a fixed code
            code = failure_code(err) if action == "sd" and allowed() else "unavailable"
            connection.send_error(msg["id"], code, "Recording unavailable")
            return
        connection.send_result(msg["id"], result)
        return
    if action in ("browser_voice", "cast", "end_cast"):
        if action == "end_cast":
            if door.cast_owner is connection:
                door.cast_owner = None
                door.cast_until = 0
                door.silence_until = max(monotonic() + 2, door.talk_until + 2)
            connection.send_result(msg["id"], True)
            return
        if (
            not door.speaker
            or not check(entity, POLICY_CONTROL)
            or not check(door.speaker.entity_id, POLICY_CONTROL)
        ):
            connection.send_error(msg["id"], "unauthorized", "Speaker control required")
            return
        if (
            door.talk_until > monotonic()
            or door.speaker.playing
            or (door.cast_owner is not connection and door.cast_until > monotonic())
            or (door.attendant.task and not door.attendant.task.done())
        ):
            connection.send_error(msg["id"], "busy", "Speaker busy")
            return
        if action == "browser_voice":
            try:
                wav = await door.attendant.browser_voice(
                    msg.get("pipeline"),
                    msg.get("message", "").strip(),
                    chime=msg.get("chime", False),
                )
            except Exception:  # noqa: BLE001 - never return TTS data in an error
                connection.send_error(
                    msg["id"], "unavailable", "Unable to synthesize voice"
                )
                return
            connection.send_result(msg["id"], {"wav": wav})
            return
        door.cast_owner = connection
        door.cast_until = monotonic() + 6
        door.silence_until = door.cast_until + 2
        await door.sentinel.yield_to("Speaker")
        connection.send_result(msg["id"], True)
        return
    if action == "mail":
        item = next(
            (m for m in door.attendant.messages if m["time"] == msg.get("timestamp")),
            None,
        )
        connection.send_result(msg["id"], item)
        return
    if action == "delete_mail":
        await door.attendant.delete(msg.get("timestamp"))
    elif action in ("answer", "test_voice", "voice_volume"):
        pipeline = msg.get("pipeline", "")
        if (pipeline or action in ("test_voice", "voice_volume")) and (
            not check(entity, POLICY_CONTROL)
            or not door.speaker
            or not check(door.speaker.entity_id, POLICY_CONTROL)
            or (action == "answer" and not msg.get("enabled"))
        ):
            connection.send_error(
                msg["id"], "unauthorized", "Camera and speaker control required"
            )
            return
        try:
            if action == "voice_volume":
                await door.attendant.set_voice_percent(msg.get("voice_percent"))
            elif action == "test_voice":
                await door.attendant.test_voice(pipeline)
            else:
                await door.attendant.configure(
                    pipeline, msg.get("delivery", "").strip()
                )
        except (ValueError, HomeAssistantError):
            connection.send_error(
                msg["id"], "unavailable", "Check the voice pipeline and speaker"
            )
            return
    elif action == "capture":
        device = door.resolve()
        enabled = msg.get("enabled", False)
        if enabled and not (device and "movement_detect_pic" in device.status):
            connection.send_error(
                msg["id"], "unavailable", "Motion reports unavailable"
            )
            return
        async with door.lock:
            await door.gallery.async_save({"images": door.saved, "capture": enabled})
            door.capture = enabled
            door.photo_status = "Waiting for motion" if enabled else "Off"
    elif action == "snapshot":
        device = door.resolve()
        if not device or not device.online:
            connection.send_error(msg["id"], "unavailable", "Camera unavailable")
            return
        if (
            door.capture_task and not door.capture_task.done()
        ) or monotonic() < door.next_capture:
            connection.send_error(msg["id"], "busy", "Snapshot cooldown")
            return
        door.next_capture = monotonic() + 10
        door.capture_task = hass.async_create_task(door.snapshot(manual=True))
        await door.capture_task
    elif action == "clear":
        async with door.lock:
            await door.gallery.async_save({"images": [], "capture": door.capture})
            door.saved = []
            door.photo_status = "Waiting for motion" if door.capture else "Off"
    elif action == "monitor":
        if not check(entity, POLICY_CONTROL):
            connection.send_error(msg["id"], "unauthorized", "Camera control required")
            return
        await door.sentinel.configure(
            msg.get("enabled", False), msg.get("sounds"), msg.get("threshold")
        )
    connection.send_result(msg["id"], door.summary(user))
