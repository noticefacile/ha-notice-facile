"""Tests of the API client."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notice_facile.api import (
    NoticeFacileClient,
    NoticeFacileError,
    NoticeFacileRateLimited,
)

from .conftest import MANUAL_URL, SEARCH_URL, load_fixture, mock_search


async def test_search(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """A search returns the result list and sends only the query."""
    mock_search(
        aioclient_mock, "Bosch SMV4HCX48E", "en", load_fixture("search_bosch_smv4hcx48e_en.json")
    )
    client = NoticeFacileClient(async_get_clientsession(hass), "test-agent")
    results = await client.async_search("Bosch SMV4HCX48E", "en")
    assert results[0]["id"] == 321212
    assert aioclient_mock.call_count == 1
    _method, url, _data, headers = aioclient_mock.mock_calls[0]
    assert dict(url.query) == {"q": "Bosch SMV4HCX48E", "lang": "en", "limit": "10"}
    assert headers["User-Agent"] == "test-agent"


async def test_manual(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """The manual endpoint gives the localized URL."""
    aioclient_mock.get(
        MANUAL_URL,
        params={"id": "321212", "lang": "de"},
        json=load_fixture("manual_321212_de.json"),
    )
    client = NoticeFacileClient(async_get_clientsession(hass), "test-agent")
    data = await client.async_manual(321212, "de")
    assert data["url"].startswith("https://www.notice-facile.com/de/")


async def test_rate_limited(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """HTTP 429 raises a dedicated error with the server delay."""
    aioclient_mock.get(SEARCH_URL, status=429, headers={"Retry-After": "42"})
    client = NoticeFacileClient(async_get_clientsession(hass), "test-agent")
    with pytest.raises(NoticeFacileRateLimited) as err:
        await client.async_search("x", "en")
    assert err.value.retry_after == 42


@pytest.mark.parametrize(
    ("status", "payload"),
    [(500, {}), (200, {"results": "nope"}), (200, ["not", "a", "dict"])],
)
async def test_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status: int, payload: object
) -> None:
    """Server errors and malformed answers raise NoticeFacileError."""
    aioclient_mock.get(SEARCH_URL, status=status, json=payload)
    client = NoticeFacileClient(async_get_clientsession(hass), "test-agent")
    with pytest.raises(NoticeFacileError):
        await client.async_search("x", "en")


async def test_requests_are_spaced(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Two consecutive requests are separated by the minimum interval."""
    aioclient_mock.get(SEARCH_URL, json={"results": []})
    client = NoticeFacileClient(async_get_clientsession(hass), "test-agent", min_interval=2.0)
    with patch("custom_components.notice_facile.api.asyncio.sleep") as sleep:
        await client.async_search("a", "en")
        await client.async_search("b", "en")
    assert sleep.call_count == 1
    assert 0 < sleep.call_args.args[0] <= 2.0
