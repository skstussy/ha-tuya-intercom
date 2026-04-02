# Tuya Intercom Home Assistant Starter

This ZIP contains a **starter custom integration** for Home Assistant aimed at Tuya intercom and doorbell devices.

## What it includes

- Config flow for Tuya cloud credentials
- Signed Tuya OpenAPI requests
- Device discovery polling
- Camera entity scaffold with stream allocation call
- Ring binary sensor scaffold
- Answer and hangup button scaffolds
- Debug-friendly structure for expanding toward walkie-talkie support

## Important limitations

This package is a **starter framework**, not a guaranteed fully working production integration for every Tuya intercom model.

Tuya intercom support is highly device-specific. In particular:

- Device discovery may need a different Tuya endpoint depending on your cloud project/account-linking setup
- Stream allocation responses vary by product family
- Ring/answer/hangup command codes vary by device
- Walkie-talkie / two-way audio is **not implemented** in this starter package

## Install

1. Unzip the package.
2. Copy `custom_components/tuya_intercom` into your Home Assistant `custom_components` folder.
3. Restart Home Assistant.
4. Add the integration from **Settings → Devices & Services**.
5. Enter your Tuya Access ID, Access Secret, and regional endpoint.

## Suggested logger settings

Add this to your `configuration.yaml` while testing:

```yaml
logger:
  default: info
  logs:
    custom_components.tuya_intercom: debug
```

## Recommended next debugging steps

After installation, capture and inspect:

- the returned device list
- `/devices/{id}/status`
- `/devices/{id}/functions`
- the stream allocation response

Those responses will let you map the exact DP codes and complete stream/talk support for your model.
