# Tuya Intercom 0.4.1

**Incoming call** pulses on the dashboard for 30 seconds. Tap it to watch and listen in place. Only **Talk** requests the microphone and stops automatic answering. On-demand **Live view** starts muted.

**Motion gallery** shows **Auto on** or **Auto off** alongside the photo count. Check the latest motion report even if a photo failed. If you upgraded from 0.3.2, check **Save motion photos** once.

**Audio Sentinel** checks the doorbell’s incoming audio counters when a connection stalls. Some cameras advertise a microphone but supply no packets. The new diagnostics help identify this issue. They cannot recover a missing feed.

**Speaker** adds **WebRTC chime** and **Answering service** adds **Speak via WebRTC**. These manual tests use the browser’s Talk connection without opening its microphone. Short backend clips now have extra time to play. Keep automatic answering off until someone at the door can hear **Test voice at door** and you can hear them.

Keep the linked entry and card. Update, restart Home Assistant and refresh each dashboard or reopen the companion app. Choose **Test call** to try the new alert on one screen.

[Live view](https://github.com/skstussy/ha-tuya-intercom/blob/0.4.1/docs/live-view.md) · [Motion and speaker checks](https://github.com/skstussy/ha-tuya-intercom/blob/0.4.1/docs/intercom-card.md) · [Answering service](https://github.com/skstussy/ha-tuya-intercom/blob/0.4.1/docs/answering.md)
