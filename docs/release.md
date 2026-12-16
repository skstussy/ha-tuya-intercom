# Tuya Intercom 0.6.2

## Switch between Talk and Jarvis

With Live view open on a compatible WebRTC connection, **Test voice at door** and **Speak via WebRTC** reuse the Talk channel. If Talk is active, confirming the prompt stops your microphone. Video and Listen stay on. Tap **Talk** to speak again or interrupt the announcement.

Let **Finishing speaker playback** clear before ending a test. The sender allows four extra seconds for delayed playback. Reopening Live view or starting another test can take a few seconds while the previous connection closes.

## Voice volume starts at 65%

After updating, restart Home Assistant Core once and refresh the dashboard. Under **Intercom controls → Answering service**, check **Voice volume** before using automatic replies. This new setting starts at 65% even on existing installations. Changes save automatically per doorbell. Talk and listening levels stay unchanged. Setting **Speaker → Chimes & media** to zero still mutes Jarvis.

Use **Preview here** to check the voice privately. Outgoing packet counts cannot confirm what is audible at the door. [Voice test guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.6.2/docs/answering.md#test-from-indoors)
