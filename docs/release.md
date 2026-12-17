# Tuya Intercom 0.6.8

## Audio Sentinel and the doorbell button

> **Known issue** — On affected models, the physical doorbell button won’t work while Sentinel is listening. Only enable Sentinel if you don’t need the doorbell to ring.

The dashboard now shows this warning beside **Start monitoring** and **Stop monitoring**. We observed the issue while using Direct audio. When the device fails to report a button press, Home Assistant can’t alert you or start the answering service.

## After updating

Restart Home Assistant Core and refresh the dashboard on each device. This update keeps your existing monitoring setting.

If you rely on the doorbell button and Sentinel is running, open **Intercom controls → Audio Sentinel**, choose **Stop monitoring** and test the button.
