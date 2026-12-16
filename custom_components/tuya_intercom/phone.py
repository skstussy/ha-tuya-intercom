"""Optional tagged Companion notifications for one linked doorbell."""

import asyncio
import re
from secrets import token_hex


def dashboard_path(path):
    """Only relative HA dashboard routes, never URLs supplied by a push service."""
    return bool(
        isinstance(path, str)
        and re.fullmatch(
            r"/(?:lovelace|[a-z0-9_]+-[a-z0-9_-]+)(?:/[a-zA-Z0-9_-]+)*/?", path
        )
        and len(path) <= 180
    )


class PhoneAlerts:
    def __init__(self, hass, store):
        self.hass = hass
        self.store = store
        self.target = ""
        self.mode = "rings"
        self.path = ""
        self.status = "Off"
        self.lock = asyncio.Lock()
        self.active = None
        self.tasks = set()

    def choices(self):
        services = self.hass.services
        if hasattr(services, "async_services_for_domain"):
            names = services.async_services_for_domain("notify")
        else:
            names = services.async_services().get("notify", {})
        return sorted(n for n in names if re.fullmatch(r"mobile_app_[a-z0-9_]+", n))

    async def setup(self):
        saved = await self.store.async_load() or {}
        if dashboard_path(saved.get("path")) and isinstance(saved.get("target"), str):
            self.target = saved["target"]
            if saved.get("mode") in ("rings", "voicemail", "both"):
                self.mode = saved["mode"]
            self.path = saved["path"]
            self.status = "Ready"

    def summary(self):
        choices = self.choices()
        status = (
            self.status
            if not self.target or self.target in choices
            else "Phone unavailable"
        )
        return {
            "target": self.target,
            "mode": self.mode,
            "path": self.path,
            "choices": choices,
            "status": status,
        }

    async def configure(self, target, path, mode="rings"):
        if mode not in ("rings", "voicemail", "both"):
            raise ValueError
        if target and (target not in self.choices() or not dashboard_path(path)):
            raise ValueError
        async with self.lock:
            await self.store.async_save(
                {"target": target, "path": path if target else "", "mode": mode}
            )
            self.target = target
            self.mode = mode
            self.path = path if target else ""
            self.active = None
            self.status = "Ready" if target else "Off"

    def ring(self, ring):
        if not self.target or self.mode == "voicemail":
            return
        # An unrelated random tag keeps the HA pickup token off the push network.
        self.active = (ring, self.target, "intercom-" + token_hex(12))
        self.schedule(self.active, False)

    def picked_up(self, ring):
        if self.active and self.active[0] == ring:
            item, self.active = self.active, None
            self.schedule(item, True)

    def voicemail(self, reference):
        """Link to one saved message. The reference grants no access to audio."""
        if (
            self.target
            and self.mode != "rings"
            and re.fullmatch(r"[0-9a-f]{24}", reference)
        ):
            self.schedule(
                (None, self.target, "voicemail-" + reference), False, reference
            )

    def schedule(self, item, clear, reference=None):
        task = self.hass.async_create_background_task(
            self.notify(item, clear, reference), "Tuya Intercom phone notification"
        )
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def notify(self, item, clear, reference=None):
        async with self.lock:
            _, target, tag = item
            if (
                (reference and self.mode == "rings")
                or target != self.target
                or (not reference and not clear and item != self.active)
            ):
                return
            payload = {"message": "clear_notification", "data": {"tag": tag}}
            if reference:
                url = f"{self.path}?intercom_mail={reference}"
                payload["title"] = "Doorbell voicemail"
                payload["message"] = "Message saved. Tap to open the player."
                payload["data"].update(url=url, clickAction=url)
            elif not clear:
                payload["title"] = "Doorbell"
                payload["message"] = "Someone rang. Tap to open the intercom."
                payload["data"].update(url=self.path, clickAction=self.path)
            try:
                if target not in self.choices():
                    self.status = "Phone unavailable"
                    return
                async with asyncio.timeout(8):
                    await self.hass.services.async_call(
                        "notify", target, payload, blocking=True
                    )
                self.status = "Clear requested" if clear else "Alert requested"
            except Exception:  # noqa: BLE001 - do not display push or service details
                self.status = (
                    "Could not clear alert" if clear else "Could not send alert"
                )

    async def close(self):
        self.active = None
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
