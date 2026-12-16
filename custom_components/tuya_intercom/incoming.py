"""Bounded, receive-only audio from the linked Tuya sharing account."""

import asyncio
import base64
from contextlib import asynccontextmanager
from time import monotonic
from urllib.parse import urljoin, urlsplit

from aiohttp import ClientTimeout
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .monitor import pcm_reader

FRAME_BYTES = 3200  # 100 ms of mono 16 kHz s16le


def https_origin(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username is not None:
        raise ValueError
    return parts.hostname, parts.port or 443


def playlist(url, data):
    """Only play same-origin, unencrypted transport streams. Never pass a playlist to FFmpeg."""
    origin = https_origin(url)
    lines = data.decode("utf-8-sig").splitlines()
    if not lines or lines[0].strip() != "#EXTM3U":
        raise ValueError
    segments = []
    for line in lines[1:]:
        line = line.strip()
        if line.startswith(
            ("#EXT-X-KEY:", "#EXT-X-MAP:", "#EXT-X-STREAM-INF:", "#EXT-X-BYTERANGE:")
        ):
            raise ValueError
        if line and not line.startswith("#"):
            segment = urljoin(url, line)
            if https_origin(segment) != origin:
                raise ValueError
            segments.append(segment)
    return segments


class LiveSegments:
    """Feed only the live edge to the pipe, with a bounded window of seen URLs."""

    def __init__(self, session, url):
        self.session = session
        self.url = url

    def get(self, url):
        return self.session.get(
            url, allow_redirects=False, timeout=ClientTimeout(total=8)
        )

    async def iter_chunked(self, size):
        seen = []
        while True:
            async with self.get(self.url) as response:
                if response.status != 200:
                    raise ValueError
                data = bytearray()
                async for chunk in response.content.iter_chunked(size):
                    data.extend(chunk)
                    if len(data) > 65536:
                        raise ValueError
            items = playlist(self.url, data)
            for url in items[-3:] if seen else items[-1:]:
                if url in seen:
                    continue
                async with self.get(url) as response:
                    if response.status != 200:
                        raise ValueError
                    async for chunk in response.content.iter_chunked(size):
                        yield chunk
                seen = [*seen[-15:], url]
            await asyncio.sleep(1)


@asynccontextmanager
async def decode(hass, protocol, url):
    """The URL comes only from the SDK. No browser-supplied sources or redirects."""
    if protocol == "rtsp":
        if not url.startswith(("rtsp://", "rtsps://")):
            raise ValueError
        async with pcm_reader(url=url) as reader:
            yield reader
        return
    https_origin(url)
    session = async_get_clientsession(hass)
    if protocol == "hls":
        async with pcm_reader(LiveSegments(session, url), container="mpegts") as reader:
            yield reader
        return
    if protocol != "flv":
        raise ValueError
    async with session.get(
        url,
        allow_redirects=False,
        timeout=ClientTimeout(total=None, sock_connect=6, sock_read=8),
    ) as response:
        if response.status != 200:
            raise ValueError
        async with pcm_reader(response.content, container="flv") as reader:
            yield reader


async def relay(hass, manager, device_id, allowed, send):
    """Try low latency first. Never send one stray packet as evidence of usable audio."""
    for protocol in ("flv", "rtsp", "hls"):
        if not allowed():
            return
        send({"source": protocol, "state": "connecting"})
        stage = "unavailable"
        started = False
        try:
            async with asyncio.timeout(9):
                url = await hass.async_add_executor_job(
                    manager.get_device_stream_allocate, device_id, protocol
                )
            if not allowed():
                return
            if not isinstance(url, str) or not url:
                raise ValueError
            stage = "no_audio"
            async with asyncio.timeout(18 if protocol == "hls" else 11) as timeout:
                async with decode(hass, protocol, url) as reader:
                    frame = await reader.readexactly(FRAME_BYTES * 3)
                    timeout.reschedule(None)
                    deadline = monotonic()
                    while allowed():
                        send(
                            {
                                "source": protocol,
                                "pcm": base64.b64encode(frame).decode("ascii"),
                            }
                        )
                        started = True
                        deadline = max(deadline, monotonic()) + len(frame) / 32000
                        await asyncio.sleep(deadline - monotonic())
                        async with asyncio.timeout(8):
                            frame = await reader.readexactly(FRAME_BYTES)
                    return
        except Exception:  # noqa: BLE001 - a provider error can contain signed media URLs
            if not allowed():
                return
            if started:
                send({"state": "ended"})
                return
            send({"source": protocol, "state": stage})
    send({"state": "failed"})
