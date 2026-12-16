# Intercom dashboard card

Update Tuya Intercom and refresh the dashboard. Add a **Manual** card using your camera entity.

```yaml
type: custom:tuya-intercom-card
entity: camera.front_door
```

**Live view** opens on this screen. Tap **Listen** for incoming audio and **Talk** for a compatible speaker connection. The linked event and camera must belong to the same device. See [live view and two-way talk](live-view.md) for stream discovery.

## Mobile app

A connected dashboard can display the same popup in the Home Assistant companion app. A sleeping or backgrounded phone may suspend the connection. Use a separate [mobile notification](https://companion.home-assistant.io/docs/notifications/notifications-basic/) to reach a locked phone. This example sends text only. Replace the sensor, phone action and dashboard path. Tapping it takes you to the dashboard where you can open **Live view**.

```yaml
alias: Doorbell alert on my phone
triggers:
  - trigger: state
    entity_id: binary_sensor.tuya_intercom_ring
    from: "off"
    to: "on"
actions:
  - action: notify.mobile_app_my_phone
    data:
      title: Front door
      message: Someone rang the doorbell
      data:
        url: "/lovelace/front-door"
        clickAction: "/lovelace/front-door"
```

## Storage and motion gallery

The card reads the Tuya device’s last reported storage and recording status. It has no format, erase or record command for the doorbell. **No card detected** corresponds to [Tuya storage status](https://developer.tuya.com/en/docs/iot-device-dev/tuyaos-package-ipc-device?id=Kcn1q62z79dla) 5. **Unavailable** or **Unknown** means Home Assistant cannot confirm card presence. After installing a card, check it in Tuya Smart and wait for the doorbell to reconnect and report **Ready**. A ready card and enabled recording are separate checks.

Tuya’s [SD playback interface](https://developer.tuya.com/en/docs/app-development/playback?id=Kceuhbunk1r9z) belongs to its camera SDK. The linked HA integration exposes no SD file list. Use Tuya Smart to view existing recordings.

To start a separate gallery, an administrator opens **Motion gallery → Save motion snapshots**. On a new Tuya `movement_detect_pic` report the integration requests a fresh camera image. The image can arrive after the motion. Capture is limited to one attempt per ten seconds. This requires an available camera, a working snapshot stream and motion reports. No SD card is required.

- **Older** and **Newer** browse the latest 20 JPEGs, up to 512 KiB each. The timestamp is the time HA acquired the image.
- Images stay in Home Assistant’s private storage across restarts. Users with camera and picture event access can see them. Protect backups that contain the gallery.
- **Stop saving** leaves existing images in place. **Clear gallery** deletes the HA copies after confirmation. Removing the linked entry removes its gallery. Capture defaults to off after restarting or reloading the integration.

## Speaker announcements

**Tuya Intercom Speaker** is a Home Assistant media player. It requires a matching direct Tuya source on the WebRTC Camera server, go2rtc with the [FFmpeg playback endpoint](https://github.com/AlexxIT/go2rtc/blob/master/internal/ffmpeg/api.go), FFmpeg and a compatible camera audio return channel. The server must reach Home Assistant’s internal URL. A matching source allows a test but cannot confirm audible output.

1. Start with low volume. **Test chime** sends a short sound to the physical doorbell. Have someone confirm they heard it.
2. To speak text, choose a TTS provider, type a message and select **Announce**. Use a local provider for local speech generation.
3. **Stop** interrupts playback. A live talk session takes priority. The player handles one clip at a time and rejects additional playback while busy.

Automations can also send local WAV, MP3, OGG or FLAC audio from My media. Input files are limited to 8 MiB and 45 seconds. A short-lived, signed link lets the configured go2rtc server read the converted clip. Arbitrary remote media URLs are rejected. Review media player permissions before enabling automations.

```yaml
action: media_player.play_media
target:
  entity_id: media_player.tuya_intercom_speaker
data:
  media_content_type: music
  media_content_id: media-source://media_source/local/welcome.wav
```

## Audio Sentinel

Audio Sentinel uses the same local YAMNet classifier as [HA Hikvision Bridge](https://github.com/skstussy/ha-hikvision-bridge). The first start downloads the official model (about 15 MB) and verifies its SHA-256 digest. The doorbell audio stream may still travel through Tuya. HA runs FFmpeg and NumPy locally and discards the decoded audio after analysis.

An administrator selects sounds and a minimum score, then chooses **Start monitoring**. The default selection includes 30 of 60 sounds. **Apply** updates a running monitor. **Stop monitoring** releases the stream. Monitoring uses the camera microphone independently of browser listening and continues when dashboards close. It starts off after a restart or integration reload. Only monitor where permitted. Continuous use can affect battery life, bandwidth, CPU and other viewers.

The card shows the last detection. The event `tuya_intercom_sound` includes `camera`, `sound`, `confidence` and a Unix timestamp in `time`. Duplicate labels are limited to one event per 15 seconds. Speech detection is suppressed during intercom talk and announcements to reduce feedback. Verify detections before using them in automations.

```yaml
alias: Front door knock
triggers:
  - trigger: event
    event_type: tuya_intercom_sound
    event_data:
      camera: camera.front_door
      sound: knock
actions:
  - action: persistent_notification.create
    data:
      message: Possible knock at the front door
```
