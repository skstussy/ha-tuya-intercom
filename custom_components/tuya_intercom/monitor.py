"""Opt-in local sound recognition. No PCM or stream addresses are retained."""

import asyncio
import time
from contextlib import asynccontextmanager, suppress
from urllib.parse import urljoin

from aiohttp import ClientTimeout
from homeassistant.components import camera
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .audio_model import DEFAULT_SOUNDS, HOP, WINDOW, load_model
from .const import DOMAIN
from .popup import SOUND_SIGNAL, bridge_server, discover


async def feed_audio(content, writer):
    """Stream the verified response with backpressure and no disk cache."""
    try:
        async for chunk in content.iter_chunked(16384):
            writer.write(chunk)
            await writer.drain()
    finally:
        writer.close()


@asynccontextmanager
async def pcm_reader(content=None, url=None):
    """Decode one live source as 16 kHz mono PCM in memory."""
    bridge = content is not None
    source = (
        ("-protocol_whitelist", "pipe", "-f", "mov", "-i", "pipe:0")
        if bridge
        else ("-rtsp_transport", "tcp", "-i", url)
    )
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "quiet",
        *source,
        "-map",
        "0:a:0",
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-f",
        "s16le",
        "pipe:1",
        stdin=asyncio.subprocess.PIPE if bridge else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.TaskGroup() as group:
            if bridge:
                group.create_task(feed_audio(content, proc.stdin))
            yield proc.stdout
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
        await proc.communicate()


class Sentinel:
    def __init__(self, door):
        self.door = door
        self.task = None
        self.status = "Off"
        self.last = None
        self.sounds = list(DEFAULT_SOUNDS)
        self.threshold = 0.4
        self.cooldown = {}

    async def enable(self, enabled):
        if not enabled and self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            self.task = None
        if not enabled:
            self.status = "Off"
            if self.last:
                self.publish(self.last["camera"], None)
                self.last = None
        elif self.task is None or self.task.done():
            self.status = "Loading model"
            self.task = self.door.hass.async_create_background_task(
                self.run(), "Tuya Intercom Audio Sentinel"
            )

    async def run(self):
        hass = self.door.hass
        try:
            model = await hass.async_add_executor_job(
                load_model, hass.config.path(".storage", DOMAIN)
            )
            while True:
                try:
                    self.status = "Connecting"
                    await self.listen(model)
                except Exception:  # noqa: BLE001 - never forward camera errors containing URLs
                    self.status = "Audio unavailable · retrying"
                    await asyncio.sleep(30)
        except (ValueError, ImportError, OSError):
            self.status = "Model unavailable"

    async def listen(self, model):
        hass = self.door.hass
        entity = self.door.camera
        if not entity:
            raise ValueError
        server = bridge_server(hass)
        device_id = self.door.device_id
        if server and device_id:
            try:
                alias, _ = await discover(hass, device_id)
                if (
                    alias
                    and server == bridge_server(hass)
                    and device_id == self.door.device_id
                    and entity == self.door.camera
                ):
                    self.status = "Connecting · go2rtc"
                    async with async_get_clientsession(hass).get(
                        urljoin(server, "api/stream.mp4"),
                        params={
                            "src": alias,
                            "audio": "opus,pcma,pcmu,aac,pcm,pcml,mp3",
                        },
                        allow_redirects=False,
                        timeout=ClientTimeout(total=None, sock_connect=8, sock_read=15),
                    ) as response:
                        if response.status == 200:
                            await self.decode(model, entity, content=response.content)
                            return
            except Exception:  # noqa: BLE001 - never expose stream or connection details
                self.status = "Trying Tuya camera"
        if entity != self.door.camera or device_id != self.door.device_id:
            raise ValueError
        async with asyncio.timeout(18):
            url = await camera.async_get_stream_source(hass, entity)
        if not url or not url.startswith(("rtsp://", "rtsps://")):
            raise ValueError
        await self.decode(model, entity, url=url)

    async def decode(self, model, entity, *, content=None, url=None):
        async with pcm_reader(content, url) as reader:
            pcm = b""
            while self.door.camera == entity:
                async with asyncio.timeout(15):
                    pcm += await reader.readexactly(2 * WINDOW - len(pcm))
                samples = model.np.frombuffer(pcm, dtype="<i2")
                scores = await self.door.hass.async_add_executor_job(
                    model.classify, samples
                )
                if self.door.camera != entity:
                    break
                self.status = (
                    "Listening · go2rtc" if content is not None else "Listening · Tuya"
                )
                self.detect(entity, scores)
                pcm = pcm[HOP * 2 :]
            raise ValueError

    def publish(self, entity, detection):
        async_dispatcher_send(
            self.door.hass, SOUND_SIGNAL, self.door.source, entity, detection
        )

    def detect(self, entity, scores):
        now = time.monotonic()
        strongest = None
        for name in self.sounds:
            if scores[name] < self.threshold or self.cooldown.get(name, 0) > now:
                continue
            if name == "speech" and now < self.door.silence_until:
                continue
            self.cooldown[name] = now + 15
            detection = {
                "camera": entity,
                "sound": name,
                "confidence": round(scores[name], 3),
                "time": int(time.time()),
            }
            self.door.hass.bus.async_fire("tuya_intercom_sound", dict(detection))
            if not strongest or detection["confidence"] > strongest["confidence"]:
                strongest = detection
        if strongest:
            self.last = strongest
            self.publish(entity, strongest)
