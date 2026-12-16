"""Synchronous Tuya OpenAPI client. Run network calls in HA's executor."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import threading
import time
import uuid
from typing import Any
from urllib.parse import urlencode

import requests

from .const import ENDPOINTS


class TuyaAPIError(Exception):
    """Sanitised failure without account data or request URLs."""

    def __init__(self, message: str, code: str = "") -> None:
        self.code = code
        super().__init__(message)


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[\w-]+", value, re.ASCII):
        raise TuyaAPIError("Invalid Tuya identifier", "invalid_id")
    return value


def _items(value: Any) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(x, dict) for x in value):
        raise TuyaAPIError("Unexpected Tuya list response")
    return value


class TuyaAPI:
    def __init__(
        self, access_id: str, access_secret: str, endpoint: str, device_id: str = ""
    ) -> None:
        self.endpoint = endpoint.strip().lower().rstrip("/")
        if self.endpoint not in ENDPOINTS:
            raise TuyaAPIError("Unknown Tuya region", "invalid_endpoint")
        self.access_id = access_id.strip()
        self.access_secret = access_secret.strip()
        if not self.access_id or not self.access_secret:
            raise TuyaAPIError("Missing project credentials", "invalid_auth")
        self.device_id = _identifier(device_id) if device_id else ""
        self._token = ""
        self._expires = 0.0
        self._token_lock = threading.Lock()

    def _headers(self, method: str, path: str, body: str, token: str) -> dict[str, str]:
        timestamp = str(int(time.time() * 1000))
        nonce = uuid.uuid4().hex
        digest = hashlib.sha256(body.encode()).hexdigest()
        message = (
            f"{self.access_id}{token}{timestamp}{nonce}{method}\n{digest}\n\n{path}"
        )
        signature = hmac.new(
            self.access_secret.encode(), message.encode(), hashlib.sha256
        )
        headers = {
            "client_id": self.access_id,
            "sign_method": "HMAC-SHA256",
            "t": timestamp,
            "nonce": nonce,
            "sign": signature.hexdigest().upper(),
            "Content-Type": "application/json",
        }
        if token:
            headers["access_token"] = token
        return headers

    def _send(self, method: str, path: str, payload: dict | None, token: str) -> Any:
        body = json.dumps(payload, separators=(",", ":")) if payload is not None else ""
        try:
            response = requests.request(
                method,
                self.endpoint + path,
                headers=self._headers(method, path, body, token),
                data=body,
                timeout=15,
                allow_redirects=False,
            )
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as err:
            raise TuyaAPIError(f"Tuya request failed ({type(err).__name__})") from None
        if not isinstance(data, dict):
            raise TuyaAPIError("Unexpected Tuya response")
        if data.get("success") is not True:
            code = str(data.get("code", ""))
            if not code.isdecimal():
                code = "unknown"
            raise TuyaAPIError(f"Tuya error {code}", code)
        return data.get("result")

    def get_token(self, rejected: str | None = None) -> str:
        """Only one concurrent caller renews an expired or rejected token."""
        with self._token_lock:
            if (
                self._token
                and self._token != rejected
                and time.monotonic() < self._expires
            ):
                return self._token
            result = self._send("GET", "/v1.0/token?grant_type=1", None, "")
            if (
                not isinstance(result, dict)
                or not isinstance(result.get("access_token"), str)
                or not result["access_token"]
            ):
                raise TuyaAPIError("Missing Tuya token")
            try:
                lifetime = int(result.get("expire_time", 7200))
            except (ValueError, TypeError):
                raise TuyaAPIError("Invalid token lifetime") from None
            self._token = result["access_token"]
            self._expires = time.monotonic() + max(0, lifetime - 60)
            return self._token

    def _request(self, method: str, path: str, payload: dict | None = None) -> Any:
        token = self.get_token()
        try:
            return self._send(method, path, payload, token)
        except TuyaAPIError as err:
            if err.code not in {"1010", "1011", "1012"}:
                raise
        # Only retry an explicit token rejection. Never replay a timed-out command.
        return self._send(method, path, payload, self.get_token(rejected=token))

    def get_devices(self) -> list[dict]:
        """Read one selected device or all pages of the linked app accounts."""
        if self.device_id:
            device = self._request("GET", f"/v1.0/devices/{self.device_id}")
            if not isinstance(device, dict) or device.get("id") != self.device_id:
                raise TuyaAPIError("Device not found", "invalid_id")
            return [device]

        devices = {}
        seen = set()
        params = {"size": "20"}
        while True:
            query = urlencode(sorted(params.items()))
            page = self._request(
                "GET", f"/v1.0/iot-01/associated-users/devices?{query}"
            )
            if not isinstance(page, dict):
                raise TuyaAPIError("Unexpected device page")
            for device in _items(page.get("devices")):
                devices[_identifier(device.get("id"))] = device
            if not page.get("has_more"):
                return list(devices.values())
            cursor = page.get("last_row_key")
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise TuyaAPIError("Invalid device page cursor")
            seen.add(cursor)
            params["last_row_key"] = cursor

    def get_device_status(self, device_id: str) -> list[dict]:
        return _items(
            self._request("GET", f"/v1.0/devices/{_identifier(device_id)}/status")
        )

    def get_device_functions(self, device_id: str) -> list[dict]:
        result = self._request(
            "GET", f"/v1.0/devices/{_identifier(device_id)}/functions"
        )
        return _items(result.get("functions") if isinstance(result, dict) else result)

    def send_commands(self, device_id: str, commands: list[dict]) -> None:
        result = self._request(
            "POST",
            f"/v1.0/devices/{_identifier(device_id)}/commands",
            {"commands": commands},
        )
        if result is not True:
            raise TuyaAPIError("Tuya did not confirm the command")

    def allocate_stream(self, device_id: str, uid: str | None) -> dict:
        prefix = f"/v1.0/users/{_identifier(uid)}" if uid else "/v1.0"
        result = self._request(
            "POST",
            f"{prefix}/devices/{_identifier(device_id)}/stream/actions/allocate",
            {"type": "rtsp"},
        )
        if not isinstance(result, dict):
            raise TuyaAPIError("Missing Tuya stream response")
        return result
