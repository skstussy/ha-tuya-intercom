# Tuya Intercom 0.3.4

**Audio Sentinel** now requests audio from the verified go2rtc stream first. This helps doorbells that play video through WebRTC while the native Tuya RTSP stream fails. If the stream cannot be verified or decoded, Sentinel tries the linked HA camera and retries after 30 seconds if necessary.

1. Update, restart Home Assistant and refresh the dashboard. Keep your current Tuya integration and card.
2. In **Audio Sentinel**, choose sounds and select **Start monitoring**. **Listening · go2rtc** or **Listening · Tuya** means the classifier has processed audio. Monitoring uses the doorbell microphone and continues while dashboards are closed. **Stop monitoring** releases the stream.
3. If upgrading from 0.3.2, also review **Recording & motion** and re-enable **Motion gallery → Save motion photos** if desired. This choice now survives restarts. Audio monitoring always starts off.

[Card guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.3.4/docs/intercom-card.md) · [Recording and gallery changes in 0.3.3](https://github.com/skstussy/ha-tuya-intercom/releases/tag/0.3.3)
