# Tuya Intercom 0.5.0

Administrators can now use **Live view → Record → Stop** to save a private Home Assistant clip from the matched go2rtc stream. Open **Recordings → HA clips** to play, download or delete a clip. The limit is ten clips per doorbell, up to a minute and 32 MiB each. Outdoor audio is included when available.

For optional **SD card** playback, open **Reconfigure** on the linked entry and approve the QR login with Tuya Smart or Smart Life. This grants app account access and saves the session and linked camera key in HA. Protect backups. The experimental native reader uses the MIT-licensed playback engine from [Tuya Recordings](https://github.com/Wheemer/tuya-recordings). No separate integration is needed. Compatibility requires testing with your camera.

**End call** now checks whether go2rtc remains connected on an administrator’s dashboard. An ended stream cannot confirm a Tuya call hang-up. If the doorbell stays red or ignores another press, use Tuya Smart for calls while this is under investigation.

Keep your existing card. Update, restart HA and reopen the dashboard. [Recording and playback guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.0/docs/intercom-card.md#recordings)
