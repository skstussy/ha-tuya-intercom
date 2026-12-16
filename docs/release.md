# Tuya Intercom 0.5.3

If **Find days** and **Load day** previously stopped with a missing camera messaging version, keep your SD link. After restarting Home Assistant, refresh your dashboard, close other viewers and try **Recordings → SD card → Find days**.

The reader can use the existing Tuya session to request detailed settings for the paired doorbell. It verifies the camera and saved key. If Tuya still omits the messaging version, a manual index request can try the library’s default 2.2 format. A successful index response is required before using that fallback for video. Recovered settings stay in memory until the integration reloads.

This repair addresses the missing version. Playback still depends on camera and SD card support. [Recording and playback guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.3/docs/intercom-card.md#recordings)
