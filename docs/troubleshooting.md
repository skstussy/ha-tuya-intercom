# Troubleshooting

## Marketplace cannot find the repository

Confirm the repository is public. Your own GitHub login can see private code that Marketplace cannot read. If an old installation reports a missing version, check the repository visibility, branch and release list before reinstalling. Keep a backup of the current files.

## Tuya Intercom does not appear after installation

Check the [folder layout](installation.md#private-or-manual-installation) and restart Home Assistant. Look in **Settings → System → Logs** for `tuya_intercom`. The built-in **Tuya** integration is a separate entry.

## I have a camera but no Doorbell picture

Inspect the device’s events and disabled entities. Check the names in `status` and `status_range` in a local device diagnostic. If `doorbell_pic` is missing, try a physical press and check again. A camera alone does not establish event support.

## The form asks for an Access ID

Check that Tuya Intercom is at least 0.2.0 and Home Assistant has restarted after installation. If no enabled Tuya picture event is found, setup opens the cloud form. Cancel it, check the built-in Tuya integration, and try adding Tuya Intercom again. A linked entry needs no developer credentials.

## The Ring sensor is off or unavailable

Check the sensor’s `source_entity` attribute in **Developer tools → States**. The source must send a fresh timestamp with event type `triggered`. The sensor ignores direct transitions from unavailable and updates older than ten seconds. If the event updates but the sensor seems off, look in History for a short pulse. Reload the integration after renaming the source.

## The automation fires on motion or reconnect

Check the event that changed in **Activity**, then inspect the automation trace. Confirm the selected entity is **Doorbell picture**. The 0.1.0 Ring sensor can trigger on motion. A picture can also be generated on reconnect by some devices. Repeat the [device test](devices.md) and disable the automation if it is unreliable.

## Motion is on but the gallery is empty

Check **Recording & motion → Motion alarm** and **Motion gallery → Save motion photos** separately. **Auto off** means earlier pictures remain visible but no new automatic photos are saved. Older versions through 0.3.2 forgot this setting on restart.

Walk across the camera view without ringing. Look for a new **Last motion report** time. If it stays unchanged, check sensitivity and motion events in Tuya Smart. If the time advances but a picture is missing, allow ten seconds between attempts and try **Take photo** to test the camera connection. SD clips are separate and can be checked in Tuya Smart.

## Ring works but no incoming call appears

Refresh every dashboard after the update. Check that the linked picture event and a single enabled Tuya camera belong to the same device. The viewing account needs access to the Ring sensor, event and camera. Open the camera directly to test playback. Suspended browsers can miss live events. See [live view and talk](live-view.md) for audio and discovery checks.

## The visitor hears me but I hear nothing

Check the phone’s media volume and audio output. Tap **Listen** if the player asks for it. **Receiving sound** means the incoming WebRTC track carries audio energy. A silent track or missing packets points to the camera or stream. Compare the result in Tuya Smart. Test chimes and speech travel in the opposite direction.

## Live view works but Ring and SD status are unavailable

The [Direct live session](live-view.md) uses a separate Tuya app authorization. Ring and status updates also depend on the original Tuya integration. Check **Settings → Devices & services → Tuya**. If the entry failed to load and logs show `1108 uri path invalid`, wait a few minutes and use **Reload** on the affected Tuya entry. A single failed request can interrupt setup for all devices on that account. See [Home Assistant issue 198583](https://github.com/home-assistant/core/issues/198583).

After the hub recovers, confirm SD status and test a new physical press. The linked picture event and the Tuya Smart stream do not require an IoT Core developer subscription. Project subscription errors in API Explorer apply to the separate developer API.

## Cloud login works but there are no entities

Check the project’s linked account and data center. Try a specific Device ID if automatic discovery misses the device. Check project authorization and remaining API quota if updates stop. Reload the entry once and check for a redacted error code.

## The camera is idle or the call buttons do nothing

Open the camera and check playback. *Idle* describes the current state. It does not confirm that a stream can start. Cloud video needs a compatible camera and stream permissions. Use the original Tuya app for calls if there is no supported command or audio path.

## Report a problem

[Open an issue](https://github.com/skstussy/ha-tuya-intercom/issues) with your model, versions, setup path, expected result and actual result. Include only the relevant field names or a short sanitized error. Version 0.1.0 debug logs can include signed stream URLs. Never post the original logs or diagnostics.
