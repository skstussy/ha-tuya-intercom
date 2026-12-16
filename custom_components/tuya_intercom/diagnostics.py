"""Return capability names only, never device IDs, credentials, values or URLs."""

from .const import CONF_PULSE, CONF_SOURCE, DOMAIN


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    if CONF_SOURCE in entry.data:
        return {
            "source": "tuya_doorbell_picture",
            "pulse_seconds": entry.data[CONF_PULSE],
        }
    coordinator = hass.data[DOMAIN][entry.entry_id]
    return {
        "devices": [
            {
                "category": device["category"],
                "online": device["online"],
                "has_uid": bool(device["uid"]),
                "status_codes": sorted(device["status"] or {}),
                "functions": [
                    {"code": f.get("code"), "type": f.get("type")}
                    for f in device["functions"]
                ],
            }
            for device in coordinator.data.values()
        ]
    }
