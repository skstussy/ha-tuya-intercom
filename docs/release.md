# Tuya Intercom 0.4.2

**End call** closes the camera and microphone on this screen. **Stop talking** returns to viewing. The card shows **Idle**, **Connected** or **In call**.

Switching apps, changing dashboards or hiding the tab releases the live view. After two minutes without interaction, the player closes automatically. Choose **Keep open** during the final 15 seconds to extend the session.

**Talk** closes this screen’s preview before connecting to go2rtc. The player can now report a silent microphone or stalled outgoing packets. Hearing the voice at the physical speaker still needs confirmation.

Other viewers and Audio Sentinel run independently. For a test with the doorbell idle, close the camera everywhere and leave Sentinel and automatic answering off.

Keep the linked entry and card. Update, restart Home Assistant and refresh each dashboard or reopen the companion app.

[Live view and Talk](https://github.com/skstussy/ha-tuya-intercom/blob/0.4.2/docs/live-view.md) · [Storage and monitoring](https://github.com/skstussy/ha-tuya-intercom/blob/0.4.2/docs/intercom-card.md)
