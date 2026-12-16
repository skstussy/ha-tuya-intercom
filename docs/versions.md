# Versions and test status

## 0.1.0 starter

The repository’s original experimental build provides a developer project configuration form, signed Tuya requests, device polling and initial camera, ring and call entities. It has no verified end-to-end call support.

Known limitations include token expiry, missed camera categories, false rings from motion, guessed call commands and device-specific streaming failures. Use the [built-in event test](devices.md) to establish what your doorbell reports independently.

## 0.2.0

See the [0.2.0 release](https://github.com/skstussy/ha-tuya-intercom/releases/tag/0.2.0).

- Select an existing Tuya **Doorbell picture** event without another login. The existing camera stays in Tuya.
- Turn a new picture timestamp into a Ring sensor pulse. The default is five seconds. Another event extends the pulse.
- Ignore unchanged timestamps, stale events and direct transitions from unavailable.
- In optional cloud mode, select a device by ID, renew expired tokens and show call buttons only for recognized Boolean commands.
- Export status and command names without copying picture data or credential values.

## 0.3.0

See the [release notes](release.md) and [live view guide](live-view.md). Linked rings open the paired camera on connected dashboards. A dashboard card offers on-demand viewing. Two-way audio uses native WebRTC or a matching go2rtc stream.

## 0.3.1

If the original Tuya camera stalls, ends or shows only a preview, the popup can use the matched go2rtc stream for receive-only playback. It checks the device match before connecting. Microphone access remains a separate user action.

## 0.3.2

Verify an active Tuya source against the saved go2rtc configuration when playback hides the source URL. Test the popup locally and check the latest ring result on this screen.

### Test coverage

| Check | Evidence |
| --- | --- |
| Event selection, timing, cloud responses, stream matching, SD status and sound events | 24 offline tests. |
| Home Assistant event handling | On Core 2026.12.2 a simulated event produced a pulse, a timed reset and clean recovery after a disconnect. |
| Device capabilities | One 83225EPC diagnostic confirmed the built-in camera and picture event. |
| Button press versus motion | One 83225EPC running 0.2.0 pulsed for five seconds on press and stayed off on a walk-by. |
| Dashboard and permissions | Automated tests use simulated cameras and users. |
| Live upgrade, video and two-way audio | Physical verification in Home Assistant pending. |

Check [GitHub Releases](https://github.com/skstussy/ha-tuya-intercom/releases) before upgrading. A version number in a manifest does not establish that a release has been published.
