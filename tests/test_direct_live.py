"""Offline mobile-app signaling checks. No Tuya account or network required."""

import asyncio
from dataclasses import dataclass
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "tuya_intercom"
spec = importlib.util.spec_from_file_location("fixture.direct_live", ROOT / "direct_live.py")
live = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live)

SDP = (
    "v=0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 0\r\na=sendrecv\r\n"
    "m=video 9 UDP/TLS/RTP/SAVPF 96\r\na=recvonly\r\n"
)
ICE = "candidate:8 1 udp 42 192.0.2.10 1234 typ host"
CONFIG = {
    "auth": "fixture-private",
    "motoId": "test_router",
    "skill": '{"videos":[{"streamType":2,"codecType":4},{"streamType":4,"codecType":2}]}',
    "p2pConfig": {"ices": [{"urls": ["stun:example.invalid:3478?transport=udp"]}]},
}


class Signaling(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.link = live.LiveSession("camera_1")
        self.link.uid = "fixture_user"

    def incoming(self, kind, msg, **changes):
        head = dict(type=kind, sessionid=self.link.session, **{"from": "camera_1"})
        head.update(changes)
        return json.dumps({"protocol": 302, "data": {"header": head, "msg": msg}}).encode()

    def test_camera_and_session_filter(self):
        self.link.offered = True
        for change in ({"sessionid": "other"}, {"from": "other"}, {"to": "other"}):
            self.link.receive(self.incoming("answer", {"sdp": SDP}, **change))
        for bad in (b"not JSON", b"{}", b"null", b'{"protocol":302,"data":[]}', b"\xff"):
            self.link.receive(bad)
        self.link.receive(self.incoming("candidate", {"candidate": ICE + "\r\nm=data"}))
        self.assertTrue(self.link.queue.empty())
        for _ in range(2):
            self.link.receive(self.incoming("answer", {"sdp": SDP, "sid": "secret"}))
        self.assertEqual(self.link.queue.get_nowait(), ("receive", "answer", {"sdp": SDP}))
        self.assertTrue(self.link.queue.empty())

    def test_bounded_and_ordered(self):
        with self.assertRaises(ValueError):
            self.link.submit("offer", SDP)
        self.link.stage = "offer"
        for kind, value in [
            ("candidate", ICE), ("offer", SDP + "m=application 9 foo\r\n"),
            ("offer", SDP + "a" * 16384), ("disconnect", ""),
        ]:
            with self.assertRaises(ValueError):
                self.link.submit(kind, value)
        self.link.submit("offer", SDP + "a=extmap:3 abc\r\na=" + ICE + "\r\n")
        self.assertEqual(self.link.queue.get_nowait()[2], {"sdp": SDP})
        with self.assertRaises(ValueError):
            self.link.submit("offer", SDP)
        for _ in range(48):
            self.link.submit("candidate", ICE)
        with self.assertRaises(ValueError):
            self.link.submit("candidate", ICE)

    def test_ice_fields_and_video_choices(self):
        self.assertEqual(live.stream_type(CONFIG), 1)
        self.assertEqual(live.stream_type({"skill": {"videos": [{"streamType": 2}]}}), 0)
        with self.assertRaises(ValueError):
            live.stream_type({"skill": {"videos": [{"codecType": 4}]}})
        self.assertEqual(live.ice_servers([
            {"urls": "https://example.invalid"}, {"urls": "stun:example.invalid?transport=udp",
                                                    "auth": "private"},
            {"urls": "turn:relay.invalid:443", "username": "user", "credential": "temporary",
             "sid": "private"},
        ]), [{"urls": "stun:example.invalid"},
             {"urls": "turn:relay.invalid:443", "username": "user", "credential": "temporary"}])
        for device in ("#", "other/device", "+", "", None):
            with self.assertRaises(ValueError):
                live.LiveSession(device)

    def test_unlinked_device_rejected_before_api(self):
        mqtt = SimpleNamespace(NativeAppMqttConfig=Mock())
        api = Mock()
        setup = SimpleNamespace(native_app_call=api, native_app_session=Mock())
        with patch.dict(sys.modules, {
            "fixture.sd_native.lib.native_app_mqtt": mqtt,
            "fixture.sd_native.lib.native_setup": setup,
        }):
            with self.assertRaises(ValueError):
                live.prepare({"device_local_keys": {"other": "key"}}, "camera_1")
        api.assert_not_called()

    def test_linked_session_config_and_unique_client(self):
        @dataclass(frozen=True)
        class Broker:
            client_id: str

        base = Broker("app_mb_sd_user_DEFAULT")
        config = Mock()
        config.from_saved_session.return_value = base
        session = {"uid": "user"}
        api = Mock(return_value=CONFIG)
        data = {"device_local_keys": {"camera_1": "key"}, "region": "eu", "app_profile": "tuya"}
        with patch.dict(sys.modules, {
            "fixture.sd_native.lib.native_app_mqtt": SimpleNamespace(NativeAppMqttConfig=config),
            "fixture.sd_native.lib.native_setup": SimpleNamespace(
                native_app_call=Mock(return_value=api), native_app_session=Mock(return_value=session)
            ),
        }):
            uid, broker, rtc = live.prepare(data, "camera_1")
            config.from_saved_session.assert_called_once_with(session, "eu", "tuya")
            self.assertEqual(uid, "user")
            self.assertIs(rtc, CONFIG)
            self.assertRegex(broker.client_id, "^app_mb_[a-f0-9]{32}_user_DEFAULT$")
            self.assertEqual(base.client_id, "app_mb_sd_user_DEFAULT")
            api.assert_called_once_with("smartlife.m.rtc.config.get", "1.0", {"devId": "camera_1"}, {})
            api.close.assert_called_once()
            api.return_value = {"devId": "other"}
            with self.assertRaises(ValueError):
                live.prepare(data, "camera_1")
            self.assertEqual(api.close.call_count, 2)

    async def exercise(self, cancel=False, revoke=False):
        events = []
        published = []
        broker = Mock()
        client = broker.start.return_value
        client.is_connected.return_value = True
        link = self.link
        allowed = True

        def publish(topic, raw, qos):
            self.assertEqual(topic, "/av/moto/test_router/u/camera_1")
            self.assertEqual(qos, 1)
            packet = json.loads(raw)["data"]
            kind = packet["header"]["type"]
            published.append(kind)
            if kind == "offer":
                self.assertEqual(packet["msg"]["auth"], "fixture-private")
                self.assertEqual(packet["msg"]["stream_type"], 1)
                callback = broker.start.call_args.args[1]
                for key, value in [("candidate", {"candidate": "a=" + ICE}), ("answer", {"sdp": SDP})]:
                    callback(None, None, SimpleNamespace(payload=self.incoming(key, value)))
            return SimpleNamespace(rc=0)

        client.publish.side_effect = publish
        ready = asyncio.Event()

        def send(event):
            nonlocal allowed
            events.append(event)
            if event["state"] == "ready":
                link.submit("offer", SDP)
                link.submit("candidate", ICE)
            if event["state"] == "answer":
                ready.set()
                if revoke:
                    allowed = False
                elif not cancel:
                    link.receive(self.incoming("disconnect", {}))

        loop = asyncio.get_running_loop()
        hass = SimpleNamespace(async_add_executor_job=lambda f, *a: loop.run_in_executor(None, f, *a))
        mqtt = SimpleNamespace(NativeAppMqttClient=lambda _: broker)
        with patch.dict(sys.modules, {"fixture.sd_native.lib.native_app_mqtt": mqtt}), \
             patch.object(live, "prepare", return_value=(link.uid, None, CONFIG)):
            async with asyncio.timeout(3):
                task = asyncio.create_task(link.run(hass, {}, lambda: allowed, send))
                await ready.wait()
                if cancel:
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                else:
                    await task
        self.assertEqual(published, ["offer", "candidate", "disconnect"])
        self.assertEqual([event["state"] for event in events], ["ready", "candidate", "answer"])
        self.assertNotIn("fixture-private", repr(events))
        self.assertNotIn("test_router", repr(events))
        self.assertNotIn(link.uid, repr(events))
        self.assertTrue(link.closed)
        broker.close.assert_called_once_with("/av/u/fixture_user")

    async def test_full_signaling_session(self):
        await self.exercise()

    async def test_browser_close(self):
        await self.exercise(cancel=True)

    async def test_permission_revocation(self):
        await self.exercise(revoke=True)
