"""Stream helpers for Tuya intercom devices."""

from __future__ import annotations

import logging

_LOGGER = logging.getLogger(__name__)


class StreamManager:
    """Allocate and normalize Tuya stream responses."""

    def __init__(self, api) -> None:
        self.api = api

    def get_stream_url(self, device_id: str) -> str | None:
        response = self.api.allocate_stream(device_id)
        result = response.get("result", {})
        if not isinstance(result, dict):
            _LOGGER.debug("Unexpected stream result for %s: %s", device_id, result)
            return None

        # Tuya stream payloads vary by product family.
        url = (
            result.get("hls")
            or result.get("rtsp")
            or result.get("flv")
            or result.get("rtmp")
            or result.get("url")
        )
        if not url and isinstance(result.get("streams"), list):
            for candidate in result["streams"]:
                if isinstance(candidate, dict):
                    url = candidate.get("url") or candidate.get("hls") or candidate.get("rtsp")
                    if url:
                        break
        _LOGGER.debug("Stream allocation response for %s: %s", device_id, result)
        return url
