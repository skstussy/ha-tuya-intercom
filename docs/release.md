# Tuya Intercom 0.6.1

## Check your voice assistant indoors

In **Intercom controls → Answering service**, choose **Preview here**. The fixed voice sample plays only on the device you are using. Leave Live view closed. The card shows the duration and peak level. A silent sample is flagged before the browser can send it outside.

**Speaker → Announcement volume** shows the percentage applied to announcements. Your phone microphone, Live view listening volume and the hardware speaker setting are independent.

## Check the outgoing audio

When you choose to send a WebRTC announcement or use **Test voice at door** with Live view open, the card checks browser audio packets and the go2rtc audio sender when available. These measurements cannot confirm the physical speaker was audible.

Restart Home Assistant Core once after updating, then refresh the dashboard. No new QR login or changes to your pipeline are needed. [Indoor test guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.6.1/docs/answering.md#test-from-indoors)
