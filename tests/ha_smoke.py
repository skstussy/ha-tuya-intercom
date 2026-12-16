"""Exercise the linked sensor with a real HA event bus and a synthetic Tuya source."""

import asyncio
from datetime import UTC, datetime
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.tuya_intercom import (
    binary_sensor,
    button,
    camera,
    config_flow,
    diagnostics,
    door,
    media_player,
    popup,
)
from custom_components.tuya_intercom.linked import LinkedRingSensor


async def main():
    assert all((binary_sensor, button, camera, config_flow, diagnostics))
    with TemporaryDirectory() as tmp:
        hass = HomeAssistant(tmp)
        hass.state = CoreState.running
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
                platform="tuya", device_id="test"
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
            linked.capture = True
            linked.gallery = AsyncMock()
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
                assert await popup.discover(hass, "sample") == ("front", "matched")
                assert session.get.call_count == 2
                session.get.assert_called_with(
                    "http://example.invalid/api/config", allow_redirects=False
                )
            await sensor.async_added_to_hass()
            assert sensor.available and not sensor.is_on
            hass.states.async_set(
                source, datetime.now(UTC).isoformat(), {"event_type": "triggered"}
            )
            await hass.async_block_till_done()
            assert transitions[-1] == (True, True), transitions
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
            for viewer in viewers[1:]:
                viewer.send_message.assert_not_called()
            for viewer in viewers:
                viewer.subscriptions[1]()


if __name__ == "__main__":
    asyncio.run(main())
