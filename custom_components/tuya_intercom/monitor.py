"""Opt-in local sound recognition. No PCM or stream addresses are retained."""

import asyncio
import time
from collections import Counter, deque
from contextlib import asynccontextmanager, suppress
from itertools import pairwise
from urllib.parse import urljoin

from aiohttp import ClientTimeout
from homeassistant.components import camera
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send

from . import direct_audio
from .audio_model import DEFAULT_SOUNDS, HOP, SOUNDS, WINDOW, load_model
from .const import DOMAIN
from .popup import SOUND_SIGNAL, bridge_server, discover


def audio_hint(stream):
    """Report only aggregate receiver health. Never send source data to the UI."""
    producers = stream.get("producers") if isinstance(stream, dict) else None
    if not isinstance(producers, list) or len(producers) != 1:
        return None
    producer = producers[0]
    if not isinstance(producer, dict) or producer.get("format_name") != "tuya/webrtc":
        return None
    receivers = producer.get("receivers")
    if not isinstance(receivers, list):
        return None
    hint = "missing" if receivers else None
    for receiver in receivers:
        if not isinstance(receiver, dict):
            continue
        codec = receiver.get("codec")
        if not isinstance(codec, dict) or codec.get("codec_type") != "audio":
            continue
        if receiver.get("packets") or receiver.get("bytes"):
            return "packets"
        hint = "empty"
    return hint


async def feed_audio(content, writer):
    """Stream the verified response with backpressure and no disk cache."""
    try:
        async for chunk in content.iter_chunked(16384):
            writer.write(chunk)
            await writer.drain()
    finally:
        writer.close()


@asynccontextmanager
async def pcm_reader(content=None, url=None, *, container="mov"):
    """Decode one live source as 16 kHz mono PCM in memory."""
    bridge = content is not None
    source = (
        (
            "-protocol_whitelist",
            "pipe",
            "-analyzeduration",
            "500000",
            "-probesize",
            "32768",
            "-f",
            container,
            "-i",
            "pipe:0",
        )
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
            feeder = (
                group.create_task(feed_audio(content, proc.stdin)) if bridge else None
            )
            try:
                yield proc.stdout
            finally:
                if feeder:
                    feeder.cancel()
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
        await proc.communicate()


def classify_window(model, pcm):
    """Run inference and measure eight bands on the executor, away from HA's loop."""
    np = model.np
    samples = np.frombuffer(pcm, dtype="<i2")
    scores = model.classify(samples)
    # Eight 64 ms frames at 16 kHz. Bin resolution is 15.625 Hz.
    frames = samples[-8192:].reshape(8, 1024).astype("f") / 32768
    power = np.abs(np.fft.rfft(frames * np.hanning(1024)) / 256) ** 2
    bins = (2, 6, 12, 24, 48, 96, 160, 256, 513)
    peak = [power[:, a:b].sum(axis=1).max() for a, b in pairwise(bins)]
    # Map -60..0 dB to the display range. No audio leaves this worker.
    bands = np.clip(100 + np.log10(np.maximum(peak, 1e-8)) * (100 / 6), 0, 100)
    return scores, bands.round().astype(int).tolist()


class Sentinel:
    def __init__(self, door, store=None):
        self.door = door
        self.store = store
        self.lock = asyncio.Lock()
        self.task = None
        self.reader = None
        self.resume_after = 0
        self.pause_reason = ""
        self.prefer_direct = False
        self.history = deque(maxlen=10)
        self.counts = Counter()
        self.windows = 0
        self.last_frame = None
        self.detail = ""
        self.status = "Off"
        self.hint = None
        self.last = None
        self.sounds = list(DEFAULT_SOUNDS)
        self.threshold = 0.4
        self.cooldown = {}

    async def restore(self):
        saved = await self.store.async_load()
        if not isinstance(saved, dict):
            return
        sounds = saved.get("sounds")
        threshold = saved.get("threshold")
        if not (
            isinstance(sounds, list)
            and sounds
            and all(isinstance(s, str) and s in SOUNDS for s in sounds)
            and type(threshold) in (int, float)
            and 0.01 <= threshold <= 1
        ):
            return
        self.sounds, self.threshold = list(dict.fromkeys(sounds)), threshold
        if saved.get("enabled") is True:
            await self.enable(True)

    async def configure(self, enabled, sounds=None, threshold=None):
        async with self.lock:
            selected = list(dict.fromkeys(sounds or self.sounds))
            score = self.threshold if threshold is None else threshold
            if not 0.01 <= score <= 1 or self.door.video.closed:
                raise ValueError
            if not enabled:
                await self.enable(False)
            await self.store.async_save(
                {"enabled": enabled, "sounds": selected, "threshold": score}
            )
            self.sounds, self.threshold = selected, score
            if enabled and not self.door.video.closed:
                await self.enable(True)

    def summary(self):
        return {
            "history": list(self.history),
            "counts": dict(self.counts),
            "windows": self.windows,
            "last_frame": self.last_frame,
            "detail": self.detail,
        }

    def pause(self, reason, seconds=3):
        """Cancel only our reader. Never cancel the foreground owner's worker."""
        until = time.monotonic() + seconds
        if until >= self.resume_after:
            self.resume_after, self.pause_reason = until, reason
        if self.reader and not self.reader.done() and not self.reader.cancelling():
            self.reader.cancel()

    async def yield_to(self, reason, seconds=3):
        self.pause(reason, seconds)
        if self.reader and not self.reader.done():
            # A delayed camera handshake must never hold up a call indefinitely.
            await asyncio.wait({self.reader}, timeout=2)

    def busy(self):
        door = self.door
        now = time.monotonic()
        if door.video.closed:
            return "Closing"
        if door.talk_until > now:
            return "Talk"
        if door.attendant.task and not door.attendant.task.done():
            return "Answering service"
        if door.cast_until > now or (door.speaker and door.speaker.playing):
            return "Speaker"
        if door.audio_task and not door.audio_task.done():
            return "Live audio"
        if door.video.sd_pending:
            return "SD playback"
        if door.video.task:
            return "Recording"
        if door.call_check.running:
            return "Call check"
        if now < self.resume_after:
            return self.pause_reason
        if door.silence_until > now:
            return "Speaker"
        return ""

    async def enable(self, enabled):
        if not enabled and self.task:
            self.task.cancel()
            with suppress(asyncio.CancelledError):
                await self.task
            self.task = None
        if not enabled:
            self.status = "Off"
            self.hint = None
            self.detail = ""
            self.history.clear()
            self.counts.clear()
            self.cooldown.clear()
            self.windows = 0
            self.last_frame = None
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
            while not self.door.video.closed:
                if reason := self.busy():
                    self.status = "Paused · " + reason
                    self.detail = ""
                    await asyncio.sleep(0.5)
                    continue
                self.status = "Connecting"
                self.detail = ""
                try:
                    if not self.door.resolve() or not self.door.device_id:
                        self.detail = "Waiting for the linked Tuya camera."
                        raise ValueError
                    self.reader = asyncio.create_task(self.listen(model))
                    try:
                        await asyncio.shield(self.reader)
                    except asyncio.CancelledError:
                        if asyncio.current_task().cancelling():
                            raise
                        continue
                    finally:
                        if not self.reader.done() and not self.reader.cancelling():
                            self.reader.cancel()
                        await asyncio.gather(self.reader, return_exceptions=True)
                        self.reader = None
                except Exception:  # noqa: BLE001 - never forward camera errors containing URLs
                    self.status = "Audio unavailable · retrying"
                    for _ in range(30):
                        if self.busy():
                            break
                        await asyncio.sleep(1)
        except Exception:  # noqa: BLE001 - show only a fixed model error on the card
            self.status = "Model unavailable"
            self.detail = (
                "Check model access and storage. Apply to retry or stop monitoring."
            )

    async def probe(self, server, alias):
        """Check live counters before the audio-only HTTP request times out."""
        await asyncio.sleep(9)
        if self.status != "Connecting · go2rtc" or server != bridge_server(
            self.door.hass
        ):
            return
        try:
            async with async_get_clientsession(self.door.hass).get(
                urljoin(server, "api/streams"),
                allow_redirects=False,
                timeout=ClientTimeout(total=3),
            ) as response:
                if response.status == 200:
                    streams = await response.json(content_type=None)
                    if (
                        isinstance(streams, dict)
                        and self.status == "Connecting · go2rtc"
                    ):
                        self.hint = audio_hint(streams.get(alias))
        except Exception:  # noqa: BLE001 - diagnostics must never interrupt playback
            return

    async def listen(self, model):
        hass = self.door.hass
        entity = self.door.camera
        if not entity:
            raise ValueError
        server = bridge_server(hass)
        device_id = self.door.device_id
        self.hint = None
        data = self.door.video.sd_cache or self.door.entry.data.get("sd")
        linked = data and device_id in data.get("device_local_keys", {})
        if server and device_id and not (linked and self.prefer_direct):
            probe = None
            try:
                alias, _ = await discover(hass, device_id)
                if not alias:
                    self.hint = "unmatched"
                if (
                    alias
                    and server == bridge_server(hass)
                    and device_id == self.door.device_id
                    and entity == self.door.camera
                ):
                    self.status = "Connecting · go2rtc"
                    probe = asyncio.create_task(self.probe(server, alias))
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
                        self.hint = "rejected"
            except Exception:  # noqa: BLE001 - never expose stream or connection details
                self.status = "Trying Tuya camera"
            finally:
                if probe:
                    probe.cancel()
                    await asyncio.gather(probe, return_exceptions=True)
        if entity != self.door.camera or device_id != self.door.device_id:
            raise ValueError
        if linked:
            # Wait for relay teardown before attempting RTSP. Cancellation must
            # propagate directly to the supervisor when a call takes priority.
            if self.busy():
                return
            self.status = "Connecting · Direct audio"
            self.detail = "Opening the linked Tuya audio session."
            try:
                await self.direct(model, entity, device_id, data)
            except Exception:  # noqa: BLE001 - don't include provider messages
                self.detail = "Direct audio unavailable."
            self.prefer_direct = False
            if (
                self.busy()
                or entity != self.door.camera
                or device_id != self.door.device_id
            ):
                return
        self.status = "Connecting · Tuya RTSP"
        if not linked:
            self.detail = "Link Tuya Smart to enable Direct audio."
        async with asyncio.timeout(18):
            url = await camera.async_get_stream_source(hass, entity)
        if not url or not url.startswith(("rtsp://", "rtsps://")):
            raise ValueError
        await self.decode(model, entity, url=url)

    async def direct(self, model, entity, device, data):
        """Use a bounded PCM buffer. Never take the Talk or Jarvis audio slot."""
        door = self.door
        queue = asyncio.Queue(maxsize=2)
        buffer = bytearray()
        owner = asyncio.current_task()

        def allowed():
            return (
                not owner.cancelling()
                and not self.busy()
                and door.device_id == device
                and door.camera == entity
            )

        def feed(block):
            buffer.extend(block)
            while len(buffer) >= WINDOW * 2:
                if queue.full():
                    queue.get_nowait()
                queue.put_nowait(bytes(buffer[: WINDOW * 2]))
                del buffer[: HOP * 2]

        def progress(event):
            stage = event.get("stage")
            if stage == "reconnecting":
                buffer.clear()
                while not queue.empty():
                    queue.get_nowait()
                self.status = "Reconnecting · Direct audio"
            self.detail = {
                "config": "Checking the Tuya Smart link.",
                "session": "Opening the camera connection.",
                "preview": "Starting the camera microphone.",
                "waiting": "Waiting for incoming audio.",
                "packets": "Waiting for decodable audio.",
                "decoder": "Checking the Direct audio decoder.",
                "decode": "Checking the incoming audio format.",
                "connection_timeout": "The camera connection timed out.",
                "stalled": "The camera stopped sending audio.",
                "disconnected": "The camera disconnected.",
                "reconnecting": "Restarting the audio stream.",
            }.get(stage, "Connecting to the linked camera.")
            if event.get("state") == "failed":
                self.detail = {
                    "config": "Direct audio could not load the linked camera.",
                    "session": "Direct audio could not connect to the camera.",
                    "preview": "Camera preview failed to start.",
                    "waiting": "Direct audio received no packets.",
                    "packets": "Direct audio received packets without usable sound.",
                    "decoder": "Direct audio decoder unavailable.",
                    "decode": "Direct audio could not decode the camera format.",
                }.get(stage, "Direct audio stopped. " + self.detail)

        async def consume():
            while True:
                pcm = await queue.get()
                if not allowed():
                    return
                await self.analyze(model, entity, pcm, "Direct audio")

        async with asyncio.TaskGroup() as group:
            consumer = group.create_task(consume())
            try:
                await direct_audio.relay(
                    door.hass, data, device, allowed, progress, on_pcm=feed
                )
            finally:
                consumer.cancel()

    async def analyze(self, model, entity, pcm, source):
        scores, bands = await self.door.hass.async_add_executor_job(
            classify_window, model, pcm
        )
        if self.door.camera != entity:
            return
        self.hint = None
        self.detail = ""
        self.prefer_direct = source == "Direct audio"
        self.status = "Listening · " + source
        self.windows += 1
        self.last_frame = int(time.time())
        self.detect(entity, scores)
        async_dispatcher_send(
            self.door.hass, SOUND_SIGNAL + "_levels", self.door.source, entity, bands
        )

    async def decode(self, model, entity, *, content=None, url=None):
        async with pcm_reader(content, url) as reader:
            pcm = b""
            while self.door.camera == entity:
                async with asyncio.timeout(15):
                    pcm += await reader.readexactly(2 * WINDOW - len(pcm))
                await self.analyze(
                    model, entity, pcm, "go2rtc" if content is not None else "Tuya"
                )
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
            self.history.appendleft(detection)
            self.counts[name] += 1
            if not strongest or detection["confidence"] > strongest["confidence"]:
                strongest = detection
        if strongest:
            self.last = strongest
            self.publish(entity, strongest)
