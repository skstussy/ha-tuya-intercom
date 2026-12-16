# Tuya Intercom 0.3.3

**Recording & motion** brings the controls exposed by your linked Tuya device onto the intercom card. Check SD capacity, adjust sensitivity and select event recording where supported. The card warns if Home Assistant cannot confirm a change. Some doorbells ignore the separate motion recording switch.

**Motion gallery** adds **Take photo** and remembers your automatic capture choice across restarts. Snapshots use a verified go2rtc stream when available and fall back to the Home Assistant camera. Home Assistant keeps up to 20 images for users with access to the camera and its picture event. View SD video clips in Tuya Smart.

**Speaker playback** now uses the current Home Assistant HTTP application key to serve temporary audio clips. Failures identify the stage that failed without logging the clip URL. Audible playback still depends on go2rtc and camera support.

1. Update the integration, restart Home Assistant and refresh each dashboard. Keep your current entries and card.
2. Review **Recording & motion**. For event clips, choose **Events** before enabling **Video recording**. Check playback in Tuya Smart.
3. As an administrator, try **Take photo**. To save future motion photos, turn on **Save motion photos** after upgrading from 0.3.2. Walk past the doorbell and check the gallery. The camera must send motion picture reports.

[Card guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.3.3/docs/intercom-card.md) · [Live view and talk](https://github.com/skstussy/ha-tuya-intercom/blob/0.3.3/docs/live-view.md)
