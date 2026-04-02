"""Config flow for Tuya Intercom."""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResult

from .api import TuyaAPI, TuyaAPIError
from .const import CONF_ACCESS_ID, CONF_ACCESS_SECRET, CONF_ENDPOINT, DEFAULT_NAME, DOMAIN

_LOGGER = logging.getLogger(__name__)


class TuyaIntercomConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Tuya Intercom."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None) -> FlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            api = TuyaAPI(
                access_id=user_input[CONF_ACCESS_ID],
                access_secret=user_input[CONF_ACCESS_SECRET],
                endpoint=user_input[CONF_ENDPOINT],
            )
            try:
                await self.hass.async_add_executor_job(api.get_token)
                devices = await self.hass.async_add_executor_job(api.get_devices)
                title = DEFAULT_NAME
                if devices:
                    title = f"{DEFAULT_NAME} ({len(devices)} device{'s' if len(devices) != 1 else ''})"
                await self.async_set_unique_id(f"{user_input[CONF_ACCESS_ID]}::{user_input[CONF_ENDPOINT]}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=title, data=user_input)
            except TuyaAPIError as err:
                _LOGGER.warning("Tuya validation failed: %s", err)
                errors["base"] = "cannot_connect"
            except Exception:  # pragma: no cover - defensive
                _LOGGER.exception("Unexpected error validating Tuya credentials")
                errors["base"] = "unknown"

        schema = vol.Schema(
            {
                vol.Required(CONF_ACCESS_ID): str,
                vol.Required(CONF_ACCESS_SECRET): str,
                vol.Required(CONF_ENDPOINT, default="https://openapi.tuyaeu.com"): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
