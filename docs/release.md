# Tuya Intercom 0.6.8-beta.1

This prerelease is for testing on a physical doorbell. Back up Home Assistant before installing. [0.6.7](https://github.com/skstussy/ha-tuya-intercom/releases/tag/0.6.7) remains the stable release.

## Audio Sentinel and the doorbell button

> **Known issue** — On affected models, the physical doorbell button won’t work while Sentinel is listening. Only enable Sentinel if you don’t need the doorbell to ring.

The dashboard now shows this warning beside **Start monitoring** and **Stop monitoring**. We observed the issue while using Direct audio. When the device fails to report a button press, Home Assistant can’t alert you or start the answering service.

## Connection and speech fixes

- Once camera media arrives, Tuya Intercom stops waiting for an acknowledgement of the setup offer. This prevents a redundant KCP timeout from closing the channel that receives disconnect notices.
- If speech recognition times out or is unavailable on the first question, the answering service asks the visitor to repeat it once. Voicemail still requires an explicit request and a recording notice.

## After updating

Restart Home Assistant Core and refresh the dashboard on each device. This update keeps your existing monitoring setting.

If you rely on the doorbell button and Sentinel is running, open **Intercom controls → Audio Sentinel**, choose **Stop monitoring** and test the button.

## What to test

1. Leave Sentinel and call diagnostics off. Press the doorbell and leave the call unanswered. Allow 18 seconds after Home Assistant receives the ring, plus connection time.
2. Ask to leave a message. If prompted to repeat yourself, ask again. Wait for the recording notice before speaking.
3. Check the notification and play the message from the dashboard banner. Confirm the service returns to **Ready** and check for KCP warnings in the Home Assistant log.
