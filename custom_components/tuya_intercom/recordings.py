"""Private MP4 files and explicitly requested SD excerpts for a single doorbell."""

import asyncio
import base64
import re
import secrets
import threading
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, time
from urllib.parse import urljoin

from aiohttp import ClientTimeout
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import sd_access
from .popup import bridge_server, discover

MAX_BYTES = 32 * 1024 * 1024
CHUNK = 192 * 1024
LIMIT = 10
NAME = re.compile(r"[0-9]{10}-[0-9a-f]{16}")


def folder(hass, entry):
    return Path(hass.config.path(".storage", "tuya_intercom.video." + entry.entry_id))


def inventory(root):
    if not root.is_dir() or root.is_symlink():
        return []
    return sorted(
        [
            {"id": p.stem, "size": p.stat().st_size}
            for p in root.glob("*.mp4")
            if NAME.fullmatch(p.stem) and not p.is_symlink() and p.is_file()
        ],
        key=lambda r: r["id"],
        reverse=True,
    )


def read_part(root, key, offset):
    if not NAME.fullmatch(key) or root.is_symlink():
        raise ValueError
    path = root / (key + ".mp4")
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open("rb") as handle:
        handle.seek(offset)
        return handle.read(CHUNK)


def remove_files(root):
    for item in inventory(root):
        (root / (item["id"] + ".mp4")).unlink(missing_ok=True)
    if root.is_dir() and not root.is_symlink() and not any(root.iterdir()):
        root.rmdir()


def save(root, key, video, pcm):
    """Finalize fragmented MP4 to seekable H.264/AAC. Never use a camera URL as an input."""
    import subprocess

    if not NAME.fullmatch(key) or root.is_symlink() or len(inventory(root)) >= LIMIT:
        raise ValueError
    if not 12 <= len(video) <= MAX_BYTES or video[4:8] != b"ftyp":
        raise ValueError
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as tmp:
        path = Path(tmp) / "ready.mp4"
        args = [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            "pipe",
            "-f",
            "mov",
            "-i",
            "pipe:0",
        ]
        if pcm:
            audio = Path(tmp) / "door.pcm"
            audio.write_bytes(pcm)
            args += ["-f", "s16le", "-ar", "16000", "-ac", "1", "-i", str(audio)]
        args += [
            "-map",
            "0:v:0",
            "-map",
            "1:a:0" if pcm else "0:a:0?",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-t",
            "60",
            "-movflags",
            "+faststart",
            str(path),
        ]
        subprocess.run(
            args,
            input=video,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=20,
            check=True,
        )
        if not 1024 <= path.stat().st_size <= MAX_BYTES:
            raise ValueError
        path.chmod(0o600)
        path.replace(root / (key + ".mp4"))
    return inventory(root)


class Recordings:
    def __init__(self, door):
        self.door = door
        self.hass = door.hass
        self.root = folder(self.hass, door.entry)
        self.files = []
        self.owner = self.task = self.token = None
        self.status = ""
        self.audio = bytearray()
        self.sd_rows = {}
        self.sd_cache = None
        self.sd_source = None
        self.sd_preview = None
        self.sd_pending = self.expiry = None
        self.sd_progress = None
        self.cancel = threading.Event()
        self.closed = False

    async def close(self):
        self.closed = True
        self.cancel.set()
        self.clear_preview()
        if self.task:
            self.stop.set()
            await asyncio.gather(self.task, return_exceptions=True)

    def clear_preview(self):
        self.sd_preview = None
        if self.expiry:
            self.expiry.cancel()
            self.expiry = None

    def audio_frame(self, owner, frame):
        if (
            self.owner is owner
            and self.task
            and self.started
            and not self.stop.is_set()
        ):
            offset = max(0, int((monotonic() - self.started) * 16000) * 2)
            if len(self.audio) < offset - 8000:
                self.audio.extend(bytes(min(offset, 1920000) - len(self.audio)))
            if len(self.audio) < 1920000:
                self.audio.extend(frame)

    async def start(self, owner, allowed):
        if self.closed or self.task or self.sd_pending or len(self.files) >= LIMIT:
            raise ValueError
        self.owner, self.token = owner, secrets.token_hex(12)
        self.stop = asyncio.Event()
        self.started = 0
        self.until = monotonic() + 10
        self.status = "Connecting"
        self.task = self.hass.async_create_background_task(
            self.record(allowed), "Tuya Intercom manual clip"
        )
        return {"token": self.token}

    async def record(self, allowed):
        data = bytearray()
        key = f"{int(time())}-{secrets.token_hex(8)}"
        device = self.door.device_id
        try:
            server = bridge_server(self.hass)
            alias, _ = await discover(self.hass, device)
            if (
                not server
                or not alias
                or server != bridge_server(self.hass)
                or not allowed()
                or self.stop.is_set()
            ):
                raise ValueError
            async with async_get_clientsession(self.hass).get(
                urljoin(server, "api/stream.mp4"),
                params={
                    "src": alias,
                    "video": "h264,h265",
                    "audio": "aac,pcma,pcmu,pcm,pcml,opus",
                    "duration": "60s",
                },
                timeout=ClientTimeout(total=None, sock_connect=5, sock_read=8),
                allow_redirects=False,
            ) as res:
                if res.status != 200:
                    raise ValueError
                self.started = monotonic()
                self.status = "Recording"
                async for chunk in res.content.iter_chunked(65536):
                    if not allowed() or device != self.door.device_id:
                        raise ValueError
                    if (
                        self.stop.is_set()
                        or monotonic() >= min(self.started + 60, self.until)
                        or len(data) + len(chunk) > MAX_BYTES - 1048576
                    ):
                        break
                    data.extend(chunk)
            if self.closed or not allowed():
                raise ValueError
            self.status = "Saving"
            self.files = await self.hass.async_add_executor_job(
                save, self.root, key, bytes(data), bytes(self.audio)
            )
            self.status = "Saved"
        except Exception:  # noqa: BLE001 - source errors may contain signed media URLs
            self.status = "Clip failed"
        finally:
            self.audio.clear()
            self.task = self.owner = None

    async def sd(self, owner, msg):
        if self.closed or self.task or self.sd_pending:
            raise ValueError
        device = self.door.device_id
        day = msg.get("day")
        month = msg.get("month")
        if month:
            operation, args = (
                sd_access.recording_days,
                (date.fromisoformat(month + "-01"),),
            )
        elif day:
            operation, args = sd_access.browse, (date.fromisoformat(day),)
        else:
            clip = self.sd_rows[(msg["start"], msg["end"])]
            operation, args = sd_access.excerpt, (clip, msg["position"])
        self.clear_preview()
        self.cancel = threading.Event()
        progress = sd_access.PlaybackProgress()
        pending = self.sd_pending = self.hass.async_add_executor_job(
            sd_access.request,
            self.sd_cache or self.door.entry.data.get("sd"),
            device,
            operation,
            args,
            self.cancel,
            progress,
            msg.get("seconds", 60),
        )
        self.sd_progress = (owner, progress)
        try:
            async with asyncio.timeout(90):
                result, data, source = await asyncio.shield(pending)
        finally:
            self.sd_progress = None
            self.cancel.set()

            def settled(job):
                if not job.cancelled():
                    job.exception()
                self.sd_pending = None

            pending.add_done_callback(settled)
        if self.closed or device != self.door.device_id:
            raise ValueError
        # Keep the working settings in this instance only after a valid result.
        if self.sd_cache is None:
            self.sd_cache = data
            self.sd_source = source
        if month:
            return {"days": result, "source": self.sd_source}
        if day:
            self.sd_rows = result
            return {"rows": sorted(result.keys()), "source": self.sd_source}
        token = secrets.token_hex(16)
        self.sd_preview = (owner, token, result)
        self.expiry = asyncio.get_running_loop().call_later(120, self.clear_preview)
        return {"id": token, "size": len(result)}

    async def handle(self, owner, msg, allowed):
        action = msg["action"]
        key = msg.get("clip", "")
        if action == "record":
            return await self.start(owner, allowed)
        if action in ("record_status", "record_stop"):
            if self.token != key or (self.task and owner is not self.owner):
                raise ValueError
            if self.task:
                if action == "record_stop":
                    self.stop.set()
                else:
                    self.until = monotonic() + 10
            return {"status": self.status, "busy": bool(self.task)}
        if action == "sd":
            return await self.sd(owner, msg)
        if action == "sd_progress":
            if self.sd_progress and self.sd_progress[0] is owner:
                return self.sd_progress[1].snapshot
            return {}
        if action == "delete_clip":
            if self.task or not NAME.fullmatch(key) or self.root.is_symlink():
                raise ValueError
            await self.hass.async_add_executor_job((self.root / (key + ".mp4")).unlink)
            self.files = await self.hass.async_add_executor_job(inventory, self.root)
            return True
        offset = msg.get("offset", 0)
        if self.sd_preview and self.sd_preview[:2] == (owner, key):
            part = self.sd_preview[2][offset : offset + CHUNK]
            if offset + len(part) >= len(self.sd_preview[2]):
                self.clear_preview()
        else:
            part = await self.hass.async_add_executor_job(
                read_part, self.root, key, offset
            )
        if not part:
            raise ValueError
        return {"part": base64.b64encode(part).decode("ascii")}
