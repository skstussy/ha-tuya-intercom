"""Decode read-only Tuya storage reports without treating missing data as absence."""

STATES = {
    "1": "Ready",
    "2": "Card error",
    "3": "Low space",
    "4": "Formatting",
    "5": "No card detected",
}


def card_status(device):
    if not device or not device.online:
        return {"state": "Unavailable"}
    status = device.status
    result = {"state": STATES.get(str(status.get("sd_status")), "Unknown")}
    if isinstance(recording := status.get("record_switch"), bool):
        result["recording"] = recording
    return result


def motion_update(changes, times, now_ms, last_ms):
    """Tuya may use the same picture marker for separate live reports."""
    key = "movement_detect_pic"
    if not changes or key not in changes:
        return None
    stamp = (times or {}).get(key)
    if stamp is None:
        stamp = now_ms
    if not isinstance(stamp, (int, float)):
        return None
    if stamp < 10**11:
        stamp *= 1000
    if -2000 <= now_ms - stamp < 15000 and stamp > last_ms:
        return stamp
    return None
