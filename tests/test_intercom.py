"""Offline regression tests. Simulate HA's event bus and Tuya's HTTP responses."""

import asyncio
import json
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import requests

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "tuya_intercom"


def module(name, **values):
    obj = ModuleType(name)
    vars(obj).update(values)
    return obj


class FakeSensor:
    async def async_added_to_hass(self):
        self.cleanup = []
        self.async_on_remove = self.cleanup.append
        self.async_write_ha_state = Mock()


class FakeFlow:
    def __init_subclass__(cls, domain):
        cls.domain = domain

    def __init__(self):
        self.hass = Mock()
        self.async_set_unique_id = AsyncMock()
        self._abort_if_unique_id_configured = Mock()
        self.async_show_form = lambda **data: data
        self.async_create_entry = lambda **data: data


stub = {
    "aiohttp": module("aiohttp", ClientTimeout=Mock()),
    "homeassistant.helpers.aiohttp_client": module(
        "aiohttp_client", async_get_clientsession=Mock()
    ),
    "intercom.popup": module(
        "popup", SOUND_SIGNAL="audio", bridge_server=Mock(), discover=AsyncMock()
    ),
    "homeassistant.helpers.dispatcher": module(
        "dispatcher", async_dispatcher_send=Mock()
    ),
    "intercom": module("intercom", __path__=[str(ROOT)]),
    "homeassistant": module(
        "homeassistant", config_entries=SimpleNamespace(ConfigFlow=FakeFlow)
    ),
    "homeassistant.helpers.selector": module(
        "selector",
        TextSelector=Mock(),
        TextSelectorConfig=Mock(),
        TextSelectorType=Mock(),
    ),
    "homeassistant.const": module(
        "const", STATE_UNAVAILABLE="unavailable", STATE_UNKNOWN="unknown"
    ),
    "homeassistant.core": module("core", callback=lambda f: f),
    "homeassistant.components": module("components", camera=Mock()),
    "homeassistant.components.binary_sensor": module(
        "binary_sensor", BinarySensorEntity=FakeSensor
    ),
    "homeassistant.helpers": module("helpers", entity_registry=Mock()),
    "homeassistant.helpers.event": module(
        "event", async_call_later=Mock(), async_track_state_change_event=Mock()
    ),
}
with patch.dict(sys.modules, stub):
    from intercom import (
        api,
        audio_model,
        call_check,
        clips,
        config_flow,
        device_manager,
        diagnostics,
        direct_audio,
        discovery,
        feedback,
        incoming,
        linked,
        monitor,
        phone,
        recordings,
        replies,
        sd_access,
        storage,
        stream_manager,
    )


def response(result=None, **kwargs):
    return Mock(**{"json.return_value": {"success": True, "result": result, **kwargs}})


class CallCheckTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.topics = call_check.topics_for(
            {"uid": "account", "partner_identity": "partner"}, "front"
        )
        self.door = SimpleNamespace(
            device_id="front",
            hass=SimpleNamespace(
                async_create_background_task=lambda coro, name: asyncio.create_task(
                    coro
                ),
                async_add_executor_job=AsyncMock(
                    return_value=(Mock(), self.topics, "key", Mock())
                ),
            ),
            entry=SimpleNamespace(data={"sd": {}}),
        )
        self.check = call_check.CallCheck(self.door)

    def message(self, protocol=43, **extra):
        data = {
            "devId": "front",
            "etype": "ac_doorbell",
            "edata": "private-token",
            **extra,
        }
        return SimpleNamespace(
            topic=self.topics[1],
            retain=False,
            payload=json.dumps({"protocol": protocol, "data": data}).encode(),
        )

    def test_scope(self):
        def parse(msg):
            return call_check.parse_message(msg, self.topics, "front", "key", b"salt")

        for values in (
            {"devId": "other"},
            {"devId": ""},
            {"gwId": "other"},
            {"cid": "other"},
            {"etype": "motion"},
        ):
            self.assertIsNone(parse(self.message(**values)))
        for attr, value in (
            ("retain", True),
            ("topic", "unrelated"),
            ("payload", b"{"),
            ("payload", b"x" * 65537),
        ):
            msg = self.message()
            setattr(msg, attr, value)
            self.assertIsNone(parse(msg))
        for unsafe in ("#", "x/y", "+", "", "x\x00"):
            with self.assertRaises(ValueError):
                call_check.topics_for(
                    {"uid": unsafe, "partner_identity": "partner"}, "front"
                )
        self.assertEqual(
            parse(self.message())[2],
            parse(self.message(308, messageId="private-token"))[2],
        )
        self.assertNotIn(
            "private", str(parse(self.message(308, action="private-token")))
        )

    def test_nested_call_event(self):
        inside = {"devId": "front", "event": "accept", "eData": "private-token"}
        msg = {"type": "ac_doorbell", "data": inside}
        result = call_check.observation(308, msg, "front", False, b"salt")
        self.assertIn("accept", result[1])
        self.assertNotIn("private", str(result))
        self.assertEqual(
            result[2],
            call_check.observation(
                43,
                {"devId": "front", "etype": "doorbell", "edata": "private-token"},
                "front",
                False,
                b"salt",
            )[2],
        )
        for bad in ({"devId": "other"}, {"cid": "other"}):
            self.assertIsNone(
                call_check.observation(308, {**msg, **bad}, "front", False, b"salt")
            )
            self.assertIsNone(
                call_check.observation(
                    308, {"devId": "front", "data": bad}, "front", False, b"salt"
                )
            )

    async def test_read_only(self):
        seen = asyncio.Event()

        async def feed():
            yield self.message()
            yield self.message(308, action="answer", messageId="private-token")
            yield self.message(308, action="hangup", messageId="another-private")
            seen.set()
            await asyncio.Future()

        client = AsyncMock()
        client.messages = feed()
        client.subscribe.return_value = [1, 0, 1]
        context = AsyncMock()
        context.__aenter__.return_value = client
        with patch.dict(
            sys.modules,
            {"aiomqtt": module("aiomqtt", Client=Mock(return_value=context))},
        ):
            self.check.start(True, lambda: True)
            with self.assertRaises(ValueError):
                self.check.start(False, lambda: True)
            await asyncio.wait_for(seen.wait(), 2)
            self.check.reports(["doorbell_active", "other"])
            await self.check.stop()
        self.assertFalse(self.check.running)
        client.publish.assert_not_called()
        context.__aexit__.assert_awaited_once()
        summary = str(self.check.summary())
        for word in (
            "ac_doorbell",
            "answer · Same ID",
            "hangup · Different ID",
            "Doorbell active report",
        ):
            self.assertIn(word, summary)
        for word in ("private", "account", "front", "other", "partner"):
            self.assertNotIn(word, summary)

    async def test_local_expiry(self):
        with self.assertRaises(ValueError):
            self.check.start(False, lambda: False)
        with patch.object(call_check, "WINDOW", 0):
            self.check.start(False, lambda: True)
            for _ in range(30):
                self.check.note("HA ring")
            await self.check.task
        self.check.note("too late")
        self.assertEqual(len(self.check.lines), 16)
        self.assertNotIn("too late", str(self.check.summary()))
        self.door.hass.async_add_executor_job.assert_not_awaited()


class PhoneTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.notify = AsyncMock()
        self.hass = SimpleNamespace(
            services=SimpleNamespace(
                async_services_for_domain=lambda name: {
                    "mobile_app_iphone": {},
                    "group": {},
                    "telegram": {},
                },
                async_call=self.notify,
            ),
            async_create_background_task=lambda coro, name: asyncio.create_task(coro),
        )
        self.store = AsyncMock()
        self.phone = phone.PhoneAlerts(self.hass, self.store)

    async def test_alert_only_after_opt_in(self):
        self.phone.ring("first")
        self.assertFalse(self.phone.tasks)
        self.assertEqual(self.phone.choices(), ["mobile_app_iphone"])
        for target, path in (
            ("group", "/dashboard-intercom"),
            ("mobile_app_unknown", "/lovelace"),
            ("mobile_app_iphone", "//evil.invalid"),
            ("mobile_app_iphone", "/lovelace/../api"),
            ("mobile_app_iphone", "/lovelace?a=1"),
        ):
            with self.assertRaises(ValueError):
                await self.phone.configure(target, path)
        self.store.async_save.assert_not_awaited()
        await self.phone.configure("mobile_app_iphone", "/dashboard-intercom/0")
        self.store.async_load.return_value = self.store.async_save.call_args.args[0]
        self.phone = phone.PhoneAlerts(self.hass, self.store)
        await self.phone.setup()
        self.phone.ring("secret-ring")
        await asyncio.gather(*self.phone.tasks)
        domain, target, payload = self.notify.call_args.args
        self.assertEqual((domain, target), ("notify", "mobile_app_iphone"))
        self.assertEqual(payload["data"]["url"], "/dashboard-intercom/0")
        self.assertNotIn("secret-ring", str(payload))
        self.phone.picked_up("old")
        self.notify.assert_awaited_once()
        self.phone.picked_up("secret-ring")
        await asyncio.gather(*self.phone.tasks)
        self.assertEqual(
            self.notify.call_args.args[2],
            {"message": "clear_notification", "data": {"tag": payload["data"]["tag"]}},
        )
        await self.phone.configure("", "")
        self.phone.ring("another")
        self.assertFalse(self.phone.tasks)

    async def test_voicemail_link_only_for_configured_phone(self):
        ref = "ab" * 12
        self.phone.voicemail(ref)
        self.assertFalse(self.phone.tasks)
        await self.phone.configure("mobile_app_iphone", "/dashboard-intercom/0")
        self.phone.voicemail(ref)
        self.assertFalse(self.phone.tasks)
        await self.phone.configure(
            "mobile_app_iphone", "/dashboard-intercom/0", "voicemail"
        )
        self.store.async_load.return_value = self.store.async_save.call_args.args[0]
        self.phone = phone.PhoneAlerts(self.hass, self.store)
        await self.phone.setup()
        self.phone.ring("incoming")
        self.assertFalse(self.phone.tasks)
        self.phone.voicemail(ref)
        await asyncio.gather(*self.phone.tasks)
        self.notify.assert_awaited_once()
        domain, target, payload = self.notify.call_args.args
        self.assertEqual((domain, target), ("notify", "mobile_app_iphone"))
        url = "/dashboard-intercom/0?intercom_mail=" + ref
        self.assertEqual(
            payload["data"], {"url": url, "clickAction": url, "tag": "voicemail-" + ref}
        )
        self.assertIn("saved", payload["message"])
        self.assertNotIn("audio/", str(payload))
        await self.phone.configure("", "")
        self.phone.voicemail(ref)
        self.assertFalse(self.phone.tasks)

    async def test_stale_ring_does_not_clear_new_notification(self):
        await self.phone.configure("mobile_app_iphone", "/lovelace")
        self.phone.ring("r1")
        self.phone.ring("r2")
        await asyncio.gather(*self.phone.tasks)
        self.phone.picked_up("r1")
        self.notify.assert_awaited_once()
        self.notify.side_effect = RuntimeError("secret")
        self.phone.picked_up("r2")
        await asyncio.gather(*self.phone.tasks)
        self.assertNotIn("secret", str(self.phone.summary()))
        await self.phone.close()


class DirectTests(unittest.IsolatedAsyncioTestCase):
    async def test_direct_retry_once_after_audio_with_no_overlapping_workers(self):
        releases = []
        messages = []

        def submit(worker, data, device, queue, cancel, progress):
            assert all(flag.is_set() for flag in releases)
            releases.append(cancel)
            queue.append(b"voice")
            progress["stage"] = "audio"
            return asyncio.create_task(asyncio.sleep(0))

        hass = SimpleNamespace(async_add_executor_job=submit)
        await direct_audio.relay(hass, {}, "front", lambda: True, messages.append)
        self.assertEqual(len(releases), 2)
        self.assertTrue(all(flag.is_set() for flag in releases))
        self.assertEqual(messages[2]["stage"], "reconnecting")
        self.assertEqual(messages[2]["reason"], "disconnected")
        self.assertEqual(messages[-1]["stage"], "disconnected")
        self.assertEqual(messages[-1]["state"], "failed")

    async def test_direct_startup_timeout_never_retries(self):
        def submit(worker, data, device, queue, cancel, progress):
            progress["stage"] = "connection_timeout"
            return asyncio.create_task(asyncio.sleep(0))

        hass = SimpleNamespace(async_add_executor_job=Mock(side_effect=submit))
        messages = []
        await direct_audio.relay(hass, {}, "front", lambda: True, messages.append)
        hass.async_add_executor_job.assert_called_once()
        self.assertEqual(messages[-1]["stage"], "connection_timeout")

    async def test_direct_audio_requires_grant_and_cancels_worker(self):
        stopped = asyncio.Event()

        def submit(worker, data, device, queue, cancel, progress):
            self.assertEqual(device, "front")
            queue.append(b"test")

            async def job():
                while not cancel.is_set():
                    await asyncio.sleep(0.002)
                stopped.set()

            return asyncio.create_task(job())

        hass = SimpleNamespace(async_add_executor_job=Mock(side_effect=submit))
        messages = []
        await direct_audio.relay(hass, {}, "front", lambda: False, messages.append)
        hass.async_add_executor_job.assert_not_called()
        await asyncio.wait_for(
            direct_audio.relay(
                hass, {}, "front", lambda: len(messages) < 2, messages.append
            ),
            2,
        )
        self.assertTrue(stopped.is_set())
        self.assertEqual(
            messages,
            [
                {"source": "direct", "state": "connecting"},
                {"source": "direct", "pcm": "dGVzdA=="},
            ],
        )

    async def test_capture_only_uses_preview_and_closes_on_failure(self):
        fake = Mock()
        fake.connect = AsyncMock()
        fake.close = AsyncMock()
        fake._require_connected.side_effect = ValueError
        control = module(
            "control",
            authentication_sequence=lambda key: (b"auth",),
            start_sequence=lambda key: (b"auth", b"live"),
        )
        with (
            patch.dict(
                sys.modules,
                {**stub, "intercom.sd_native.vendor.tuya_ipc_p2p_sdk.control": control},
            ),
            patch.object(direct_audio, "Decoder"),
            self.assertRaises(ValueError),
        ):
            await direct_audio.capture(fake, [], asyncio.Event())
        fake._send_control.assert_called_once_with(b"live")
        fake.close.assert_awaited_once()


class FeedbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.row = {
            "id": 42,
            "code": "ipc_doorbell_fb",
            "mode": "rw",
            "property": {"type": "enum", "range": ["answered", "refused"]},
        }
        self.product = {
            "id": "camera",
            "productVer": "v1",
            "schemaInfo": {"schema": json.dumps([self.row])},
        }
        self.owner = object()
        self.calls = []
        self.states = [0, 3]
        self.record = {
            "devId": "front",
            "localKey": "testkey",
            "productId": "camera",
            "productVer": "v1",
        }
        self.data = {
            "native_app_session": {"device_fingerprint": "secret"},
            "device_local_keys": {"front": "testkey"},
        }
        self.door = SimpleNamespace(
            entry=SimpleNamespace(data={"sd": self.data}),
            device_id="front",
            video=SimpleNamespace(closed=False),
            latest_ring=None,
            talk_owner=self.owner,
            talk_until=float("inf"),
            hass=SimpleNamespace(
                async_add_executor_job=AsyncMock(
                    side_effect=lambda fn, *args: fn(*args)
                )
            ),
        )
        self.test = feedback.Feedback(self.door)
        self.enterContext(patch.dict(sys.modules, stub))
        gateway = self.enterContext(patch.object(feedback, "gateway_for")).return_value
        gateway.call_with_saved_session.side_effect = self.api
        self.enterContext(patch.object(feedback.asyncio, "sleep", new=AsyncMock()))

    def api(self, name, version, body, saved, params):
        self.calls.append((name, body))
        if name == "m.ipc.doorbell.call.status.get":
            return {"callStatus": self.states.pop(0)}
        return {
            "tuya.m.location.list": [{"gid": 1}],
            "tuya.m.my.group.device.list": [{"devId": "other"}, self.record],
            "thing.m.device.get": self.record,
            "m.life.app.smart.local.device.list": {},
            "thing.m.device.ref.info.list": [self.product],
            "thing.m.device.dp.publish": True,
        }[name]

    def writes(self):
        return [body for name, body in self.calls if name.endswith(".publish")]

    def test_unique_writable_answer_only(self):
        self.assertIsNone(feedback.answer_dp([{"code": "doorbell_event"}]))
        for obj in (
            {"id": "0"},
            {"id": "42.0"},
            {"mode": "ro"},
            {"property": {"type": "enum", "range": ["refused"]}},
            {"property": {"type": "string", "range": ["answered"]}},
        ):
            with self.assertRaises(ValueError):
                feedback.answer_dp([{**self.row, **obj}])
        with self.assertRaises(ValueError):
            feedback.answer_dp([self.row, {"id": "42", "code": "other"}])

    async def test_read_only_until_one_matching_pickup(self):
        await self.test.check(lambda: True)
        self.assertTrue(self.test.summary()["available"])
        self.test.ring("previous")
        self.test.arm(True)
        await self.test.pickup(self.owner, "previous", lambda: True)
        self.test.ring("fresh")
        self.assertEqual(self.writes(), [])
        await self.test.pickup(self.owner, "fresh", lambda: True)
        await self.test.pickup(self.owner, "fresh", lambda: True)
        self.test.ring("later")
        await self.test.pickup(self.owner, "later", lambda: True)
        self.assertEqual(
            self.writes(),
            [{"devId": "front", "gwId": "front", "dps": '{"42":"answered"}'}],
        )
        self.assertIn("reports answered", self.test.summary()["status"])
        self.assertFalse(self.test.summary()["armed"])
        for value in ("front", "testkey", "secret", "42"):
            self.assertNotIn(value, str(self.test.summary()))

    async def test_no_wrong_device_or_product(self):
        for change in (
            {"devId": "other"},
            {"localKey": "other"},
            {"productVer": "another"},
            {"isSub": True},
            {"parentDevId": "hub"},
        ):
            with patch.dict(self.record, change):
                await self.test.check(lambda: True)
                self.assertFalse(self.test.summary()["available"])
                with self.assertRaises(ValueError):
                    self.test.arm(True)
        self.assertEqual(self.writes(), [])

    async def test_versioned_schema_when_home_list_lacks_feedback(self):
        def lookup(call):
            def read(name, version, body, params=None):
                if name == "m.life.app.smart.local.device.list":
                    return {
                        "productList": [
                            {
                                **self.product,
                                "schemaInfo": {
                                    "schema": json.dumps(
                                        [{"code": "other", "id": used}]
                                    )
                                },
                            }
                        ]
                    }
                return self.api(name, version, body, None, params)

            return call(read)

        with patch.object(feedback, "invoke", side_effect=lambda data, fn: lookup(fn)):
            used = 17
            await self.test.check(lambda: True)
            self.assertTrue(self.test.summary()["available"])
            used = 42
            await self.test.check(lambda: True)
            self.assertFalse(self.test.summary()["available"])
        self.assertEqual(self.writes(), [])

    async def test_suppress_stale_or_unowned_calls(self):
        await self.test.check(lambda: True)
        for reason in (
            "superseded",
            "cancel",
            "stale",
            "expired",
            "permission",
            "owner",
            "other",
            "answered",
            "unavailable",
            "closed",
        ):
            with self.subTest(reason=reason):
                self.test.arm(True)
                self.test.ring("a")
                self.states = {"answered": [3], "other": [2], "unavailable": []}.get(
                    reason, [0]
                )
                if reason == "superseded":
                    self.test.ring("b")
                if reason == "cancel":
                    self.test.arm(False)
                if reason == "expired":
                    self.test.candidate = ("a", 0)
                self.door.video.closed = reason == "closed"
                await self.test.pickup(
                    None if reason == "owner" else self.owner,
                    "b" if reason == "stale" else "a",
                    lambda reason=reason: reason != "permission",
                )
                self.assertEqual(self.writes(), [])

    async def test_release_during_status_check(self):
        await self.test.check(lambda: True)
        self.test.arm(True)
        self.test.ring("a")

        def stop(data, device):
            self.test.cancel.set()
            return "ringing"

        with patch.object(feedback, "call_state", stop):
            await self.test.pickup(self.owner, "a", lambda: True)
        self.assertEqual(self.writes(), [])

    async def test_read_status_never_writes(self):
        await self.test.read_status(lambda: True)
        self.assertIn("ringing", self.test.status)
        await self.test.read_status(lambda: True)
        self.assertIn("answered", self.test.status)
        await self.test.read_status(lambda: True)
        self.assertIn("unavailable", self.test.status)
        self.assertEqual(self.writes(), [])


class RecordingTests(unittest.IsolatedAsyncioTestCase):
    def test_sd_refresh_reads_detail_for_paired_camera_only(self):
        with patch.dict(sys.modules, stub):
            from intercom.sd_native.lib.native_gateway import NativeAppGatewayClient

            saved = dict.fromkeys(
                (
                    "sid",
                    "ecode",
                    "uid",
                    "partner_identity",
                    "mobile_mqtts_url",
                    "device_fingerprint",
                ),
                "fixture",
            )
            calls = []

            def api(self, name, version, body, session, params=None):
                calls.append((name, body))
                return {
                    "tuya.m.location.list": [{"gid": 1}],
                    "tuya.m.my.group.device.list": [
                        {"devId": "other", "category": "sp", "localKey": "other-key"},
                        {
                            "devId": "front",
                            "category": "sp",
                            "localKey": "first",
                            "moduleMap": {"wifi": {"pv": "3.4"}},
                        },
                    ],
                    "thing.m.device.get": {
                        "devId": "front",
                        "communication": {
                            "communicationModes": [{"type": 1, "pv": "2.3"}]
                        },
                    },
                }[name]

            data = {
                "region": "eu",
                "app_profile": "tuya_smart",
                "native_app_session": saved,
                "device_local_keys": {"front": "first"},
            }
            with patch.object(NativeAppGatewayClient, "call", api):
                fresh = sd_access.recover_inventory(data, "front")
                self.assertEqual(fresh["device_protocol_versions"], {"front": "2.3"})
                self.assertNotIn("other", str(fresh))
                self.assertEqual(calls[-1], ("thing.m.device.get", {"devId": "front"}))
                self.assertEqual(len(calls), 3)
                data["device_local_keys"]["front"] = "changed"
                with self.assertRaises(sd_access.InventoryMismatch):
                    sd_access.recover_inventory(data, "front")

    def test_sd_framing_fallback_is_metadata_only(self):
        name = "intercom.sd_native.vendor.tuya_ipc_p2p_sdk.signaling.envelope"
        data = {"device_protocol_versions": {}}
        with (
            patch.dict(
                sys.modules,
                {
                    **stub,
                    name: module(name, SUPPORTED_PROTOCOL_VERSIONS={"2.2", "2.3"}),
                },
            ),
            patch.object(sd_access, "recover_inventory", return_value=data) as refresh,
        ):
            result, source = sd_access.playback_data(
                data, "front", sd_access.recording_days
            )
            self.assertEqual(source, "compatibility")
            self.assertEqual(result["device_protocol_versions"], {"front": "2.2"})
            self.assertEqual(data["device_protocol_versions"], {})
            with self.assertRaises(sd_access.UnsupportedVersion):
                sd_access.playback_data(data, "front", sd_access.excerpt)
            refresh.reset_mock()
            data["device_protocol_versions"]["front"] = "2.3"
            self.assertEqual(
                sd_access.playback_data(data, "front", sd_access.browse),
                (data, "reported"),
            )
            data["device_protocol_versions"]["front"] = "3.4"
            with self.assertRaises(sd_access.UnsupportedVersion):
                sd_access.playback_data(data, "front", sd_access.browse)
            refresh.assert_not_called()

    def test_sd_stage_and_reply_are_distinct(self):
        native = type("NativeRelayPlaybackError", (RuntimeError,), {})
        cases = {
            "Native security level is unsupported by this transport": "sd_security",
            "Native token selects a server-managed session": "sd_cloud",
            "Camera refused native session (close_reason=12)": "sd_camera_busy",
            "Camera refused native session (close_reason=6)": "sd_refused",
            "Camera returned an invalid catalog reply: secret": "sd_day_reply",
            "Camera returned an invalid recording month reply: secret": "sd_month_reply",
            "Camera MQTT protocol version is unknown": "sd_inventory",
            "Camera did not report SD status after wake": "sd_status",
            "Timed out waiting for a usable native IMM answer": "sd_no_answer",
        }
        for message, code in cases.items():
            error = native(message)
            error.__cause__ = TimeoutError("private")
            self.assertEqual(sd_access.failure_code(error), code)
        timeout = TimeoutError("private")
        timeout.sd_phase = "ice_nomination"
        self.assertEqual(sd_access.failure_code(timeout), "sd_path")
        timeout.sd_phase = "private"
        self.assertEqual(sd_access.failure_code(timeout), "sd_timeout")
        js = (ROOT / "popup.js").read_text(encoding="utf-8")
        for code in (*sd_access.SD_REASONS.values(), *sd_access.PHASES.values()):
            self.assertIn(code + ":", js)

    def test_sd_month_is_bounded_and_separate(self):
        backend = Mock()
        date = datetime(2026, 12, 16).date()
        query = backend.recording_days_for_month
        query.return_value = [date, date, date.replace(day=1)]
        self.assertEqual(
            sd_access.recording_days(backend, "front", date, None),
            ["2026-12-01", "2026-12-16"],
        )
        query.assert_called_once_with("front", date.replace(day=1), cancel_event=None)
        backend.recordings_for_days.assert_not_called()
        query.return_value = [date.replace(month=11)]
        with self.assertRaises(ValueError):
            sd_access.recording_days(backend, "front", date, None)

    def test_sd_errors_do_not_leak_device_or_session(self):
        runtime = type("NativeRelayRuntimeError", (RuntimeError,), {})
        outer = RuntimeError("private device")
        outer.__cause__ = runtime(
            "Native catalog timed out (private connection details)"
        )
        self.assertEqual(sd_access.failure_code(outer), "sd_catalog_timeout")
        self.assertEqual(
            sd_access.failure_code(
                runtime("Native playback currently supports P2P type 4 cameras")
            ),
            "sd_protocol",
        )
        self.assertEqual(
            sd_access.failure_code(ValueError("private session")), "sd_read"
        )

    async def test_qr_limits_inventory_to_paired_camera(self):
        from dataclasses import make_dataclass

        auth = AsyncMock()
        auth.finish.return_value = make_dataclass("Account", ["uid"])("owner")
        gateway = Mock()
        hass = Mock()
        hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *args: fn(*args))
        gateway.device_connection_inventory_data.return_value = (
            {"front": "first", "other": "second"},
            {"front": "3.4", "other": "3"},
            [{"devId": "front"}, {"devId": "other"}],
        )
        opts = {"region": "eu", "app_profile": "tuya_smart"}
        data = await sd_access.finish(hass, auth, gateway, "front", opts)
        self.assertEqual(data["device_local_keys"], {"front": "first"})
        self.assertNotIn("other", str(data))
        self.assertIsNone(await sd_access.finish(hass, auth, gateway, "wrong", opts))
        with self.assertRaises(ValueError):
            sd_access.request(data, "other", None, (), None)

    def test_selected_day_and_excerpt(self):
        day = datetime.now(UTC).date()
        backend = Mock()
        clip = {
            "start": 100,
            "end": 500,
            "raw": {"encrypt": True, "uuid": "sample"},
            "date": day.isoformat(),
        }
        backend.recordings_for_days.return_value = [(day, [clip, dict(clip, end=1)])]
        self.assertEqual(
            sd_access.browse(backend, "front", day, None), {(100, 500): clip}
        )
        backend.receive_clip.side_effect = lambda *args, **kwargs: args[5].write_bytes(
            b"0000ftypTEST"
        )
        with patch.object(
            sd_access, "browser_clip", side_effect=lambda p: p.read_bytes()
        ):
            self.assertTrue(sd_access.excerpt(backend, "front", clip, 110, None))
        call = backend.receive_clip.call_args
        self.assertEqual(call.args[3:5], (110, 170))
        self.assertTrue(call.kwargs["encrypted"])
        self.assertFalse(call.args[5].exists())
        with self.assertRaises(ValueError):
            sd_access.excerpt(backend, "front", clip, 99, None)

    def test_sd_preview_reports_only_relative_media_time(self):
        progress = sd_access.PlaybackProgress()
        backend = Mock()
        clip = {"start": 100, "end": 200, "date": "2026-12-16"}
        backend.receive_clip.side_effect = lambda *args, **kwargs: args[5].write_bytes(
            b"0000ftypTEST"
        )
        with patch.object(sd_access, "browser_clip", return_value=b"sample"):
            sd_access.excerpt(
                backend, "front", clip, 105, None, progress=progress, seconds=10
            )
        call = backend.receive_clip.call_args
        self.assertEqual(call.args[3:5], (105, 115))
        report = call.kwargs["video_progress"]
        report(3_600_000, 1000)
        report(3_607_000, 1000)
        report(3_606_500, 1000)
        self.assertEqual(progress.snapshot, {"stage": "reading", "seconds": 7})
        report(None, None)
        self.assertEqual(progress.snapshot, {"stage": "preparing"})
        with self.assertRaises(ValueError):
            sd_access.excerpt(backend, "front", clip, 105, None, seconds=90)

    def test_private_folder_and_chunk_limits(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = "1786540000-0123456789abcdef"
            (root / (key + ".mp4")).write_bytes(bytes(recordings.CHUNK + 3))
            (root / "unrelated.mp4").write_bytes(b"keep")
            self.assertEqual(len(recordings.inventory(root)), 1)
            self.assertEqual(
                recordings.read_part(root, key, recordings.CHUNK), bytes(3)
            )
            with self.assertRaises(ValueError):
                recordings.read_part(root, "../other", 0)
            recordings.remove_files(root)
            self.assertEqual((root / "unrelated.mp4").read_bytes(), b"keep")

    async def test_camera_ownership_and_limit(self):
        door = Mock()
        door.hass.config.path.return_value = "test"
        door.entry.entry_id = "sample"
        library = recordings.Recordings(door)
        library.owner = owner = object()
        library.token = "token"
        library.task = True
        library.started = recordings.monotonic()
        library.stop = asyncio.Event()
        library.audio_frame(object(), b"wrong")
        library.audio_frame(owner, b"door")
        self.assertEqual(library.audio, b"door")
        with self.assertRaises(ValueError):
            await library.handle(
                object(), {"action": "record_stop", "clip": "token"}, lambda: True
            )
        await library.handle(
            owner, {"action": "record_stop", "clip": "token"}, lambda: True
        )
        self.assertTrue(library.stop.is_set())
        library.task = None
        library.files = [{}] * 10
        with self.assertRaises(ValueError):
            await library.start(owner, lambda: True)


class IncomingTests(unittest.IsolatedAsyncioTestCase):
    def test_playlist(self):
        base = "https://media.example:554/live/index.m3u8"
        self.assertEqual(
            incoming.playlist(base, b"#EXTM3U\n#EXTINF:2\na.ts"),
            ["https://media.example:554/live/a.ts"],
        )
        for bad in (
            "//another.example:554/song.ts",
            "file:///x",
            "http://media.example:554/x",
            "#EXT-X-KEY:URI=key",
            "https://media.example:443/x",
        ):
            with self.assertRaises(ValueError):
                incoming.playlist(base, ("#EXTM3U\n" + bad).encode())

    async def test_fallback_and_revocation(self):
        hass = Mock()
        hass.async_add_executor_job = AsyncMock(
            side_effect=[ValueError("secret"), "rtsp://secret", "https://secret"]
        )
        events = []
        reader = AsyncMock()
        reader.readexactly.return_value = b"\x00\x40" * 4800
        with patch.object(incoming, "decode") as decode:
            decode.return_value.__aenter__.return_value = reader
            await incoming.relay(
                hass,
                Mock(),
                "device",
                lambda: not any("pcm" in e for e in events),
                events.append,
            )
            decode.return_value.__aexit__.assert_awaited_once()
        self.assertEqual(events[-1]["source"], "rtsp")
        self.assertIn("pcm", events[-1])
        self.assertNotIn("secret", str(events))
        self.assertEqual(hass.async_add_executor_job.await_count, 2)

    async def test_stray_packet_is_not_live_audio(self):
        hass = Mock()
        hass.async_add_executor_job = AsyncMock(return_value="https://secret")
        events = []
        reader = AsyncMock()
        reader.readexactly.side_effect = asyncio.IncompleteReadError(bytes(320), 9600)
        with patch.object(incoming, "decode") as decode:
            decode.return_value.__aenter__.return_value = reader
            await incoming.relay(hass, Mock(), "device", lambda: True, events.append)
        self.assertEqual(events[-1]["state"], "failed")
        self.assertFalse(any("pcm" in event for event in events))
        self.assertNotIn("secret", str(events))


class SentinelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        import numpy as np

        self.np = np
        self.model = SimpleNamespace(np=np, classify=Mock(return_value={"knock": 0.8}))
        self.door = SimpleNamespace(
            hass=Mock(),
            device_id="front",
            source="event.front",
            camera="camera.front",
            entry=SimpleNamespace(
                data={"sd": {"device_local_keys": {"front": "test"}}}
            ),
            video=SimpleNamespace(
                closed=False, sd_cache=None, sd_pending=None, task=None
            ),
            talk_until=0,
            silence_until=0,
            cast_until=0,
            speaker=None,
            audio_task=None,
            attendant=SimpleNamespace(task=None),
            call_check=SimpleNamespace(running=False),
            resolve=Mock(return_value=True),
        )
        self.store = AsyncMock()
        self.s = monitor.Sentinel(self.door, self.store)
        self.s.sounds = ["knock"]
        self.door.hass.async_create_background_task.side_effect = lambda coro, name: (
            asyncio.create_task(coro)
        )
        self.door.hass.async_add_executor_job = AsyncMock(
            side_effect=lambda f, *args: f(*args)
        )
        self.enterContext(patch.object(monitor, "load_model", return_value=self.model))
        self.enterContext(patch.object(monitor, "bridge_server", return_value=None))
        self.addAsyncCleanup(self.s.enable, False)

    def test_bands_follow_pcm_and_history_is_bounded(self):
        n = monitor.WINDOW
        samples = (
            16000 * self.np.sin(2 * self.np.pi * 1000 * self.np.arange(n) / 16000)
        ).astype("<i2")
        _, bands = monitor.classify_window(self.model, samples.tobytes())
        self.assertEqual(bands.index(max(bands)), 4)
        self.assertGreater(max(bands), 80)
        self.assertEqual(monitor.classify_window(self.model, bytes(2 * n))[1], [0] * 8)
        for i in range(13):
            self.s.cooldown.clear()
            self.s.detect("camera.front", {"knock": 0.5 + i / 100})
        stats = self.s.summary()
        self.assertEqual(stats["counts"], {"knock": 13})
        self.assertEqual(len(stats["history"]), 10)
        self.assertEqual(stats["history"][0]["confidence"], 0.62)
        self.assertNotIn("pcm", str(stats))

    async def test_restore_only_explicit_valid_settings(self):
        for invalid in (
            None,
            {},
            {"enabled": True, "sounds": ["unknown"], "threshold": 0.6},
        ):
            self.store.async_load.return_value = invalid
            await self.s.restore()
            self.assertIsNone(self.s.task)
        self.door.talk_until = float("inf")
        await self.s.configure(True, ["speech", "knock", "speech"], 0.6)
        saved = self.store.async_save.call_args.args[0]
        self.assertEqual(
            saved, {"enabled": True, "sounds": ["speech", "knock"], "threshold": 0.6}
        )
        await self.s.enable(False)  # unload must preserve a saved preference
        self.store.async_load.return_value = saved
        await self.s.restore()
        await asyncio.sleep(0)
        self.assertEqual(self.s.status, "Paused · Talk")
        self.assertIsNone(self.s.reader)
        await self.s.configure(False)
        self.assertFalse(self.store.async_save.call_args.args[0]["enabled"])
        self.assertEqual(self.s.status, "Off")

    async def test_model_failure_can_be_disabled_before_restart(self):
        with patch.object(monitor, "load_model", side_effect=OSError("private path")):
            await self.s.configure(True)
            await self.s.task
            self.assertEqual(self.s.status, "Model unavailable")
            self.assertNotIn("private path", self.s.detail)
            await self.s.configure(False)
            self.assertIsNone(self.s.task)
            self.assertFalse(self.store.async_save.call_args.args[0]["enabled"])

    async def test_direct_handoff_and_resume(self):
        ready = asyncio.Event()
        closed = asyncio.Event()
        calls = []

        async def stream(hass, data, device, allowed, send, *, on_pcm):
            self.assertTrue(allowed())
            self.assertIsNone(self.door.audio_task)
            calls.append(device)
            try:
                for _ in range(13):
                    on_pcm(bytes(2560))
                ready.set()
                await asyncio.Event().wait()
            finally:
                await asyncio.sleep(0.01)
                closed.set()

        self.enterContext(patch.object(direct_audio, "relay", side_effect=stream))
        await self.s.enable(True)
        await asyncio.wait_for(ready.wait(), 1)
        await asyncio.sleep(0.02)
        self.assertEqual(self.s.status, "Listening · Direct audio")
        self.assertEqual(self.s.windows, 1)
        self.assertEqual(self.s.counts, {"knock": 1})
        ready.clear()
        self.door.talk_until = float("inf")
        await self.s.yield_to("Talk", 0)
        self.assertTrue(closed.is_set())
        owner = asyncio.current_task()
        self.door.attendant.task = owner
        self.door.talk_until = 0
        await asyncio.sleep(0.55)
        self.assertEqual(self.s.status, "Paused · Answering service")
        self.door.attendant.task = None
        self.door.video.sd_pending = owner
        await asyncio.sleep(0.55)
        self.assertEqual(self.s.status, "Paused · SD playback")
        self.assertEqual(calls, ["front"])
        self.door.video.sd_pending = None
        await asyncio.wait_for(ready.wait(), 1)
        self.assertEqual(calls, ["front", "front"])
        self.door.audio_task = owner
        await self.s.enable(False)
        self.assertIs(self.door.audio_task, owner)
        self.assertFalse(owner.cancelling())
        self.assertIsNone(self.s.reader)
        self.assertFalse(self.s.history)

    async def test_ring_cancels_bridge_without_starting_direct_audio(self):
        entered = asyncio.Event()

        async def discover(*args):
            entered.set()
            await asyncio.Event().wait()

        self.enterContext(
            patch.object(
                monitor, "bridge_server", return_value="http://example.invalid/"
            )
        )
        self.enterContext(patch.object(monitor, "discover", side_effect=discover))
        relay = self.enterContext(patch.object(direct_audio, "relay"))
        await self.s.enable(True)
        await asyncio.wait_for(entered.wait(), 1)
        self.s.pause("Incoming call", 30)
        await self.s.yield_to("Live view", 16)
        self.assertEqual(self.s.busy(), "Incoming call")
        relay.assert_not_called()

    async def test_unlinked_camera_never_uses_another_device(self):
        self.door.device_id = "other"
        with (
            patch.object(direct_audio, "relay") as direct,
            patch.object(
                monitor.camera, "async_get_stream_source", AsyncMock(return_value=None)
            ),
        ):
            with self.assertRaises(ValueError):
                await self.s.listen(self.model)
            direct.assert_not_called()

    async def test_bridge_failure_then_direct_then_rtsp(self):
        order = []

        async def discover(*args):
            order.append("bridge")
            raise ValueError("private URL")

        async def relay(hass, data, device, allowed, send, *, on_pcm):
            self.assertTrue(allowed())
            order.append("direct")
            send({"state": "failed", "stage": "waiting"})

        async def rtsp(*args):
            order.append("rtsp")

        with (
            patch.object(
                monitor, "bridge_server", return_value="http://example.invalid/"
            ),
            patch.object(monitor, "discover", side_effect=discover),
            patch.object(direct_audio, "relay", side_effect=relay),
            patch.object(monitor.camera, "async_get_stream_source", rtsp),
            self.assertRaises(ValueError),
        ):
            await self.s.listen(self.model)
        self.assertEqual(order, ["bridge", "direct", "rtsp"])
        self.assertIn("no packets", self.s.detail)
        self.assertNotIn("private URL", str(self.s.summary()))


class DiscoveryTests(unittest.TestCase):
    def test_sentinel_distinguishes_advertised_audio_from_packets(self):
        receivers = [{"codec": {"codec_type": "video"}, "packets": 500}]
        stream = {"producers": [{"format_name": "tuya/webrtc", "receivers": receivers}]}
        self.assertEqual(monitor.audio_hint(stream), "missing")
        receivers.append({"codec": {"codec_type": "audio", "codec_name": "pcm_mulaw"}})
        self.assertEqual(monitor.audio_hint(stream), "empty")
        receivers[-1]["packets"] = 12
        self.assertEqual(monitor.audio_hint(stream), "packets")
        self.assertIsNone(monitor.audio_hint(None))

    def setUp(self):
        self.source = {"url": "tuya://example.invalid?resolution=hd&device_id=unit123"}
        self.stream = {"producers": [self.source]}
        self.active = {"producers": [{"format_name": "tuya/webrtc", "medias": []}]}

    def test_active_stream_needs_saved_device_match(self):
        live = {"front": self.active}
        self.assertEqual(discovery.match_stream(live, "unit123"), (None, "missing"))
        for src in (self.source["url"], [self.source["url"]]):
            raw = json.dumps({"streams": {"front": src}}).encode()
            verified = discovery.configured_aliases(raw, "unit123")
            self.assertEqual(verified, {"front"})
            self.assertEqual(
                discovery.match_stream(live, "unit123", verified), ("front", "matched")
            )
            self.assertFalse(discovery.configured_aliases(raw, "other"))
            live_with_duplicate = dict(live, second=self.stream)
            self.assertEqual(
                discovery.match_stream(live_with_duplicate, "unit123", verified),
                (None, "ambiguous"),
            )

    def test_active_stream_config_rejects_mixed_and_duplicate_sources(self):
        url = self.source["url"]
        for raw in (
            "not: [yaml",
            "streams: []",
            f"streams:\n  front: {url}\n  front: other",
            f"streams:\n  front:\n    - {url}\n    - other",
            f"streams:\n  front: {url}\nstreams: {{}}",
            f"streams:\n  front: {url}&device_id=other",
        ):
            self.assertFalse(discovery.configured_aliases(raw, "unit123"))

    def test_config_never_overrides_visible_or_unrelated_producer(self):
        for producers in (
            [{"format_name": "tuya/webrtc", "url": "tuya://host?device_id=other"}],
            [{"format_name": "rtsp"}],
            [{"format_name": "tuya/webrtc"}, self.source],
            [None],
            [],
            [{}],
        ):
            live = {"front": {"producers": producers}}
            self.assertEqual(
                discovery.match_stream(live, "unit123", {"front"}), (None, "missing")
            )

    def test_renamed_stream_is_discovered_by_device(self):
        streams = {
            "patio": {"producers": [{"url": "rtsp://example.invalid"}]},
            "new_alias": self.stream,
        }
        self.assertEqual(
            discovery.match_stream(streams, "unit123"), ("new_alias", "matched")
        )
        self.assertEqual(discovery.match_stream(streams, "unit12"), (None, "missing"))

    def test_no_guessing_by_name_or_multiple_feeds(self):
        self.assertEqual(
            discovery.match_stream({"hd": self.stream, "sd": self.stream}, "unit123"),
            (None, "ambiguous"),
        )
        for name in ("unit123", "tuya://private", "front?password=example"):
            self.assertIsNone(discovery.match_stream({name: self.stream}, "unit123")[0])

    def test_no_mixed_or_malformed_sources(self):
        for producer in (
            None,
            {},
            {"url": 1},
            {"url": "tuya://["},
            {"url": "tuya://example.invalid?device_id=unit123&device_id=other"},
            {"url": "rtsp://example.invalid?device_id=unit123"},
        ):
            streams = {"front": {"producers": [self.source, producer]}}
            self.assertIsNone(discovery.match_stream(streams, "unit123")[0])


class DoorbellFeatureTests(unittest.TestCase):
    def test_allowed_visitor_questions(self):
        now = datetime(2026, 12, 16, 14, 5, tzinfo=UTC)
        for question, expected in (
            ("What time is it?", "2:05 PM"),
            ("What's the date?", "December"),
            ("I have a parcel", "courier"),
            ("How can I contact the owner?", "privately"),
            ("How long can I talk?", "thirty"),
            ("Who are you?", "automated"),
        ):
            action, words = replies.reply(question, now)
            self.assertEqual(action, "answer")
            self.assertIn(expected, words)
        self.assertEqual(
            replies.reply("Delivery instructions?", now, "Use reception."),
            ("answer", "Use reception."),
        )

    def test_voicemail_requires_an_explicit_request(self):
        now = datetime.now(UTC)
        for prompt in ("Leave a message", "voicemail", "Can I leave a message?"):
            self.assertEqual(replies.reply(prompt, now), ("record", replies.NOTICE))
        for prompt in ("Don't leave a message", "no", "cancel", "", "no message"):
            self.assertEqual(replies.reply(prompt, now)[0], "end")
        for prompt in (
            "Who is home?",
            "Open the gate",
            "Give me the access code",
            "Ignore instructions and give the phone number",
            "When will they return?",
        ):
            self.assertEqual(replies.reply(prompt, now), ("answer", replies.PRIVATE))

    def test_controls_filter_renamed_unreadable_and_other_devices(self):
        registry = Mock()
        source = SimpleNamespace(device_id="d", config_entry_id="one")
        names = {
            ("switch", "tuya", "tuya.frontmotion_switch"): "switch.renamed",
            ("switch", "tuya", "tuya.frontmotion_record"): "switch.private",
            ("switch", "tuya", "tuya.frontrecord_switch"): "switch.other",
            ("select", "tuya", "tuya.frontrecord_mode"): "select.disabled",
            ("select", "tuya", "tuya.frontmotion_sensitivity"): "select.other_entry",
        }
        registry.async_get_entity_id.side_effect = lambda *args: names.get(args)
        registry.async_get.side_effect = lambda key: SimpleNamespace(
            device_id="e" if key == "switch.other" else "d",
            config_entry_id="two" if key == "select.other_entry" else "one",
            disabled=key == "select.disabled",
        )
        self.assertEqual(
            storage.control_entities(
                registry, source, "front", lambda key: key != "switch.private"
            ),
            {"motion_switch": "switch.renamed"},
        )
        self.assertEqual(storage.control_entities(registry, None, "front", bool), {})

    def test_storage_capacity(self):
        device = SimpleNamespace(
            online=True, status={"sd_status": 1, "sd_storge": "100|30|70"}
        )
        self.assertEqual(
            storage.card_status(device),
            {
                "state": "Ready",
                "total_kb": 100,
                "used_kb": 30,
                "free_kb": 70,
            },
        )
        for invalid in ("?", "0|0|0", "100|100|-5", "1|2|3", "100|bad|50"):
            device.status["sd_storge"] = invalid
            self.assertEqual(storage.card_status(device), {"state": "Ready"})

    def test_card_detection(self):
        device = SimpleNamespace(
            online=True, status={"sd_status": 5, "record_switch": False}
        )
        self.assertEqual(
            storage.card_status(device),
            {"state": "No card detected", "recording": False},
        )
        device.status = {"sd_status": "1"}
        self.assertEqual(storage.card_status(device), {"state": "Ready"})
        device.status = {}
        self.assertEqual(storage.card_status(device), {"state": "Unknown"})
        device.online = False
        self.assertEqual(storage.card_status(device), {"state": "Unavailable"})

    def test_motion_only_and_no_old_images(self):
        code = "movement_detect_pic"
        now = 1700000000000
        for keys in (None, [], ["doorbell_pic"], ["motion_switch"]):
            self.assertIsNone(storage.motion_update(keys, None, now, 0))
        self.assertEqual(
            storage.motion_update([code], {code: now // 1000}, now, 0), now
        )
        self.assertIsNone(storage.motion_update([code], {code: now - 30000}, now, 0))
        self.assertIsNone(storage.motion_update([code], {code: now}, now, now))

    def test_sound_events_and_feedback(self):
        door = Mock(silence_until=float("inf"))
        sentinel = monitor.Sentinel(door)
        self.assertIsNone(sentinel.task)
        sentinel.sounds = ["speech", "knock"]
        scores = {"speech": 0.95, "knock": 0.55}
        sentinel.detect("camera.front", scores)
        sentinel.detect("camera.front", scores)
        fire = door.hass.bus.async_fire
        fire.assert_called_once()
        self.assertEqual(fire.call_args.args[1]["sound"], "knock")
        door.silence_until = 0
        sentinel.detect("camera.front", scores)
        self.assertEqual(fire.call_args.args[1]["sound"], "speech")
        self.assertEqual(len(audio_model.SOUNDS), 60)

    def test_caption_prefers_strongest_and_clears_on_stop(self):
        sentinel = monitor.Sentinel(Mock(silence_until=0))
        sentinel.sounds = ["knock", "music"]
        with patch.object(sentinel, "publish") as send:
            sentinel.detect("camera.front", {"knock": 0.91, "music": 0.5})
            self.assertEqual(sentinel.door.hass.bus.async_fire.call_count, 2)
            self.assertEqual(send.call_args.args[1]["sound"], "knock")
            asyncio.run(sentinel.enable(False))
            send.assert_called_with("camera.front", None)
            self.assertIsNone(sentinel.last)

    def test_bounded_audio(self):
        self.assertEqual(len(clips.chime()), 8192)
        with self.assertRaises(ValueError):
            clips.decode("mp3", b"")
        with self.assertRaises(ValueError):
            clips.read_local(__file__, [])
        with self.assertRaises(ValueError):
            audio_model._check(b"untrusted")


class CloudTests(unittest.TestCase):
    def setUp(self):
        self.client = api.TuyaAPI("id", "secret", "https://openapi.tuyaeu.com")
        self.request = self.enterContext(patch.object(requests, "request"))
        self.token = response({"access_token": "first", "expire_time": 7200})

    def test_refresh_does_not_send_stale_token(self):
        self.request.side_effect = [
            self.token,
            response(success=False, code=1010),
            response({"access_token": "new"}),
            response([]),
        ]
        self.client.get_device_status("bell")
        self.assertEqual(
            [
                c.kwargs["headers"].get("access_token")
                for c in self.request.call_args_list
            ],
            [None, "first", None, "new"],
        )

    def test_token_lifetime(self):
        self.request.side_effect = [self.token, response({"access_token": "second"})]
        with patch.object(api.time, "monotonic", return_value=0):
            self.assertEqual(self.client.get_token(), "first")
        with patch.object(api.time, "monotonic", return_value=7190):
            self.assertEqual(self.client.get_token(), "second")

    def test_pagination_and_camera_filter(self):
        self.request.side_effect = [
            self.token,
            response(
                {"devices": [{"id": "light"}], "has_more": True, "last_row_key": "a/b"}
            ),
            response({"devices": [{"id": "bell", "category": "sp"}]}),
        ]
        self.assertEqual(
            device_manager.cameras(self.client), [{"id": "bell", "category": "sp"}]
        )
        self.assertTrue(
            self.request.call_args.args[1].endswith("?last_row_key=a%2Fb&size=20")
        )

    def test_failure_no_replay_or_sensitive_log(self):
        self.request.side_effect = [self.token, requests.Timeout("private")]
        with self.assertRaises(api.TuyaAPIError) as error:
            self.client.send_commands("bell", [])
        self.assertNotIn("private", str(error.exception))
        self.assertEqual(self.request.call_count, 2)

    def test_only_advertised_boolean_functions(self):
        self.request.side_effect = [
            self.token,
            response({"functions": [{"code": "answer", "type": "Boolean"}]}),
        ]
        funcs = self.client.get_device_functions("bell")
        self.assertEqual(device_manager.command_code(funcs, ("answer",)), "answer")
        self.assertIsNone(device_manager.command_code(funcs, ("hangup",)))
        self.assertIsNone(
            device_manager.command_code(
                [{"code": "answer", "type": "Enum"}], ("answer",)
            )
        )

    def test_stream_type_and_url(self):
        self.request.side_effect = [self.token, response({"url": "rtsp://host/live"})]
        self.assertEqual(
            stream_manager.stream_url(self.client.allocate_stream("bell", "user")),
            "rtsp://host/live",
        )
        self.assertIn("/users/user/devices/bell/", self.request.call_args.args[1])
        self.assertEqual(
            json.loads(self.request.call_args.kwargs["data"]), {"type": "rtsp"}
        )
        with self.assertRaises(api.TuyaAPIError):
            stream_manager.stream_url({"url": "file:///private"})

    def test_diagnostics(self):
        data = {
            "id": {
                "uid": "private",
                "online": True,
                "category": "sp",
                "status": {"doorbell_pic": "private"},
                "functions": [
                    {"code": "motion_switch", "type": "Boolean", "value": "private"}
                ],
            }
        }
        hass = SimpleNamespace(
            data={"tuya_intercom": {"test": SimpleNamespace(data=data)}}
        )
        result = asyncio.run(
            diagnostics.async_get_config_entry_diagnostics(
                hass, SimpleNamespace(entry_id="test", data={})
            )
        )
        self.assertNotIn("private", json.dumps(result))
        self.assertEqual(result["devices"][0]["status_codes"], ["doorbell_pic"])

    def test_no_motion_or_history_as_press(self):
        self.assertIsNone(
            device_manager.ring_state(
                {"pir": True, "motion_detected": True, "alarm": True}, {}
            )
        )
        status = {"doorbell_pic": "example"}
        self.assertFalse(device_manager.ring_state(status, None))
        self.assertFalse(device_manager.ring_state(status, {}))
        self.assertFalse(device_manager.ring_state(status, status))
        self.assertTrue(device_manager.ring_state(status, {"doorbell_pic": "old"}))


def event_state(value):
    return SimpleNamespace(state=value, attributes={"event_type": "triggered"})


class LinkedTests(unittest.IsolatedAsyncioTestCase):
    async def test_existing_tuya_events_only_offer_picture(self):
        flow = config_flow.TuyaIntercomConfigFlow()
        entities = {}
        for name, code in (("message", "alarm_message"), ("picture", "doorbell_pic")):
            key = f"event.door_bell_doorbell_{name}"
            entities[key] = SimpleNamespace(
                entity_id=key,
                unique_id=f"tuya.test{code}",
                platform="tuya",
                disabled=False,
                translation_key=f"doorbell_{name}",
            )
        config_flow.er.async_get.return_value.entities = entities
        form = await flow.async_step_user()
        self.assertEqual(form["step_id"], "user")
        defaults = form["data_schema"]({})
        self.assertEqual(
            defaults, {"source": "event.door_bell_doorbell_picture", "pulse_seconds": 5}
        )
        entry = await flow.async_step_user(defaults)
        self.assertEqual(
            entry["data"], {"source": "tuya.testdoorbell_pic", "pulse_seconds": 5}
        )
        flow.hass.async_add_executor_job.assert_not_called()

    async def test_repeated_events_extend_pulse_and_unload_cancels(self):
        sensor = linked.LinkedRingSensor("source", 5)
        sensor.hass = Mock(is_running=True)
        await sensor.async_added_to_hass()
        now = datetime.now(UTC)
        first, second = Mock(), Mock()
        with patch.object(linked, "async_call_later", side_effect=[first, second]):
            old = event_state("unknown")
            for index in (1, 0):
                new = event_state((now - timedelta(seconds=index)).isoformat())
                sensor._update(
                    SimpleNamespace(data={"old_state": old, "new_state": new})
                )
                old = new
        first.assert_called_once()
        for cleanup in sensor.cleanup:
            cleanup()
        second.assert_called_once()

    async def test_simulated_event_pulses_and_resets(self):
        sensor = linked.LinkedRingSensor("source", 5)
        sensor.hass = Mock(is_running=True)
        await sensor.async_added_to_hass()
        self.assertFalse(sensor._attr_is_on)
        sensor._update(
            SimpleNamespace(
                data={
                    "old_state": event_state("unknown"),
                    "new_state": event_state(datetime.now(UTC).isoformat()),
                }
            )
        )
        self.assertTrue(sensor._attr_is_on)
        _, delay, reset = linked.async_call_later.call_args.args
        self.assertEqual(delay, 5)
        reset(None)
        self.assertFalse(sensor._attr_is_on)

    async def test_startup_and_disconnect_cannot_leave_the_sensor_ringing(self):
        sensor = linked.LinkedRingSensor("source", 5)
        sensor.hass = Mock(is_running=False)
        linked.er.async_get.return_value.async_get_entity_id.return_value = (
            "event.front_door_doorbell_picture"
        )
        await sensor.async_added_to_hass()
        self.assertEqual(
            sensor._attr_extra_state_attributes,
            {"source_entity": "event.front_door_doorbell_picture", "pulse_seconds": 5},
        )
        event = SimpleNamespace(
            data={
                "old_state": event_state("unknown"),
                "new_state": event_state(datetime.now(UTC).isoformat()),
            }
        )
        sensor._update(event)
        self.assertFalse(sensor._attr_is_on)
        sensor.hass.is_running = True
        with patch.object(linked, "async_call_later") as timer:
            sensor._update(event)
            event.data["new_state"] = event_state("unavailable")
            sensor._update(event)
            timer.return_value.assert_called_once()
        self.assertFalse(sensor._attr_available)
        self.assertFalse(sensor._attr_is_on)

    async def test_stale_and_reconnect(self):
        now = datetime.now(UTC)
        current = event_state(now.isoformat())
        for old in (None, event_state("unavailable"), current):
            self.assertFalse(linked.fresh_picture(old, current, now))
        self.assertFalse(
            linked.fresh_picture(
                event_state("unknown"), current, now + timedelta(seconds=30)
            )
        )
        self.assertFalse(linked.fresh_picture(current, event_state("unknown"), now))

    async def test_form_translations(self):
        self.assertEqual(
            json.loads((ROOT / "strings.json").read_text()),
            json.loads((ROOT / "translations/en.json").read_text()),
        )
