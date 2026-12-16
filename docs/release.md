# Tuya Intercom 0.5.4

After restarting Home Assistant, refresh your dashboard. With your existing QR link, open **Call diagnostics → Check support** to see whether your doorbell offers answer feedback. **Read call status** checks what Tuya currently reports. Both are read-only and require administrator access and camera control.

On supported products, **Enable one pickup** lets an administrator test sending an answer to Tuya when **Talk** starts on a new ring. This is off by default. No background camera connection is added. Talk also requests browser echo cancellation and noise suppression.

Native pickup remains experimental. **End call** releases HA media. There is no verified physical hang-up command for this call type. [Test instructions and limitations](https://github.com/skstussy/ha-tuya-intercom/blob/0.5.4/docs/intercom-card.md#call-diagnostics)
