# Tuya Intercom 0.5.9

SD playback shows elapsed time, seconds of video received, MP4 preparation and file transfer progress. Choose **Preview 10s** to check a longer recording before loading up to a minute. The bar shows activity during steps with no known total.

After **End call**, open the SD recording once. If Direct audio or a previous SD session is still closing, the player waits up to 15 seconds and retries the same selection. It also waits for a local clip to finish saving. Repeated taps cannot replace the active request.

If an operation is still active, the card identifies it. Other dashboards, active recordings and diagnostics are left alone. [SD playback guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.9/docs/intercom-card.md#recordings)

## Listening improvements from 0.5.8

**Live view → Listen** now tries **Direct audio** automatically for linked administrators when WebRTC has no audio track or sends no audio packets for about five seconds. Quiet outdoor audio stays on WebRTC. Muted video does not trigger the switch.

- The **Outside** slider adjusts listening volume on the current screen. The speaker at the door stays unchanged.
- Blue **Outside** bars show incoming sound. Pink **Mic** bars show your local microphone during Talk. Reduced motion disables the animations.
- Direct audio uses the existing Tuya app link for up to two minutes. This extra connection can compete with video and SD playback. Mute sound or end the call to release it.
- The compact dashboard and uninterrupted Talk on compatible go2rtc streams from 0.5.7 are included.

Manual Direct audio has delivered outdoor sound on an 83225EPC. Automatic switching while talking has been tested with simulated audio in Chrome. Physical two-way verification is pending.

Restart Home Assistant Core once after updating, then refresh the dashboard. Existing QR links are retained. [Live view and audio guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.9/docs/live-view.md#direct-audio)
