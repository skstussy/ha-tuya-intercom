# Tuya Intercom 0.4.0

**An optional answering service** can handle a ring when nobody selects Talk within 20 seconds. It uses the English speech engines and voice from a selected Wyoming pipeline, including custom Piper voices. It answers a short list of questions without sending them to the conversation agent. Visitors can ask to leave a voice message after a recording notice. Home Assistant keeps the latest ten messages for administrators.

The service starts off. Test the speaker and incoming audio with someone outside before enabling it. Pickup in the Tuya Smart app is invisible to the integration. Use Talk in this integration to take over. See the [setup and privacy guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.4.0/docs/answering.md).

**Listen and Talk now sit inside the video.** Blue means incoming sound is enabled. While the microphone is connecting, tap **Cancel** to stop. A red **Stop talking** control indicates the microphone is on. A small meter responds to the outgoing track when the browser supports it. Reduced motion preferences are respected.

**Audio Sentinel captions** show the strongest new detection and confidence on the matching live video and card for eight seconds. Sounds leave the popup timer alone and never open a camera or microphone. Monitoring must already be enabled. The last detection remains in the Sentinel section until monitoring stops.

Update, restart Home Assistant, then refresh each dashboard or reopen the mobile app. Keep the existing integration and card. Use **Test popup** to try the layout. Check that someone outside can hear you before relying on Talk.

[Live view](https://github.com/skstussy/ha-tuya-intercom/blob/0.4.0/docs/live-view.md) · [Audio Sentinel](https://github.com/skstussy/ha-tuya-intercom/blob/0.4.0/docs/intercom-card.md#audio-sentinel)
