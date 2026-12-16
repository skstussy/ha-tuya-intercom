# Device support

## Test a press and a walk-by

Open your doorbell in **Settings → Devices & services → Devices**. Keep its **Activity** panel visible. Record the time of the most recent **Doorbell picture** event before you start.

| Test | Expected result for a useful ring signal |
| --- | --- |
| Press the physical button once | A new picture event appears close to the press. |
| Wait for the device to settle, then walk past without pressing | The picture event time stays the same, even if a motion event appears. |
| Press again | A second picture event appears with a new time. |
| Check after a normal restart | Restoring the previous event should not count as a new visitor. |

If the results vary, call the automation a **picture alert**. For example, a device that takes pictures whenever it wakes can send an event without anyone pressing the button. The [automation example](examples.md) is deliberately worded for this case.

## Tuya 83225EPC

One device reported category `sp` in Home Assistant Core 2026.12.2. The table summarizes the built-in Tuya device diagnostics. Different firmware or account permissions may change what appears.

| Signal or capability | What we observed |
| --- | --- |
| Camera | The built-in stream returned HTTP 404. On 0.3.1 the Intercom card played live video in Chrome using the matched Tuya Smart stream in go2rtc. |
| SD card | Inserting the card changed `sd_status` from 5 to 1. The card reported capacity and free space while recording remained off. |
| `doorbell_pic` | A **Doorbell picture** event had fired. The trigger type was `triggered`. |
| `alarm_message` | **Doorbell message** existed with an unknown state. |
| `doorbell_active` | A string field was present. Its value did not establish a reliable press signal. |
| `movement_detect_pic` | A separate motion picture field was present. |
| Commands | Motion sensitivity, motion alarm, motion recording, video recording, recording mode and storage formatting. No answer or hangup command appeared. |

In a separate test on 0.2.0, a physical press turned the Ring sensor on for five seconds. A walk-by left it off. Talk works in the Tuya Smart app on this unit. The [Intercom player](live-view.md) received an audio track during muted playback. Confirm audibility in each direction with someone at the door.

On 0.4.0, phone Talk reached the door speaker. During passive listening, go2rtc 1.10.0 advertised incoming PCMU at 8 kHz. Both HD and SD tests showed video packets and no incoming microphone packets. The owner confirmed that an answered call in Tuya Smart carried sound both ways. Check passive listening separately from a two-way call.

On 0.4.2, a physical press with the camera idle produced the normal dialing sound and a dashboard alert. The visitor heard phone Talk. The bridge received only one microphone packet during the call and returned to zero viewers after hang-up. Incoming sound through the alternate stream remains unverified.

On 0.4.3, the owner heard outdoor sound through **Listen** without selecting the alternate audio route. The cause of earlier silence remains unknown. Simultaneous two-way audio, manual clips and native SD reads still require an on-device test.

On 0.5.3 the linked SD reader opened a recording. A physical call appeared as Tuya message 43 with type `doorbell`. The outdoor indicator cleared when the owner answered in Tuya Smart, before using Talk. The short comparison trace showed no matching 308 event. The built-in integration’s command list alone cannot confirm whether the app account offers answer feedback.

## Report another model

Use the device’s **Download diagnostics** action locally. For a public issue, type only the model, firmware if known, Home Assistant version, integration version and relevant field names from `status` and `function`. Include the results of the three physical tests above.

Keep the original export private. It can include identifiers, account details, network information and media. Do not attach a full diagnostic file, a signed video URL or a photo.
