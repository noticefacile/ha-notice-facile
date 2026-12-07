"""Tests of the diagnostics."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notice_facile.diagnostics import async_get_config_entry_diagnostics

from .conftest import add_device, load_fixture, mock_search, setup_entry


async def test_diagnostics(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """Diagnostics only contain counters."""
    add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    mock_search(
        aioclient_mock, "Bosch SMV4HCX48E", "en", load_fixture("search_bosch_smv4hcx48e_en.json")
    )
    await setup_entry(hass, mock_entry)
    diag = await async_get_config_entry_diagnostics(hass, mock_entry)
    assert diag["language"] == "en"
    assert diag["devices_with_manual"] == 1
    assert diag["cache"] == {"found": 1}
    assert diag["pending_lookups"] == 0
