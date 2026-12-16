# Versions and test status

## 0.1.0 starter

The repository’s original experimental build provides a developer project configuration form, signed Tuya requests, device polling and initial camera, ring and call entities. It has no verified end-to-end call support.

Known limitations include token expiry, missed camera categories, false rings from motion, guessed call commands and device-specific streaming failures. Use the [built-in event test](devices.md) to establish what your doorbell reports independently.

## 0.2.0

See [setup and changes](release.md). Hardware validation is still needed on each model.

- Select an existing Tuya **Doorbell picture** event without another login. The existing camera stays in Tuya.
- Turn a new picture timestamp into a Ring sensor pulse. The default is five seconds. Another event extends the pulse.
- Ignore unchanged timestamps, stale events and direct transitions from unavailable.
- In optional cloud mode, select a device by ID, renew expired tokens and show call buttons only for recognized Boolean commands.
- Export status and command names without copying picture data or credential values.

### What still needs testing

| Check | Evidence |
| --- | --- |
| Event selection, pulse timing, token renewal and response parsing | 14 offline tests passed. |
| Home Assistant event handling | On Core 2026.12.2 a simulated event produced a pulse, a timed reset and clean recovery after a disconnect. |
| Device capabilities | One 83225EPC diagnostic confirmed the built-in camera and picture event. |
| Install, restart and reload | Live upgrade verification pending. |
| Button press versus motion | Physical comparison pending. |
| Live video and call controls | No verified model-specific result. Two-way audio is unsupported. |

Check [GitHub Releases](https://github.com/skstussy/ha-tuya-intercom/releases) before upgrading. A version number in a manifest does not establish that a release has been published.
