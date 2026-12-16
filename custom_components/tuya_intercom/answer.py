"""Optional unanswered-ring attendant. Only the selected local speech engines are used."""

import asyncio
import base64
import struct
from time import monotonic, time
from urllib.parse import urljoin

from aiohttp import ClientTimeout
from homeassistant.components import assist_pipeline, stt, tts
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .clips import TEST_SOUND
from .const import DOMAIN
from .media_player import clip_wave
from .monitor import pcm_reader
from .popup import SIGNAL
from .replies import GREETING, NOTICE, OFFER, reply

WAIT = 20
LIMIT = 10


def mailbox_store(hass, entry):
    return Store(hass, 1, f"{DOMAIN}.mailbox.{entry.entry_id}", private=True)


def voices(hass):
    """Use only English Wyoming pairs. Never invoke the conversation agent."""
    try:
        pipelines = assist_pipeline.async_get_pipelines(hass)
    except KeyError:
        return {}
    registry = er.async_get(hass)
    result = {}
    for pipe in pipelines:
        if not all(
            (pipe.stt_engine, pipe.tts_engine, pipe.stt_language, pipe.tts_language)
        ):
            continue
        if not all(
            lang.lower().startswith("en")
            for lang in (pipe.stt_language, pipe.tts_language)
        ):
            continue
        if not all(
            (entry := registry.async_get(entity))
            and entry.platform == "wyoming"
            and not entry.disabled
            for entity in (pipe.stt_engine, pipe.tts_engine)
        ):
            continue
        result[pipe.id] = pipe
    return result


def encode_message(pcm):
    """Downsample mono speech to 8 kHz for bounded dashboard playback."""
    data = bytearray(len(pcm) // 2)
    for n, (left, right) in enumerate(struct.iter_unpack("<hh", pcm)):
        struct.pack_into("<h", data, 2 * n, (left + right) // 2)
    return base64.b64encode(clip_wave(data, 1)).decode("ascii")


async def recognize(hass, pipe, pcm):
    engine = stt.async_get_speech_to_text_entity(hass, pipe.stt_engine)
    if not engine:
        raise ValueError
    metadata = stt.SpeechMetadata(
        language=pipe.stt_language,
        format=stt.AudioFormats.WAV,
        codec=stt.AudioCodecs.PCM,
        bit_rate=stt.AudioBitRates.BITRATE_16,
        sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
        channel=stt.AudioChannels.CHANNEL_MONO,
    )

    async def chunks():
        for start in range(0, len(pcm), 3200):
            yield pcm[start : start + 3200]

    async with asyncio.timeout(15):
        result = await engine.async_process_audio_stream(metadata, chunks())
    if result.result != stt.SpeechResultState.SUCCESS:
        raise ValueError
    return result.text or ""


class Attendant:
    def __init__(self, door):
        self.door = door
        self.hass = door.hass
        self.store = mailbox_store(self.hass, door.entry)
        self.lock = asyncio.Lock()
        self.messages = []
        self.pipeline = ""
        self.delivery = ""
        self.status = "Off"
        self.task = None
        self.window = None
        self.cancel_listener = None
        self.camera = None
        self.target = None
        self.speaking = False

    async def setup(self):
        saved = await self.store.async_load() or {}
        self.messages = saved.get("messages", [])[:LIMIT]
        self.pipeline = saved.get("pipeline", "")
        self.delivery = saved.get("delivery", "")
        self.status = "Ready" if self.pipeline else "Off"
        self.cancel_listener = async_dispatcher_connect(self.hass, SIGNAL, self.ring)

    async def close(self):
        if self.cancel_listener:
            self.cancel_listener()
            self.cancel_listener = None
        await self.interrupt()

    def summary(self):
        return {
            "choices": {
                pid: f"{pipe.name} · {pipe.tts_voice or pipe.tts_engine}"
                for pid, pipe in voices(self.hass).items()
            },
            "pipeline": self.pipeline,
            "delivery": self.delivery,
            "status": self.status,
            "messages": [
                {"time": m["time"], "seconds": m["seconds"]} for m in self.messages
            ],
        }

    async def write(self, pipeline, delivery, messages):
        await self.store.async_save(
            {"messages": messages, "pipeline": pipeline, "delivery": delivery}
        )
        self.pipeline, self.delivery, self.messages = pipeline, delivery, messages

    async def configure(self, pipeline, delivery):
        if pipeline and (
            pipeline not in voices(self.hass)
            or not self.door.speaker
            or not self.door.speaker.available
        ):
            raise ValueError
        await self.interrupt()
        async with self.lock:
            await self.write(pipeline, delivery, self.messages)
            self.status = "Ready" if pipeline else "Off"

    async def delete(self, timestamp):
        async with self.lock:
            await self.write(
                self.pipeline,
                self.delivery,
                [m for m in self.messages if m["time"] != timestamp],
            )

    @callback
    def ring(self, sensor, source, camera, ring=None):
        if source != self.door.source or camera != self.door.camera:
            return
        if ring:
            self.door.new_ring(sensor, source, camera, ring)
        if (
            not self.pipeline
            or self.door.talk_until > monotonic()
            or (self.task and not self.task.done())
        ):
            return
        self.camera = camera
        self.status = "Waiting for pickup"
        self.task = self.hass.async_create_background_task(
            self.run(), "Tuya Intercom answering service"
        )

    async def interrupt(self):
        task = self.task
        if not task or task.done():
            return
        if self.speaking and self.door.speaker and self.door.speaker.playing:
            try:
                async with asyncio.timeout(3):
                    await self.door.speaker.async_media_stop()
            except (HomeAssistantError, TimeoutError):
                self.status = "Playback stop unconfirmed"
            finally:
                task.cancel()
        else:
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.status = "Ready" if self.pipeline else "Off"

    def check(self):
        if (
            not self.pipeline
            or self.door.camera != self.camera
            or self.door.talk_until > monotonic()
        ):
            raise ValueError
        return voices(self.hass)[self.pipeline]

    async def run(self):
        try:
            await asyncio.sleep(WAIT)
            self.status = "Checking door audio"
            self.check()
            speaker = self.door.speaker
            if not speaker or speaker.playing or not speaker.volume_level:
                raise ValueError
            async with asyncio.timeout(135):
                self.target = await speaker.resolve()
                if not self.target:
                    raise ValueError
                server, alias = self.target
                async with async_get_clientsession(self.hass).get(
                    urljoin(server, "api/stream.mp4"),
                    params={"src": alias, "audio": "opus,pcma,pcmu,aac,pcm,pcml,mp3"},
                    timeout=ClientTimeout(total=None, sock_connect=8, sock_read=12),
                    allow_redirects=False,
                ) as response:
                    if response.status != 200:
                        raise ValueError
                    async with pcm_reader(response.content) as reader:
                        async with asyncio.timeout(12):
                            await reader.readexactly(3200)
                        async with asyncio.TaskGroup() as group:
                            stream = group.create_task(self.pump(reader))
                            try:
                                await self.conversation()
                            finally:
                                stream.cancel()
            self.status = "Ready"
        except Exception:  # noqa: BLE001 - never expose speech or signed URLs
            self.status = "Failed · " + self.status
        finally:
            self.window = None
            self.target = None

    async def pump(self, reader):
        """Discard frames during prompts. Each collection window has a hard bound."""
        while True:
            async with asyncio.timeout(10):
                packet = await reader.readexactly(3200)
            if self.window is not None:
                self.window.put_nowait(packet)

    async def collect(self, message=False):
        self.check()
        self.status = "Recording message" if message else "Listening for a question"
        self.window = asyncio.Queue(maxsize=12)
        data = bytearray()
        quiet = heard = 0
        try:
            for _ in range(300 if message else 80):
                packet = await self.window.get()
                data.extend(packet)
                energy = sum(s * s for (s,) in struct.iter_unpack("<h", packet))
                if energy > 1600 * 220**2:
                    quiet = 0
                    heard += 1
                else:
                    quiet += 1
                if heard >= 2 and quiet >= (30 if message else 14):
                    break
                if not heard and quiet >= 60:
                    break
            return bytes(data) if heard >= 2 else b""
        finally:
            self.window = None

    def prompt(self, pipe, text):
        return tts.generate_media_source_id(
            self.hass,
            text,
            engine=pipe.tts_engine,
            language=pipe.tts_language,
            options={"voice": pipe.tts_voice} if pipe.tts_voice else {},
            cache=False,
        )

    async def test_voice(self, pipeline):
        """Only send a fixed sample. No audio input or configuration change."""
        speaker = self.door.speaker
        pipe = voices(self.hass).get(pipeline)
        if (
            not pipe
            or (self.task and not self.task.done())
            or not speaker
            or not speaker.volume_level
        ):
            raise ValueError
        target = await speaker.resolve()
        if not target:
            raise ValueError
        media = self.prompt(pipe, "Hello. This is a doorbell speaker test.")
        await speaker.async_play_media(
            "music", media, require_delivery=True, expected_target=target
        )

    async def browser_voice(self, pipeline, message, *, chime=False):
        """Synthesize a bounded clip for explicit playback via the dashboard peer."""
        speaker = self.door.speaker
        if not speaker or not speaker.volume_level:
            raise ValueError
        if chime:
            prompt = TEST_SOUND
        else:
            pipe = voices(self.hass).get(pipeline)
            if not pipe:
                raise ValueError
            prompt = self.prompt(
                pipe, message or "Hello. This is a doorbell speaker test."
            )
        pcm = await speaker.load(prompt)
        wav = await self.hass.async_add_executor_job(
            clip_wave, pcm, speaker.volume_level
        )
        return base64.b64encode(wav).decode("ascii")

    async def say(self, text):
        self.status = "Speaking at door"
        pipe = self.check()
        speaker = self.door.speaker
        if not speaker.volume_level or await speaker.resolve() != self.target:
            raise ValueError
        media = self.prompt(pipe, text)
        self.speaking = True
        try:
            await speaker.async_play_media(
                "music",
                media,
                require_delivery=True,
                expected_target=self.target,
                active_conversation=True,
            )
        finally:
            self.speaking = False
        self.check()

    async def conversation(self):
        await self.say(GREETING)
        for turn in range(2):
            audio = await self.collect()
            if not audio:
                return
            self.status = "Recognizing speech"
            text = await recognize(self.hass, self.check(), audio)
            action, response = reply(text, dt_util.now(), self.delivery)
            if action == "record":
                await self.say(NOTICE)
                message = await self.collect(message=True)
                if not message:
                    await self.say("No message recorded. Goodbye.")
                    return
                self.status = "Saving message"
                wav = await self.hass.async_add_executor_job(encode_message, message)
                item = {
                    "time": int(time()),
                    "seconds": round(len(message) / 32000, 1),
                    "wav": wav,
                }
                async with self.lock:
                    self.check()
                    await self.write(
                        self.pipeline,
                        self.delivery,
                        [item, *self.messages[: LIMIT - 1]],
                    )
                self.hass.bus.async_fire(
                    "tuya_intercom_voicemail",
                    {"camera": self.camera, "time": item["time"]},
                )
                await self.say("Message saved. Goodbye.")
                return
            if action == "end" or turn:
                await self.say(response)
                return
            await self.say(response + " " + OFFER)
