"""One short, user-requested return audio session via the paired Tuya app."""

import asyncio
import base64
from collections import deque
from threading import Event

from .sd_access import playback_data

# The playback transport already supplies parsed live Tuya RTP audio frames.
CODECS = {
    133: "pcm_mulaw",
    132: "pcm_alaw",
    0xFFFE: "pcm_s16le",
    4: "aac",
    86018: "aac",
    86076: "opus",
}


class Decoder:
    def __init__(self):
        import av

        self.av = av
        self.codec = None
        self.format = None
        self.resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)

    def decode(self, frame):
        info = frame.codec_info
        name = CODECS[info.codec]
        rate = 48000 if name == "opus" else info.sample_rate
        if (
            info.channels not in (1, 2)
            or not 8000 <= rate <= 96000
            or not 0 < len(frame.payload) <= 65536
        ):
            raise ValueError
        fmt = (name, rate, info.channels)
        if self.codec is None:
            self.codec = self.av.CodecContext.create(name, "r")
            self.codec.sample_rate = rate
            self.codec.layout = "mono" if info.channels == 1 else "stereo"
            self.format = fmt
        if fmt != self.format:
            raise ValueError
        for source in self.codec.decode(self.av.Packet(frame.payload)):
            for out in self.resampler.resample(source):
                yield bytes(out.planes[0])[: out.samples * 2]


def prepare(data, device):
    from .sd_native.lib.native_provider import NativeAppCameraConfigProvider
    from .sd_native.lib.native_setup import native_app_call, native_app_session

    data, _ = playback_data(data, device, None)
    session = native_app_session(data)
    api = native_app_call(data)
    try:
        provider = NativeAppCameraConfigProvider(
            call_api=api,
            local_key_lookup=data["device_local_keys"].get,
            protocol_version_lookup=data["device_protocol_versions"].get,
            wake_capability_lookup=data.get("device_wake_capabilities", {}).get,
            app_session=session,
            app_region=data["region"],
            app_profile_id=data["app_profile"],
            app_device_fingerprint=session["device_fingerprint"],
        )
        config = provider.session_config(device)
        if config.dev_id != device or config.p2p_type != 4:
            raise ValueError
        return config, session, api
    except BaseException:
        api.close()
        raise


async def capture(transport, queue, cancel, progress=None):
    """Reuse the SDK's live preview start, without repeating authentication."""
    from .sd_native.vendor.tuya_ipc_p2p_sdk.control import (
        authentication_sequence,
        start_sequence,
    )

    if progress is None:
        progress = {}
    try:
        progress["stage"] = "decoder"
        decoder = Decoder()
        progress["stage"] = "session"
        async with asyncio.timeout(22):
            await transport.connect(media=True)
        if cancel.is_set():
            return
        # Discard video locally. No SD playback, speaker or device-setting writes.
        transport._video.set_message_handler(lambda _record: None)
        progress["stage"] = "preview"
        for packet in start_sequence("")[len(authentication_sequence("")) :]:
            transport._send_control(packet)
        progress["stage"] = "waiting"
        pcm = bytearray()
        while not cancel.is_set():
            transport._require_connected()
            try:
                frame = await asyncio.wait_for(transport._media_frames.get(), 0.2)
            except TimeoutError:
                if transport.audio_records_received and progress["stage"] == "waiting":
                    progress["stage"] = "packets"
                continue
            if not frame.is_audio:
                continue
            if progress["stage"] != "audio":
                progress["stage"] = "decode"
            for block in decoder.decode(frame):
                pcm.extend(block)
                while len(pcm) >= 2560:
                    progress["stage"] = "audio"
                    queue.append(bytes(pcm[:2560]))
                    del pcm[:2560]
    finally:
        await transport.close()


def worker(data, device, queue, cancel, progress):
    """Keep Tuya libraries, decoder and blocking bootstrap off HA's loop."""
    from .sd_native.lib.native_relay_playback import NativeRelayPlaybackSession

    if cancel.is_set():
        return
    progress["stage"] = "config"
    config, session, api = prepare(data, device)
    try:

        async def stream():
            transport = NativeRelayPlaybackSession(config, session, call_api=api)
            task = asyncio.create_task(capture(transport, queue, cancel, progress))
            try:
                while not task.done() and not cancel.is_set():
                    await asyncio.wait({task}, timeout=0.1)
            finally:
                if not task.done():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        if not cancel.is_set():
            asyncio.run(stream())
    finally:
        api.close()


async def relay(hass, data, device, allowed, send):
    cancel = Event()
    queue = deque(maxlen=5)
    if not allowed():
        return
    send({"source": "direct", "state": "connecting"})
    progress = {"stage": "setup"}
    prior = "setup"
    pending = hass.async_add_executor_job(worker, data, device, queue, cancel, progress)
    try:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 32
        while allowed() and loop.time() < deadline and not pending.done():
            stage = progress["stage"]
            if stage != prior and stage not in ("audio", "decode"):
                send({"source": "direct", "state": "connecting", "stage": stage})
                prior = stage
            if not queue:
                await asyncio.sleep(0.04)
                continue
            send(
                {
                    "source": "direct",
                    "pcm": base64.b64encode(queue.popleft()).decode("ascii"),
                }
            )
            deadline = loop.time() + 6
            await asyncio.sleep(0.075)
        if allowed():
            send({"source": "direct", "state": "failed", "stage": progress["stage"]})
    finally:
        cancel.set()
        # Keep resource ownership until the worker closes its P2P transport.
        await asyncio.shield(asyncio.gather(pending, return_exceptions=True))
