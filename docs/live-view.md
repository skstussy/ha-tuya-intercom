# Live view and two-way talk

For the motion gallery, Audio Sentinel, speaker announcements and phone notifications, see the [intercom card guide](intercom-card.md).

## When someone rings

Keep the linked **Doorbell picture** entry. After updating, restart Home Assistant and fully refresh each browser or reopen the companion app. No extra dashboard resource, automation or Browser Mod installation is required.

1. Open the Tuya camera directly and check live video. Then leave a Home Assistant dashboard open on each screen you want to test.
2. Press the physical button once. Each connected dashboard with read access to the event, Ring sensor and camera should open its own muted view. There must be exactly one enabled Tuya camera on the event’s device.
3. Tap **Listen** to hear the visitor when audio is available. **Mute** silences that screen. Use **Keep open** for a longer conversation. Otherwise the view closes 30 seconds after the last ring, including during talk. Close it early with **×** or Escape.

The five-second Ring sensor and the popup have separate timers. A new picture can extend both. Check the [walk-by test](devices.md) on your model. Suspended apps, locked phones and disconnected tabs can miss a ring. Past rings are never replayed. Every eligible dashboard may show live video, including shared screens. Each player can use camera bandwidth.

## Check the door at any time

The lower-right controls stay inside the picture. **Listen** enables incoming audio and turns blue. **Talk** asks for the microphone. Amber means connecting and red means the microphone is on. The meter uses the outgoing track where available and stops with Talk. Reduced motion hides the animation. Neither the microphone indicator nor the meter confirms the visitor heard you.

When Audio Sentinel is running, an eight-second caption appears at the top right for a new detection on this doorbell. The caption works even with the player muted.

Use **Test popup** on the card to open a 30-second muted preview on this screen. It does not trigger the Ring sensor, automations or other dashboards. A real press can leave a **Last ring on this screen** message with the time and player status. It lasts for the current page session. The message describes playback on this screen only.

Edit the dashboard, choose **Add card → Manual**, and substitute the camera entity from the Tuya device.

```yaml
type: custom:tuya-intercom-card
entity: camera.front_door
```

**Live view** opens on that screen only and stays open until dismissed. The card and ring popup share the same player. A preview or a silent feed can mean the source lacks video or audio tracks. Check the original camera before changing the integration.

## Set up talk

If the original Tuya camera stalls, ends or shows only a preview, the popup can use the matched go2rtc stream for receive-only playback. It checks the device match before connecting. Microphone access remains a separate user action.

Open Home Assistant over HTTPS in a browser that supports the microphone. Use a user account with camera control permission. The microphone stays off until you choose **Talk**. Grant permission in that browser if prompted. Use **Stop talking** to release it. Hiding the page or closing the popup also ends talk. **Listen** controls incoming sound separately.

### Native camera talk

Tuya Intercom prefers Home Assistant’s native microphone control when the camera advertises two-way audio and the active player uses WebRTC. In Core 2026.12.2 this capability also depends on the two-way audio preview in Labs. Check the original camera’s controls. A video stream alone does not establish a speaker connection.

### Tuya Smart and go2rtc

If talk works only in Tuya Smart, try this experimental route. The standard Tuya integration does not automatically create a named two-way stream. This setup uses the [WebRTC Camera integration](https://github.com/AlexxIT/WebRTC#two-way-audio) and its configured [go2rtc Tuya source](https://github.com/AlexxIT/go2rtc/blob/master/internal/tuya/README.md). A separate go2rtc instance on another server will only work if WebRTC Camera uses that server.

1. If the doorbell already has a direct Tuya stream on that server, skip to step 3. Otherwise use go2rtc with Tuya support (1.9.13 or later). In its trusted local interface, choose **Add → Tuya**, select your region and connect Tuya Smart. Keep the management interface private.
2. Save one named stream for the doorbell using the discovered Tuya source. Give it a simple alias such as `front_door`. Keep the source URL and credentials on the server. Confirm video, incoming audio and microphone support in WebRTC Camera.
3. Reopen **Live view**. No stream name is required in Tuya Intercom. It reads the WebRTC Camera server’s stream list and matches the Tuya device ID in the source with Home Assistant’s device registry. It checks again before starting talk. The dashboard receives only the matched alias and status. Signaling uses Home Assistant’s signed WebRTC Camera endpoint.
4. Tap **Talk** and ask someone at the door to confirm they hear you. Confirm incoming sound with **Listen**. The microphone indicator shows the local microphone state. It cannot confirm that sound reached the speaker.

The named stream path requires unrestricted entity read access in addition to camera control. Keep existing account restrictions in place. The built-in camera view can still work without talk.

When go2rtc hides the source during playback, Home Assistant verifies the active Tuya alias against the same server’s saved configuration. This reads the YAML in memory on the HA server and checks for one direct source with the expected device ID. Keep the management API private. If the config is unavailable or disagrees with the doorbell, close the player, check the saved stream and try again. Never post that file or copy its contents into a card.

| Popup message | Check |
| --- | --- |
| No matching Tuya Smart stream | The server must expose a direct `tuya://` producer with a matching `device_id`. RTSP restreams, masked IDs and mixed sources cannot be verified. Use a plain alias without identifiers or credentials. |
| Multiple matching streams | Keep one unambiguous direct source for the doorbell on the selected server. The integration will not guess between HD and SD aliases. |
| Server unavailable | Check the WebRTC Camera integration and the availability of its configured go2rtc server. |
| Talk connection failed | Test two-way WebRTC directly and check microphone permission, network reachability and speaker support. The doorbell may limit concurrent sessions. |

Never paste a stream URL, account credentials, a device identifier or raw diagnostics into the dashboard or an issue.
