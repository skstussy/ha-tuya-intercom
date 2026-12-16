# Troubleshooting

## Marketplace cannot find the repository

Confirm the repository is public. Your own GitHub login can see private code that Marketplace cannot read. If an old installation reports a missing version, check the repository visibility, branch and release list before reinstalling. Keep a backup of the current files.

## Tuya Intercom does not appear after installation

Check the [folder layout](installation.md#private-or-manual-installation) and restart Home Assistant. Look in **Settings → System → Logs** for `tuya_intercom`. The built-in **Tuya** integration is a separate entry.

## I have a camera but no Doorbell picture

Inspect the device’s events and disabled entities. Check the names in `status` and `status_range` in a local device diagnostic. If `doorbell_pic` is missing, try a physical press and check again. A camera alone does not establish event support.

## The automation fires on motion or reconnect

Check the event that changed in **Activity**, then inspect the automation trace. Confirm the selected entity is **Doorbell picture**. The 0.1.0 Ring sensor can trigger on motion. A picture can also be generated on reconnect by some devices. Repeat the [device test](devices.md) and disable the automation if it is unreliable.

## Cloud login works but there are no entities

Check the project’s linked account and data center. The starter’s discovery endpoint and name filter can miss devices. If updates stop later, the starter does not renew expired tokens automatically. Reload the entry once and check for a redacted error code.

## The camera is idle or the call buttons do nothing

Open the camera and check playback. *Idle* describes the current state. It does not confirm that a stream can start. Cloud video needs a compatible camera and stream permissions. Use the original Tuya app for calls if there is no supported command or audio path.

## Report a problem

[Open an issue](https://github.com/skstussy/ha-tuya-intercom/issues) with your model, versions, setup path, expected result and actual result. Include only the relevant field names or a short sanitized error. Version 0.1.0 debug logs can include signed stream URLs. Never post the original logs or diagnostics.
