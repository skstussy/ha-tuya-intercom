# Tuya Intercom 0.6.5

## Saved voicemail

The administrator card shows **Voicemail saved** with a timestamp, duration and **Play** button. The notice works even with Intercom controls collapsed. Dismiss it with × to keep the message in your mailbox.

For a phone notification, open **Intercom controls → Phone alerts**, select your Companion app, choose **Voicemail only** or **Rings and voicemail** and save. Tap the notification to open the matching message, then tap **Play**. The recording stays in Home Assistant until you request playback. Existing ring-only alerts keep their original behavior.

## Earlier pickup

When automatic answering is enabled, Home Assistant now waits **18 seconds** after it receives a ring before connecting to the doorbell. The greeting follows once the audio connection is ready. **Talk** takes over at any time. Opening Live view or using **Listen** leaves the timer running.

Restart Home Assistant Core once after updating and refresh the dashboard. The new timing applies to existing installations. Your voice, volume and voicemail settings stay the same.
