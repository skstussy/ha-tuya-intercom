"""Explicit QR setup and one-shot SD requests for one linked camera."""

import json
import subprocess
from dataclasses import asdict
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

REGIONS = {
    "eu": "Central Europe",
    "we": "Western Europe",
    "us": "Western America",
    "ea": "Eastern America",
    "cn": "China",
    "in": "India",
    "sg": "Singapore",
}


# The bundled reader uses one exception type both before and after connection.
# Never send an exception string, traceback, device identifier or SDK note to HA.
SD_REASONS = {
    "Native security level is unsupported": "sd_security",
    "Native token selects a server-managed": "sd_cloud",
    "Camera MQTT protocol version is unknown": "sd_inventory",
    "Camera refused native session (close_reason=12)": "sd_camera_busy",
    "Camera refused native session": "sd_refused",
    "Camera did not complete local P2P": "sd_lan",
    "Native MQTT offer": "sd_offer",
    "Native MQTT signaling stopped": "sd_mqtt",
    "Native LAN signaling stopped": "sd_lan",
    "Native initial HTTP": "sd_bootstrap",
    "Native HTTP offer": "sd_bootstrap",
    "Camera SD status query route": "sd_status_route",
    "Camera SD status prevents": "sd_not_ready",
    "Camera SD status": "sd_status",
    "Camera did not report SD status": "sd_status",
    "Camera wake": "sd_wake",
    "Timed out waiting for a usable native": "sd_no_answer",
    "Invalid native IMM answer": "sd_answer",
    "Camera rejected command": "sd_rejected",
    "Camera rejected the playback catalog": "sd_rejected",
    "Camera returned an invalid recording month": "sd_month_reply",
    "Camera returned an invalid catalog": "sd_day_reply",
    "Camera returned an invalid paged catalog": "sd_paged_reply",
    "Paged catalog": "sd_paged_reply",
    "Native LAN delivery failed": "sd_delivery",
    "Native transport cleanup": "sd_cleanup",
    "Previous native transport": "sd_cleanup",
    "Native camera operation exceeded": "sd_timeout",
    "Native playback currently supports P2P type 4": "sd_protocol",
    "Native relay playback currently supports P2P type 4": "sd_protocol",
    "Native catalog timed out": "sd_catalog_timeout",
    "Camera did not acknowledge playback": "sd_play_timeout",
}

PHASES = {
    "select_transport": "sd_session",
    "http_prepare": "sd_bootstrap",
    "http_offer": "sd_bootstrap",
    "lan_connect": "sd_lan",
    "lan_offer": "sd_lan",
    "mqtt_subscribe": "sd_mqtt",
    "mqtt_offer": "sd_offer",
    "connector_wake": "sd_wake",
    "mqtt_wake": "sd_wake",
    "mqtt_sd_status": "sd_status",
    "http_sd_status": "sd_status",
    "lan_sd_status": "sd_status",
    "ice_gather": "sd_gather",
    "wait_connection": "sd_handshake",
    "ice_nomination": "sd_path",
    "native_control": "sd_control",
}


def failure_code(error):
    """Return a fixed category only. SDK exception text can contain secrets."""
    stages = {
        "RecordingBackendAuthError": "sd_login",
        "NativeGatewayAuthError": "sd_login",
        "NativeCameraConfigAuthError": "sd_login",
        "NativeGatewayDeviceOfflineError": "sd_offline",
        "NativeAppMqttError": "sd_mqtt",
        "NativeGatewayError": "sd_gateway",
        "NativeGatewayProtocolError": "sd_gateway",
        "NativeCameraConfigError": "sd_config",
        "NativeSessionError": "sd_config",
        "NativeSimpleError": "sd_catalog",
        "NativeMuxError": "sd_format",
        "NativePlaybackError": "sd_media",
        "NativeMediaCryptoError": "sd_media",
        "InventoryMismatch": "sd_mismatch",
        "UnsupportedVersion": "sd_version",
        "NativeBackendSetupError": "sd_setup",
        "NativeRelayRuntimeError": "sd_transport",
        "NativeRelayPlaybackError": "sd_transport",
        "TuyaIpcP2pConnectionError": "sd_transport",
        "RecordingBackendUnavailable": "sd_session",
        "RecordingBackendError": "sd_catalog",
    }
    stage = "sd_read"
    for _ in range(8):
        if not error:
            break
        if isinstance(error, ImportError):
            return "sd_import"
        if isinstance(error, subprocess.SubprocessError):
            return "sd_format"
        if type(error).__name__ in (
            "NativeRelayRuntimeError",
            "NativeRelayPlaybackError",
        ):
            message = str(error)
            for prefix, code in SD_REASONS.items():
                if message.startswith(prefix):
                    return code
        if phase := PHASES.get(getattr(error, "sd_phase", None)):
            return phase
        if isinstance(error, TimeoutError):
            return "sd_timeout"
        stage = stages.get(type(error).__name__, stage)
        if stage in ("sd_login", "sd_offline"):
            return stage
        error = error.__cause__
    return stage


def gateway_for(options):
    from .sd_native.lib.native_gateway import NativeAppGatewayClient

    if options["region"] not in REGIONS or options["app_profile"] not in (
        "tuya_smart",
        "smart_life",
    ):
        raise ValueError
    return NativeAppGatewayClient(
        region=options["region"], app_profile_id=options["app_profile"]
    )


async def begin(hass, options):
    from .sd_native.lib.native_auth import NativeQrAuthorization

    gateway = await hass.async_add_executor_job(gateway_for, options)

    async def call(api, version, body):
        return await hass.async_add_executor_job(gateway.call, api, version, body)

    profile = gateway.app_profile
    auth = NativeQrAuthorization(
        call,
        device_fingerprint=gateway.device_fingerprint,
        qr_create_api=profile.qr_create_api,
        qr_finish_api=profile.qr_finish_api,
        qr_scheme=profile.qr_scheme,
    )
    try:
        return gateway, auth, await auth.begin()
    except BaseException:
        await hass.async_add_executor_job(gateway.session.close)
        raise


class InventoryMismatch(ValueError):
    """The account no longer returns the same paired device and key."""


class UnsupportedVersion(ValueError):
    """Do not replace a camera's explicit version with an incompatible one."""


async def finish(hass, auth, gateway, device, options):
    try:
        session = asdict(await auth.finish())
        return await hass.async_add_executor_job(
            camera_inventory, gateway, session, device, options
        )
    finally:
        await hass.async_add_executor_job(gateway.session.close)


def camera_inventory(gateway, session, device, options):
    keys, versions, devices = gateway.device_connection_inventory_data(
        session, refresh_protocols=True, target_device=device
    )
    row = next((d for d in devices if d.get("devId") == device), None)
    if not row or not keys.get(device):
        return None
    return {
        "region": options["region"],
        "app_profile": options["app_profile"],
        "native_app_session": session,
        "device_local_keys": {device: keys[device]},
        "device_protocol_versions": {device: versions[device]}
        if device in versions
        else {},
        "device_wake_capabilities": {
            device: {
                "capability": row.get("wakeCapability", "unknown"),
                "direct": row.get("wakeDirect") is True,
                "lan_signaling_capable": row.get("lanSignalingCapable") is True,
                "sd_low_power": row.get("sdLowPowerWake"),
                "sd_status_mqtt_capable": row.get("sdStatusMqttCapable") is True,
                "sd_status_lan_error_route": row.get("sdStatusLanErrorRoute", ""),
                "sd_status_mqtt_dp": row.get("sdStatusMqttDp", ""),
                "sd_status_http_dp": row.get("sdStatusHttpDp", ""),
                "sd_status_lan_dp": row.get("sdStatusLanDp", ""),
            }
        },
    }


def recover_inventory(data, device):
    """Reuse the authorized app identity and require the same local key."""
    session = data["native_app_session"]
    gateway = gateway_for(data)
    try:
        gateway.device_fingerprint = session["device_fingerprint"]
        fresh = camera_inventory(gateway, session, device, data)
    finally:
        gateway.session.close()
    if (
        not fresh
        or fresh["device_local_keys"][device] != data["device_local_keys"][device]
    ):
        raise InventoryMismatch
    return fresh


def playback_data(data, device, operation):
    """Discover messaging framing without substituting a Wi-Fi firmware version."""
    from .sd_native.vendor.tuya_ipc_p2p_sdk.signaling.envelope import (
        SUPPORTED_PROTOCOL_VERSIONS,
    )

    version = data.get("device_protocol_versions", {}).get(device)
    if not version:
        data = recover_inventory(data, device)
        version = data["device_protocol_versions"].get(device)
    if version and version not in SUPPORTED_PROTOCOL_VERSIONS:
        raise UnsupportedVersion
    if version:
        return data, "reported"
    # Use the reader's default for one user-requested index query only.
    # Never probe a list of versions or use an untested fallback for media.
    if operation not in (browse, recording_days):
        raise UnsupportedVersion
    return {**data, "device_protocol_versions": {device: "2.2"}}, "compatibility"


def recording_days(backend, device, month, cancel):
    """Ask for dates only. Do not infer an empty timeline from a failed read."""
    dates = backend.recording_days_for_month(
        device, month.replace(day=1), cancel_event=cancel
    )
    if not isinstance(dates, list) or any(
        type(d) is not date or (d.year, d.month) != (month.year, month.month)
        for d in dates
    ):
        raise ValueError
    return sorted({d.isoformat() for d in dates})


def browse(backend, device, day, cancel):
    rows = backend.recordings_for_days(device, {}, {}, [day], cancel_event=cancel)
    clips = {}
    for item in rows[0][1]:
        start, end = item["start"], item["end"]
        if 0 < start < end and end - start <= 86400:
            clips[(start, end)] = item
    return clips


class PlaybackProgress:
    """Publish only relative media time, never a frame or camera timestamp."""

    def __init__(self):
        self.first = None
        self.span = 0
        self.snapshot = {"stage": "connecting"}

    def packet(self, timestamp, scale):
        if timestamp is None and scale is None:
            self.snapshot = {"stage": "preparing"}
            return
        if type(timestamp) is int and type(scale) is int and scale > 0:
            seconds = timestamp / scale
            if self.first is None:
                self.first = seconds
            self.span = max(self.span, int(seconds - self.first))
        # Replace the snapshot as a unit for the HA loop reading this worker.
        self.snapshot = {"stage": "reading", "seconds": self.span}


def excerpt(backend, device, clip, position, cancel, *, progress=None, seconds=60):
    """Remux only a bounded excerpt. The original SD recording stays on the device."""
    if not clip["start"] <= position < clip["end"] or seconds not in (10, 60):
        raise ValueError
    end = min(clip["end"], position + seconds)
    raw = clip.get("raw", {})
    encrypted = str(raw.get("encrypt")).lower() in ("1", "true") or bool(
        raw.get("uuid") and (raw.get("encryptMD5") or raw.get("encrypt_md5"))
    )
    with TemporaryDirectory(prefix="intercom-sd-") as tmp:
        path = Path(tmp) / "segment.mp4"
        backend.receive_clip(
            device,
            {},
            {},
            position,
            end,
            path,
            catalog_day=date.fromisoformat(clip["date"]),
            encrypted=encrypted,
            encryption_uuid=str(raw.get("uuid") or ""),
            fragments_json=json.dumps(
                {"fragments": [{"start": position, "end": end}]}, separators=(",", ":")
            ),
            cancel_event=cancel,
            video_progress=progress.packet if progress else None,
        )
        if not 12 <= path.stat().st_size <= 32 * 1024 * 1024:
            raise ValueError
        return browser_clip(path)


def browser_clip(path):
    """The native muxer may put raw G.711 in MOV. Make the audio playable in browsers."""
    target = path.with_name("player.mp4")
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-t",
            "60",
            "-movflags",
            "+faststart",
            str(target),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=20,
        check=True,
    )
    if not 1024 <= target.stat().st_size <= 32 * 1024 * 1024:
        raise ValueError
    return target.read_bytes()


def request(data, device, operation, args, cancel, progress=None, seconds=60):
    """All native dependencies and blocking I/O stay off HA's event loop."""
    if (
        not data
        or device not in data.get("device_local_keys", {})
        or data["region"] not in REGIONS
    ):
        raise ValueError
    from .sd_native.lib.commands import manual_catalog_refresh, on_demand_offer_retries
    from .sd_native.lib.native_setup import build_recordings_backend

    data, source = playback_data(data, device, operation)
    if cancel.is_set():
        raise ValueError
    backend = build_recordings_backend(data)
    try:
        scope = (
            manual_catalog_refresh
            if operation in (recording_days, browse)
            else on_demand_offer_retries
        )
        with scope():
            if operation is excerpt:
                result = operation(
                    backend, device, *args, cancel, progress=progress, seconds=seconds
                )
            else:
                result = operation(backend, device, *args, cancel)
        return result, data, source
    finally:
        close = getattr(backend, "close", None)
        if close:
            close()
