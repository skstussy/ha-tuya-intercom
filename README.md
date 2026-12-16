<p align="center">
  <img src="IMG/tuya-intercom.png" width="360" alt="Tuya Intercom">
</p>

# Tuya Intercom for Home Assistant

Find out what your Tuya video doorbell sends when someone presses the button. Keep your existing camera, check the event history and build a Home Assistant notification that you can test at the door.

[Installation](docs/installation.md) · [Device support](docs/devices.md) · [Dashboard and alerts](docs/examples.md) · [Troubleshooting](docs/troubleshooting.md) · [Releases](https://github.com/skstussy/ha-tuya-intercom/releases)

**[Tuya Intercom 0.2.0](docs/release.md)** adds a Ring binary sensor to Home Assistant using your existing Tuya **Doorbell picture** event. It requires no second login and makes no extra cloud requests in this mode. The signal is experimental. Verify which actions produce a picture on your device.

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
| Live video | Open the camera in Home Assistant and confirm it plays. The *Idle* state alone tells you little about playback. |
| Doorbell activity | Check the **Doorbell picture** timestamp. Motion and message events can mean different things on different models. |
| Ring sensor | Choose a pulse of 1–60 seconds. A second picture restarts the timer. Generic motion events are ignored. |
| Answer and hang up | Optional cloud mode shows buttons only for recognized Boolean commands. The 83225EPC we inspected exposed neither command. |
| Two-way audio | Currently unsupported. |

[See the 83225EPC findings](docs/devices.md) and learn how to report another model without sharing camera data.

## Add a dashboard card

Replace these example entity IDs with yours. This card uses Home Assistant’s own dashboard controls.

```yaml
type: picture-glance
title: Front door
camera_image: camera.front_door
camera_view: live
entities:
  - event.front_door_doorbell_picture
```

**Optional OpenAPI mode** uses a separate [Tuya Developer Platform project](docs/configuration.md) for camera discovery, cloud status and compatible commands. Keep the linked event mode if you already have the camera and picture event in Home Assistant.

## Help and contributions

Read the [guides](docs/index.md) or [report an issue](https://github.com/skstussy/ha-tuya-intercom/issues). Include the model, versions and what changed during the press and walk-by tests. Keep device IDs, keys, raw diagnostics, images and stream links private.

Independent community project developed with generative AI assistance. [Ko-fi](https://ko-fi.com/skstussy43571) · [PayPal](https://www.paypal.com/donate/?hosted_button_id=G2PU9CH6A53HU) · [MIT license](LICENSE)
