# Live view and two-way talk

For the motion gallery, Audio Sentinel, speaker announcements and phone notifications, see the [intercom card guide](intercom-card.md).

## When someone rings

Keep the linked **Doorbell picture** entry. After updating, restart Home Assistant and fully refresh each browser or reopen the companion app. No extra dashboard resource, automation or Browser Mod installation is required.

1. Open the Tuya camera directly and check live video. Then leave a Home Assistant dashboard open on each screen you want to test.
2. Press the physical button once. Each connected dashboard with read access to the event, Ring sensor and camera should show **Incoming call** on the matching card or in the current dashboard. There must be exactly one enabled Tuya camera on the event’s device.
3. Tap the alert to open video in place with incoming sound enabled. Your microphone stays off. Only **Talk** takes over from the answering service. **Mute** silences this screen. Choose **End call** to release this screen’s camera and microphone.

An unopened alert expires after 30 seconds. The five-second Ring sensor works independently. Check the [walk-by test](devices.md) on your model. Suspended apps, locked phones and disconnected tabs can miss a ring. Past rings are never replayed.

## Connection status

**View closed** applies to this screen. **Connected** means the player has a live feed. **In call** means the microphone is on. **Stop talking** releases the microphone and returns to viewing. **End call** closes both. Other screens control their own connections. Audio Sentinel pauses for Intercom Live view and can resume after all views close.

After **End call**, an administrator with a matched go2rtc stream can see whether the bridge still has active clients. The dashboard checks existing stream metadata for about 30 seconds without starting a stream. A closed stream does not prove the physical bell can ring again. If the light stays red or another press is ignored, check Tuya Smart for an active call. Use Tuya Smart for calls until you have verified repeat ringing.

[Tuya's doorbell calls guide](https://developer.tuya.com/en/docs/app-development/android-doorbell?id=Kalemt2dq2tjw) describes device-specific answer and hang-up messages. This integration receives a picture event and has no verified Tuya call identifier. See the [optional one-ring test](intercom-card.md#tuya-pickup) for devices that explicitly offer answer feedback. Home Assistant cannot dismiss another app’s notifications through Companion alerts.

Switching tabs, hiding the app, leaving the dashboard or losing the HA connection closes the player. Returning to the tab does not reopen the camera. The player also closes after two minutes without interaction. During the final 15 seconds choose **Keep open** to extend video and the active Direct audio or Tuya audio session together. Interacting with the live player resets both idle timers. Only the dashboard that opened the audio can extend it. If incoming audio expires while Talk is on, your microphone may still be transmitting. Use **Stop talking** to release the microphone or **End call** to close the view. Background sounds and speech cannot keep it open indefinitely.

## Check the door at any time

The lower-right controls stay inside the picture. **Listen** enables incoming audio and turns blue. **Talk** asks for the microphone. Amber means connecting and red means the microphone is on. The meter uses the outgoing track where available and stops with Talk. Reduced motion hides the animation. Neither the microphone indicator nor the meter confirms the visitor heard you.

A recent Audio Sentinel detection can remain visible for up to eight seconds, even with the player muted. Opening Live view pauses new analysis so the camera is available to Talk.

Use **Test call** on the card to show the incoming call alert on this screen. It does not trigger the Ring sensor, automations or other dashboards. A real press can leave a **Last ring on this screen** message with the time and player status. It lasts for the current page session. The message describes playback on this screen only.

Edit the dashboard, choose **Add card → Manual**, and substitute the camera entity from the Tuya device.

```yaml
type: custom:tuya-intercom-card
entity: camera.front_door
```

**Live view** opens muted on that screen. Choose **Listen** for incoming sound. When the button reads **Mute sound**, listening is on. **Talk** starts the microphone and enables listening unless you explicitly muted it.

The blue **Outside** bars measure incoming sound before the local volume adjustment. The pink **Mic** bars measure your own microphone during Talk. Neither meter confirms what the other person can hear. The bars need an accessible audio stream and a browser with Web Audio support. Reduced motion hides the animations.

The **Outside** slider starts at 100% for each new view. It affects only that screen, including Direct audio. If the browser cannot control playback volume, use the device volume buttons. Use **Intercom controls → Answering service → Voice volume** for voice messages and automatic replies. Use **Speaker → Chimes & media** for other playback at the door.

## Set up talk

Open Home Assistant over HTTPS using an account with camera control permission. If the original camera stalls or only shows a preview, Tuya Intercom can use a verified go2rtc stream. When supported, it reserves an empty audio channel at connection time. Watching and listening leave the phone microphone off and do not count as pickup.

Choose **Talk** and grant microphone permission if prompted. With a compatible stream, video keeps playing as the microphone connects. **Mute mic** pauses your voice. **Stop talking** releases the microphone and leaves the live view open with your current listening preference. **End call** closes the connection. Hiding the page also releases it.

On an administrator dashboard, Talk checks the outgoing go2rtc packet count when available. A rising count shows activity at the bridge. Verify the sound with a listener at the door.

If the speaker is silent after several seconds of speaking, use **Reconnect Talk** while the microphone is active. This option appears on a compatible WebRTC preview. It releases the preview and Direct audio, then briefly restarts video with a fresh microphone connection. Stop any manual recording first. Direct audio can reconnect automatically if needed. Use **End call** before testing Jarvis.

If the player lacks the extra channel or the browser cannot attach the microphone, Talk reconnects with a single connection for video and two-way audio. A brief interruption is expected in that case.

The microphone indicator uses local browser statistics where available. **Sending microphone sound** requires outgoing packets and nonzero input energy. If you see **No microphone sound detected**, check the selected phone input and microphone permission. **No outgoing audio packets** means the sender stalled. End the call before retrying.

### Native camera talk

Tuya Intercom prefers Home Assistant’s native microphone control when the camera advertises two-way audio and the active player uses WebRTC. In Core 2026.12.2 this capability also depends on the two-way audio preview in Labs. Check the original camera’s controls. A video stream alone does not establish a speaker connection.

### When the doorbell sends video without sound

Open **Live view → Listen**. Linked administrators can use Direct audio as described below. If you still hear nothing, **Try Tuya audio** can check the cloud streams. This requests a separate stream through the existing Home Assistant Tuya account. It may briefly compete with video on cameras with a session limit. It never requests the phone microphone, answers a ring or saves audio.

The card tries HTTPS FLV, fresh RTSP and HTTPS HLS in order. HLS may lag several seconds. It supports unencrypted MPEG-TS segments on the playlist origin. **Unavailable** means Tuya did not provide a usable link. **No audio** means the stream failed to deliver enough decodable audio. **Receiving sound** means the dashboard measured a signal. Verify it by listening to a visitor.

The test needs camera read and control access and read access to the paired event. One dashboard can run it at a time. **Mute**, **Stop Tuya audio** and **End call** release it, as does leaving the view. It expires after two minutes without interaction in Live view. The test pauses Sentinel while the camera is in use. It leaves the monitoring preference, Jarvis settings and saved go2rtc source unchanged.

### Direct audio

For administrators who linked the doorbell through the SD setup, the player automatically tries **Direct audio** once when listening is enabled and WebRTC has no audio track or stops sending audio packets for about five seconds. Quiet audio with packets arriving stays on WebRTC. Muted views and zero listening volume skip automatic startup.

You can also choose **Direct audio** manually. This opens a second, experimental Tuya type 4 camera preview through the linked account while Live view is active. The two-minute idle timeout applies. It can use Tuya signaling or relay services and may compete with video on cameras that limit simultaneous sessions. Video from that extra connection is discarded. The existing HA video and microphone route remain in use. The test does not start recording. A manually running HA clip can include the received sound.

If an established camera connection drops or stops supplying audio for six seconds, Home Assistant closes it and tries once to reconnect within the current idle timeout. The card distinguishes a disconnect, timeout, decoder error and normal expiry. Startup failures and deliberate stops do not trigger this retry.

1. Start **Live view**, tap **Listen** and wait for audio. If the switch does not happen, tap **Direct audio**. Wait for the status under the video. A successful SD read alone does not prove live audio support.
2. With the phone away from the doorbell, ask someone outside to speak. Use headphones to reduce feedback. Tap **Talk** and verify both directions. **Mute mic** keeps the WebRTC connection open for listening while suppressing the microphone. **Resume mic** turns it back on. Use **Stop talking** to release the microphone completely.
3. **Stop direct audio**, **Mute sound**, leaving the view or **End call** releases the extra session. SD browsing and the Tuya diagnostic feed share its connection and cannot run alongside it.

If the status stops at camera connection, close other viewers and check that the SD account is still linked. A connected camera with no audio packets, packets that cannot be decoded and a quiet but working stream are separate outcomes. No audio returned by the FLV, RTSP and HLS test does not establish that the microphone is broken.

### Tuya Smart and go2rtc

If talk works only in Tuya Smart, try this experimental route. The standard Tuya integration does not automatically create a named two-way stream. This setup uses the [WebRTC Camera integration](https://github.com/AlexxIT/WebRTC#two-way-audio) and its configured [go2rtc Tuya source](https://github.com/AlexxIT/go2rtc/blob/master/internal/tuya/README.md). A separate go2rtc instance on another server will only work if WebRTC Camera uses that server.

1. If the doorbell already has a direct Tuya stream on that server, skip to step 3. Otherwise use go2rtc with Tuya support (1.9.13 or later). In its trusted local interface, choose **Add → Tuya**, select your region and connect Tuya Smart. Keep the management interface private.
2. Save one named stream for the doorbell using the discovered Tuya source. Give it a simple alias such as `front_door`. Keep the source URL and credentials on the server. Confirm video, incoming audio and microphone support in WebRTC Camera.
3. Reopen **Live view**. No stream name is required in Tuya Intercom. It reads the WebRTC Camera server’s stream list and matches the Tuya device ID in the source with Home Assistant’s device registry. It checks again before starting talk. The dashboard receives only the matched alias and status. Signaling uses Home Assistant’s signed WebRTC Camera endpoint.
4. Tap **Talk** and ask someone at the door to confirm they hear you. Confirm incoming sound with **Listen**. The microphone indicator shows the local microphone state. It cannot confirm that sound reached the speaker.

The named stream path requires unrestricted entity read access in addition to camera control. Keep existing account restrictions in place. The built-in camera view can still work without talk.

When go2rtc hides the source during playback, Home Assistant verifies the active Tuya alias against the same server’s saved configuration. This reads the YAML in memory on the HA server and checks for one direct source with the expected device ID. Keep the management API private. If the config is unavailable or disagrees with the doorbell, close the player, check the saved stream and try again. Never post that file or copy its contents into a card.

| Player message | Check |
| --- | --- |
| No matching Tuya Smart stream | The server must expose a direct `tuya://` producer with a matching `device_id`. RTSP restreams, masked IDs and mixed sources cannot be verified. Use a plain alias without identifiers or credentials. |
| Multiple matching streams | Keep one unambiguous direct source for the doorbell on the selected server. The integration will not guess between HD and SD aliases. |
| Server unavailable | Check the WebRTC Camera integration and the availability of its configured go2rtc server. |
| Talk connection failed | Test two-way WebRTC directly and check microphone permission, network reachability and speaker support. The doorbell may limit concurrent sessions. |

Never paste a stream URL, account credentials, a device identifier or raw diagnostics into the dashboard or an issue.
