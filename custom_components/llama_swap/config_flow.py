"""Config flow for llama-swap."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import LlamaSwapAuthError, LlamaSwapClient, LlamaSwapError
from .const import CONF_API_KEY, DOMAIN

SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL, default="http://"): str,
        vol.Optional(CONF_API_KEY): str,
    }
)


class LlamaSwapConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the llama-swap URL and check it answers."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            api_key = user_input.get(CONF_API_KEY) or None
            await self.async_set_unique_id(url.lower())
            self._abort_if_unique_id_configured()
            client = LlamaSwapClient(async_get_clientsession(self.hass), url, api_key)
            try:
                version = await client.version()
            except LlamaSwapAuthError:
                errors["base"] = "invalid_auth"
            except LlamaSwapError:
                errors["base"] = "cannot_connect"
            else:
                data = {CONF_URL: url}
                if api_key:
                    data[CONF_API_KEY] = api_key
                return self.async_create_entry(
                    title=f"llama-swap {version.get('version', '')}".strip(),
                    data=data,
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, user_input),
            errors=errors,
        )
