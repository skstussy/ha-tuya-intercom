# Answering service and voicemail

This experimental service runs in Home Assistant even when dashboards are closed. It starts off. Once enabled, it waits 20 seconds after a linked ring. Choosing **Talk** on any connected dashboard claims the call, including while the microphone is connecting. A failed microphone request can therefore cancel automatic answering for that ring. **Listen**, viewing the camera and dismissing the alert leave the timer running. Pickup in Tuya Smart is invisible to HA.

## Before enabling

1. Confirm a physical button press fires the Ring sensor and a walk-by does not. **Test call** never starts the service.
2. Verify **Live view → Listen** and **Talk**. The service needs working return audio and a speaker that visitors can hear. A successful transmission alone cannot prove anyone heard the notice.
3. In **Settings → Voice assistants**, choose an English pipeline with two [Wyoming](https://www.home-assistant.io/integrations/wyoming/) engines running on hardware you trust. For example, use faster-whisper with a small English model and Piper with your preferred voice. See [HA local voice setup](https://www.home-assistant.io/voice_control/voice_remote_local_assistant/). The card reads the selected pipeline’s voice and languages. It leaves the recognition model, conversation agent and home controls untouched. Verify the Wyoming hosts are local. A remote Wyoming server would receive speech.
4. As an administrator open **Answering service**, choose the pipeline, close Live view and use **Test voice at door** at a suitable volume. This plays a fixed sample without turning on answering or recording. Confirm it is audible outside.
5. Optionally enter delivery instructions safe for anyone at the door. These words can be spoken to any visitor. Never enter codes, personal details or schedules. Select **Enable**. The choice survives restarts. **Turn off** cancels the current conversation and leaves saved messages intact.

## Test from indoors

Start with **Intercom controls → Answering service → Preview here**. Home Assistant generates the same fixed voice sample used for the outdoor test. Only this device plays it. You can leave Live view closed. The preview never requests a microphone, opens a camera connection or takes a call. Tap **Stop preview** or close the section to stop.

**Voice volume** starts at 65% on upgrade and saves automatically for this doorbell. It applies to previews, voice tests, **Speak via WebRTC** and automatic replies. **Speaker → Chimes & media** controls ordinary speaker playback. Setting it to zero also mutes the answering service.

The result shows the clip duration and peak level after applying **Voice volume**. A peak closer to 0 dBFS means a stronger digital signal. The slider scales announcements inside Home Assistant. It leaves Talk, the intercom’s hardware volume and your listening volume unchanged. If the preview sounds clear, voice generation is working.

### Optional outdoor check

1. Use one dashboard. Close other camera views, including Tuya Smart. Select **Live view → Listen** and wait for **Receiving sound**. Leave **Talk** off.
2. On the same screen, expand **Intercom controls → Answering service**. Check the selected voice, then choose **Test voice at door**. Confirm only when it is appropriate to play a short sentence **outside**. Wait for **Finishing speaker playback** to clear. The sender stays connected for four extra seconds to give the doorbell time to play the last words.
3. Listen for the doorbell microphone to pick up the sentence. Echo cancellation can remove it, so a silent return is inconclusive. The card checks the outgoing audio when the clip ends. **Stop sending**, **Talk** or **End call** interrupts the test.

**Browser** reports the change in audio packets sent over WebRTC. **go2rtc** reports the change on the matched Tuya audio sender when a single counter is available. A zero count warrants checking that stage. An unavailable count means the path could not be measured. The counts are sampled independently and can include silence or other audio on the same stream. They cannot confirm physical playback.

The test always uses the fixed sentence. For a custom announcement use **Speak via WebRTC**. Both share the current WebRTC Talk sender when Live view is open on the same dashboard. If Talk is on, confirming the message stops your microphone, including a paused mic. Cancelling leaves Talk unchanged. Video and Listen stay on. Tap **Talk** to speak again or interrupt the message. Sending a message by itself never requests your microphone or claims a ring. A player without a usable sender asks you to wait or close Live view. A different phone or tab cannot share this connection.

## Automatic replies

With Live view closed, **Test voice at door** checks Home Assistant’s own WebRTC sender. It sends a fixed sample without starting speech recognition. This is a separate check from the indoor test.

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

Open **Answering service → Private voicemail**, select a timestamp, choose **Load message** and press play. **Delete** removes the selected HA copy. Only administrators with access to the linked event and camera can load messages. The integration retains the latest ten WAV messages in private HA storage and drops the oldest when full. Removing the linked entry removes its mailbox. Protect HA storage and backups.

No visitor transcript is saved by this integration. The doorbell stream can still travel through Tuya. Speech providers, device recording and backups have independent retention settings. Only enable recording where permitted. The HA event `tuya_intercom_voicemail` includes the camera entity and Unix timestamp. It carries no recording or transcript.

Check the status on the card after a trial. If the microphone, local pipeline, WebRTC speaker or verified stream fails, fix that stage before relying on automatic answering. To take over, open **Incoming call** or **Live view** and choose **Talk**.
