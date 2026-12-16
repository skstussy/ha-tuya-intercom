# Tuya cloud setup

Use this optional connection only if you need direct access to Tuya OpenAPI. If you have a **Doorbell picture** event, [linked mode](installation.md) can add a Ring sensor using the existing Tuya connection.

## Connect a developer project

1. In the [Tuya Developer Platform](https://platform.tuya.com/), open your cloud project. Check that the linked app account lists the doorbell and the project has permission to read its devices and status.
2. Find the project’s **Access ID**, **Access Secret** and **data center**. Check [Tuya’s data center list](https://developer.tuya.com/en/docs/iot/api-request?id=Ka4a8uuo1j4t4). The default is Central Europe.
3. In **Settings → Devices & services → Add integration → Tuya Intercom**, select **Tuya OpenAPI** if a source menu appears. Enter the project credentials in Home Assistant and select the matching region. An optional Device ID limits discovery to one device.
4. Open the new integration entry. Check whether it found the doorbell and whether its entities update after a real press.

The mobile app’s login password and Home Assistant’s Tuya user code cannot substitute for the developer project credentials. Keep configuration backups private.

## How cloud mode works

The integration polls the selected device or pages through linked accounts every 15 seconds. It reuses status included in device responses when possible, caches commands and renews access tokens. Polling counts toward project quotas and can miss short signals. Reload the entry after changing the available devices or commands.

The Ring sensor follows known call fields or a changed doorbell picture. Missing data can leave the state unknown. Generic alarms and motion fields are ignored. Test your model before depending on the result.

Camera playback requires compatible Tuya stream permissions. Call buttons appear only for recognized Boolean commands. Check the meaning of each command on your device before using it. Two-way audio is unavailable.
