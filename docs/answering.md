# Answering service and voicemail

This experimental service runs in Home Assistant even when dashboards are closed. It starts off. Once enabled, it waits 20 seconds after a linked ring. Choosing **Talk** on any connected dashboard claims the call, including while the microphone is connecting. A failed microphone request can therefore cancel automatic answering for that ring. **Listen**, viewing the camera and dismissing the alert leave the timer running. Pickup in Tuya Smart is invisible to HA.

## Before enabling

1. Confirm a physical button press fires the Ring sensor and a walk-by does not. **Test call** never starts the service.
2. Verify **Live view → Listen** and **Speaker → Test chime** with someone outside. Confirm the volume is audible. The service needs incoming go2rtc audio and a working speaker return path. A successful clip request alone cannot prove the visitor heard the notice.
3. In **Settings → Voice assistants**, choose an English pipeline with two [Wyoming](https://www.home-assistant.io/integrations/wyoming/) engines running on hardware you trust. For example, use faster-whisper with a small English model and Piper with your preferred voice. See [HA local voice setup](https://www.home-assistant.io/voice_control/voice_remote_local_assistant/). The card reads the selected pipeline’s voice and languages. It leaves the recognition model, conversation agent and home controls untouched. Verify the Wyoming hosts are local. A remote Wyoming server would receive speech.
4. As an administrator open **Answering service**, choose the pipeline and use **Test voice at door** at a suitable volume. This plays a fixed sample without turning on answering or recording. Confirm it is audible outside.
5. Optionally enter delivery instructions safe for anyone at the door. These words can be spoken to any visitor. Never enter codes, personal details or schedules. Select **Enable**. The choice survives restarts. **Turn off** cancels the current conversation and leaves saved messages intact.

### When Talk works but the voice test is silent

Try **Speak via WebRTC** on the open dashboard. Leave the message blank for a sample or enter a short announcement. This sends synthesized speech through the browser’s Talk connection without opening your microphone. Keep the screen in the foreground until it finishes. This manual test does not enable the service or take the call. Automatic replies still need the backend speaker. Keep answering off until **Test voice at door** is audible outside.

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

Check the status on the card after a trial. If the microphone, local pipeline, authenticated speaker clip or verified stream fails, fix that stage before relying on automatic answering. To take over, open **Incoming call** or **Live view** and choose **Talk**.
