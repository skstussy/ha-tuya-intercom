"""Single audio-only WebRTC consumer for unattended doorbell conversations."""

import asyncio
from contextlib import asynccontextmanager
from fractions import Fraction
from urllib.parse import urljoin

from aiortc import (
    AudioStreamTrack,
    MediaStreamError,
    RTCConfiguration,
    RTCPeerConnection,
    RTCRtpSender,
    RTCSessionDescription,
)
from av import AudioFrame, AudioResampler

RATE = 8000
SAMPLES = 160
SIZE = 2 * SAMPLES


class PromptTrack(AudioStreamTrack):
    """Pace signed mono PCM. Send nothing between turns."""

    def __init__(self):
        super().__init__()
        self.ready = asyncio.Event()
        self.drained = asyncio.Event()
        self.offset = 0
        self.pts = 0

    def start_prompt(self, pcm):
        if self.ready.is_set() or not pcm or len(pcm) % 2:
            raise ValueError
        self.audio = memoryview(bytes(SIZE * 45) + pcm + bytes(SIZE * 20))
        self.offset = 0
        self.deadline = asyncio.get_running_loop().time()
        self.drained.clear()
        self.ready.set()

    async def recv(self):
        await self.ready.wait()
        loop = asyncio.get_running_loop()
        await asyncio.sleep(max(0, self.deadline - loop.time()))
        self.deadline = max(loop.time(), self.deadline) + SAMPLES / RATE
        frame = AudioFrame(format="s16", layout="mono", samples=SAMPLES)
        frame.planes[0].update(
            bytes(self.audio[self.offset : self.offset + SIZE]).ljust(SIZE, b"\0")
        )
        frame.pts, frame.sample_rate, frame.time_base = (
            self.pts,
            RATE,
            Fraction(1, RATE),
        )
        self.pts += SAMPLES
        self.offset += SIZE
        if self.offset >= len(self.audio):
            self.audio = None
            self.ready.clear()
            self.drained.set()
        return frame


class TalkPeer:
    def __init__(self, pc):
        self.pc = pc
        self.track = PromptTrack()
        self.outbound = pc.addTransceiver(self.track, direction="sendonly")
        codecs = RTCRtpSender.getCapabilities("audio").codecs
        self.outbound.setCodecPreferences(
            sorted(
                codecs,
                key=lambda c: c.mimeType.lower() not in ("audio/pcmu", "audio/pcma"),
            )
        )
        # A receive channel also identifies this as a go2rtc stream consumer.
        self.inbound = pc.addTransceiver("audio", direction="recvonly")

    async def connect(self, session, target):
        server, alias = target
        async with asyncio.timeout(22):
            await self.pc.setLocalDescription(await self.pc.createOffer())
            async with session.post(
                urljoin(server, "api/webrtc"),
                params={"src": alias},
                headers={"Content-Type": "application/sdp"},
                data=self.pc.localDescription.sdp.encode(),
                allow_redirects=False,
            ) as response:
                if response.status not in (200, 201):
                    raise ValueError
                answer = await response.text()
            await self.pc.setRemoteDescription(
                RTCSessionDescription(sdp=answer, type="answer")
            )
            if self.outbound.currentDirection != "sendonly":
                raise ValueError
            while self.pc.connectionState in ("new", "connecting"):
                await asyncio.sleep(0.05)
            self.check()

    def check(self):
        if self.pc.connectionState != "connected":
            raise ConnectionError

    async def packets(self):
        reports = await self.outbound.sender.getStats()
        return sum(s.packetsSent for s in reports.values() if s.type == "outbound-rtp")

    async def play(self, pcm, stopped):
        """Require actual RTP transmission before proceeding to the next turn."""
        self.check()
        before = await self.packets()
        if stopped.is_set():
            raise ValueError
        self.track.start_prompt(pcm)
        async with asyncio.timeout(6 + len(pcm) / (RATE * 2)):
            while not self.track.drained.is_set():
                self.check()
                if stopped.is_set():
                    raise ValueError
                await asyncio.sleep(0.04)
            self.check()
            if stopped.is_set() or await self.packets() - before < len(pcm) // SIZE + 1:
                raise ValueError

    async def receive(self, feed):
        """Drain the remote track even when linked Direct audio is selected."""
        track = self.inbound.receiver.track
        if not track or self.inbound.currentDirection != "recvonly":
            return
        converter = AudioResampler(format="s16", layout="mono", rate=16000)
        try:
            while True:
                for frame in converter.resample(await track.recv()):
                    feed(bytes(frame.planes[0])[: frame.samples * 2])
        except MediaStreamError:
            return


@asynccontextmanager
async def voice_link(session, target):
    pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    try:
        peer = TalkPeer(pc)
        await peer.connect(session, target)
        yield peer
    finally:
        await pc.close()
