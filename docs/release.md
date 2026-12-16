# Tuya Intercom 0.2.0

Use **Doorbell picture** from Home Assistant’s built-in Tuya integration to create a **Tuya Intercom Ring** sensor without another Tuya login.

1. Keep the built-in **Tuya** integration and doorbell. Install **Tuya Intercom** from `skstussy/ha-tuya-intercom` in Marketplace and restart Home Assistant.
2. Open **Settings → Devices & services → Add integration → Tuya Intercom**. Select the picture event for your doorbell and accept the five-second duration.
3. Press the button. Check that the Ring sensor turns on and returns to off. Walk past without pressing to check for false alerts. Some models send pictures for other reasons.

The optional cloud mode renews tokens, supports direct device selection and limits call buttons to recognized Boolean commands. The inspected 83225EPC reported no answer or hangup commands. Two-way audio remains unsupported.

This experimental version needs a physical press test on each model. Keep a backup before upgrading.
