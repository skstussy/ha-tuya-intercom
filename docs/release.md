# Tuya Intercom 0.5.6

**Intercom controls** starts collapsed. Tap once to reveal the settings and media sections. Close the group to stop local clip and voicemail playback. Incoming calls, Live view, Test call and call status stay visible.

You can upgrade directly from 0.5.4. Restart Core once and refresh the dashboard. Existing QR links are retained.

## Also included from 0.5.5

- **Talk** requests incoming audio even after a video-only preview. Explicit mute is respected. Use **Mute mic** to pause your voice while continuing to listen over WebRTC.
- If the cloud streams are silent, choose **Direct audio** using the existing Tuya QR link. This experimental preview can compete with another viewer and expires after two minutes. [Audio test guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.6/docs/live-view.md#direct-audio)
- **Phone alerts** can send an optional Companion notification and request its removal when Talk connects. Open the dashboard within 30 seconds to see the pending ring. Alerts start off.
- **Check support** now checks a versioned product definition when the home listing has no answer setting. Tuya Smart can still ring independently. This update does not change its settings or force an unsupported answer command. [Pickup and phone alerts](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.6/docs/intercom-card.md#phone-alerts)
