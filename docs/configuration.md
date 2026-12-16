# Tuya cloud setup

Version 0.1.0 uses Tuya OpenAPI. If you only want the [dashboard and picture alert](examples.md), your existing Home Assistant Tuya connection may already provide everything you need.

## Connect a developer project

1. In the [Tuya Developer Platform](https://platform.tuya.com/), open your cloud project. Check that the linked app account lists the doorbell and the project has permission to read its devices and status.
2. Find the project’s **Access ID**, **Access Secret** and **data center**. Use the [OpenAPI endpoint for that data center](https://developer.tuya.com/en/docs/iot/api-request?id=Ka4a8uuo1j4t4). The default in 0.1.0 is Central Europe. Confirm the region in your project before using it.
3. In **Settings → Devices & services → Add integration → Tuya Intercom**, enter those three values. Enter credentials only in your own Home Assistant instance. Use the exact HTTPS host published by Tuya.
4. Open the new integration entry. Check whether it found the doorbell and whether its entities update after a real press.

The mobile app’s login password and Home Assistant’s Tuya user code cannot substitute for the developer project credentials. Keep configuration backups private.

## What the starter does

The starter polls every 15 seconds. It requests the device list, then status and function data for each returned device. This can consume API quota quickly on larger accounts. A successful login can still return no devices.

Version 0.1.0 filters by device name and category. Category `sp` and names containing a space like “Door Bell” can be missed. A Ring sensor can also match motion or alarm fields. Compare it with the built-in picture event before using it.

Avoid pressing the starter’s call buttons unless the actual commands and their values have been confirmed for your device. The starter can try a guessed code. Two-way audio is unavailable.
