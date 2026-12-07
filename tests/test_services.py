"""Tests of the notice_facile.lookup action."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notice_facile.const import DOMAIN, SERVICE_LOOKUP

from .conftest import add_device, load_fixture, mock_search, setup_entry


async def test_lookup_brand_and_model(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """Look up a product that is not a Home Assistant device."""
    await setup_entry(hass, mock_entry)
    mock_search(aioclient_mock, "Roborock S7", "en", load_fixture("search_roborock_s7_en.json"))

    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_LOOKUP,
        {"brand": "Roborock", "model": "S7"},
        blocking=True,
        return_response=True,
    )
    assert response["found"] is True
    assert response["cached"] is False
    assert response["manual"]["title"] == "ROBOROCK S7"
    assert response["manual"]["match"] == "exact"
    assert response["manual"]["url"].startswith("https://www.notice-facile.com/")


async def test_lookup_not_found(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """Nothing reliable found: found is false, no guess."""
    await setup_entry(hass, mock_entry)
    mock_search(
        aioclient_mock,
        "Philips Hue color lamp",
        "en",
        load_fixture("search_philips_hue_color_lamp_en.json"),
    )
    response = await hass.services.async_call(
        DOMAIN,
        SERVICE_LOOKUP,
        {"brand": "Philips", "model": "Hue color lamp"},
        blocking=True,
        return_response=True,
    )
    assert response == {
        "brand": "Philips",
        "model": "Hue color lamp",
        "language": "en",
        "found": False,
        "cached": False,
        "manual": None,
    }


async def test_lookup_device_uses_cache(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """A device already resolved is answered without any request."""
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    mock_search(
        aioclient_mock, "Bosch SMV4HCX48E", "en", load_fixture("search_bosch_smv4hcx48e_en.json")
    )
    await setup_entry(hass, mock_entry)
    calls = aioclient_mock.call_count

    response = await hass.services.async_call(
        DOMAIN, SERVICE_LOOKUP, {"device_id": device.id}, blocking=True, return_response=True
    )
    assert response["cached"] is True
    assert response["manual"]["id"] == 321212
    assert aioclient_mock.call_count == calls


async def test_lookup_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """Validation and API errors are reported."""
    await setup_entry(hass, mock_entry)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, SERVICE_LOOKUP, {"device_id": "nope"}, blocking=True, return_response=True
        )
    device = add_device(hass, other_entry, "x", "Unknown", None)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, SERVICE_LOOKUP, {"device_id": device.id}, blocking=True, return_response=True
        )
    mock_search(aioclient_mock, "Bosch SMV4HCX48E", "en", status=500)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_LOOKUP,
            {"brand": "Bosch", "model": "SMV4HCX48E"},
            blocking=True,
            return_response=True,
        )


async def test_lookup_requires_loaded_entry(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """The action fails clearly when the integration is not loaded."""
    await setup_entry(hass, mock_entry)
    await hass.config_entries.async_unload(mock_entry.entry_id)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_LOOKUP,
            {"brand": "Bosch", "model": "X1"},
            blocking=True,
            return_response=True,
        )
