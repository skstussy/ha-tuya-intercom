# Tuya Intercom 0.3.1

If the original Tuya camera stalls, ends or shows only a preview, the popup can use the matched go2rtc stream for receive-only playback. It checks the device match before connecting. Microphone access remains a separate user action. Keep your existing entry and card, update, restart Home Assistant and refresh each dashboard.

Linked doorbells now open a muted live view on connected Home Assistant dashboards with permission to see the camera, Ring sensor and picture event. The popup closes after 30 seconds. Tap **Keep open** to stay connected or **Listen** to hear incoming audio when available.

1. Back up Home Assistant. Update Tuya Intercom, restart Home Assistant and fully refresh each dashboard. Keep your existing Tuya integration and 0.2.0 linked entry.
2. Press the doorbell with two dashboards open. Check that both popups open muted. Walk past separately to check for false rings.
3. For on-demand viewing, add the **Tuya Intercom** dashboard card and select your camera in YAML.

The [intercom card](https://github.com/skstussy/ha-tuya-intercom/blob/0.3.1/docs/intercom-card.md) shows SD status, offers physical speaker announcements with go2rtc, and includes opt-in Audio Sentinel recognition and a 20-image HA motion gallery. Use Tuya Smart for the doorbell’s original SD archive. Monitoring and snapshots start off. No SD settings are changed.

**Experimental two-way talk** uses Home Assistant’s native WebRTC microphone or a matching Tuya stream already configured on the WebRTC Camera integration’s go2rtc server. The integration discovers the stream by device ID. It skips ambiguous matches and opens the microphone only after you choose **Talk**.

One 83225EPC passed the press and walk-by test on 0.2.0. Popup and audio tests use simulated media. Verify live video and both audio directions on your device. [Live view and talk setup](https://github.com/skstussy/ha-tuya-intercom/blob/0.3.1/docs/live-view.md) · [Installation](https://github.com/skstussy/ha-tuya-intercom/blob/0.3.1/docs/installation.md)
