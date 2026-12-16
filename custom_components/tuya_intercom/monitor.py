"""Opt-in local sound recognition. No PCM or stream addresses are retained."""

import asyncio
import time
from contextlib import suppress

from homeassistant.components import camera

from .audio_model import DEFAULT_SOUNDS, HOP, WINDOW, load_model
from .const import DOMAIN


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
        async with asyncio.timeout(18):
            url = await camera.async_get_stream_source(hass, entity)
        if not url or not url.startswith(("rtsp://", "rtsps://")):
            raise ValueError
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "quiet",
            "-rtsp_transport",
            "tcp",
            "-i",
            url,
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
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        pcm = b""
        try:
            while self.door.camera == entity:
                async with asyncio.timeout(15):
                    pcm += await proc.stdout.readexactly(2 * WINDOW - len(pcm))
                samples = model.np.frombuffer(pcm, dtype="<i2")
                scores = await hass.async_add_executor_job(model.classify, samples)
                self.status = "Listening"
                self.detect(entity, scores)
                pcm = pcm[HOP * 2 :]
            raise ValueError
        finally:
            if proc.returncode is None:
                with suppress(ProcessLookupError):
                    proc.kill()
            await proc.communicate()

    def detect(self, entity, scores):
        now = time.monotonic()
        for name in self.sounds:
            if scores[name] < self.threshold or self.cooldown.get(name, 0) > now:
                continue
            if name == "speech" and now < self.door.silence_until:
                continue
            self.cooldown[name] = now + 15
            self.last = {
                "camera": entity,
                "sound": name,
                "confidence": round(scores[name], 3),
                "time": int(time.time()),
            }
            self.door.hass.bus.async_fire("tuya_intercom_sound", dict(self.last))
