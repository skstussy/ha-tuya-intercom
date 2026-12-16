<p align="center">
  <img src="IMG/tuya-intercom.png" width="360" alt="Tuya Intercom">
</p>

# Tuya Intercom for Home Assistant

Find out what your Tuya video doorbell sends when someone presses the button. Keep your existing camera, check the event history and build a Home Assistant notification that you can test at the door.

[Installation](docs/installation.md) · [Device support](docs/devices.md) · [Dashboard and alerts](docs/examples.md) · [Troubleshooting](docs/troubleshooting.md) · [Releases](https://github.com/skstussy/ha-tuya-intercom/releases)

**Project status** · [0.1.0](docs/versions.md) is an experimental Tuya OpenAPI integration. The [0.2.0 preview](docs/versions.md#020-preview) adds a short Ring signal from an existing Tuya event. It has passed simulated tests and is awaiting a physical doorbell test. It is not included in 0.1.0.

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
| Ring sensor | The 0.1.0 sensor can mistake motion for a press. The planned 0.2.0 sensor follows fresh picture events for 1–60 seconds. |
| Answer and hang up | The 83225EPC we inspected exposed neither command. Buttons in 0.1.0 can appear even when the hardware lacks support. |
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

**Trying the custom integration?** Follow the [installation guide](docs/installation.md) for Marketplace, HACS or a private manual install. Version 0.1.0 requires a separate Tuya Developer Platform project. Back up your configuration before replacing an existing installation.

## Help and contributions

Read the [guides](docs/index.md) or [report an issue](https://github.com/skstussy/ha-tuya-intercom/issues). Include the model, versions and what changed during the press and walk-by tests. Keep device IDs, keys, raw diagnostics, images and stream links private.

Independent community project developed with generative AI assistance. [Ko-fi](https://ko-fi.com/skstussy43571) · [PayPal](https://www.paypal.com/donate/?hosted_button_id=G2PU9CH6A53HU) · [MIT license](LICENSE)
