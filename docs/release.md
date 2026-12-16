# Tuya Intercom 0.6.0

## Test your voice assistant from indoors

Open **Live view → Listen** and wait for **Receiving sound**. Leave **Talk** off. On the same dashboard, choose **Intercom controls → Answering service → Test voice at door**. Confirm to play a short sentence at the outdoor speaker. Echo cancellation may prevent you hearing it back.

The test, **Speak via WebRTC** and **WebRTC chime** can now use the open Talk connection without requesting your microphone or interrupting video. Starting Talk or ending the call stops the announcement.

## Unanswered calls and Direct audio

- With Live view closed, **Test voice at door** uses Home Assistant’s WebRTC sender. Automatic replies use one connection for the conversation and can use linked Direct audio when WebRTC has no return audio.
- After an unexpected disconnect or audio timeout, Direct audio tries to reconnect once. The original two-minute dashboard listening limit still applies.

Restart Home Assistant Core once after updating and refresh the dashboard. The integration adds an aiortc dependency. Your existing pipeline and camera link are retained. Verify the outdoor speaker before relying on automatic replies. [Answering service guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.6.0/docs/answering.md)
