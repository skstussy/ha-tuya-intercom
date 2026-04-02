"""Helpers for device filtering and lookups."""

from __future__ import annotations

CAMERA_HINTS = {"camera", "ipc", "doorbell", "intercom", "ac_doorbell"}
RING_CODES = {"doorbell", "alarm", "pir", "motion_detected", "call_accept"}
ANSWER_CODES = ("answer", "accept", "pickup", "call_accept")
HANGUP_CODES = ("hangup", "reject", "decline", "call_reject")


def is_camera_like(device: dict) -> bool:
    category = str(device.get("category", "")).lower()
    name = str(device.get("name", "")).lower()
    return any(hint in category or hint in name for hint in CAMERA_HINTS)


def get_status_value(status_items: list[dict], code: str):
    for item in status_items:
        if item.get("code") == code:
            return item.get("value")
    return None
