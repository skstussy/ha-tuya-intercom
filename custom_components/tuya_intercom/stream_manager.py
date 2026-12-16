"""Extract usable stream addresses without logging signed URLs."""

from urllib.parse import urlsplit

from .api import TuyaAPIError


def stream_url(result: dict) -> str:
    candidates = [result]
    if isinstance(result.get("streams"), list):
        candidates.extend(result["streams"])
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        for key in ("rtsp", "url", "hls", "rtmp", "flv"):
            url = candidate.get(key)
            if isinstance(url, str):
                try:
                    parsed = urlsplit(url)
                except ValueError:
                    continue
                if (
                    parsed.scheme in {"rtsp", "rtsps", "https", "rtmp", "rtmps"}
                    and parsed.hostname
                ):
                    return url
    raise TuyaAPIError("Tuya returned no usable stream URL")
