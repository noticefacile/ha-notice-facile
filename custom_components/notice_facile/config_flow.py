"""Config flow for Notice Facile: only the language of the manual pages."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
import voluptuous as vol

from .const import (
    CONF_LANGUAGE,
    CONF_MANUAL_DEVICES,
    DEFAULT_LANGUAGE,
    DEFAULT_MANUAL_DEVICES,
    DOMAIN,
    LANGUAGES,
)

LANGUAGE_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=LANGUAGES,
        translation_key="language",
        mode=SelectSelectorMode.DROPDOWN,
    )
)


def _language_schema(default: str) -> vol.Schema:
    return vol.Schema({vol.Required(CONF_LANGUAGE, default=default): LANGUAGE_SELECTOR})


def _options_schema(language: str, manual_devices: bool) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_LANGUAGE, default=language): LANGUAGE_SELECTOR,
            vol.Required(CONF_MANUAL_DEVICES, default=manual_devices): BooleanSelector(),
        }
    )


class NoticeFacileConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the setup of Notice Facile."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the language of the manuals."""
        if user_input is not None:
            return self.async_create_entry(title="Notice Facile", data=user_input)

        ha_language = (self.hass.config.language or "").split("-")[0].lower()
        default = ha_language if ha_language in LANGUAGES else DEFAULT_LANGUAGE
        return self.async_show_form(step_id="user", data_schema=_language_schema(default))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return NoticeFacileOptionsFlow()


class NoticeFacileOptionsFlow(OptionsFlow):
    """Change the language and the manual devices after setup."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current = self.config_entry.options.get(
            CONF_LANGUAGE, self.config_entry.data.get(CONF_LANGUAGE, DEFAULT_LANGUAGE)
        )
        manual_devices = self.config_entry.options.get(CONF_MANUAL_DEVICES, DEFAULT_MANUAL_DEVICES)
        return self.async_show_form(
            step_id="init", data_schema=_options_schema(current, manual_devices)
        )
