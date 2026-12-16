"""Tuya image-doorbell feedback. No MQTT 308 or generic device writes."""

import asyncio
import json
import re
from threading import Event
from time import monotonic

from .sd_access import gateway_for

CODE = "ipc_doorbell_fb"


def answer_dp(schema):
    """A writable enum with a unique ID is the only supported command."""
    if (
        not isinstance(schema, list)
        or not schema
        or not all(isinstance(x, dict) for x in schema)
    ):
        raise ValueError
    rows = [x for x in schema if x.get("code") == CODE]
    if not rows:
        return None
    if len(rows) != 1:
        raise ValueError
    row = rows[0]
    prop = row.get("property")
    dp = str(row.get("id"))
    if (
        not re.fullmatch(r"[1-9][0-9]{0,2}", dp)
        or int(dp) > 255
        or sum(str(x.get("id")) == dp for x in schema) != 1
        or row.get("mode") not in ("rw", "w")
        or not isinstance(prop, dict)
        or prop.get("type") != "enum"
        or not isinstance(prop.get("range"), list)
        or "answered" not in prop["range"]
    ):
        raise ValueError
    return dp


def invoke(data, fn):
    gateway = gateway_for(data)
    try:
        saved = data["native_app_session"]
        gateway.device_fingerprint = saved["device_fingerprint"]

        def call(name, version, body, params=None):
            return gateway.call_with_saved_session(name, version, body, saved, params)

        return fn(call)
    finally:
        gateway.session.close()


def inspect_device(data, device):
    """Look up the current product version and verify the QR-linked camera."""

    def check(call):
        for home in call("tuya.m.location.list", "2.1", {}):
            if type(home.get("gid")) is not int:
                continue
            params = {"gid": str(home["gid"])}
            devices = call("tuya.m.my.group.device.list", "1.0", {}, params)
            for item in devices:
                if item.get("devId") != device:
                    continue
                key = data["device_local_keys"][device]
                if not key or item.get("localKey") != key:
                    raise ValueError
                detail = call("thing.m.device.get", "4.1", {"devId": device}, params)
                product = detail.get("productId")
                ver = detail.get("productVer")
                if (
                    not product
                    or product != item.get("productId")
                    or detail.get("devId") != device
                    or detail.get("localKey", key) != key
                    or detail.get("isSub")
                    or item.get("isSub")
                    or detail.get("parentDevId")
                    or item.get("parentDevId")
                    or (detail.get("communication") or {}).get("communicationNode")
                    not in (None, "", device)
                    or detail.get("communicationId") not in (None, "", device)
                ):
                    raise ValueError
                # Use the same version-matched home snapshot as the SD reader.
                from .sd_native.lib.native_gateway import NativeGatewayError

                try:
                    snapshot = call(
                        "m.life.app.smart.local.device.list",
                        "1.1",
                        {"homeId": home["gid"], "groupType": "homeGroup"},
                    )
                except NativeGatewayError:
                    snapshot = None
                if isinstance(snapshot, dict):
                    matches = [
                        p
                        for p in snapshot.get("productList") or []
                        if p.get("id") == product
                        and (p.get("productVer") or None) == (ver or None)
                    ]
                    if len(matches) == 1 and (matches[0].get("schemaInfo") or {}).get(
                        "schema"
                    ):
                        home_schema = json.loads(matches[0]["schemaInfo"]["schema"])
                        if dp := answer_dp(home_schema):
                            return dp
                    else:
                        home_schema = None
                else:
                    home_schema = None
                query = {"pid": product}
                if ver:
                    query["ver"] = ver
                try:
                    products = call(
                        "thing.m.device.ref.info.list",
                        "6.1",
                        {
                            "productIds": json.dumps([query], separators=(",", ":")),
                            "zigbeeGroup": True,
                        },
                    )
                except NativeGatewayError:
                    if home_schema:
                        return None
                    raise
                matches = [
                    p
                    for p in products
                    if p.get("id") == product
                    and (p.get("productVer") or None) == (ver or None)
                ]
                if len(matches) != 1:
                    raise ValueError
                dp = answer_dp(json.loads(matches[0]["schemaInfo"]["schema"]))
                if (
                    dp
                    and home_schema
                    and any(str(row.get("id")) == dp for row in home_schema)
                ):
                    raise ValueError
                return dp
        raise ValueError

    return invoke(data, check)


def call_state(data, device):
    def read(call):
        result = call("m.ipc.doorbell.call.status.get", "1.0", {"devId": device})
        if (
            result.get("devId", device) != device
            or type(result.get("callStatus")) is not int
        ):
            raise ValueError
        return {0: "ringing", 3: "answered"}.get(result["callStatus"], "other")

    return invoke(data, read)


class Feedback:
    """An admin may arm one future ring for five minutes after a read-only check."""

    def __init__(self, door):
        self.door = door
        self.cancel = Event()
        self.reset()
        self.busy = False

    def reset(self):
        self.cancel.set()
        self.device = None
        self.dp = None
        self.checked = 0
        self.armed = 0
        self.candidate = None
        self.status = "Check whether Tuya offers pickup for this doorbell."

    def summary(self):
        if self.device and self.device != self.door.device_id:
            self.reset()
        if self.candidate and monotonic() >= self.candidate[1]:
            self.candidate = None
            self.status = "Ring expired. No Tuya pickup sent."
        return {
            "available": bool(self.dp and self.checked > monotonic()),
            "armed": self.armed > monotonic() or bool(self.candidate),
            "busy": self.busy,
            "status": self.status,
        }

    async def check(self, allowed):
        if self.busy:
            raise ValueError
        self.reset()
        self.busy = True
        device = self.door.device_id
        self.status = "Checking Tuya…"
        try:
            data = self.door.entry.data["sd"]
            dp = await self.door.hass.async_add_executor_job(
                inspect_device, data, device
            )
            if device != self.door.device_id or not allowed():
                raise ValueError
            self.device = device
            self.dp = dp
            self.checked = monotonic() + 300
            self.status = (
                "Tuya offers answer feedback."
                if dp
                else "This product has no Tuya answer feedback setting. HA pickup only."
            )
        except Exception:  # noqa: BLE001 - do not forward account or transport errors
            self.status = "Could not verify a writable answer setting. HA pickup only."
        finally:
            self.busy = False

    def arm(self, enabled):
        if self.busy or (enabled and not self.summary()["available"]):
            raise ValueError
        self.armed = self.checked if enabled else 0
        self.candidate = None
        if self.dp:
            self.status = "Tuya offers answer feedback."

    def ring(self, token):
        self.cancel.set()
        if self.candidate:
            self.status = "New ring. Previous test cancelled."
        self.candidate = None
        if self.summary()["armed"]:
            self.candidate = (token, monotonic() + 30)
            self.armed = 0
            self.status = "Waiting for Talk on this ring."

    async def read_status(self, allowed):
        if self.busy:
            raise ValueError
        self.busy = True
        try:
            state = await self.door.hass.async_add_executor_job(
                call_state, self.door.entry.data["sd"], self.door.device_id
            )
            if allowed():
                self.status = {
                    "ringing": "Tuya reports ringing. This can outlast the outdoor tone.",
                    "answered": "Tuya reports answered.",
                    "other": "Tuya reports neither ringing nor answered.",
                }[state]
        except Exception:  # noqa: BLE001 - redact failed reads
            self.status = "Tuya call status unavailable."
        finally:
            self.busy = False

    async def pickup(self, owner, token, allowed):
        candidate = self.candidate
        self.candidate = None
        if not candidate or candidate[0] != token or self.busy:
            return
        cancel = self.cancel = Event()
        device = self.device
        dp = self.dp
        door = self.door

        def valid():
            return (
                not cancel.is_set()
                and allowed()
                and device
                and device == self.device == door.device_id
                and dp
                and dp == self.dp
                and door.talk_owner is owner
                and monotonic() < min(candidate[1], door.talk_until)
                and not door.latest_ring
                and not door.video.closed
            )

        def send():
            def publish(call):
                if cancel.is_set() or monotonic() >= deadline:
                    return False
                return (
                    call(
                        "thing.m.device.dp.publish",
                        "1.0",
                        {
                            "devId": device,
                            "gwId": device,
                            "dps": json.dumps({dp: "answered"}, separators=(",", ":")),
                        },
                    )
                    is True
                )

            return invoke(data, publish)

        self.busy = True
        try:
            self.status = "HA pickup only. No current Tuya ring verified."
            if not valid():
                return
            data = door.entry.data["sd"]
            state = await door.hass.async_add_executor_job(call_state, data, device)
            if state != "ringing" or not valid():
                return
            deadline = min(door.talk_until, candidate[1])
            self.status = "Requesting Tuya pickup…"
            if not await door.hass.async_add_executor_job(send):
                self.status = "Tuya did not accept the pickup request."
                return
            self.status = "Pickup sent. Tuya call status unconfirmed."
            await asyncio.sleep(1)
            if (
                valid()
                and await door.hass.async_add_executor_job(call_state, data, device)
                == "answered"
            ):
                self.status = "Tuya reports answered."
        except Exception:  # noqa: BLE001 - preserve local Talk without leaking gateway data
            if self.status == "Requesting Tuya pickup…":
                self.status = "Tuya pickup result unknown."
        finally:
            self.busy = False
