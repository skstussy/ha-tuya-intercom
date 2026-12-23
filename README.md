<p align="center">
  <img src="IMG/tuya-intercom.png" width="360" alt="Tuya Intercom">
</p>

# Tuya Intercom for Home Assistant

<p align="center">
  <strong>☕ Tip Me</strong> · <a href="https://ko-fi.com/skstussy43571">Ko-fi</a> · <a href="https://www.paypal.com/donate/?hosted_button_id=G2PU9CH6A53HU">PayPal</a>
</p>

See who rang on your open Home Assistant dashboards. Keep the existing Tuya camera, listen on demand and use two-way talk when the doorbell has a compatible audio connection.

[Installation](docs/installation.md) · [Device support](docs/devices.md) · [Dashboard and alerts](docs/examples.md) · [Troubleshooting](docs/troubleshooting.md) · [Releases](https://github.com/skstussy/ha-tuya-intercom/releases)

**[Tuya Intercom 0.7.1](docs/release.md)** uses [Direct live](docs/live-view.md) for all live calls. Link your Tuya app once, then tap **Live view** to connect. The card follows your HA theme. Choose **Intercom controls → Theme → Classic** for the original blue design.

> **Known issue with Audio Sentinel** — On affected models, the physical doorbell button won’t work while Sentinel is listening. Only enable Sentinel if you don’t need the doorbell to ring.

You can play, pause and seek in the voicemail banner. Home Assistant starts connecting the answering service after 18 seconds without pickup. Choose **Talk** to answer yourself. Administrators can play saved voicemail directly from the card or enable [voicemail-only phone alerts](docs/intercom-card.md#phone-alerts). Close Live view to test announcements. Set **Voice volume** under [Answering service](docs/answering.md#test-from-indoors) and use **Preview here** to check the voice on your device. The default is 65%. Expand **Intercom controls** for recordings, settings and [optional phone alerts](docs/intercom-card.md#phone-alerts). Tuya Smart alerts remain separate. [Check native pickup support](docs/intercom-card.md#call-diagnostics). Only **Talk** requests your microphone and takes over from the optional [answering service](docs/answering.md).

## Connect your existing doorbell

1. Keep **Tuya** and the original device. In **Settings → Marketplace → Add from link**, enter `skstussy/ha-tuya-intercom`. Install **Tuya Intercom** and restart Home Assistant.
2. Open **Settings → Devices & services → Add integration → Tuya Intercom**. Select the doorbell picture event and accept the five-second pulse.
3. Find **Tuya Intercom Ring** in Entities. A new picture should turn it on briefly. Open its history to check short pulses. The camera stays in Tuya.

If you see a cloud credentials form instead, check whether the built-in picture event is enabled. [Installation and migration](docs/installation.md) · [Troubleshooting](docs/troubleshooting.md)

## Start with one press

You can run this check with Home Assistant’s [built-in Tuya integration](https://www.home-assistant.io/integrations/tuya/) before installing anything else.

1. Open **Settings → Devices & services → Devices** and select your doorbell. Look for **Doorbell picture** under **Events**.
2. Press the physical button once and watch the event time. Wait a few seconds, walk past the camera without pressing and check the time again.
3. If only the press changed the time, try the [test notification](docs/examples.md#test-a-notification). If both changed it, use the event as a picture alert. It cannot reliably tell you when a visitor rang.

## What works on my model?

| Feature | What to check |
| --- | --- |
| Live video | A linked Tuya app session, an administrator dashboard over HTTPS and a compatible H.264 WebRTC camera are required. |
| Doorbell activity | Check the **Doorbell picture** timestamp. Motion and message events can mean different things on different models. |
| Ring sensor | Choose a pulse of 1–60 seconds. A second picture restarts the timer. Generic motion events are ignored. |
| Recordings | Play existing HA clips and browse compatible SD cards via the linked app session. Direct live has no manual recording control. |
| Motion gallery | Read Tuya’s storage status and optionally keep the latest 20 motion snapshots in HA. |
| Doorbell speaker | Send local clips or TTS announcements through a compatible go2rtc audio return channel. |
| Audio Sentinel | Opt in to local recognition of up to 60 sounds. Use `tuya_intercom_sound` events in automations. |
| Answer and hang up | Optional cloud mode shows buttons only for recognized Boolean commands. The 83225EPC we inspected exposed neither command. |
| Two-way audio | Direct live uses the negotiated speaker channel for Talk. Verify speech at the door. |

[See the 83225EPC findings](docs/devices.md) and learn how to report another model without sharing camera data.

## Add a dashboard card

The incoming call alert works without adding a card. For on-demand viewing, add this manual card and replace the camera entity with yours.

```yaml
type: custom:tuya-intercom-card
entity: camera.front_door
```

See the [intercom card and mobile guide](docs/intercom-card.md) for phone alerts, storage, speaker announcements and Audio Sentinel. Snapshot capture and audio monitoring start off. Test these experimental features on your own doorbell.

**Optional OpenAPI mode** uses a separate [Tuya Developer Platform project](docs/configuration.md) for camera discovery, cloud status and compatible commands. Keep the linked event mode if you already have the camera and picture event in Home Assistant.

## Help and contributions

Read the [guides](docs/index.md) or [report an issue](https://github.com/skstussy/ha-tuya-intercom/issues). Include the model, versions and what changed during the press and walk-by tests. Keep device IDs, keys, raw diagnostics, images and stream links private.

Independent community project developed with generative AI assistance. [MIT license](LICENSE)

<p align="center">
  <strong>☕ Tip Me</strong> · <a href="https://ko-fi.com/skstussy43571">Ko-fi</a> · <a href="https://www.paypal.com/donate/?hosted_button_id=G2PU9CH6A53HU">PayPal</a>
</p>
