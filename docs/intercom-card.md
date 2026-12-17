# Intercom dashboard card

Update Tuya Intercom and refresh the dashboard. Add a **Manual** card using your camera entity.

```yaml
type: custom:tuya-intercom-card
entity: camera.front_door
```

The card starts with **Intercom controls** collapsed. Expand this row for recordings, motion, photos, speaker, answering service, Audio Sentinel, phone alerts and diagnostics. Each section still opens independently. Closing the group hides private previews and stops playback inside the group. The voicemail banner above it has its own player. Live calls and background services continue. Controls that require administrator access remain hidden from other viewers.

Tap **Incoming call** to open the video here with sound on. On-demand **Live view** starts muted. Tap **Listen** for incoming audio and **Talk** for a compatible speaker connection. The linked event and camera must belong to the same device. See [live view and two-way talk](live-view.md) for stream discovery.

## Phone alerts

This option starts off. On the dashboard you want the phone to open, an administrator with camera control can expand **Phone alerts**, select a registered Home Assistant Companion phone and save. Choose **Off** and save to stop future alerts. No changes are made to Tuya Smart, which can still ring independently.

Under **Notify me about**, choose **Voicemail only**, **Rings only** or **Rings and voicemail**. Existing ring alerts stay set to **Rings only** until changed. Choose **Voicemail only** to keep Tuya Smart as the sole ring alert.

After Home Assistant saves voicemail, the optional alert links to that message on the configured dashboard. Tap the notification, then **Play** in the banner. Pause or drag the progress bar without opening Intercom controls. Only authorized administrators can load the recording. The notification contains a random message reference and the dashboard path. It carries no recording, transcript or access credentials. Older recordings remain accessible from the mailbox. A link to a deleted or expired message cannot play a substitute.

With ring alerts enabled, the linked ring event sends a standard [tagged Companion notification](https://companion.home-assistant.io/docs/notifications/notifications-basic/#clearing). It includes a relative link to this dashboard and generic ring text that can appear on the lock screen. It contains no camera image, audio or pickup token. Treat the event as a possible press if your model sends doorbell pictures for other reasons.

Opening the dashboard during the first 30 seconds can restore the incoming banner. Tap it to see the visitor. **Talk** with a live microphone on a matching HA call within one minute requests removal of that notification. Companion delivery and clearing depend on the phone and its notification permissions. A local **Test call** sends nothing. Unanswered calls can leave a missed notification.

## Call diagnostics

**Answered in HA** means a dashboard reported a live Talk microphone for that ring within one minute. This clears matching HA banners without closing other viewers. It cannot confirm that a visitor heard you or that Tuya Smart stopped ringing. **End call** releases the local viewer. If the doorbell stays red, use Tuya Smart to manage the physical call.

### Tuya pickup

If you already linked the camera by QR for [SD access](#recordings), open **Call diagnostics → Check support** as an administrator with camera control. This reads the paired device and product details using the saved Tuya session. If the home listing lacks the answer field, a version-specific product check looks for the same field and rejects conflicting device commands. **Read call status** separately requests Tuya’s latest status for this doorbell. Some accounts or models may return no status or an outdated one. Neither check sends a command.

**Enable one pickup** appears only when the paired product offers a writable `ipc_doorbell_fb` enum with `answered`. The test expires five minutes after the support check or on reload. To use it, enable it before a new physical press. Open **Incoming call** and start **Talk** as an administrator within 30 seconds. The first matching HA pickup consumes the test. A camera viewer without administrator access can still use their existing Talk permissions, but cannot send a Tuya answer.

Before sending, HA checks the Talk owner, ring, camera and Tuya ringing status. The request addresses the device. Tuya’s feedback setting has no per-call identifier. Avoid testing during overlapping calls. Listen, the local test banner and the answering service cannot send it. A gateway acknowledgement only means Tuya accepted a request. Check whether the phone actually stops ringing.

**End call** closes the local media connection. There is no verified native hang-up command for this type. Declining a new call would be a different action. Use **Read call status** after closing to compare with the outdoor indicator. [Tuya describes separate call protocols](https://developer.tuya.com/en/docs/app-development/android-doorbell?id=Kalemt2dq2tjw) for different doorbell types.

### Watch events

Administrators with camera control can run a two-minute check.

- **Watch HA** observes the linked doorbell’s selected device reports, HA ring, Talk and release. It needs no additional login.
- **Watch HA + Tuya** uses the optional [SD link](#recordings) to listen for device and account messages from Tuya. SD browsing is unavailable during this check. A connected feed verifies subscription only. A partial feed can miss events.
- **Stop check** disconnects early. The check opens no media, sends no call commands and leaves the answering service enabled if it was already on. It runs on HA even if the dashboard closes.
- Only this doorbell’s event labels and elapsed times appear. The latest 16 entries stay in memory until the next check or integration reload. App identifiers are compared using a temporary digest. Raw messages and identifiers are never saved by the check.

A **43** line identifies a recognized doorbell event. A **308** line indicates a call signal. **Same ID** links it to the last observed app ring. A missing line does not establish that the device ignored a call. HA picture events alone do not identify a native call.

## Mobile app

A connected dashboard can display the same incoming call alert in the Home Assistant companion app. A sleeping or backgrounded phone may suspend the connection. Use a separate [mobile notification](https://companion.home-assistant.io/docs/notifications/notifications-basic/) to reach a locked phone. This example sends text only. Replace the sensor, phone action and dashboard path. Tapping it takes you to the dashboard where you can open **Live view**.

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

The gallery holds Home Assistant snapshots. [Recordings](#recordings) adds manual video clips and optional SD playback. The standard Tuya controls on the tested 83225EPC provide storage status and recording settings.

Open **Recording & motion**. The card finds the built-in Tuya switches and selectors for the linked device, including renamed entities. Missing, disabled and inaccessible entities are hidden. Read-only or unavailable settings are disabled. The integration never formats the card.

1. Enable **Motion alarm** to detect movement. This can trigger Tuya alerts. Adjust **Sensitivity** if available.
2. Wait for **SD · Ready**. **No card detected** corresponds to [Tuya storage status](https://developer.tuya.com/en/docs/iot-device-dev/tuyaos-package-ipc-device?id=Kcn1q62z79dla) 5. **Unavailable** or **Unknown** means Home Assistant cannot confirm card presence. Capacity appears when the doorbell reports it.
3. Choose **Events** before turning on **Video recording**. [Tuya recording modes](https://developer.tuya.com/cn/docs/app-development/sdcard?id=Ka6nxw2eufia3) include event clips and continuous recording. Events can include button presses as well as motion. Some models expose a separate **Motion recording** switch. Check that changes stick. A device may expose a switch and still ignore a command.
4. Walk past without ringing, then check **Playback** in Tuya Smart. **Recording enabled** indicates the reported switch state. Only playback confirms that a clip was saved.

Tuya's [SD playback interface](https://developer.tuya.com/en/docs/app-development/playback?id=Kceuhbunk1r9z) uses a separate camera session. Close live view before opening the SD timeline.

Tap **Open** once. The card disables the SD controls while your request is running. It waits up to 15 seconds if Direct audio or another SD session is closing or if a local clip is saving. If the activity is still running, the message identifies it. Check other open dashboards for Direct audio. A Tuya call check only needs to be stopped if the message names that check.

The **Motion gallery** heading shows whether automatic saving is on. **Last motion report** shows the latest fresh Tuya motion event seen during this session, even if saving was off or the photo failed. A ring uses a separate event.

In **Motion gallery**, an administrator can use **Take photo** to save one image without enabling automatic capture. Turn on **Save motion photos** to save a new image for each fresh Tuya `movement_detect_pic` report. The integration tries a JPEG from the matched go2rtc stream first, then the HA camera. Capture is limited to one attempt per ten seconds. An image may arrive after the visitor has moved away. This works independently of the SD card. The gallery starts empty and cannot import earlier events.

- **Older** and **Newer** browse the latest 20 JPEGs, up to 512 KiB each. The timestamp is the time HA acquired the image.
- Images stay in Home Assistant’s private storage across restarts. Users with camera and picture event access can see them. Protect backups that contain the gallery.
- Capture defaults to off. Enable it again after upgrading from 0.3.2. From 0.3.3 onward, the choice survives restarts. Turning saving off keeps existing images. **Clear gallery** deletes the HA copies after confirmation. Removing the linked entry removes its gallery.

## Recordings

Both tabs require an administrator with access to the linked camera and doorbell event. The integration does not enable automatic recording. Only record where permitted.

### HA clips

1. Open **Live view** on a linked doorbell with a verified go2rtc stream. Tap **Record** in the picture. This captures the matched camera stream, including outdoor audio when available. It does not request your phone microphone. The doorbell microphone may pick up sound from its own speaker.
2. Tap **Stop** to save. Ending the call or leaving the view also requests a stop. If the dashboard disconnects, the backend expires its recording lease after ten seconds. A very short recording may end before the first keyframe.
3. Open **Recordings → HA clips**. Choose a clip, then **Open clip** to load the player and **Download MP4** link. No QR login is needed for HA clips.

Each doorbell holds up to ten clips of up to 60 seconds and 32 MiB each. High bitrates can shorten a clip. At capacity, download and delete a clip to make room. Files live under Home Assistant’s private `.storage` directory and may be in backups. They survive a restart. Removing the linked entry removes its manual clips, snapshots and voicemail. Protect your backups and downloaded files.

### SD card

1. Check for an existing recording in Tuya Smart. A ready card can be empty when video recording is off.
2. In **Settings → Devices & services → Tuya Intercom**, open the linked entry's **⋮ → Reconfigure**. Choose the account region and app, then scan the QR code in that app and approve sign-in. Submit after approval. Keep the QR private.
3. This optional login grants a Tuya app session with account access. Setup reads the device inventory to match the linked doorbell. HA keeps the session and only the matched camera's key and connection details in its config entry. **Reconfigure → Disconnect SD access** removes that local authorization. Manage the app session in Tuya for account-side revocation.
4. Close live view. Choose **Recordings → SD card**, select a date and tap **Load day**. **Find days** optionally lists dates with recordings in the chosen month. If one command fails, the other may still work. A successful calendar query verifies that the camera answered a metadata request. Reading a clip requires a separate media connection.
5. Select a time range. Longer recordings have a start-position slider. Choose **Preview 10s** for a shorter sample or open up to one minute at a time. The bar shows activity during connection and MP4 preparation. While reading video, it tracks the time spanned by received video timestamps. The elapsed timer shows how long you have waited. The final percentage measures bytes transferred from HA to this dashboard. Once loaded, press Play or **Download MP4**. A temporary excerpt is removed after transfer or expiry. No SD files are deleted, formatted or copied automatically to HA clips.

If the saved Tuya link lacks a messaging version, the next manual SD query reads the account inventory and requests details for the linked camera. If the device or its key no longer matches, the request stops. When the version remains absent, **Compatibility mode** tries the library’s 2.2 messaging format on a calendar or timeline request. Only a successful response enables its reuse for video. Recovered settings stay in memory until reload. An explicit unsupported version stops the request.

This experimental reader incorporates the MIT-licensed native engine from [Tuya Recordings](https://github.com/Wheemer/tuya-recordings) and its modified Tuya IPC P2P SDK. [License notices](../custom_components/tuya_intercom/sd_native/NOTICE.md) ship with Tuya Intercom. No second integration is required. Device support varies. A successful QR sign-in and SD status alone do not establish playback support. Some cameras allow one session at a time. If a read fails, close other viewers and try a short clip visible in Tuya Smart. Video codec support depends on the browser.

## Speaker announcements

**Tuya Intercom Speaker** is a Home Assistant media player. It requires a matching direct Tuya source on the WebRTC Camera server, go2rtc with the [FFmpeg playback endpoint](https://github.com/AlexxIT/go2rtc/blob/master/internal/ffmpeg/api.go), FFmpeg and a compatible camera audio return channel. The server must reach Home Assistant’s internal URL. A matching source allows a test but cannot confirm audible output.

1. Close Live view before playing announcements or chimes. Start with a low **Chimes & media** level. Setting it to zero also silences the answering service. Adjust Jarvis separately under **Answering service → Voice volume**. **Test chime** sends a short sound to the physical doorbell. Have someone confirm they heard it.
2. To speak text, choose a TTS provider, type a message and select **Announce**. Use a local provider for local speech generation.
3. **Stop** interrupts playback. A live talk session takes priority. The player handles one clip at a time and rejects additional playback while busy.

If Talk is audible but the chime is silent, an administrator can try **WebRTC chime** while the dashboard stays open. It sends generated audio through the matched Talk connection without using the microphone. Compare both sounds at the door before enabling automatic announcements.

Automations can also send local WAV, MP3, OGG or FLAC audio from My media. Input files are limited to 8 MiB and 45 seconds. A short-lived, signed link lets the configured go2rtc server read the converted clip. Arbitrary remote media URLs are rejected. Review media player permissions before enabling automations.

```yaml
action: media_player.play_media
target:
  entity_id: media_player.tuya_intercom_speaker
data:
  media_content_type: music
  media_content_id: media-source://media_source/local/welcome.wav
```

## Answering service

Administrators can select an English Wyoming pipeline and review messages on this card. Read the [setup and privacy guide](answering.md) before enabling automatic replies. Monitoring and automatic answering are independent.

## Audio Sentinel

> **Known issue** — On affected models, the physical doorbell button won’t work while Sentinel is listening. Only enable Sentinel if you don’t need the doorbell to ring. If Home Assistant never receives the ring, it can’t pause Sentinel or start the answering service.

Open **Intercom controls → Audio Sentinel** as an administrator with control of the camera. Select sounds and a minimum score, then choose **Start monitoring**. The default selection includes 30 of 60 sounds. Use **Apply** to save changes while running. Monitoring starts off on upgrade from 0.6.6 or earlier. Starting with 0.6.7, HA remembers the on/off setting, selected sounds and threshold through reloads and restarts.

**Listening** means HA classified at least one audio window. Sentinel tries the matched go2rtc stream, then Direct audio through the paired Tuya Smart session if available, then the Tuya RTSP feed. After Direct audio succeeds it gets first try when monitoring resumes. If all sources fail, check the connection detail and retry status. A live video picture or packet count alone cannot confirm working audio.

The administrator panel shows eight measured frequency bands, the number of audio windows analyzed, the last audio time, counts by sound and the ten latest detections. Quiet audio can produce a flat meter. Check that the audio count advances. Only settings persist. Stopping monitoring or restarting clears session history.

**Paused** means a foreground operation has priority. An HA ring pauses monitoring for at least 30 seconds. Live view, Talk, the answering service, announcements, call checks and SD operations can extend the pause. The viewer renews its reservation while open. Allow up to 16 seconds after closing the last view, plus reconnection time. HA cannot detect an independent Tuya Smart viewer or a press the device never reports. If the physical bell stops ringing, choose **Stop monitoring**, close other viewers and retest.

Audio Sentinel uses the local YAMNet classifier from [HA Hikvision Bridge](https://github.com/skstussy/ha-hikvision-bridge). The first start downloads the official model (about 15 MB) and verifies its SHA-256 digest. The camera microphone stays in use even with dashboards closed. Audio can travel through Tuya. HA decodes it locally and discards it after analysis. Only monitor where permitted. Continuous use can affect battery life, bandwidth, CPU and other viewers.

The card and open video show the strongest new detection and its confidence for eight seconds. Captions require read access to the linked event and camera. They never start a call. Stopping monitoring clears the caption and last detection. The event `tuya_intercom_sound` includes `camera`, `sound`, `confidence` and a Unix timestamp in `time`. Each matching label can raise a separate event, limited to one per 15 seconds per label. Speech detection is suppressed during intercom talk and announcements to reduce feedback. Verify detections before using them in automations.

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
