"""Tests of the config and options flows."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.notice_facile.const import CONF_LANGUAGE, DOMAIN

from .conftest import setup_entry


async def test_user_flow_defaults_to_ha_language(hass: HomeAssistant) -> None:
    """The language defaults to the Home Assistant language."""
    hass.config.language = "fr"
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    schema = result["data_schema"].schema
    default = next(k for k in schema if k == CONF_LANGUAGE).default()
    assert default == "fr"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LANGUAGE: "fr"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Notice Facile"
    assert result["data"] == {CONF_LANGUAGE: "fr"}


async def test_unsupported_ha_language_defaults_to_english(hass: HomeAssistant) -> None:
    """A language without manuals falls back to English."""
    hass.config.language = "ja"
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    default = next(k for k in result["data_schema"].schema if k == CONF_LANGUAGE).default()
    assert default == "en"


async def test_single_instance(hass: HomeAssistant) -> None:
    """Only one entry is allowed."""
    MockConfigEntry(domain=DOMAIN, data={CONF_LANGUAGE: "en"}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options_flow_changes_language(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """The language can be changed later; the entry reloads with it."""
    await setup_entry(hass, mock_entry)
    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_LANGUAGE: "de"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert mock_entry.runtime_data.language == "de"
