"""Tuya app WebRTC signaling. Media stays on the camera/browser peer."""

import asyncio
from contextlib import suppress
from dataclasses import replace
import json
import re
import secrets
import time

_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
_ICE = re.compile(
    r"(stun|turn|turns):(?:[A-Za-z0-9.-]+|\[[0-9a-fA-F:]+\])"
    r"(?::[0-9]{1,5})?(?:\?transport=(?:udp|tcp))?"
)


def identifier(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError
    return value


def ice_servers(servers):
    """Only the ICE parameters required by the dashboard, never the app config."""
    result = []
    for item in servers[:12]:
        if not isinstance(item, dict):
            continue
        urls = item.get("urls", item.get("url"))
        if isinstance(urls, str):
            urls = [urls]
        if not isinstance(urls, list):
            continue
        for url in urls[:4]:
            if not isinstance(url, str) or len(url) > 300 or not _ICE.fullmatch(url):
                continue
            if url.startswith("stun:"):
                result.append({"urls": url.split("?")[0]})
            elif all(
                isinstance(item.get(k), str) and 0 < len(item[k]) <= 2048
                for k in ("username", "credential")
            ):
                result.append({
                    "urls": url, "username": item["username"],
                    "credential": item["credential"],
                })
    return result


def stream_type(config):
    """Prefer the H.264 substream for phones. HEVC data channels need a different player."""
    skill = config.get("skill") or {}
    if isinstance(skill, str):
        skill = json.loads(skill)
    videos = skill.get("videos") or []
    choices = set()
    for video in videos:
        if str(video.get("codecType")) in ("4", "H265", "HEVC"):
            continue
        code = int(video.get("streamType", 1))
        if code in (0, 1, 2, 4):
            choices.add({2: 0, 4: 1}.get(code, code))
    if videos and not choices:
        raise ValueError
    return 0 if choices == {0} else 1


def prepare(data, device):
    """Use the existing QR-linked mobile session and its TLS broker."""
    from .sd_native.lib.native_app_mqtt import NativeAppMqttConfig
    from .sd_native.lib.native_setup import native_app_call, native_app_session

    if identifier(device) not in data.get("device_local_keys", {}):
        raise ValueError
    session = native_app_session(data)
    broker = NativeAppMqttConfig.from_saved_session(
        session, data["region"], data["app_profile"]
    )
    # A preview must not evict the SD client if the broker is slow to release it.
    prefix, sep, identity = broker.client_id.rpartition("_mb_")
    parts = identity.rsplit("_", 2)
    if not sep or len(parts) != 3:
        raise ValueError
    broker = replace(
        broker, client_id=f"{prefix}_mb_{secrets.token_hex(16)}_{parts[1]}_{parts[2]}"
    )
    api = native_app_call(data)
    try:
        config = api("smartlife.m.rtc.config.get", "1.0", {"devId": device}, {})
    finally:
        api.close()
    if not isinstance(config, dict) or config.get("devId", device) != device:
        raise ValueError
    return identifier(session["uid"]), broker, config


def candidate(value):
    if not isinstance(value, str) or len(value) > 1024:
        raise ValueError
    value = value.strip().removeprefix("a=")
    if not value.startswith("candidate:") or not value.isascii() or not value.isprintable():
        raise ValueError
    return value


def description(value, *, offer):
    if not isinstance(value, str) or not 0 < len(value) <= 16384:
        raise ValueError
    lines = value.splitlines()
    kinds = [line.split(" ", 1)[0] for line in lines if line.startswith("m=")]
    if lines[0] != "v=0" or kinds != ["m=audio", "m=video"] or "\0" in value:
        raise ValueError
    if offer:
        # Tuya's signaling envelope is limited to 8 KiB. Send ICE separately.
        lines = [line for line in lines if not line.startswith(
            ("a=extmap", "a=candidate:", "a=end-of-candidates")
        )]
    return "\r\n".join(lines) + "\r\n"


class LiveSession:
    """One camera, HA subscription and MQTT session. No generic message proxy."""

    def __init__(self, device):
        self.device = identifier(device)
        self.session = secrets.token_hex(16)
        self.queue = asyncio.Queue(maxsize=96)
        self.stage = "config"
        self.offered = False
        self.answered = False
        self.remaining = 48
        self.closed = False
        self.client = None

    def submit(self, kind, value):
        if self.closed or self.stage not in ("offer", "answer", "live"):
            raise ValueError
        if kind == "offer" and not self.offered:
            msg = {"sdp": description(value, offer=True)}
            self.offered = True
        elif kind == "candidate" and self.offered and self.remaining:
            self.remaining -= 1
            msg = {"candidate": "a=" + candidate(value)}
        else:
            raise ValueError
        self.queue.put_nowait(("send", kind, msg))

    def receive(self, raw):
        """Run on the HA loop. Ignore messages for other cameras or sessions."""
        if self.closed or not self.offered:
            return
        try:
            packet = json.loads(raw)
            if packet.get("protocol") not in (302, "302"):
                return
            header = packet["data"]["header"]
            if (
                header.get("from") != self.device
                or header.get("to", self.uid) != self.uid
                or header.get("sessionid") != self.session
            ):
                return
            kind = header["type"]
            msg = packet["data"].get("msg", {})
            if kind == "answer" and not self.answered:
                fields = {"sdp": description(msg["sdp"], offer=False)}
                self.answered = True
            elif kind == "candidate":
                fields = {"candidate": candidate(msg["candidate"])}
            elif kind == "disconnect":
                fields = {}
            else:
                return
            self.queue.put_nowait(("receive", kind, fields))
        except (KeyError, ValueError, TypeError, AttributeError, RecursionError, asyncio.QueueFull):
            return

    def publish(self, kind, fields):
        message = {"mode": "webrtc", **fields}
        if kind == "offer":
            message.update(
                auth=self.auth, token=self.servers, stream_type=self.stream,
                datachannel_enable=False, replay={"is_replay": 0},
            )
        header = {
            "from": self.uid, "to": self.device, "moto_id": self.moto,
            "type": kind, "sessionid": self.session, "tid": "", "seq": 0, "rtx": 0,
        }
        packet = {
            "protocol": 302, "pv": "2.2", "t": int(time.time() * 1000),
            "data": {"header": header, "msg": message},
        }
        payload = json.dumps(packet, separators=(",", ":")).encode()
        if len(payload) > 8192:
            raise ValueError
        info = self.client.publish(f"/av/moto/{self.moto}/u/{self.device}", payload, qos=1)
        if info.rc:
            raise ConnectionError

    async def run(self, hass, data, allowed, send):
        from .sd_native.lib.native_app_mqtt import NativeAppMqttClient

        owner = None
        startup = None
        loop = asyncio.get_running_loop()
        try:
            self.uid, broker, config = await hass.async_add_executor_job(
                prepare, data, self.device
            )
            if not allowed():
                return
            self.stage = "codec"
            if config.get("supportsWebrtc") is False:
                raise ValueError
            self.stream = stream_type(config)
            self.stage = "config"
            self.moto = identifier(config["motoId"])
            self.auth = config["auth"]
            p2p = config["p2pConfig"]
            if isinstance(p2p, str):
                p2p = json.loads(p2p)
            self.servers = p2p["ices"]
            if not isinstance(self.auth, str) or not self.auth or not isinstance(self.servers, list):
                raise ValueError

            def on_message(_client, _userdata, message):
                if not self.closed and len(message.payload) <= 32768:
                    loop.call_soon_threadsafe(self.receive, message.payload)

            self.stage = "mqtt"
            topic = f"/av/u/{self.uid}"
            owner = NativeAppMqttClient(broker)
            startup = hass.async_add_executor_job(owner.start, topic, on_message)
            self.client = await asyncio.shield(startup)
            if not allowed():
                return
            self.stage = "offer"
            send({"state": "ready", "ice": ice_servers(self.servers)})
            deadline = loop.time() + 30
            while allowed():
                if not self.client.is_connected():
                    raise ConnectionError
                if not self.answered and loop.time() > deadline:
                    raise TimeoutError
                try:
                    async with asyncio.timeout(1):
                        direction, kind, fields = await self.queue.get()
                except TimeoutError:
                    continue
                if not allowed():
                    return
                if direction == "send":
                    self.publish(kind, fields)
                    if kind == "offer":
                        self.stage = "answer"
                elif kind == "disconnect":
                    break
                else:
                    if kind == "answer":
                        self.stage = "live"
                    send({"state": kind, **fields})
        finally:
            self.closed = True
            if owner:
                if startup is not None and not startup.done():
                    await asyncio.shield(asyncio.gather(startup, return_exceptions=True))
                if self.client and self.offered:
                    with suppress(Exception):
                        self.publish("disconnect", {})
                await hass.async_add_executor_job(owner.close, topic)
