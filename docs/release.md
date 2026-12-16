# Tuya Intercom 0.3.2

This release includes a new video doorbell icon for Home Assistant and Marketplace, bundled in both standard and high-resolution sizes.

**Talk during live video.** When go2rtc hides a running Tuya stream’s source, Home Assistant checks the saved source on the same server before opening the microphone. It reads the configuration in memory and sends only the matched alias and status to the dashboard. Ambiguous matches and changes of destination stop the call.

**Test a popup without ringing the bell.** Select **Test popup** on the intercom card to open a muted 30-second view on that screen only. After a real press, the card displays the last ring time and player status for this page session. Stalled cameras now try the verified WebRTC fallback sooner.

1. Update Tuya Intercom, restart Home Assistant and refresh each dashboard. Keep your existing Tuya integration, linked entry and card.
2. Try **Test popup**, then **Keep open** and **Listen**. Select **Talk** to enable your microphone and **Stop talking** to release it. Verify sound with someone at the door.
3. Press the physical button with the dashboards open. Check the real popup and the status on each screen. A local test does not fire automations or test event delivery.

Two-way audio is experimental. An enabled microphone alone cannot confirm sound reached the doorbell. [Live view and talk guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.3.2/docs/live-view.md) · [Card setup](https://github.com/skstussy/ha-tuya-intercom/blob/0.3.2/docs/intercom-card.md)
