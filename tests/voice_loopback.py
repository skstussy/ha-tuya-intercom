"""Synthetic doorbell for verifying backend WebRTC without any audio devices."""

import asyncio
import itertools
import math
import struct
from contextlib import asynccontextmanager

from aiortc import (
    AudioStreamTrack,
    RTCConfiguration,
    RTCPeerConnection,
    RTCSessionDescription,
)
from voice_peer import voice_link


class Bridge:
    def __init__(self, door):
        self.door = door
        self.offers = 0

    @asynccontextmanager
    async def post(self, url, *, params, headers, data, allow_redirects):
        assert url == "http://bridge.invalid/api/webrtc"
        assert params == {"src": "door"} and headers == {
            "Content-Type": "application/sdp"
        }
        assert not allow_redirects
        self.offers += 1
        await self.door.setRemoteDescription(
            RTCSessionDescription(sdp=data.decode(), type="offer")
        )
        receive, send = self.door.getTransceivers()
        receive.direction = "recvonly"
        self.incoming = receive.receiver.track
        send.direction = "sendonly"
        send.sender.replaceTrack(AudioStreamTrack())
        await self.door.setLocalDescription(await self.door.createAnswer())
        yield self

    status = 201

    async def text(self):
        return self.door.localDescription.sdp


async def main():
    door = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    bridge = Bridge(door)
    try:
        async with (
            asyncio.timeout(20),
            voice_link(bridge, ("http://bridge.invalid/", "door")) as peer,
        ):
            returned = asyncio.Event()
            receiver = asyncio.create_task(peer.receive(lambda pcm: returned.set()))
            try:
                await returned.wait()
                for hz in (440, 880):
                    tone = b"".join(
                        struct.pack(
                            "<h", int(9500 * math.sin(i * 2 * math.pi * hz / 8000))
                        )
                        for i in range(4000)
                    )
                    await peer.play(tone, asyncio.Event())
                    while True:
                        frame = await bridge.incoming.recv()
                        assert frame.sample_rate == 8000
                        pcm = bytes(frame.planes[0])[: frame.samples * 2]
                        samples = [v for (v,) in struct.iter_unpack("<h", pcm)]
                        crossings = sum(
                            (a < 0) != (b < 0) for a, b in itertools.pairwise(samples)
                        )
                        if (
                            max(samples) > 6000
                            and abs(crossings - 2 * hz * frame.samples / 8000) < 2
                        ):
                            break
                assert bridge.offers == 1
                stop = asyncio.Event()
                speaking = asyncio.create_task(peer.play(tone, stop))
                await asyncio.sleep(0.1)
                stop.set()
                try:
                    await speaking
                except ValueError:
                    pass
                else:
                    raise AssertionError("Talk failed to stop playback")
            finally:
                receiver.cancel()
                await asyncio.gather(receiver, return_exceptions=True)
        assert peer.pc.connectionState == "closed"
        print(
            "PASS: two voice prompts, return audio, interruption and cleanup on one peer"
        )
    finally:
        await door.close()


if __name__ == "__main__":
    asyncio.run(main())
