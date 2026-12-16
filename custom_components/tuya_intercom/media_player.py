"""Deliver a bounded local clip through go2rtc's camera backchannel."""

import asyncio
import io
import math
import secrets
import struct
import wave
from contextlib import asynccontextmanager
from datetime import timedelta
from importlib import import_module
from time import monotonic
from urllib.parse import urljoin

from aiohttp import ClientError, web
from homeassistant.components import media_source, tts
from homeassistant.components.http import KEY_HASS, HomeAssistantView
from homeassistant.components.http.auth import async_sign_path
from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import get_url

from .clips import LOCAL, RATE, TEST_SOUND, TTS, chime, decode, read_local
from .const import DOMAIN
from .popup import bridge_server, discover

SCAN_INTERVAL = timedelta(seconds=60)
CLIPS = f"{DOMAIN}_clips"
DELIVERED = f"{DOMAIN}_delivered"


def speaker_pcm(pcm):
    """Allow time for Tuya to open and drain the return channel on short clips."""
    return bytes(RATE * 2) + pcm + bytes(RATE * 2 * 4)


def scale_pcm(pcm, volume):
    samples = (round(v * volume) for (v,) in struct.iter_unpack("<h", pcm))
    return struct.pack(f"<{len(pcm) // 2}h", *samples)


def clip_wave(pcm, volume):
    data = io.BytesIO()
    with wave.open(data, "wb") as output:
        output.setparams((1, 2, RATE, 0, "NONE", "NONE"))
        output.writeframes(scale_pcm(pcm, volume))
    return data.getvalue()


@asynccontextmanager
async def talk_link(hass, target):
    module = await hass.async_add_executor_job(
        import_module, ".voice_peer", __package__
    )
    async with module.voice_link(async_get_clientsession(hass), target) as peer:
        yield peer


class ClipView(HomeAssistantView):
    """An authenticated clip exists in memory only during a playback request."""

    url = "/api/tuya_intercom/clip/{token}"
    name = "api:tuya_intercom:clip"
    requires_auth = True

    async def get(self, request, token):
        clip = request.app[KEY_HASS].data.get(CLIPS, {}).get(token)
        if not clip:
            raise web.HTTPNotFound()
        request.app[KEY_HASS].data.setdefault(DELIVERED, set()).add(token)
        return web.Response(
            body=clip, content_type="audio/wav", headers={"Cache-Control": "no-store"}
        )


async def async_setup_entry(hass, entry, async_add_entities):
    door = hass.data[DOMAIN][entry.entry_id]
    door.speaker = DoorSpeaker(door)
    async_add_entities([door.speaker], update_before_add=True)


class DoorSpeaker(MediaPlayerEntity):
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_supported_features = (
        MediaPlayerEntityFeature.PLAY_MEDIA
        | MediaPlayerEntityFeature.STOP
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.MEDIA_ANNOUNCE
    )
    _attr_volume_level = 0.4
    _attr_name = "Tuya Intercom Speaker"
    _attr_available = False

    def __init__(self, door):
        self.door = door
        self._attr_unique_id = "speaker_" + door.entry.data["source"]
        self.playing = None
        self.target = None

    @property
    def state(self):
        return MediaPlayerState.PLAYING if self.playing else MediaPlayerState.IDLE

    async def resolve(self):
        device = self.door.resolve()
        if not device or not device.online:
            return None
        server = bridge_server(self.hass)
        stream, _ = await discover(self.hass, self.door.device_id)
        if stream and server and server == bridge_server(self.hass):
            return (server, stream)
        return None

    async def async_update(self):
        if not self.playing:
            self._attr_available = bool(await self.resolve())

    async def async_set_volume_level(self, volume):
        if not math.isfinite(volume) or not 0 <= volume <= 1:
            raise HomeAssistantError("Invalid clip volume")
        self._attr_volume_level = volume
        self.async_write_ha_state()

    async def load(self, media_id):
        if media_id == TEST_SOUND:
            return await self.hass.async_add_executor_job(chime)
        if media_id.startswith(TTS):
            fmt, data = await tts.async_get_media_source_audio(self.hass, media_id)
        elif media_id.startswith(LOCAL):
            item = await media_source.async_resolve_media(
                self.hass, media_id, self.entity_id
            )
            if not item.path:
                raise ValueError
            fmt, data = await self.hass.async_add_executor_job(
                read_local, item.path, tuple(self.hass.config.media_dirs.values())
            )
        else:
            raise ValueError
        return await self.hass.async_add_executor_job(decode, fmt, data)

    async def post(self, target, path, **params):
        server, stream = target
        async with asyncio.timeout(12):
            async with async_get_clientsession(self.hass).post(
                urljoin(server, path),
                params={"dst": stream, **params},
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    raise ValueError

    async def async_play_media(self, media_type, media_id, **kwargs):
        if (
            self.playing
            or max(self.door.talk_until, self.door.cast_until) > monotonic()
        ):
            raise HomeAssistantError("Doorbell speaker busy")
        token = secrets.token_hex(24)
        self.playing = asyncio.Event()
        self.async_write_ha_state()
        failure = "Unable to prepare the local speaker clip"
        try:
            await self.door.sentinel.yield_to("Speaker")
            pcm = await self.load(media_id)
            if not kwargs.get("via_talk"):
                pcm = speaker_pcm(pcm)
            failure = "No verified go2rtc stream for this doorbell"
            target = await self.resolve()
            if not target or target != kwargs.get("expected_target", target):
                raise ValueError
            if self.playing.is_set() or self.door.talk_until > monotonic():
                if kwargs.get("require_delivery"):
                    raise ValueError
                return
            if kwargs.get("via_talk"):
                failure = "Unable to send voice through the WebRTC Talk channel"
                level = kwargs.get("voice_volume", self.volume_level)
                if not self.volume_level or not 0 < level <= 1:
                    raise ValueError
                scaled = await self.hass.async_add_executor_job(scale_pcm, pcm, level)

                async def speak(peer):
                    if (
                        await self.resolve() != target
                        or self.playing.is_set()
                        or self.door.talk_until > monotonic()
                    ):
                        raise ValueError
                    self.door.silence_until = monotonic() + len(pcm) / (RATE * 2) + 7
                    await peer.play(scaled, self.playing)

                if peer := kwargs.get("talk_peer"):
                    await speak(peer)
                else:
                    # Continue sending silence before closing a standalone test.
                    # Conversational prompts must leave room for the reply.
                    scaled += bytes(RATE * 2 * 4)
                    async with talk_link(self.hass, target) as peer:
                        await speak(peer)
                return
            clip = await self.hass.async_add_executor_job(
                clip_wave, pcm, self.volume_level
            )
            if self.playing.is_set() or self.door.talk_until > monotonic():
                raise ValueError
            self.hass.data.setdefault(CLIPS, {})[token] = clip
            failure = "Unable to sign the temporary speaker clip"
            path = async_sign_path(
                self.hass, f"/api/tuya_intercom/clip/{token}", timedelta(seconds=20)
            )
            failure = "No Home Assistant internal URL for speaker playback"
            base = get_url(self.hass, allow_external=False)
            self.target = target
            duration = len(pcm) / (RATE * 2)
            self.door.silence_until = monotonic() + duration + 2
            failure = "go2rtc playback failed. Check internal URL reachability, FFmpeg and camera audio support"
            await self.post(target, "api/ffmpeg", file=base + path)
            if not self.playing.is_set():
                try:
                    await asyncio.wait_for(self.playing.wait(), timeout=duration + 1)
                except TimeoutError:
                    pass
            if (self.playing.is_set() and kwargs.get("require_delivery")) or (
                not self.playing.is_set()
                and token not in self.hass.data.get(DELIVERED, ())
            ):
                failure = (
                    "Doorbell playback stopped or the bridge did not fetch the clip"
                )
                raise ValueError
        except Exception:  # noqa: BLE001 - redact provider errors and temporary media links
            raise HomeAssistantError(failure) from None
        finally:
            self.hass.data.get(CLIPS, {}).pop(token, None)
            self.hass.data.get(DELIVERED, set()).discard(token)
            self.target = self.playing = None
            if self.hass and self.entity_id:
                self.async_write_ha_state()

    async def async_media_stop(self):
        if self.playing:
            self.playing.set()
            if self.target:
                try:
                    await self.post(self.target, "api/streams", src="")
                except (ClientError, ValueError, TimeoutError):
                    raise HomeAssistantError(
                        "Could not stop doorbell playback"
                    ) from None

    async def async_will_remove_from_hass(self):
        await self.async_media_stop()
        await super().async_will_remove_from_hass()
