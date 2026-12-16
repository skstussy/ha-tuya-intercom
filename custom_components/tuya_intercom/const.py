"""Constants for Tuya Intercom."""

DOMAIN = "tuya_intercom"
PLATFORMS = ["camera", "binary_sensor", "button"]
DEFAULT_NAME = "Tuya Intercom"
CONF_ACCESS_ID = "access_id"
CONF_ACCESS_SECRET = "access_secret"
CONF_ENDPOINT = "endpoint"
CONF_DEVICE_ID = "device_id"
CONF_SOURCE = "source"
CONF_PULSE = "pulse_seconds"
OPENAPI = "openapi"
DEFAULT_SCAN_INTERVAL = 15

ENDPOINTS = {
    "https://openapi.tuyaeu.com": "Central Europe",
    "https://openapi-weaz.tuyaeu.com": "Western Europe",
    "https://openapi.tuyaus.com": "Western America",
    "https://openapi-ueaz.tuyaus.com": "Eastern America",
    "https://openapi.tuyain.com": "India",
    "https://openapi-sg.iotbing.com": "Singapore",
    "https://openapi.tuyacn.com": "China",
}
