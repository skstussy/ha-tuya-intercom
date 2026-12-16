# Tuya Intercom 0.5.1

When someone answers an incoming call with **Talk** and the microphone goes live, other connected HA dashboards clear the matching banner and show **Answered in HA**. Opening video or tapping **Listen** leaves the other alerts alone.

Administrators can open **Call diagnostics** to watch for doorbell events for two minutes. **Watch HA + Tuya** optionally uses the existing SD account link. It sends no answer, reject or hang-up commands. Jarvis keeps its existing settings. Tuya Smart may continue ringing and the physical call may remain active after closing HA.

The SD reader now distinguishes recognized login, camera connection, unsupported protocol and timeline errors. Device compatibility still needs verification.

Update, restart Home Assistant and refresh each dashboard. Your existing card and SD link stay in place. [Call diagnostics guide](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.1/docs/intercom-card.md#call-diagnostics)
