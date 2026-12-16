# Tuya Intercom 0.5.2

Open **Recordings → SD card → Find days** to ask the camera which days have recordings in the selected month. Select a date and use **Load day** to read its timeline. Either request can be used independently.

Manual reads now use the playback library’s bounded retry behavior. The card distinguishes an incompatible camera, busy session, missing response, failed direct network path and unreadable timeline when the camera or library provides enough information. Compatibility still depends on the doorbell.

Update, restart Home Assistant and refresh the dashboard. Keep your existing SD account link. [Recording and playback guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.2/docs/intercom-card.md#recordings)
