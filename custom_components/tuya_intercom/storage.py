"""Decode Tuya storage reports and locate related control entities."""

STATES = {
    "1": "Ready",
    "2": "Card error",
    "3": "Low space",
    "4": "Formatting",
    "5": "No card detected",
}

CONTROLS = {
    "motion_switch": "switch",
    "motion_sensitivity": "select",
    "record_switch": "switch",
    "motion_record": "switch",
    "record_mode": "select",
}


def control_entities(registry, source, device_id, readable):
    """Resolve the native Tuya entities, including user-renamed ones."""
    if not source or not source.device_id or not device_id:
        return {}
    result = {}
    for key, domain in CONTROLS.items():
        entity = registry.async_get_entity_id(domain, "tuya", f"tuya.{device_id}{key}")
        if not entity or not readable(entity):
            continue
        entry = registry.async_get(entity)
        if (
            entry
            and entry.device_id == source.device_id
            and entry.config_entry_id == source.config_entry_id
            and not entry.disabled
        ):
            result[key] = entity
    return result


def card_status(device):
    if not device or not device.online:
        return {"state": "Unavailable"}
    status = device.status
    result = {"state": STATES.get(str(status.get("sd_status")), "Unknown")}
    if isinstance(recording := status.get("record_switch"), bool):
        result["recording"] = recording
    if result["state"] in ("Ready", "Low space"):
        try:
            total, used, free = map(int, str(status.get("sd_storge", "")).split("|"))
            if total > 0 and 0 <= used <= total and 0 <= free <= total:
                result.update(total_kb=total, used_kb=used, free_kb=free)
        except ValueError:
            pass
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
