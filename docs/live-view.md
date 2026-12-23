# Live view and two-way talk

**Live view** connects directly to the linked Tuya doorbell. The dashboard uses the same Tuya app authorization as SD playback. Keep the built-in Tuya integration for the camera identity and picture event. Live calls skip the HA camera stream and go2rtc, including when you retry or answer an incoming ring.

## Set up Direct live

1. Use a trusted Home Assistant installation over HTTPS. Sign in as an administrator with read and control access to the camera and read access to the paired picture event.
2. If SD playback is already linked, use that session. Otherwise [link your Tuya app](intercom-card.md#sd-card) through **Tuya Intercom → Reconfigure**. An SD card is unnecessary for live video. Protect the QR code and session because they grant account access.
3. Close other viewers and SD playback. Add the manual card below, replacing the example camera. Existing cards need no edits. The old `direct_live` option is ignored.

```yaml
type: custom:tuya-intercom-card
entity: camera.front_door
```

## Check the door at any time

Select **Live view** and wait for **Connected · Direct**. The view opens muted. Tap **Listen** to hear the doorbell and adjust the **Outside** slider. Tap **Talk** to request microphone access. Talk uses the same video connection and enables listening unless you explicitly muted it. **Mute mic** pauses outgoing sound. **Stop talking** releases the microphone and keeps video open. **End call** releases the connection.

Ask someone outside to confirm they hear you. A microphone indicator or packet count only establishes activity on your side. Close the view, press the physical button again and test over mobile data before relying on remote access.

The view closes when you leave the dashboard, hide the page, lose the HA connection or reach the inactivity limit. Use **Keep open** during the warning to extend the session.

## When someone rings

On a connected dashboard, tap **Incoming call** to view and listen. The microphone stays off until **Talk**. **Test call** shows a local banner without triggering the Ring sensor or other dashboards. Ring notifications and the live media session use separate connections.

## Theme

The card, incoming call and live viewer follow your active Home Assistant colors, including light and dark theme changes. Choose **Intercom controls → Theme → Classic** for the original dark blue design. The selection is saved for this camera in this browser when local storage is available. Choose **Home Assistant** to follow the dashboard again.

## Connection status

| What you see | What to check |
| --- | --- |
| Direct live unavailable | Verify administrator access and the linked app session. Reconfigure the link if you changed the Tuya password. |
| Camera busy or no response | Close other viewers, SD playback and the Tuya Smart live screen. Wait eight seconds and choose **Retry video**. |
| No compatible video | Direct live requires H.264 over WebRTC. HEVC data channels and special wake commands for sleeping cameras are unsupported. |
| No speaker channel | The camera must negotiate return audio. Confirm browser microphone permission and use HTTPS. |
| No incoming audio | Check phone volume, output device, the Outside slider and the audio status. Try Tuya Smart with the HA viewer closed. |

HA requests session settings and exchanges signaling through Tuya. The browser receives temporary connection details and may use a Tuya relay. Peers can learn each other’s network addresses. No additional public ports or passwords in stream URLs are required.

Direct live has no manual Record button. [Previous clips and SD playback](intercom-card.md#recordings) remain accessible. Optional [speaker announcements](intercom-card.md#speaker-announcements) and the [answering service](answering.md) still use a separately configured go2rtc bridge.

### Direct audio

The separate Direct audio path is available to Audio Sentinel and the answering service on compatible linked devices. Live calls use the audio track from the Direct live session. On affected cameras, continuous monitoring can prevent the physical button from ringing. Leave monitoring off if your model exhibits this behavior.
