# Tuya Intercom 0.6.7

## Audio Sentinel

When go2rtc cannot deliver usable audio, Sentinel can use the same linked Direct audio feed as the intercom. It gives incoming HA rings, Live view, Talk, Jarvis, announcements and SD playback priority. Monitoring resumes automatically once the camera is free.

Open **Intercom controls → Audio Sentinel** for eight live frequency bands, the latest ten detections, session totals and connection details. The selected sounds, minimum score and monitoring setting survive restarts. Detection history stays in memory.

## After updating

Restart Home Assistant Core once and refresh the dashboard on each device. Monitoring starts off on upgrade from older versions. **Start monitoring** enables continuous use of the outdoor microphone, including after restarts. **Stop monitoring** releases the stream and clears the session.

Check that the audio count advances, then open Live view and check for **Paused**. Close the view and allow up to 16 seconds plus reconnection time. Test a physical ring before relying on monitoring. If the doorbell stops reporting rings during streaming, turn monitoring off. This release also includes inline voicemail playback from 0.6.6.
