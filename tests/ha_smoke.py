"""Exercise the linked sensor with a real HA event bus and a synthetic Tuya source."""

import asyncio
from datetime import UTC, datetime
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.tuya_intercom import (
    answer,
    binary_sensor,
    button,
    camera,
    config_flow,
    diagnostics,
    direct_audio,
    door,
    incoming,
    media_player,
    monitor,
    popup,
    recordings,
    sd_access,
)
from custom_components.tuya_intercom.linked import LinkedRingSensor


async def check_audio(hass):
    """Exercise the real FFmpeg pipe with a generated, fragmented audio MP4."""
    import numpy as np

    source = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=480:sample_rate=8000:duration=2",
        "-c:a",
        "aac",
        "-movflags",
        "empty_moov+frag_keyframe+default_base_moof",
        "-f",
        "mp4",
        "pipe:1",
        stdout=asyncio.subprocess.PIPE,
    )
    data, _ = await source.communicate()
    assert source.returncode == 0 and data

    async def chunks(size):
        for start in range(0, len(data), size):
            yield data[start : start + size]

    response = SimpleNamespace(status=200, content=SimpleNamespace(iter_chunked=chunks))
    session = Mock()
    session.get.return_value = AsyncMock(**{"__aenter__.return_value": response})
    linked = SimpleNamespace(
        hass=hass,
        camera="camera.test",
        source="event.test",
        device_id="sample",
        video=SimpleNamespace(sd_cache=None),
        entry=SimpleNamespace(data={}),
        silence_until=0,
    )
    sentinel = monitor.Sentinel(linked)
    sentinel.sounds = ["knock"]
    model = SimpleNamespace(np=np, classify=Mock(return_value={"knock": 0.8}))
    with (
        patch.object(monitor, "bridge_server", return_value="http://example.invalid/"),
        patch.object(monitor, "discover", return_value=("front", None)) as discover,
        patch.object(monitor, "async_get_clientsession", return_value=session),
        patch.object(
            monitor.camera, "async_get_stream_source", return_value=None
        ) as native,
    ):
        try:
            await sentinel.listen(model)
        except ValueError:
            # Finite fixture ends, so the native fallback gets a turn.
            pass
        assert sentinel.last and sentinel.last["sound"] == "knock"
        assert model.classify.call_args.args[0].shape == (monitor.WINDOW,)
        assert np.any(model.classify.call_args.args[0])
        assert session.get.call_args.kwargs["params"]["src"] == "front"
        assert session.get.call_args.kwargs["allow_redirects"] is False
        native.assert_awaited_once_with(hass, "camera.test")
        discover.return_value = (None, "ambiguous")
        native.return_value = "rtsp://example.invalid/test"
        with patch.object(sentinel, "decode") as decode:
            await sentinel.listen(model)
            decode.assert_awaited_once_with(
                model, "camera.test", url=native.return_value
            )
        session.get.assert_called_once()


async def check_incoming(hass):
    """Exercise the alternate live decoders offline, with real encoded sine waves."""
    import numpy as np

    def check_direct():
        decoder = direct_audio.Decoder()
        frame = SimpleNamespace(
            codec_info=SimpleNamespace(codec=133, sample_rate=8000, channels=1),
            payload=bytes([0x90, 0x10]) * 80,
        )
        pcm = b"".join(decoder.decode(frame))
        assert len(pcm) > 300 and any(pcm)

    await hass.async_add_executor_job(check_direct)

    for protocol, container in (("flv", "flv"), ("hls", "mpegts")):
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=480:sample_rate=16000:duration=2",
            "-c:a",
            "aac",
            "-f",
            container,
            "pipe:1",
            stdout=asyncio.subprocess.PIPE,
        )
        encoded, _ = await proc.communicate()
        assert proc.returncode == 0 and encoded

        def get(url, encoded=encoded, **kwargs):
            assert not kwargs["allow_redirects"]

            async def chunks(size):
                if url.endswith("m3u8"):
                    yield b"#EXTM3U\n#EXTINF:2\nsegment.ts\n"
                else:
                    for start in range(0, len(encoded), size):
                        yield encoded[start : start + size]

            response = SimpleNamespace(
                status=200, content=SimpleNamespace(iter_chunked=chunks)
            )
            return AsyncMock(**{"__aenter__.return_value": response})

        with patch.object(
            incoming, "async_get_clientsession", return_value=SimpleNamespace(get=get)
        ):
            url = "https://example.invalid/" + (
                "live.m3u8" if protocol == "hls" else "live.flv"
            )
            async with asyncio.timeout(8):
                async with incoming.decode(hass, protocol, url) as reader:
                    pcm = await reader.readexactly(16000)
                    assert np.max(np.frombuffer(pcm, dtype="<i2")) > 1000


async def check_video(hass):
    """Finalize a real generated fragmented recording with and without camera audio."""
    source = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-nostdin",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=duration=2:size=320x180:rate=12",
        "-c:v",
        "mpeg4",
        "-movflags",
        "empty_moov+frag_keyframe+default_base_moof",
        "-f",
        "mp4",
        "pipe:1",
        stdout=asyncio.subprocess.PIPE,
    )
    video, _ = await source.communicate()
    assert source.returncode == 0 and video
    with TemporaryDirectory() as tmp:
        from pathlib import Path

        root = Path(tmp)
        for n, pcm in enumerate((b"", b"\x00\x10" * 32000)):
            key = "1797451000-0123456789abcde" + str(n)
            items = await hass.async_add_executor_job(
                recordings.save, root, key, video, pcm
            )
            assert len(items) == n + 1
            part = await hass.async_add_executor_job(recordings.read_part, root, key, 0)
            assert part[4:8] == b"ftyp" and (b"mp4a" in part) == bool(pcm)
        converted = await hass.async_add_executor_job(
            sd_access.browser_clip, root / (key + ".mp4")
        )
        assert converted[4:8] == b"ftyp" and b"mp4a" in converted


async def check_audio_renewal(hass, linked):
    """Keep the original audio worker alive only for its owning dashboard."""
    host = Mock(
        data=hass.data, async_create_background_task=hass.async_create_background_task
    )
    client = Mock(subscriptions={})
    client.user.is_admin = True
    client.user.permissions.check_entity.return_value = True
    started = asyncio.Event()

    async def stream(hass, data, device, allowed, send):
        assert allowed()
        started.set()
        await asyncio.Event().wait()

    with (
        patch.object(linked, "resolve", return_value=True),
        patch.object(linked, "device_id", "test"),
        patch.object(linked, "next_audio", 0),
        patch.object(linked.video, "sd_cache", {"device_local_keys": {"test": "fake"}}),
        patch.object(door, "linked_device_id", return_value="test"),
        patch.object(direct_audio, "relay", side_effect=stream) as relay,
        patch.object(door, "AUDIO_IDLE_SECONDS", 0.2),
    ):
        msg = {"camera": "camera.front", "direct": True, "id": 12, "renewable": True}
        door.listen(host, client, msg)
        worker = linked.audio_task
        await asyncio.wait_for(started.wait(), 1)
        renew = linked.renew_audio
        assert not renew(Mock(), 12) and not renew(client, 13)
        client.user.is_admin = False
        assert not renew(client, 12)
        client.user.is_admin = True
        with patch.object(door, "AUDIO_IDLE_SECONDS", 2):
            assert renew(client, 12)
        await asyncio.sleep(0.25)
        assert worker is linked.audio_task and not worker.done()
        relay.assert_awaited_once()
        # A second extension still has a finite deadline. No activity means exit.
        assert renew(client, 12)
        await asyncio.wait_for(worker, 1)
        assert not linked.audio_task and not linked.renew_audio
        assert not renew(client, 12)
        assert client.send_message.call_args.args[0]["event"]["state"] == "ended"
        linked.next_audio = 0
        started.clear()
        door.listen(host, client, {**msg, "id": 13})
        await asyncio.wait_for(started.wait(), 1)
        worker = linked.audio_task
        client.subscriptions.pop(13)()
        assert not linked.renew_audio(client, 13)
        await asyncio.gather(worker, return_exceptions=True)
        assert not linked.audio_task and not linked.renew_audio


async def check_attendant(hass):
    """Exercise speech adapters, pickup, notice, private storage and deletion offline."""
    # Route already decoded PCM to the existing sender and never publish a clip.
    target = ("http://example.invalid/", "front")
    peer = AsyncMock()
    output = SimpleNamespace(
        hass=hass,
        entity_id=None,
        playing=None,
        target=None,
        door=SimpleNamespace(talk_until=0, cast_until=0, sentinel=AsyncMock()),
        volume_level=0.4,
        async_write_ha_state=Mock(),
        resolve=AsyncMock(return_value=target),
        load=AsyncMock(return_value=b"\xe8\x03" * 160),
    )
    await media_player.DoorSpeaker.async_play_media(
        output,
        "music",
        "test",
        via_talk=True,
        talk_peer=peer,
        expected_target=target,
        require_delivery=True,
    )
    peer.play.assert_awaited_once()
    output.door.sentinel.yield_to.assert_awaited_once_with("Speaker")
    assert peer.play.call_args.args[0] == b"\x90\x01" * 160
    assert output.playing is None and output.target is None
    with patch.object(media_player, "talk_link") as connect:
        connect.return_value.__aenter__.return_value = peer
        await media_player.DoorSpeaker.async_play_media(
            output,
            "music",
            "test",
            via_talk=True,
            expected_target=target,
            require_delivery=True,
            voice_volume=0.65,
        )
        assert peer.play.call_args.args[0] == b"\x8a\x02" * 160 + bytes(64000)
        assert output.volume_level == 0.4
    speaker = AsyncMock()
    speaker.available = True
    speaker.playing = None
    speaker.volume_level = 0.4
    speaker.resolve.return_value = ("http://example.invalid", "demo")
    linked = SimpleNamespace(
        hass=hass,
        entry=SimpleNamespace(entry_id="demo"),
        camera="camera.front",
        source="event.front",
        talk_until=0,
        speaker=speaker,
        phone=Mock(),
    )
    service = answer.Attendant(linked)
    service.store = AsyncMock()
    service.store.async_load.return_value = None
    await service.setup()
    service.ring("sensor", linked.source, linked.camera)
    assert service.task is None
    pipe = SimpleNamespace(
        id="test",
        name="Local",
        stt_engine="stt.local",
        tts_engine="tts.local",
        stt_language="en",
        tts_language="en_GB",
        tts_voice="test_voice",
    )
    with (
        patch.object(
            answer.assist_pipeline, "async_get_pipelines", return_value=[pipe]
        ),
        patch.object(er, "async_get") as registry,
        patch.object(
            answer.tts,
            "generate_media_source_id",
            return_value="media-source://tts/demo",
        ) as tts_id,
        patch.object(answer.stt, "async_get_speech_to_text_entity") as speech,
    ):
        registry.return_value.async_get.return_value = SimpleNamespace(
            platform="cloud", disabled=False
        )
        assert not answer.voices(hass)
        registry.return_value.async_get.return_value = SimpleNamespace(
            platform="wyoming", disabled=False
        )
        await service.configure("test", "")
        assert service.summary()["voice_percent"] == 65
        assert service.summary()["pickup_seconds"] == answer.WAIT == 18
        await service.set_voice_percent(72)
        saved = service.store.async_save.call_args.args[0]
        restored = answer.Attendant(linked)
        restored.store = AsyncMock()
        restored.store.async_load.return_value = saved
        await restored.setup()
        assert restored.voice_percent == 72 and restored.pipeline == "test"
        await restored.close()
        await service.set_voice_percent(65)
        service.ring("sensor", "event.other", linked.camera)
        assert service.task is None
        service.ring("sensor", linked.source, linked.camera)
        first = service.task
        service.ring("sensor", linked.source, linked.camera)
        assert first and service.task is first
        await asyncio.sleep(0)
        assert service.status == "Waiting for pickup" and not first.done()
        await service.interrupt()
        assert first.cancelled() and service.status == "Ready"
        speaker.async_play_media.assert_not_awaited()
        await service.test_voice("test")
        speaker.async_play_media.assert_awaited_once()
        assert speaker.async_play_media.call_args.kwargs["via_talk"]
        assert speaker.async_play_media.call_args.kwargs["voice_volume"] == 0.65
        linked.device_id = "door"
        linked.video = SimpleNamespace(
            sd_cache={"device_local_keys": {"door": "test"}}, closed=False
        )
        linked.audio_task = None
        linked.sd_blocker = Mock(return_value=None)
        peer = AsyncMock()

        async def relay(h, data, device, allowed, status, *, on_pcm):
            assert allowed() and device == "door"
            on_pcm(bytes(2560))
            await asyncio.Event().wait()

        async def greet():
            assert linked.direct_audio
            await service.say("test")
            assert speaker.async_play_media.call_args.kwargs["talk_peer"] is peer

        with (
            patch.object(answer, "WAIT", 0),
            patch.object(answer, "talk_link") as link,
            patch.object(answer, "RETURN_WAIT", 0.01),
            patch.object(direct_audio, "relay", side_effect=relay),
            patch.object(service, "conversation", side_effect=greet) as conversation,
        ):
            link.return_value.__aenter__.return_value = peer
            # Exercise a full unanswered ring without a dashboard or a mic tap.
            service.ring("sensor", linked.source, linked.camera)
            await asyncio.wait_for(service.task, 3)
            link.assert_called_once_with(hass, speaker.resolve.return_value)
            conversation.assert_awaited_once()
            link.return_value.__aexit__.assert_awaited_once()
            assert service.status == "Ready" and service.peer is None
            assert not linked.direct_audio and linked.audio_task is None
        speaker.async_play_media.reset_mock()
        speaker.load.return_value = b"\x01\x02" * 8000
        assert (await service.browser_voice("test", "Hello")).startswith("UklG")
        assert tts_id.call_args.args[1] == "Hello"
        assert (await service.browser_voice(None, "", chime=True)).startswith("UklG")
        speaker.load.assert_awaited_with(media_player.TEST_SOUND)
        speaker.async_play_media.assert_not_awaited()
        assert not service.messages
        # A transient recognition failure may use the remaining visitor turn.
        # It must never turn question audio into a voicemail or mask pickup.
        service.target = speaker.resolve.return_value
        for failure in (TimeoutError, ConnectionError, answer.HomeAssistantError):
            with (
                patch.object(answer, "recognize", side_effect=[failure(), "Goodbye"]) as recognize,
                patch.object(service, "collect", side_effect=[b"first", b"fresh"]) as collect,
                patch.object(service, "say") as say,
            ):
                await service.conversation()
                assert recognize.await_args.args[-1] == b"fresh"
                assert collect.await_count == 2 and all(not c.kwargs for c in collect.await_args_list)
                assert say.await_count == 3 and "again" in say.await_args_list[1].args[0]
        for error in (TimeoutError, asyncio.CancelledError):
            with (
                patch.object(answer, "recognize", side_effect=error()),
                patch.object(service, "collect", return_value=b"first") as collect,
                patch.object(service, "say") as say,
            ):
                try:
                    await service.conversation()
                except error:
                    pass
                else:
                    raise AssertionError("Recognition failure or pickup was swallowed")
                expected = 2 if error is TimeoutError else 1
                assert collect.await_count == say.await_count == expected
        assert not service.messages
        linked.phone.voicemail.assert_not_called()
        tts_id.reset_mock()
        speech.return_value.async_process_audio_stream = AsyncMock(
            side_effect=[
                answer.stt.SpeechResult(text, answer.stt.SpeechResultState.SUCCESS)
                for text in ("What time is it?", "Leave a message")
            ]
        )
        with patch.object(
            service, "collect", side_effect=[b"aa", b"bb", b"\x01\x02" * 16000]
        ) as collect:
            await service.conversation()
            assert collect.call_args.kwargs == {"message": True}
        assert tts_id.call_args_list[2].args[1] == answer.NOTICE
        assert tts_id.call_args.kwargs["options"] == {"voice": "test_voice"}
        assert tts_id.call_args.kwargs["cache"] is False
        assert speaker.async_play_media.call_args.kwargs["require_delivery"]
        assert speaker.async_play_media.call_args.kwargs["voice_volume"] == 0.65
        assert len(service.messages) == 1 and service.messages[0]["wav"].startswith(
            "UklG"
        )
        assert "wav" not in service.summary()["messages"][0]
        linked.phone.voicemail.assert_called_once_with(
            service.summary()["messages"][0]["ref"]
        )
        await service.delete(service.messages[0]["time"])
        assert not service.messages
        speech.return_value.async_process_audio_stream.return_value = (
            answer.stt.SpeechResult("message", answer.stt.SpeechResultState.SUCCESS)
        )
        speech.return_value.async_process_audio_stream.side_effect = None
        speaker.async_play_media.side_effect = [None, ValueError()]
        with patch.object(service, "collect", return_value=b"aa") as capture:
            try:
                await service.conversation()
            except ValueError:
                pass
            else:
                raise AssertionError("Failed recording notice ignored")
            capture.assert_awaited_once_with()
        linked.phone.voicemail.assert_called_once()
        assert not service.messages
    await service.close()


async def main():
    assert all((binary_sensor, button, camera, config_flow, diagnostics))
    with TemporaryDirectory() as tmp:
        hass = HomeAssistant(tmp)
        hass.state = CoreState.running
        await check_audio(hass)
        await check_incoming(hass)
        await check_video(hass)
        flow = config_flow.TuyaIntercomConfigFlow()
        flow.hass = hass
        flow._auth = Mock()
        flow._qr = "synthetic"
        qr = await flow.async_step_sd_scan()
        assert qr["step_id"] == "sd_scan"
        flow.async_remove()
        await check_attendant(hass)
        source = "event.front_door_doorbell_picture"
        hass.states.async_set(source, "unknown")
        sensor = LinkedRingSensor("tuya.testdoorbell_pic", 1, popup.async_show_camera)
        sensor.hass = hass
        sensor.entity_id = "binary_sensor.test_ring"
        transitions = []
        viewers = []
        for denied in (None, "camera.front", sensor.entity_id, source):
            conn = Mock(subscriptions={})
            conn.user.permissions.check_entity.side_effect = (
                lambda entity, policy, denied=denied: entity != denied
            )
            popup.subscribe(hass, conn, {"id": 1, "type": "tuya_intercom/subscribe"})
            conn.send_result.assert_called_once_with(1)
            viewers.append(conn)
        front = SimpleNamespace(
            platform="tuya", entity_id="camera.front", disabled=False
        )

        def record_state():
            transitions.append((sensor.available, sensor.is_on))

        with (
            patch.object(er, "async_get") as registry,
            patch.object(er, "async_entries_for_device") as entries,
            patch.object(sensor, "async_write_ha_state", side_effect=record_state),
        ):
            registry.return_value.async_get_entity_id.return_value = source
            registry.return_value.async_get.return_value = SimpleNamespace(
                platform="tuya", device_id="test", config_entry_id="test"
            )
            entries.return_value = [front, front]
            assert popup.paired_camera(registry.return_value, source) is None
            entries.return_value = [front]
            entry = SimpleNamespace(
                data={"source": "tuya.testdoorbell_pic"},
                entry_id="demo",
                async_on_unload=Mock(),
            )
            linked = door.Door(hass, entry)
            assert linked.sd_blocker() is None
            worker = asyncio.create_task(asyncio.sleep(60))
            try:
                linked.call_check.task = worker
                linked.call_check.native = True
                assert linked.sd_blocker() == "sd_call_check"
                linked.call_check.native = False
                assert linked.sd_blocker() is None
                linked.video.task = worker
                linked.video.stop = asyncio.Event()
                assert linked.sd_blocker() == "sd_clip_active"
                linked.video.stop.set()
                assert linked.sd_blocker() == "sd_clip_saving"
                linked.video.task = None
                linked.video.sd_pending = worker
                assert linked.sd_blocker() == "sd_read_active"
                linked.video.cancel.set()
                assert linked.sd_blocker() == "sd_read_closing"
                linked.video.cancel.clear()
                linked.video.sd_pending = None
                linked.audio_task = worker
                linked.direct_audio = True
                assert linked.sd_blocker() == "sd_audio_active"
                worker.cancel()
                assert linked.sd_blocker() == "sd_audio_closing"
            finally:
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)
            assert linked.sd_blocker() is None
            linked.audio_task = linked.call_check.task = None
            linked.direct_audio = False
            progress = sd_access.PlaybackProgress()
            owner = object()
            linked.video.sd_progress = (owner, progress)
            query = {"action": "sd_progress"}
            assert await linked.video.handle(object(), query, None) == {}
            assert await linked.video.handle(owner, query, None) == progress.snapshot
            linked.video.sd_progress = None
            linked.phone.store = AsyncMock()
            linked.phone.store.async_load.return_value = None
            assert linked.phone.summary()["status"] == "Off"

            async def phone_alert(call):
                pass

            hass.services.async_register("notify", "mobile_app_demo", phone_alert)
            assert "mobile_app_demo" in linked.phone.choices()
            hass.services.async_remove("notify", "mobile_app_demo")
            hass.data[door.DOMAIN] = {entry.entry_id: linked}
            with patch.object(linked, "resolve") as resolve:
                for denied in (viewers[1], viewers[3]):
                    door.listen(hass, denied, {"camera": "camera.front", "id": 10})
                    denied.send_error.assert_called_once()
                resolve.assert_not_called()
            await check_audio_renewal(hass, linked)
            linked.on_update(["doorbell_pic"])
            assert not linked.last_stamp
            linked.on_update(["movement_detect_pic"])
            assert linked.last_stamp and not linked.capture_task
            linked.capture = True
            linked.gallery = AsyncMock()
            linked.attendant.store = AsyncMock()
            linked.attendant.store.async_load.return_value = None
            linked.saved = [{"time": i} for i in range(20)]
            with patch.object(
                door.camera,
                "async_get_image",
                return_value=SimpleNamespace(content=b"\xff\xd8test"),
            ):
                await linked.snapshot()
            assert len(linked.saved) == 20 and "jpeg" in linked.saved[0]
            linked.gallery.async_save.assert_awaited_once()
            linked.capture = False
            linked.device_id = "front"
            with patch.object(
                door, "stream_snapshot", return_value=b"\xff\xd8frame"
            ) as frame:
                await linked.snapshot(manual=True)
                frame.assert_awaited_once_with(hass, "front")
            assert linked.photo_status == "Photo saved"
            linked.gallery.async_save.assert_awaited_with(
                {"images": linked.saved, "capture": False}
            )
            linked.gallery.async_load.return_value = {"capture": True, "images": []}
            with patch.object(linked, "resolve") as resolve:
                await linked.setup()
                resolve.assert_called_once()
            assert linked.capture and not linked.saved
            linked.device_id = None
            speaker = media_player.DoorSpeaker(linked)
            speaker.hass = hass
            data = await speaker.load(media_player.TEST_SOUND)
            framed = media_player.speaker_pcm(data)
            assert framed == bytes(16000) + data + bytes(64000)
            wav = media_player.clip_wave(data, 0.5)
            assert wav.startswith(b"RIFF")
            hass.data[media_player.CLIPS] = {"demo": wav}
            request = SimpleNamespace(app={media_player.KEY_HASS: hass})
            response = await media_player.ClipView().get(request, "demo")
            assert (
                response.body == wav and response.headers["Cache-Control"] == "no-store"
            )
            del hass.data[media_player.CLIPS]
            try:
                await media_player.ClipView().get(request, "demo")
            except media_player.web.HTTPNotFound:
                pass
            else:
                raise AssertionError("Expired clip remained accessible")
            try:
                await speaker.load("https://example.invalid/clip.mp3")
            except ValueError:
                pass
            else:
                raise AssertionError("Remote media accepted")
            with patch.object(popup.dr, "async_get") as devices:
                test_hass = Mock()
                test_hass.config_entries.async_entries.return_value = [
                    SimpleNamespace(
                        data={"source": "test"}, state=SimpleNamespace(value="loaded")
                    )
                ]
                devices.return_value.async_get.return_value = SimpleNamespace(
                    identifiers={("tuya", "sample")}
                )
                assert popup.linked_device_id(test_hass, "camera.front") == "sample"
                assert popup.linked_device_id(test_hass, "camera.other") is None
            assert await popup.discover(hass, "sample") == (None, "no_bridge")
            status = {}
            dormant = {
                "front": {
                    "producers": [{"url": "tuya://example.invalid?device_id=sample"}]
                }
            }
            popup.matched_status(dormant, "sample", (), status)
            assert status == {"state": "closed", "viewers": 0}
            dormant["front"]["consumers"] = [{"private": "hidden"}]
            popup.matched_status(dormant, "sample", (), status)
            assert status == {"state": "active", "viewers": 1}
            status.clear()
            popup.matched_status(dormant, "other", (), status)
            assert not status

            sender = {"id": 123, "codec": {"codec_type": "audio"}}
            producer = {"format_name": "tuya/webrtc", "senders": [sender]}
            assert popup.speaker_packets([producer]) == 0
            sender["packets"] = 23
            assert popup.speaker_packets([producer]) == 23
            assert popup.speaker_packets([producer, producer]) is None
            assert popup.speaker_packets([dict(producer, format_name="rtsp")]) is None
            assert (
                popup.speaker_packets([dict(producer, senders=[sender, sender])])
                is None
            )
            sender["packets"] = "hidden"
            assert popup.speaker_packets([producer]) is None

            # Re-check a playing Tuya alias when the live producer hides its URL.
            async def chunks(_size):
                yield b"streams:\n  front:\n    - tuya://example.invalid?device_id=sample\n"

            session = Mock()
            streams = AsyncMock(status=200)
            streams.json.return_value = {
                "front": {"producers": [{"format_name": "tuya/webrtc"}]}
            }
            config = Mock(status=200)
            config.content.iter_chunked = chunks
            session.get.side_effect = [
                AsyncMock(**{"__aenter__.return_value": response})
                for response in (streams, config)
            ]
            with (
                patch.object(
                    popup, "bridge_server", return_value="http://example.invalid/"
                ),
                patch.object(popup, "async_get_clientsession", return_value=session),
            ):
                assert await popup.discover(hass, "sample", status=status) == (
                    "front",
                    "matched",
                )
                assert status == {"state": "active", "viewers": 0}
                assert session.get.call_count == 2
                session.get.assert_called_with(
                    "http://example.invalid/api/config", allow_redirects=False
                )
            linked.sentinel.reader = asyncio.create_task(asyncio.sleep(60))
            await sensor.async_added_to_hass()
            assert sensor.available and not sensor.is_on
            hass.states.async_set(
                source, datetime.now(UTC).isoformat(), {"event_type": "triggered"}
            )
            await hass.async_block_till_done()
            assert transitions[-1] == (True, True), transitions
            await asyncio.wait({linked.sentinel.reader}, timeout=1)
            assert linked.sentinel.reader.cancelled()
            assert linked.sentinel.busy() == "Incoming call"
            linked.sentinel.reader = None
            message = viewers[0].send_message.call_args.args[0]
            assert message["event"] == {
                "camera": "camera.front",
                "sensor": sensor.entity_id,
            }
            await asyncio.sleep(1.25)
            assert transitions[-1] == (True, False), transitions
            hass.states.async_set(source, "unavailable")
            await hass.async_block_till_done()
            assert transitions[-1] == (False, False), transitions
            hass.states.async_set(
                source, datetime.now(UTC).isoformat(), {"event_type": "triggered"}
            )
            await hass.async_block_till_done()
            assert transitions[-1] == (True, False), transitions
            print("Home Assistant ring sensor transitions:", transitions)
            viewers[0].send_message.assert_called_once()
            for viewer in viewers:
                popup.subscribe(hass, viewer, {"id": 3, "calls": True})
            assert linked.latest_ring
            token = linked.latest_ring[3]
            linked.talk_owner = viewers[0]
            linked.talk_until = float("inf")
            assert not linked.pickup(viewers[1], token)
            assert not linked.pickup(viewers[0], "old")
            assert linked.pickup(viewers[0], token)
            assert not linked.pickup(viewers[0], token)
            await hass.async_block_till_done()
            picked = viewers[0].send_message.call_args.args[0]
            assert (
                picked["id"] == 3
                and picked["event"]["picked_up"]
                and picked["event"]["ring"] == token
            )
            for viewer in viewers:
                viewer.subscriptions[3]()
            for viewer in viewers[1:]:
                viewer.send_message.assert_not_called()
            for index, viewer in enumerate(viewers):
                viewer.user.is_admin = index != 2
                popup.subscribe(
                    hass,
                    viewer,
                    {
                        "id": 2,
                        "type": "tuya_intercom/subscribe",
                        "audio": True,
                        "levels": True,
                    },
                )
            sound = {
                "camera": "camera.front",
                "sound": "knock",
                "confidence": 0.8,
                "time": 123,
            }
            linked.sentinel.publish("camera.front", sound)
            await hass.async_block_till_done()
            for index, viewer in enumerate(viewers):
                if index in (0, 2):
                    packet = viewer.send_message.call_args.args[0]
                    assert packet["id"] == 2 and packet["event"] == {
                        "camera": "camera.front",
                        "detection": sound,
                    }
                else:
                    viewer.send_message.assert_not_called()
                viewer.send_message.reset_mock()
            popup.async_dispatcher_send(
                hass, popup.SOUND_SIGNAL + "_levels", source, "camera.front", [42] * 8
            )
            await hass.async_block_till_done()
            assert (
                viewers[0].send_message.call_args.args[0]["event"]["levels"] == [42] * 8
            )
            for viewer in viewers[1:]:
                viewer.send_message.assert_not_called()
            for viewer in viewers:
                viewer.subscriptions[2]()
                viewer.subscriptions[1]()


if __name__ == "__main__":
    asyncio.run(main())
