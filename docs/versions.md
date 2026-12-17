# Versions and test status

## 0.1.0 starter

The repository’s original experimental build provides a developer project configuration form, signed Tuya requests, device polling and initial camera, ring and call entities. It has no verified end-to-end call support.

Known limitations include token expiry, missed camera categories, false rings from motion, guessed call commands and device-specific streaming failures. Use the [built-in event test](devices.md) to establish what your doorbell reports independently.

## 0.2.0

See the [0.2.0 release](https://github.com/skstussy/ha-tuya-intercom/releases/tag/0.2.0).

- Select an existing Tuya **Doorbell picture** event without another login. The existing camera stays in Tuya.
- Turn a new picture timestamp into a Ring sensor pulse. The default is five seconds. Another event extends the pulse.
- Ignore unchanged timestamps, stale events and direct transitions from unavailable.
- In optional cloud mode, select a device by ID, renew expired tokens and show call buttons only for recognized Boolean commands.
- Export status and command names without copying picture data or credential values.

## 0.3.0

See the [release notes](release.md) and [live view guide](live-view.md). Linked rings open the paired camera on connected dashboards. A dashboard card offers on-demand viewing. Two-way audio uses native WebRTC or a matching go2rtc stream.

## 0.3.1

If the original Tuya camera stalls, ends or shows only a preview, the popup can use the matched go2rtc stream for receive-only playback. It checks the device match before connecting. Microphone access remains a separate user action.

## 0.3.2

Verify an active Tuya source against the saved go2rtc configuration when playback hides the source URL. Test the popup locally and check the latest ring result on this screen.

## 0.3.3

The card discovers linked Tuya motion and recording controls. Administrators can take a photo on demand or enable motion capture across restarts. See the [card guide](intercom-card.md).

## 0.3.4

Audio Sentinel tries the matched go2rtc audio stream before the native Tuya camera. The card shows which source delivered audio to the classifier.

## 0.4.0

Listen and Talk appear over the video. A microphone meter shows outgoing activity on supported browsers. Short, camera-specific captions display Audio Sentinel detections. The optional [answering service](answering.md) uses local speech recognition and text to speech.

## 0.4.1

Tap a pulsing alert to open inline video with incoming sound. New controls test chimes and speech through WebRTC. The motion gallery shows automatic capture status and the latest motion report separately.

## 0.4.2

Live view closes when hidden, on navigation, or after two minutes of inactivity. End call releases this player. Talk uses a single WebRTC connection on the dashboard and reports outgoing audio activity when supported.

## 0.4.3

**Try Tuya audio** can request a separate audio feed through Home Assistant’s Tuya account when the WebRTC microphone stalls. Device support varies.

## 0.5.0

Record up to one minute to Home Assistant and play or download private clips. Optional QR authorization adds a native SD timeline for compatible doorbells. See [Recordings](intercom-card.md#recordings).

## 0.5.1

Talk acknowledges the matching incoming call across connected HA dashboards. [Call diagnostics](intercom-card.md#call-diagnostics) lets administrators compare HA events with optional Tuya app signals. Native call control remains unverified.

## 0.5.2

**Find days** reads the SD calendar independently of the daily recording list. Manual SD requests use the native library’s foreground retry behavior. The card provides separate error messages for setup, connection, index and media failures.

## 0.5.3

A linked camera missing its messaging version gets a device detail lookup when an administrator requests the SD catalog. The reader verifies the local key and uses only the paired camera’s settings.

## 0.5.4

Check for Tuya answer feedback and read the reported call state through an existing QR link. A one-ring test is available for verified writable products. Nested call events are recognized by the read-only watcher. Talk requests browser echo cancellation and noise suppression. Native pickup and physical release require device verification.

## 0.5.5

Talk can receive audio even when the previous preview lacked a track. Test a native incoming stream on demand, mute only the microphone, and optionally send tagged notifications to one Companion phone. The native pickup check now consults versioned product details when necessary.

## 0.5.6

The card groups all settings and media sections in a single **Intercom controls** row, closed by default. Calls, live video and status messages stay outside it.

## 0.5.7

Live view negotiates an empty microphone channel on compatible go2rtc streams. Starting and stopping Talk reuses the video connection. Older players can still reconnect when needed.

## 0.5.8

Listening can switch to Direct audio when WebRTC has no audio track or stops delivering packets. The Outside slider controls local playback. Two animated meters show outdoor and microphone audio separately.

## 0.5.9

SD playback adds a 10-second preview, elapsed time and progress based on video timestamps and transferred bytes. It identifies busy sessions and waits briefly for cleanup after a call. The dashboard accepts one SD request at a time and keeps the selected recording during the wait.

## 0.6.0

The dashboard reuses the current WebRTC sender for voice tests, announcements and WebRTC chimes. The answering service keeps a single WebRTC connection for its prompts and can use linked Direct audio for the visitor. Direct audio retries once after a dropout.

## 0.6.1

Preview the fixed voice sample on this device, check its peak level and see outgoing packet counts for WebRTC announcements. The Speaker section labels the announcement volume separately from Live view listening volume.

## 0.6.2

Switch between Talk and WebRTC announcements on the same video connection. Wait for the previous session to close on quick reconnects. Save a separate voice volume per doorbell, starting at 65%.

## 0.6.3

Keep manual speaker tests separate from Live view. Check go2rtc audio packets during Talk and allow a fresh microphone connection on demand. Automatic answering continues to run in Home Assistant after an unanswered ring.

## 0.6.4

Keep open extends the current incoming audio session with the video. The card warns if incoming audio expires while the microphone remains on. A Home Assistant test checks renewal, ownership, permission changes, cancellation and idle expiry.

## 0.6.5

Reduce the wait for an unanswered ring from 20 to 18 seconds. The dashboard and confirmation prompt show the delay used by Home Assistant. Play a saved voicemail from the card and optionally receive a link on your phone.

## 0.6.6

Play, pause and seek directly in the voicemail banner. The card keeps the mailbox closed and preserves its selected message.

## 0.6.7

Audio Sentinel can use linked Direct audio and pauses for foreground camera sessions. Its administrator panel shows measured frequency levels, audio checks, session counts and the latest ten detections. The monitor remembers its on/off setting, sound choices and score threshold.

## 0.6.8-beta.1

The Audio Sentinel controls now warn that monitoring can disable the physical doorbell button. The warning stays visible while monitoring is active. Existing settings are unchanged.

Native sessions stop retrying setup once camera media arrives. The answering service gives visitors one more chance if speech recognition fails on their first turn.

### Test coverage

| Check | Evidence |
| --- | --- |
| Event selection, timing, cloud responses, stream matching, linked controls, SD status, audio counters, sound events and visitor questions | Offline tests in `tests/test_intercom.py`. |
| Home Assistant event handling | On Core 2026.12.2 a simulated event produced a pulse, a timed reset and clean recovery after a disconnect. |
| Device capabilities | One 83225EPC diagnostic confirmed the built-in camera and picture event. |
| Button press versus motion | One 83225EPC running 0.2.0 pulsed for five seconds on press and stayed off on a walk-by. |
| Dashboard and permissions | Automated tests use simulated cameras and users. |
| Talk and hang-up | A local Chrome loopback in `tests/talk-loopback.html` checks simultaneous 440 Hz outgoing PCMU and 880 Hz incoming audio, mic mute, resume, two Talk sessions on one video connection and connection release. It also tests the volume slider, independent frequency bands and a simulated switch to 1250 Hz direct audio while speaking. It checks that announcements stay disabled during Talk, that Reconnect Talk replaces the old connection, and that voice tests work after closing Live view. It uses no physical doorbell. |
| Live video and two-way audio | A physical press opened live WebRTC video on 0.3.2. On 0.4.0 a visitor heard phone Talk. A user confirmed outdoor sound through manual Direct audio on an 83225EPC. A user confirmed two-way audio without a video reset on 0.5.9. Both manual voice tests were audible with Live view closed on 0.6.1. Talk was intermittently inaudible on 0.6.2. Reconnect Talk and automatic answering need verification on a physical doorbell. |

Check [GitHub Releases](https://github.com/skstussy/ha-tuya-intercom/releases) before upgrading. A version number in a manifest does not establish that a release has been published.
