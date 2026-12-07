"""Shared fixtures for the Notice Facile tests."""

from __future__ import annotations

from collections.abc import Generator
import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notice_facile.const import API_BASE_URL, CONF_LANGUAGE, DOMAIN

FIXTURES = Path(__file__).parent / "fixtures"
SEARCH_URL = f"{API_BASE_URL}/search.php"
MANUAL_URL = f"{API_BASE_URL}/manual.php"
EMPTY_SEARCH = {"query": "", "lang": "en", "match": "exact", "count": 0, "results": []}


def load_fixture(name: str) -> dict[str, Any]:
    """Load a JSON fixture (real answers recorded from the public API)."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable custom integrations in every test."""


@pytest.fixture(autouse=True)
def no_request_spacing() -> Generator[None]:
    """Do not wait between requests in tests."""
    with patch("custom_components.notice_facile.api.MIN_REQUEST_INTERVAL", 0):
        yield


def mock_search(
    aioclient_mock: AiohttpClientMocker,
    query: str,
    language: str,
    payload: dict[str, Any] | None = None,
    status: int = 200,
) -> None:
    """Register a mocked search.php answer."""
    aioclient_mock.get(
        SEARCH_URL,
        params={"q": query, "lang": language, "limit": "10"},
        json=payload if payload is not None else EMPTY_SEARCH,
        status=status,
    )


def mock_manual(
    aioclient_mock: AiohttpClientMocker, manual_id: int, language: str, payload: dict
) -> None:
    """Register a mocked manual.php answer."""
    aioclient_mock.get(MANUAL_URL, params={"id": str(manual_id), "lang": language}, json=payload)


@pytest.fixture
def mock_entry() -> MockConfigEntry:
    """A Notice Facile config entry in English."""
    return MockConfigEntry(domain=DOMAIN, title="Notice Facile", data={CONF_LANGUAGE: "en"})


@pytest.fixture
def other_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Config entry of another integration that owns the devices."""
    entry = MockConfigEntry(domain="other_integration", title="Other")
    entry.add_to_hass(hass)
    return entry


def add_device(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    identifier: str,
    manufacturer: str | None,
    model: str | None,
    **kwargs: Any,
) -> dr.DeviceEntry:
    """Create a device owned by another integration."""
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("other_integration", identifier)},
        manufacturer=manufacturer,
        model=model,
        name=f"{manufacturer} {model}",
        **kwargs,
    )


async def setup_entry(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up the integration and wait for the background lookups."""
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await drain(hass)


async def drain(hass: HomeAssistant) -> None:
    """Wait for the background lookups (the worker stops when idle)."""
    await hass.async_block_till_done(wait_background_tasks=True)
