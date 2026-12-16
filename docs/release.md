# Tuya Intercom 0.5.5

After updating, restart Core and refresh your dashboard. No new QR login is required for existing links.

- **Talk** requests incoming audio even after a video-only preview. Explicit mute is respected. Use **Mute mic** to pause your voice while continuing to listen over WebRTC.
- If the cloud streams are silent, choose **Direct audio** using the existing Tuya QR link. This experimental preview can compete with another viewer and expires after two minutes. [Audio test guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.5/docs/live-view.md#direct-audio)
- **Phone alerts** can send an optional Companion notification and request its removal when Talk connects. Open the dashboard within 30 seconds to see the pending ring. Alerts start off.
- **Check support** now checks a versioned product definition when the home listing has no answer setting. Tuya Smart can still ring independently. This update does not change its settings or force an unsupported answer command. [Pickup and phone alerts](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.5/docs/intercom-card.md#phone-alerts)
