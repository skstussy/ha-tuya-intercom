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
