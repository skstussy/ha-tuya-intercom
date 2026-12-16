"""Recognise cameras and interpret specific Tuya data points."""

from __future__ import annotations

CAMERA_HINTS = ("camera", "ipc", "doorbell", "door bell", "intercom")
RING_CODES = ("doorbell", "doorbell_ring", "ringing", "incoming_call")
ANSWER_CODES = ("answer", "accept", "pickup", "call_accept")
HANGUP_CODES = ("hangup", "reject", "decline", "call_reject")


def is_camera_like(device: dict) -> bool:
    if device.get("category") in {"sp", "cdsxj", "dghsxj"}:
        return True
    description = " ".join(
        str(device.get(k, "")) for k in ("category", "name", "product_name")
    ).lower()
    return any(hint in description for hint in CAMERA_HINTS)


def cameras(api) -> list[dict]:
    """An explicit ID allows OEM devices with unfamiliar names and categories."""
    return [d for d in api.get_devices() if api.device_id or is_camera_like(d)]


def command_code(functions: list[dict], candidates: tuple[str, ...]) -> str | None:
    supported = {
        item["code"]
        for item in functions
        if isinstance(item.get("code"), str)
        and str(item.get("type")).lower() in ("bool", "boolean")
    }
    return next((code for code in candidates if code in supported), None)


def ring_state(status: dict, previous: dict | None) -> bool | None:
    """Do not treat motion, generic alarms or historical photos as a press."""
    states = []
    for code in RING_CODES:
        value = str(status.get(code)).lower()
        if value in {"true", "1", "on", "ringing", "active"}:
            states.append(True)
        elif value in {"false", "0", "off", "idle", "inactive"}:
            states.append(False)
    if "doorbell_pic" in status:
        picture = status["doorbell_pic"]
        states.append(
            bool(
                picture
                and previous is not None
                and "doorbell_pic" in previous
                and picture != previous["doorbell_pic"]
            )
        )
    return any(states) if states else None
