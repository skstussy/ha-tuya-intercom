"""Short, read-only doorbell signal check. No call commands or media."""

import asyncio
import hashlib
import json
import secrets
import ssl
from time import monotonic

WINDOW = 120
REPORTS = {
    "doorbell_pic": "Doorbell picture",
    "doorbell_active": "Doorbell active report",
    "alarm_message": "Alarm message",
    "initiative_message": "Device message",
}
VERBS = {
    "accept",
    "answer",
    "answered",
    "hangup",
    "hang_up",
    "reject",
    "cancel",
    "heartbeat",
    "stop",
    "end",
}
FIELDS = ("action", "type", "status", "event", "cmd", "etype", "state")


def topics_for(session, device):
    uid, partner = session["uid"], session["partner_identity"]
    for value in (uid, partner, device):
        if not isinstance(value, str) or not value or any(c in value for c in "/#+\0"):
            raise ValueError
    return tuple(
        dict.fromkeys(
            (f"smart/mb/in/{device}", f"smart/mb/{uid}", f"{partner}/mb/{uid}")
        )
    )


def observation(protocol, data, device, dedicated, salt):
    """Only emit fixed labels and a temporary, per-test matching digest."""
    if (
        type(protocol) is not int
        or protocol not in (43, 308)
        or not isinstance(data, dict)
    ):
        return None
    nested = data.get("data") if protocol == 308 else None
    layers = [data, nested] if isinstance(nested, dict) else [data]
    ids = [row.get(k) for row in layers for k in ("gwId", "devId", "deviceId")]
    if any(row.get("cid") for row in layers) or any(
        value not in (None, "", device) for value in ids
    ):
        return None
    if not dedicated and device not in ids:
        return None
    token = data.get("messageId") or data.get("msgId")
    if protocol == 43:
        kind = data.get("etype")
        if kind not in ("doorbell", "ac_doorbell"):
            return None
        label = "43 · " + kind
        token = token or data.get("edata")
    else:
        data = layers[-1]
        token = data.get("eData") or data.get("messageId") or token
        label = "308 · Call signal"
        for field in FIELDS:
            value = data.get(field)
            if isinstance(value, str) and value.lower() in VERBS:
                label += " · " + value.lower()
                break
        else:
            names = [name for name in FIELDS if name in data]
            if names:
                label += " · " + ", ".join(names)
    digest = None
    if type(token) in (str, int) and 0 < len(str(token)) <= 256:
        digest = hashlib.blake2s(str(token).encode(), key=salt).digest()
    return protocol, label, digest


def parse_message(message, topics, device, key, salt):
    topic = str(message.topic)
    payload = message.payload
    if (
        message.retain
        or topic not in topics
        or not isinstance(payload, (bytes, bytearray))
        or len(payload) > 65536
    ):
        return None
    dedicated = topic == topics[0]
    try:
        if dedicated and not payload.lstrip().startswith(b"{"):
            from .sd_native.vendor.tuya_ipc_p2p_sdk.signaling.envelope import (
                decode_payload,
            )

            protocol, data = decode_payload(key.encode(), bytes(payload))
        else:
            body = json.loads(payload)
            if not isinstance(body, dict):
                return None
            protocol, data = body.get("protocol"), body.get("data")
        return observation(protocol, data, device, dedicated, salt)
    except Exception:  # noqa: BLE001 - discard malformed frames without logging content
        return None


def prepare(data, device):
    from .sd_native.lib.native_app_mqtt import NativeAppMqttConfig
    from .sd_native.vendor.tuya_ipc_p2p_sdk.signaling.envelope import decode_payload  # noqa: F401

    session = data["native_app_session"]
    topics = topics_for(session, device)
    cfg = NativeAppMqttConfig.from_saved_session(
        session, data["region"], data["app_profile"]
    )
    return cfg, topics, data["device_local_keys"][device], ssl.create_default_context()


class CallCheck:
    def __init__(self, door):
        self.door = door
        self.task = None
        self.lines = []
        self.state = "Off"
        self.native = False
        self.started = 0
        self.device = None

    @property
    def running(self):
        return bool(self.task and not self.task.done())

    def summary(self):
        return {"active": self.running, "state": self.state, "events": list(self.lines)}

    def note(self, label):
        if self.running and self.device == self.door.device_id:
            self.lines = [
                *self.lines[-15:],
                f"+{int(monotonic() - self.started)}s · {label}",
            ]

    def reports(self, changes):
        if self.running and changes:
            for code, label in REPORTS.items():
                if code in changes:
                    self.note(label)

    def start(self, native, allowed):
        if self.running or not allowed():
            raise ValueError
        self.lines = []
        self.native = native
        self.device = self.door.device_id
        self.started = monotonic()
        self.state = "Connecting to Tuya…" if native else "Watching HA reports"
        self.task = self.door.hass.async_create_background_task(
            self.run(allowed), "Tuya Intercom call check"
        )

    async def stop(self):
        if self.running:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.state = "Stopped"

    async def run(self, allowed):
        reader = None
        try:
            if self.native:
                reader = asyncio.create_task(self.read_app(allowed))
            while allowed() and monotonic() - self.started < WINDOW:
                if reader and reader.done():
                    self.state = "Tuya feed unavailable · HA only"
                await asyncio.sleep(1)
            self.state = "Finished · " + self.state
        except Exception:  # noqa: BLE001 - never return session errors
            self.state = "Stopped"
        finally:
            if reader:
                reader.cancel()
                await asyncio.gather(reader, return_exceptions=True)

    async def read_app(self, allowed):
        import aiomqtt

        cfg, topics, key, tls = await self.door.hass.async_add_executor_job(
            prepare, self.door.entry.data["sd"], self.device
        )
        if not allowed():
            return
        salt = secrets.token_bytes(16)
        last = None
        async with aiomqtt.Client(
            hostname=cfg.host,
            port=cfg.port,
            username=cfg.username,
            password=cfg.password,
            identifier=cfg.client_id,
            tls_context=tls,
            clean_session=True,
            keepalive=60,
            max_queued_incoming_messages=50,
        ) as client:
            codes = await client.subscribe([(topic, 1) for topic in topics], timeout=10)
            accepted = sum(
                int(getattr(code, "value", code)) in (0, 1) for code in codes
            )
            if not accepted:
                return
            self.state = (
                "Watching HA + Tuya"
                if accepted == len(topics)
                else "Watching HA + partial Tuya feed"
            )
            async for message in client.messages:
                if not allowed() or monotonic() - self.started >= WINDOW:
                    return
                result = parse_message(message, topics, self.device, key, salt)
                if not result:
                    continue
                protocol, label, digest = result
                if protocol == 43:
                    last = digest
                    label += " · ID present" if last else " · No ID"
                elif digest and last:
                    label += " · Same ID" if digest == last else " · Different ID"
                else:
                    label += " · Unmatched"
                self.note(label)
