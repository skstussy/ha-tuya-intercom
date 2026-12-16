"""Match an existing go2rtc stream without exporting its source or credentials."""

import re
from urllib.parse import parse_qs, urlsplit

import yaml


def hidden_tuya(stream):
    """Connected go2rtc Tuya producers expose media instead of their URL."""
    producers = stream.get("producers") if isinstance(stream, dict) else None
    return (
        isinstance(producers, list)
        and len(producers) == 1
        and isinstance(producers[0], dict)
        and producers[0].get("format_name") == "tuya/webrtc"
        and "url" not in producers[0]
    )


def configured_aliases(raw, device_id):
    """Return only verified aliases. Never log or retain the server configuration."""
    try:
        # Walk plain YAML nodes, without constructing tagged objects or merging keys.
        root = yaml.compose(raw, Loader=yaml.BaseLoader)
        if not isinstance(root, yaml.MappingNode):
            return set()
        sections = [v for k, v in root.value if k.value == "streams"]
        if len(sections) != 1 or not isinstance(sections[0], yaml.MappingNode):
            return set()
        verified = set()
        seen = set()
        for key, value in sections[0].value:
            if not isinstance(key, yaml.ScalarNode) or key.value in seen:
                return set()
            seen.add(key.value)
            if isinstance(value, yaml.SequenceNode) and len(value.value) == 1:
                value = value.value[0]
            if isinstance(value, yaml.ScalarNode) and _is_doorbell(
                {"url": value.value}, device_id
            ):
                verified.add(key.value)
        return verified
    except (yaml.YAMLError, ValueError, RecursionError):
        return set()


def match_stream(streams, device_id, verified=()):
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
        if (name in verified and hidden_tuya(stream)) or (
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
