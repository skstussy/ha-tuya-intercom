# Answering service and voicemail

This experimental service runs in Home Assistant even when dashboards are closed. It starts off. Once enabled, it waits 18 seconds after Home Assistant receives a linked ring, then connects to the doorbell. The greeting starts when audio is ready. Choosing **Talk** on any connected dashboard claims the call, including while the microphone is connecting. A failed microphone request can therefore cancel automatic answering for that ring. **Listen**, viewing the camera and dismissing the alert leave the timer running. Pickup in Tuya Smart is invisible to HA.

## Before enabling

1. Confirm a physical button press fires the Ring sensor and a walk-by does not. **Test call** never starts the service.
2. Verify the separate go2rtc speaker connection. Direct live playback alone does not test this bridge. The service needs working return audio and a speaker that visitors can hear. A successful transmission alone cannot prove anyone heard the notice.
3. In **Settings → Voice assistants**, choose an English pipeline with two [Wyoming](https://www.home-assistant.io/integrations/wyoming/) engines running on hardware you trust. For example, use faster-whisper with a small English model and Piper with your preferred voice. See [HA local voice setup](https://www.home-assistant.io/voice_control/voice_remote_local_assistant/). The card reads the selected pipeline’s voice and languages. It leaves the recognition model, conversation agent and home controls untouched. Verify the Wyoming hosts are local. A remote Wyoming server would receive speech.
4. As an administrator open **Answering service**, choose the pipeline, close Live view and use **Test voice at door** at a suitable volume. This plays a fixed sample without turning on answering or recording. Confirm it is audible outside.
5. Optionally enter delivery instructions safe for anyone at the door. These words can be spoken to any visitor. Never enter codes, personal details or schedules. Select **Enable**. The choice survives restarts. **Turn off** cancels the current conversation and leaves saved messages intact.

## Test from indoors

Start with **Intercom controls → Answering service → Preview here**. Home Assistant generates the same fixed voice sample used for the outdoor test. Only this device plays it. You can leave Live view closed. The preview never requests a microphone, opens a camera connection or takes a call. Tap **Stop preview** or close the section to stop.

**Voice volume** starts at 65% on upgrade and saves automatically for this doorbell. It applies to previews, voice tests, **Speak via WebRTC** and automatic replies. **Speaker → Chimes & media** controls ordinary speaker playback. Setting it to zero also mutes the answering service.

The result shows the clip duration and peak level after applying **Voice volume**. A peak closer to 0 dBFS means a stronger digital signal. The slider scales announcements inside Home Assistant. It leaves Talk, the intercom’s hardware volume and your listening volume unchanged. If the preview sounds clear, voice generation is working.

### Optional outdoor check

1. Close Live view on all screens and close the camera in Tuya Smart. Wait for the previous connection to finish closing.
2. In **Intercom controls → Answering service**, check the selected pipeline and voice volume. **Test voice at door** sends a fixed sample from Home Assistant. Confirm only when it is appropriate to play audio outside.
3. Listen at the door, or use a different nearby microphone. Wait for the test to finish. The doorbell's own echo cancellation can suppress its speaker.

**Speak via WebRTC** sends an optional message from your dashboard. Leave the field blank for the short test. The browser and go2rtc packet counts measure transmission. Only a listener can confirm playback. Manual outdoor prompts are disabled while Live view is open on this dashboard.

## Automatic replies

To test automatic answering, leave camera views closed and press the physical bell once. Leave the call unanswered for 18 seconds plus connection time. **Test call** only tests the dashboard alert. **Talk** takes over from the service. Opening the video or using **Listen** alone leaves the timer running.

For unanswered rings Home Assistant connects to the matched go2rtc stream and keeps one WebRTC connection for all prompts. It waits for incoming audio before greeting. If WebRTC provides no audio frames within four seconds, it tries the linked camera's [Direct audio](live-view.md#direct-audio) connection when available. SD playback, another Direct audio session or a native diagnostic check can prevent this. The service releases its connections on pickup, completion or failure. Keep the service off until you have verified both directions and the voice is audible at the door.

## What visitors can ask

| Example | Response |
| --- | --- |
| What time is it? What day is it? | HA local time or date. |
| Where should I leave the parcel? | Your public instructions, or a request to follow the courier’s own policy. |
| How do I contact the owner? | Offers voicemail without giving out a phone number. |
| Who are you? How long can I talk? | Identifies the automated assistant or explains recording limits. |
| Leave a message | Announces recording and invites a message of up to 30 seconds. |
| No, cancel or goodbye | Ends the exchange. |

The speech model transcribes the question. Fixed English rules select an approved response. There is no open-ended chat or access to Assist actions. The service takes up to two short visitor turns, so the visitor can ask a question and then request voicemail. The recording ends after about three seconds of quiet or at 30 seconds. Noise may affect recognition and silence detection.

## Messages and privacy

When Home Assistant saves a recording, the administrator card shows **Voicemail saved** with the time and duration. Tap **Play** to listen in the banner. Use **Pause** or drag the progress bar to replay part of the message. If your browser asks for another tap, press **Play** again. The × stops playback and dismisses the notice on this card. The recording stays in the mailbox. Enable [phone alerts](intercom-card.md#phone-alerts) for a link to each new voicemail.

For earlier messages, open **Answering service → Private voicemail**, select a timestamp, choose **Load message** and press play. **Delete** removes the selected HA copy. Only administrators with access to the linked event and camera can load messages. The integration retains the latest ten WAV messages in private HA storage and drops the oldest when full. Removing the linked entry removes its mailbox. Protect HA storage and backups.

No visitor transcript is saved by this integration. The doorbell stream can still travel through Tuya. Speech providers, device recording and backups have independent retention settings. Only enable recording where permitted. The HA event `tuya_intercom_voicemail` includes the camera entity and Unix timestamp. It carries no recording or transcript.

If speech recognition times out or the service is unavailable on the first question, the assistant asks the visitor to repeat it once. This uses the second turn. Recording still requires an explicit request and a spoken recording notice. If recognition fails again, check the local speech service and its Wyoming connection in Home Assistant.

Check the status on the card after a trial. If the microphone, local pipeline, WebRTC speaker or verified stream fails, fix that stage before relying on automatic answering. To take over, open **Incoming call** or **Live view** and choose **Talk**.
