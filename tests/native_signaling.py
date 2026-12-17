"""Exercise native command retries against an offline camera and clock."""

import asyncio
import struct
import unittest
from unittest.mock import AsyncMock, Mock, patch

from sd_native.lib import native_relay_playback as playback
from sd_native.lib.native_command_signaling import COMMAND_CONVERSATION, NativeCommandSignaling
from sd_native.vendor.tuya_ipc_p2p_sdk.crypto import encrypt_record
from sd_native.vendor.tuya_ipc_p2p_sdk.transport import kcp_conversation as kcp
from sd_native.vendor.tuya_ipc_p2p_sdk.transport.kcp_segment import CMD_PUSH, KcpSegment


class SignalingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clock = self.enterContext(patch.object(kcp, "_now_milliseconds", return_value=0))
        self.key = bytes(16)
        self.signal = Mock()
        self.command = NativeCommandSignaling(
            token=None, device_id="camera", uid="user", session_id="session",
            key=self.key, transmit_direct=Mock(), on_signal=self.signal,
        )
        self.addAsyncCleanup(self.command.async_close)
        self.command._connection = Mock(async_connect=AsyncMock(), async_close=AsyncMock())
        self.command.queue(b"offer")
        await self.command.start(AsyncMock(), tcp=True)
        self.assertEqual(self.command._channel.pending_count, 1)

    def advance_retries(self):
        for delay in range(8):
            self.clock.return_value += 300 * 2**delay
            self.command._channel._retransmit_once()

    async def test_missing_handshake_still_fails(self):
        with self.assertLogs(kcp.LOGGER, level="WARNING") as messages:
            self.advance_retries()
        self.assertIn("Failed to deliver KCP segment 0 after 8 transmits", messages.output[0])
        self.assertFalse(self.command.accepting_signals)

    async def test_audio_retires_offer_but_keeps_disconnect_listener(self):
        config = Mock(app_uid="user", trace_id="trace")
        config.validate.return_value = Mock(p2p_security_level=3, p2p_type=4, dev_id="camera")
        with patch.object(playback, "_stream_config"), patch.object(playback, "_mqtt_identity"):
            session = playback.NativeRelayPlaybackSession(config, {"uid":"user", "partner_identity":"app"})
        session._command = self.command
        session._on_rtp_record(2, b"bad frame", self.key)
        self.assertEqual(self.command._channel.pending_count, 1)
        audio = bytes([0x80, 0]) + bytes(10) + b"audio"
        record = encrypt_record(self.key, bytes(24) + struct.pack("<I", len(audio)) + audio)
        session._on_rtp_record(2, record, self.key)
        self.assertEqual(session._media_frames.get_nowait().payload, b"audio")
        self.command.queue(b"late candidate")
        with self.assertNoLogs(kcp.LOGGER, level="WARNING"):
            self.advance_retries()
        self.assertEqual(self.command._channel.pending_count, 0)
        self.assertTrue(self.command.accepting_signals)
        payload = (b'{"header":{"type":"disconnect","sessionid":"session","from":"camera"},'
                   b'"msg":{"close_reason":1}}')
        frame = struct.pack(">HH", 1, len(payload)) + payload + bytes(-len(payload) % 4)
        self.command.input_direct(KcpSegment(
            COMMAND_CONVERSATION, CMD_PUSH, 0, 512, 0, 0, 0, encrypt_record(self.key, frame)
        ))
        self.signal.assert_called_once()
        await asyncio.sleep(0)
        self.assertIsNone(self.command._channel._retransmit_task)


if __name__ == "__main__":
    unittest.main()
