# Tuya Intercom 0.7.1

Live view, incoming calls and retries now go directly through your linked Tuya app session. Listen and Talk share that connection. The HA video switch and automatic go2rtc fallback have been removed from live calls.

**Before upgrading**, check that you have a linked Tuya app session, an administrator dashboard over HTTPS and an H.264 WebRTC doorbell. Cameras that relied on the previous video routes may lose live viewing. Existing saved clips remain available. Direct live does not create new manual recordings. Optional announcements and automatic answering still require a compatible bridge.

The card follows your Home Assistant theme. Select **Intercom controls → Theme → Classic** for the original blue design. The selection applies to this camera in this browser.

Restart Home Assistant Core after updating and refresh each dashboard. Open **Live view** and check for **Connected · Direct**. Verify listening, speech and a second physical ring. On some models Audio Sentinel can prevent button presses while monitoring.

[Setup and troubleshooting](https://github.com/skstussy/ha-tuya-intercom/blob/0.7.1/docs/live-view.md)
