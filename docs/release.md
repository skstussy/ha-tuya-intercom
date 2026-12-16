# Tuya Intercom 0.6.4

## Keep open now extends incoming audio

Previously, Direct audio could stop at two minutes while video and the phone microphone stayed on. **Keep open** now extends the existing audio session alongside the video. It leaves the microphone and camera connections in place. The same applies to the optional Tuya audio stream.

The player still closes after two minutes without interaction. Only activity in the live player resets the timers. If incoming audio expires while Talk is active, the card warns that your microphone is still on. **Stop talking** releases your microphone and **End call** closes the view.

Update the integration, restart Home Assistant Core once, and fully refresh the dashboard or reopen the phone app. Both the dashboard and backend need the update. [Live view guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.6.4/docs/live-view.md)
