"""Match an existing go2rtc stream without exporting its source or credentials."""

import re
from urllib.parse import parse_qs, urlsplit


def match_stream(streams, device_id):
    """Require a unique named stream with only producers for this Tuya device."""
    if not isinstance(streams, dict) or not device_id:
        return None, "missing"
    matches = []
    for name, stream in streams.items():
        if not isinstance(name, str) or not re.fullmatch(
            r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}", name
        ):
            continue
        if device_id in name or not isinstance(stream, dict):
            continue
        producers = stream.get("producers")
        if (
            isinstance(producers, list)
            and producers
            and all(_is_doorbell(producer, device_id) for producer in producers)
        ):
            matches.append(name)
    if len(matches) == 1:
        return matches[0], "matched"
    return None, "ambiguous" if matches else "missing"


def _is_doorbell(producer, device_id):
    if not isinstance(producer, dict) or not isinstance(producer.get("url"), str):
        return False
    try:
        url = urlsplit(producer["url"])
        return (
            url.scheme == "tuya"
            and bool(url.hostname)
            and parse_qs(url.query, keep_blank_values=True).get("device_id")
            == [device_id]
        )
    except ValueError:
        return False
