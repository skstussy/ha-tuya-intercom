"""Send a ring indication only to dashboards permitted to view the device."""

import asyncio
from pathlib import Path
from secrets import token_hex
from urllib.parse import urljoin

import voluptuous as vol
from aiohttp import ClientError
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components import frontend, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)

from .const import CONF_SOURCE, DOMAIN
from .discovery import configured_aliases, hidden_tuya, match_stream

SIGNAL = f"{DOMAIN}_live"
PICKUP = f"{DOMAIN}_pickup"
SOUND_SIGNAL = f"{DOMAIN}_sound"
URL = f"/{DOMAIN}/popup.js"


async def async_setup_popup(hass):
    """Load the module on HA dashboards without editing Lovelace resources."""
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(URL, str(Path(__file__).with_name("popup.js")), False),
            StaticPathConfig(
                f"/{DOMAIN}/icon.png",
                str(Path(__file__).with_name("brand") / "icon.png"),
                True,
            ),
        ]
    )
    websocket_api.async_register_command(hass, subscribe)
    websocket_api.async_register_command(hass, talk_route)
    frontend.add_extra_js_url(hass, f"{URL}?v=0.6.8-beta.1")


def paired_camera(registry, source_id):
    """Never substitute an unrelated camera if the mapping is ambiguous."""
    source = registry.async_get(source_id)
    if not source or not source.device_id or source.platform != "tuya":
        return None
    cameras = [
        entity.entity_id
        for entity in er.async_entries_for_device(registry, source.device_id)
        if entity.platform == "tuya"
        and not entity.disabled
        and entity.entity_id.startswith("camera.")
    ]
    return cameras[0] if len(cameras) == 1 else None


@callback
def async_show_camera(hass, sensor_id, source_id):
    """Publish a fresh press, never an image, stream address or camera token."""
    camera_id = paired_camera(er.async_get(hass), source_id)
    if camera_id:
        async_dispatcher_send(
            hass, SIGNAL, sensor_id, source_id, camera_id, token_hex(12)
        )


@callback
@websocket_api.websocket_command(
    {
        "type": "tuya_intercom/subscribe",
        vol.Optional("audio"): bool,
        vol.Optional("levels"): bool,
        vol.Optional("calls"): bool,
    }
)
def subscribe(hass, connection, msg):
    """Only updated dashboards opt in to captions, independent of ring events."""

    @callback
    def forward(sensor_id, source_id, camera_id, ring, picked_up=False):
        allowed = connection.user.permissions.check_entity
        if all(
            allowed(entity_id, POLICY_READ)
            for entity_id in (sensor_id, source_id, camera_id)
        ):
            event = {"camera": camera_id, "sensor": sensor_id}
            if msg.get("calls"):
                event.update(ring=ring, picked_up=picked_up)
            connection.send_message(websocket_api.event_message(msg["id"], event))

    @callback
    def caption(source, camera_id, detection, *, levels=False):
        allowed = connection.user.permissions.check_entity
        if not source or not all(
            allowed(item, POLICY_READ) for item in (source, camera_id)
        ):
            return
        if paired_camera(er.async_get(hass), source) != camera_id:
            return
        connection.send_message(
            websocket_api.event_message(
                msg["id"],
                {"camera": camera_id, ("levels" if levels else "detection"): detection},
            )
        )

    stops = [async_dispatcher_connect(hass, SIGNAL, forward)]
    if msg.get("calls"):
        stops.append(async_dispatcher_connect(hass, PICKUP, forward))
    if msg.get("audio"):
        stops.append(async_dispatcher_connect(hass, SOUND_SIGNAL, caption))
    if msg.get("levels") and connection.user.is_admin:

        @callback
        def levels(source, camera_id, bands):
            if connection.user.is_admin:
                caption(source, camera_id, bands, levels=True)

        stops.append(async_dispatcher_connect(hass, SOUND_SIGNAL + "_levels", levels))

    @callback
    def unsubscribe():
        for stop in stops:
            stop()

    connection.subscriptions[msg["id"]] = unsubscribe
    connection.send_result(msg["id"])


@websocket_api.websocket_command({"type": "tuya_intercom/talk_route", "camera": str})
@websocket_api.async_response
async def talk_route(hass, connection, msg):
    """Resolve talk independently of playback, without accepting a server from a client."""
    camera = msg["camera"]
    permissions = connection.user.permissions
    allowed = camera.startswith("camera.") and all(
        permissions.check_entity(camera, policy)
        for policy in (POLICY_READ, POLICY_CONTROL)
    )
    stream, reason = None, "restricted"
    if allowed and permissions.access_all_entities(POLICY_READ):
        device_id = linked_device_id(hass, camera)
        if device_id:
            stream, reason = await discover(hass, device_id)
        else:
            reason = "unlinked"
    connection.send_result(
        msg["id"], {"allowed": allowed, "stream": stream, "reason": reason}
    )


def linked_device_id(hass, camera):
    registry = er.async_get(hass)
    for entry in hass.config_entries.async_entries(DOMAIN):
        if CONF_SOURCE not in entry.data or entry.state.value not in (
            "loaded",
            "setup_in_progress",
        ):
            continue
        source = registry.async_get_entity_id("event", "tuya", entry.data[CONF_SOURCE])
        if source and paired_camera(registry, source) == camera:
            device = dr.async_get(hass).async_get(registry.async_get(source).device_id)
            ids = (
                [key for domain, key in device.identifiers if domain == "tuya"]
                if device
                else []
            )
            return ids[0] if len(ids) == 1 else None
    return None


def bridge_server(hass):
    """Use the same go2rtc endpoint as AlexxIT WebRTC Camera's signed proxy."""
    server = hass.data.get("webrtc")
    if not server:
        return None
    if not isinstance(server, str):
        if type(server).__name__ != "Server" or not getattr(server, "available", False):
            return None
        server = "http://localhost:1984/"
    return server


def speaker_packets(producers):
    """Read the one Tuya audio sender's counter without exposing stream details."""
    if not isinstance(producers, list) or len(producers) != 1:
        return None
    producer = producers[0]
    if not isinstance(producer, dict) or producer.get("format_name") != "tuya/webrtc":
        return None
    senders = producer.get("senders")
    if not isinstance(senders, list):
        return None
    audio = [
        sender
        for sender in senders
        if isinstance(sender, dict)
        and isinstance(sender.get("codec"), dict)
        and sender["codec"].get("codec_type") == "audio"
    ]
    if len(audio) != 1:
        return None
    # go2rtc omits the packets field at zero.
    count = audio[0].get("packets", 0)
    return count if type(count) is int and 0 <= count < 2**53 else None


def matched_status(streams, device_id, aliases, status):
    """Inspect only the verified producer. No probe, media request or stream action."""
    name, reason = match_stream(streams, device_id, aliases)
    if name and status is not None:
        stream = streams[name]
        producers = stream.get("producers") or []
        consumers = stream.get("consumers") or []
        if isinstance(consumers, list):
            if consumers or any(
                p.get("format_name") or p.get("receivers") or p.get("senders")
                for p in producers
            ):
                status.update(state="active", viewers=len(consumers))
                if (count := speaker_packets(producers)) is not None:
                    status["speaker_packets"] = count
            elif len(producers) == 1 and "url" in producers[0]:
                status.update(state="closed", viewers=0)
    return name, reason


async def discover(hass, device_id, *, status=None):
    server = bridge_server(hass)
    if not server:
        return None, "no_bridge"
    try:
        async with asyncio.timeout(4):
            session = async_get_clientsession(hass)
            async with session.get(
                urljoin(server, "api/streams"), allow_redirects=False
            ) as response:
                if response.status != 200:
                    return None, "offline"
                streams = await response.json(content_type=None)
            if not isinstance(streams, dict) or not any(
                hidden_tuya(stream) for stream in streams.values()
            ):
                return matched_status(streams, device_id, (), status)
            # An active Tuya producer drops its source from /api/streams. Verify
            # the same live alias against the same server on every talk request.
            async with session.get(
                urljoin(server, "api/config"), allow_redirects=False
            ) as response:
                if response.status != 200:
                    return None, "unverified"
                raw = bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    if len(raw) + len(chunk) > 1048576:
                        return None, "unverified"
                    raw.extend(chunk)
            aliases = await hass.async_add_executor_job(
                configured_aliases, bytes(raw), device_id
            )
            return matched_status(streams, device_id, aliases, status)
    except (ClientError, TimeoutError, ValueError, RecursionError):
        # The response or exception can contain connection secrets.
        pass
    return None, "offline"
