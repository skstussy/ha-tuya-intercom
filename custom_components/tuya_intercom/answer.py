"""Optional unanswered-ring attendant. Only the selected local speech engines are used."""

import asyncio
import base64
import struct
from secrets import token_hex
from time import monotonic, time

from homeassistant.components import assist_pipeline, stt, tts
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import direct_audio
from .clips import TEST_SOUND
from .const import DOMAIN
from .media_player import clip_wave, talk_link
from .popup import SIGNAL
from .replies import GREETING, NOTICE, OFFER, reply

WAIT = 18
RETURN_WAIT = 4
DEFAULT_VOICE_PERCENT = 65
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
        raise HomeAssistantError("Speech recognition is unavailable")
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
        raise HomeAssistantError("Speech recognition failed")
    return result.text or ""


class Attendant:
    def __init__(self, door):
        self.door = door
        self.hass = door.hass
        self.store = mailbox_store(self.hass, door.entry)
        self.lock = asyncio.Lock()
        self.messages = []
        self.pipeline = ""
        self.voice_percent = DEFAULT_VOICE_PERCENT
        self.delivery = ""
        self.status = "Off"
        self.task = None
        self.window = None
        self.cancel_listener = None
        self.camera = None
        self.target = None
        self.speaking = False
        self.peer = None
        self.native_input = False

    async def setup(self):
        saved = await self.store.async_load() or {}
        self.messages = saved.get("messages", [])[:LIMIT]
        self.pipeline = saved.get("pipeline", "")
        level = saved.get("voice_percent")
        self.voice_percent = (
            level if type(level) is int and 1 <= level <= 100 else DEFAULT_VOICE_PERCENT
        )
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
            "pickup_seconds": WAIT,
            "voice_percent": self.voice_percent,
            "delivery": self.delivery,
            "status": self.status,
            "messages": [
                {"time": m["time"], "seconds": m["seconds"], "ref": m.get("ref")}
                for m in self.messages
            ],
        }

    async def write(self, pipeline, delivery, messages, *, voice_percent=None):
        level = self.voice_percent if voice_percent is None else voice_percent
        await self.store.async_save(
            {
                "messages": messages,
                "pipeline": pipeline,
                "delivery": delivery,
                "voice_percent": level,
            }
        )
        self.voice_percent = level
        self.pipeline, self.delivery, self.messages = pipeline, delivery, messages

    async def set_voice_percent(self, level):
        if type(level) is not int or not 1 <= level <= 100:
            raise ValueError
        async with self.lock:
            await self.write(
                self.pipeline, self.delivery, self.messages, voice_percent=level
            )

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
                self.status = "Connecting WebRTC Talk"
                async with talk_link(self.hass, self.target) as peer:
                    self.peer = peer
                    await self.listen_and_answer(peer)
            self.status = "Ready"
        except Exception:  # noqa: BLE001 - never expose speech or signed URLs
            self.status = "Failed · " + self.status
        finally:
            self.window = None
            self.target = None
            self.peer = None

    async def listen_and_answer(self, peer):
        """Use one peer for the entire call. Choose one source before greeting."""
        self.status = "Checking WebRTC audio"
        ready = asyncio.Event()
        direct = False
        partial = bytearray()
        window = None

        def feed(packet):
            nonlocal window
            if not packet:
                return
            ready.set()
            # Never carry a partial frame across prompts or recording boundaries.
            if window is not self.window:
                window = self.window
                partial.clear()
            if window is None:
                return
            partial.extend(packet)
            while len(partial) >= 3200:
                window.put_nowait(bytes(partial[:3200]))
                del partial[:3200]

        async with asyncio.TaskGroup() as group:
            incoming = group.create_task(
                peer.receive(lambda pcm: None if direct else feed(pcm))
            )
            native = None
            try:
                try:
                    async with asyncio.timeout(RETURN_WAIT):
                        await ready.wait()
                except TimeoutError:
                    self.status = "Connecting Direct audio"
                    direct = True
                    ready.clear()
                    native = group.create_task(self.direct_input(feed))
                    async with asyncio.timeout(35):
                        await ready.wait()
                self.check()
                await self.conversation()
            finally:
                incoming.cancel()
                if native:
                    native.cancel()

    async def direct_input(self, feed):
        """Respect exclusive ownership of the linked camera and release on pickup."""
        door = self.door
        device = door.device_id
        data = door.video.sd_cache or door.entry.data.get("sd") or {}
        if (
            not device
            or device not in data.get("device_local_keys", {})
            or door.sd_blocker()
            or (door.audio_task and not door.audio_task.done())
        ):
            raise ValueError
        owner = asyncio.current_task()
        door.audio_task = owner
        door.direct_audio = True
        self.native_input = True

        def allowed():
            return (
                door.audio_task is owner
                and not door.video.closed
                and self.pipeline
                and door.camera == self.camera
                and door.device_id == device
                and door.talk_until <= monotonic()
            )

        def status(event):
            if event.get("state") == "failed":
                self.status = "Direct audio unavailable"

        try:
            await direct_audio.relay(
                self.hass, data, device, allowed, status, on_pcm=feed
            )
            raise ValueError
        finally:
            self.native_input = False
            if door.audio_task is owner:
                door.audio_task = None
                door.direct_audio = False

    async def collect(self, message=False):
        self.check()
        self.status = "Recording message" if message else "Listening for a question"
        self.window = asyncio.Queue(maxsize=12)
        data = bytearray()
        quiet = heard = 0
        try:
            for _ in range(300 if message else 80):
                # The native reader may need one fresh connection. The whole
                # conversation is still bounded by run() and pickup interrupts it.
                async with asyncio.timeout(45 if self.native_input else 10):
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
            "music",
            media,
            require_delivery=True,
            expected_target=target,
            via_talk=True,
            voice_volume=self.voice_percent / 100,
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
            clip_wave, pcm, speaker.volume_level if chime else self.voice_percent / 100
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
                via_talk=True,
                voice_volume=self.voice_percent / 100,
                talk_peer=self.peer,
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
            pipe = self.check()
            try:
                text = await recognize(self.hass, pipe, audio)
            except (HomeAssistantError, OSError) as error:
                # Use the remaining turn for fresh speech. Never infer consent
                # to record from a timeout or replay a failed transcription.
                if turn:
                    self.status = (
                        "Speech recognition timed out"
                        if isinstance(error, TimeoutError)
                        else "Speech recognition unavailable"
                    )
                    raise
                await self.say("I couldn't process that. Please say it again.")
                continue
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
                    "ref": token_hex(12),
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
                self.door.phone.voicemail(item["ref"])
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
