"""Tuya OpenAPI client helpers."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
import uuid
from typing import Any

import requests

_LOGGER = logging.getLogger(__name__)


class TuyaAPIError(Exception):
    """Raised when the Tuya API returns an error."""


class TuyaAPI:
    """Minimal Tuya OpenAPI client for Home Assistant."""

    def __init__(self, access_id: str, access_secret: str, endpoint: str) -> None:
        self.access_id = access_id
        self.access_secret = access_secret
        self.endpoint = endpoint.rstrip("/")
        self.access_token: str | None = None
        self.session = requests.Session()
        self.session.timeout = 20

    def _build_string_to_sign(self, method: str, body: str, path: str) -> str:
        body_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
        return f"{method}\n{body_hash}\n\n{path}"

    def _sign(self, method: str, path: str, body: str = "") -> dict[str, str]:
        t = str(int(time.time() * 1000))
        nonce = str(uuid.uuid4())
        string_to_sign = self._build_string_to_sign(method, body, path)
        sign_str = f"{self.access_id}{self.access_token or ''}{t}{nonce}{string_to_sign}"
        sign = hmac.new(
            self.access_secret.encode("utf-8"),
            sign_str.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest().upper()
        return {
            "t": t,
            "nonce": nonce,
            "sign": sign,
        }

    def _headers(self, method: str, path: str, body: str = "") -> dict[str, str]:
        signed = self._sign(method, path, body)
        headers = {
            "client_id": self.access_id,
            "sign_method": "HMAC-SHA256",
            "access_token": self.access_token or "",
            "t": signed["t"],
            "nonce": signed["nonce"],
            "sign": signed["sign"],
            "Content-Type": "application/json",
        }
        return headers

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = json.dumps(payload, separators=(",", ":")) if payload is not None else ""
        url = f"{self.endpoint}{path}"
        headers = self._headers(method, path, body)
        response = self.session.request(method=method, url=url, headers=headers, data=body, timeout=20)
        response.raise_for_status()
        data = response.json()
        if not data.get("success", False):
            raise TuyaAPIError(f"{data.get('code', 'error')}: {data.get('msg', 'Unknown error')}")
        return data

    def get_token(self) -> str:
        """Get and cache an access token."""
        path = "/v1.0/token?grant_type=1"
        data = self._request("GET", path)
        token = data.get("result", {}).get("access_token")
        if not token:
            raise TuyaAPIError("No access token returned by Tuya")
        self.access_token = token
        _LOGGER.debug("Obtained Tuya access token")
        return token

    def get_devices(self) -> list[dict[str, Any]]:
        """Fetch devices visible to the current cloud project.

        Note: this is a starter endpoint. Many real projects will instead need user-linked
        device discovery or a homes/asset endpoint depending on their Tuya app setup.
        """
        data = self._request("GET", "/v1.0/devices")
        result = data.get("result", [])
        if isinstance(result, dict):
            return result.get("devices", [])
        return result

    def get_device_status(self, device_id: str) -> list[dict[str, Any]]:
        data = self._request("GET", f"/v1.0/devices/{device_id}/status")
        return data.get("result", [])

    def get_device_functions(self, device_id: str) -> list[dict[str, Any]]:
        data = self._request("GET", f"/v1.0/devices/{device_id}/functions")
        return data.get("result", [])

    def send_commands(self, device_id: str, commands: list[dict[str, Any]]) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/v1.0/devices/{device_id}/commands",
            {"commands": commands},
        )

    def allocate_stream(self, device_id: str) -> dict[str, Any]:
        return self._request("POST", f"/v1.0/devices/{device_id}/stream/actions/allocate")
