"""Config flow for Tuya Intercom."""

from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import TuyaAPI, TuyaAPIError
from .const import (
    CONF_ACCESS_ID,
    CONF_ACCESS_SECRET,
    CONF_DEVICE_ID,
    CONF_ENDPOINT,
    CONF_PULSE,
    CONF_SOURCE,
    DEFAULT_NAME,
    DOMAIN,
    ENDPOINTS,
    OPENAPI,
)
from .device_manager import cameras


class TuyaIntercomConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1
    _gateway = None
    _auth = None

    def _linked_id(self):
        from .popup import linked_device_id, paired_camera

        registry = er.async_get(self.hass)
        entry = self._get_reconfigure_entry()
        if CONF_SOURCE not in entry.data:
            return None
        source = registry.async_get_entity_id("event", "tuya", entry.data[CONF_SOURCE])
        camera = paired_camera(registry, source) if source else None
        return linked_device_id(self.hass, camera) if camera else None

    async def async_step_reconfigure(self, user_input=None):
        """Authorize SD access separately, without changing the ring configuration."""
        from .sd_access import REGIONS, begin

        entry = self._get_reconfigure_entry()
        if not (device := self._linked_id()):
            return self.async_abort(reason="sd_unlinked")
        if user_input:
            if user_input.get("disconnect"):
                return self.async_update_reload_and_abort(
                    entry, data_updates={"sd": None}
                )
            self._sd_device = device
            self._sd_input = user_input
            try:
                self._gateway, self._auth, self._qr = await begin(self.hass, user_input)
            except Exception:  # noqa: BLE001 - upstream failures may contain private session data
                return self.async_abort(reason="sd_failed")
            return await self.async_step_sd_scan()
        fields = {
            vol.Required("region", default="eu"): vol.In(REGIONS),
            vol.Required("app_profile", default="tuya_smart"): vol.In(
                {"tuya_smart": "Tuya Smart", "smart_life": "Smart Life"}
            ),
        }
        if entry.data.get("sd"):
            fields[vol.Optional("disconnect", default=False)] = bool
        return self.async_show_form(
            step_id="reconfigure", data_schema=vol.Schema(fields)
        )

    async def async_step_sd_scan(self, user_input=None):
        from homeassistant.helpers import selector

        from .sd_access import finish

        if not self._auth:
            return self.async_abort(reason="sd_failed")
        if user_input is None:
            return self.async_show_form(
                step_id="sd_scan",
                data_schema=vol.Schema(
                    {
                        vol.Optional("qr_code"): selector.QrCodeSelector(
                            selector.QrCodeSelectorConfig(
                                data=self._qr,
                                scale=5,
                                error_correction_level=selector.QrErrorCorrectionLevel.QUARTILE,
                            )
                        )
                    }
                ),
            )
        try:
            data = await finish(
                self.hass, self._auth, self._gateway, self._sd_device, self._sd_input
            )
        except Exception:  # noqa: BLE001 - never return account or gateway details
            return self.async_abort(reason="sd_failed")
        finally:
            self._gateway = self._auth = self._qr = None
        if not data or self._sd_device != self._linked_id():
            return self.async_abort(reason="sd_unlinked")
        return self.async_update_reload_and_abort(
            self._get_reconfigure_entry(), data_updates={"sd": data}
        )

    def async_remove(self):
        if self._auth:
            self._auth.cancel()
        if self._gateway:
            self.hass.async_add_executor_job(self._gateway.session.close)
        super().async_remove()

    async def async_step_user(self, user_input: dict | None = None):
        events = {
            e.entity_id: e
            for e in er.async_get(self.hass).entities.values()
            if e.entity_id.startswith("event.")
            and e.platform == "tuya"
            and not e.disabled
            and (
                e.unique_id.endswith("doorbell_pic")
                or e.translation_key == "doorbell_picture"
            )
        }
        if not events:
            return await self.async_step_cloud()
        if user_input is not None:
            selected = user_input[CONF_SOURCE]
            if selected == OPENAPI:
                return await self.async_step_cloud()
            if selected in events:
                source = events[selected]
                await self.async_set_unique_id(f"event::{source.unique_id}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Tuya Intercom ({selected})",
                    data={
                        CONF_SOURCE: source.unique_id,
                        CONF_PULSE: user_input[CONF_PULSE],
                    },
                )

        choices = {key: key for key in sorted(events)}
        choices[OPENAPI] = "Tuya OpenAPI (separate cloud project)"
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SOURCE, default=next(iter(choices))): vol.In(
                        choices
                    ),
                    vol.Required(CONF_PULSE, default=5): vol.All(
                        vol.Coerce(int), vol.Range(min=1, max=60)
                    ),
                }
            ),
        )

    async def async_step_cloud(self, user_input: dict | None = None):
        errors = {}
        placeholders = {}
        if user_input is not None:
            data = {
                key: value.strip()
                for key, value in user_input.items()
                if value is not None
            }
            await self.async_set_unique_id(
                f"{data[CONF_ACCESS_ID]}::{data[CONF_ENDPOINT]}"
            )
            self._abort_if_unique_id_configured()
            try:
                api = TuyaAPI(**data)
                devices = await self.hass.async_add_executor_job(cameras, api)
            except TuyaAPIError as err:
                if err.code in {"1004", "1005", "invalid_auth"}:
                    errors["base"] = "invalid_auth"
                elif err.code in {"1106", "28841105"}:
                    errors["base"] = "no_access"
                elif err.code == "invalid_id":
                    errors["base"] = "invalid_id"
                elif err.code:
                    errors["base"] = "api_error"
                    placeholders["code"] = err.code
                else:
                    errors["base"] = "cannot_connect"
            else:
                if devices:
                    return self.async_create_entry(title=DEFAULT_NAME, data=data)
                errors["base"] = "no_devices"

        schema = vol.Schema(
            {
                vol.Required(CONF_ACCESS_ID): str,
                vol.Required(CONF_ACCESS_SECRET): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Required(
                    CONF_ENDPOINT,
                    default=(user_input or {}).get(
                        CONF_ENDPOINT, "https://openapi.tuyaeu.com"
                    ),
                ): vol.In(ENDPOINTS),
                vol.Optional(CONF_DEVICE_ID): str,
            }
        )
        return self.async_show_form(
            step_id="cloud",
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )
