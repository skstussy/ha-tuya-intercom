"""Send a ring indication only to dashboards permitted to view the device."""

import asyncio
from pathlib import Path
from urllib.parse import urljoin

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
from .discovery import match_stream

SIGNAL = f"{DOMAIN}_live"
URL = f"/{DOMAIN}/popup.js"


async def async_setup_popup(hass):
    """Load the module on HA dashboards without editing Lovelace resources."""
    await hass.http.async_register_static_paths(
        [StaticPathConfig(URL, str(Path(__file__).with_name("popup.js")), False)]
    )
    websocket_api.async_register_command(hass, subscribe)
    websocket_api.async_register_command(hass, talk_route)
    frontend.add_extra_js_url(hass, f"{URL}?v=0.3.1")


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
        async_dispatcher_send(hass, SIGNAL, sensor_id, source_id, camera_id)


@callback
@websocket_api.websocket_command({"type": "tuya_intercom/subscribe"})
def subscribe(hass, connection, msg):
    """Scope every press to the current user on the existing HA connection."""

    @callback
    def forward(sensor_id, source_id, camera_id):
        allowed = connection.user.permissions.check_entity
        if all(
            allowed(entity_id, POLICY_READ)
            for entity_id in (sensor_id, source_id, camera_id)
        ):
            connection.send_message(
                websocket_api.event_message(
                    msg["id"], {"camera": camera_id, "sensor": sensor_id}
                )
            )

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL, forward
    )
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


async def discover(hass, device_id):
    server = bridge_server(hass)
    if not server:
        return None, "no_bridge"
    try:
        async with asyncio.timeout(4):
            async with async_get_clientsession(hass).get(
                urljoin(server, "api/streams"), allow_redirects=False
            ) as response:
                if response.status == 200:
                    return match_stream(
                        await response.json(content_type=None), device_id
                    )
    except (ClientError, TimeoutError, ValueError):
        # The response or exception can contain connection secrets.
        pass
    return None, "offline"
