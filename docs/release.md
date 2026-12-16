# Tuya Intercom 0.6.3

## Talk and automatic answering

Manual speaker tests, announcements and chimes are disabled while Live view is open on this dashboard. They can no longer stop your microphone. Close Live view to play a test. The voice volume stays at your saved level.

**Talk** takes the call. If the answering service is enabled and nobody picks up within 20 seconds, Home Assistant starts the voice assistant. Viewing or listening alone leaves the timer running.

## If the outdoor speaker is silent

Speak for several seconds. Administrators can see whether the go2rtc audio packet counter is increasing when the stream exposes it. Packets alone cannot confirm that sound played outside.

On a compatible WebRTC preview, tap **Reconnect Talk** while speaking mode is active. This releases the old connection and briefly restarts video with the microphone attached from the start. Normal Talk still uses the existing video connection.

Restart Home Assistant Core once after updating and refresh the dashboard on each device. [Live view guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.6.3/docs/live-view.md)
