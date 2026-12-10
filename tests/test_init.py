"""Tests of the integration setup, sensors and cache."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EntityCategory
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notice_facile.compat import device_config_entries
from custom_components.notice_facile.const import CONF_LANGUAGE, DOMAIN

from .conftest import (
    SEARCH_URL,
    add_device,
    drain,
    load_fixture,
    mock_manual,
    mock_search,
    setup_entry,
)


def _manual_entity_id(hass: HomeAssistant, device: dr.DeviceEntry) -> str | None:
    return er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{device.id}_manual")


async def test_manual_sensor_attached_to_device(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """A device with a known manual gets a diagnostic Manual sensor."""
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    mock_search(
        aioclient_mock, "Bosch SMV4HCX48E", "en", load_fixture("search_bosch_smv4hcx48e_en.json")
    )

    await setup_entry(hass, mock_entry)

    assert mock_entry.state is ConfigEntryState.LOADED
    entity_id = _manual_entity_id(hass, device)
    assert entity_id is not None
    entity = er.async_get(hass).async_get(entity_id)
    assert entity.device_id == device.id
    assert entity.entity_category is EntityCategory.DIAGNOSTIC

    state = hass.states.get(entity_id)
    assert state.state == "BOSCH SMV4HCX48E"
    assert (
        state.attributes["url"] == "https://www.notice-facile.com/en/manual/321212/bosch+smv4hcx48e"
    )
    assert state.attributes["manual_id"] == 321212
    assert state.attributes["match"] == "exact"
    assert state.attributes["attribution"] == "Manuals provided by notice-facile.com"

    # The device still belongs only to its own integration.
    device = dr.async_get(hass).async_get(device.id)
    assert device_config_entries(device) == {other_entry.entry_id}
    # One request for one device.
    assert aioclient_mock.call_count == 1


async def test_no_sensor_without_reliable_match(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """Approximate results never produce a wrong manual."""
    device = add_device(hass, other_entry, "hue", "Signify Netherlands B.V.", "Hue color lamp")
    mock_search(
        aioclient_mock,
        "Philips Hue color lamp",
        "en",
        load_fixture("search_philips_hue_color_lamp_en.json"),
    )

    await setup_entry(hass, mock_entry)

    assert _manual_entity_id(hass, device) is None
    assert aioclient_mock.call_count == 1


async def test_devices_without_brand_or_model_are_skipped(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """No request for devices without usable brand/model, services, software."""
    add_device(hass, other_entry, "a", None, None)
    add_device(hass, other_entry, "b", "Unknown", "Unknown")
    add_device(hass, other_entry, "c", "Bosch", None)
    add_device(hass, other_entry, "d", "ESPHome", "esp32dev")
    add_device(hass, other_entry, "e", "Bosch", "SMV4HCX48E", entry_type=dr.DeviceEntryType.SERVICE)

    await setup_entry(hass, mock_entry)

    assert aioclient_mock.call_count == 0


async def test_same_model_is_looked_up_once(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """Ten identical plugs cost a single request."""
    devices = [
        add_device(hass, other_entry, f"plug{i}", "Shelly", "Shelly Plus 1PM") for i in range(10)
    ]
    mock_search(
        aioclient_mock, "Shelly Plus 1PM", "en", load_fixture("search_shelly_plus_1pm_en.json")
    )

    await setup_entry(hass, mock_entry)

    assert aioclient_mock.call_count == 1
    assert all(_manual_entity_id(hass, d) for d in devices)


async def test_language_fallback_and_localized_url(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    other_entry: MockConfigEntry,
) -> None:
    """No Polish document: English search, then the Polish page URL."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_LANGUAGE: "pl"})
    device = add_device(hass, other_entry, "plug", "Shelly", "Shelly Plus 1PM")
    mock_search(
        aioclient_mock,
        "Shelly Plus 1PM",
        "pl",
        load_fixture("search_shelly_plus_1pm_pl_empty.json"),
    )
    mock_search(
        aioclient_mock, "Shelly Plus 1PM", "en", load_fixture("search_shelly_plus_1pm_en.json")
    )
    mock_manual(aioclient_mock, 1737688, "pl", load_fixture("manual_1737688_pl.json"))

    await setup_entry(hass, entry)

    state = hass.states.get(_manual_entity_id(hass, device))
    assert (
        state.attributes["url"]
        == "https://www.notice-facile.com/pl/instrukcja/1737688/shelly+plus+1pm"
    )
    assert state.attributes["language"] == "pl"
    # Category of the English result is kept (the Polish one is not translated).
    assert state.attributes["category"] == "Water pump"
    assert aioclient_mock.call_count == 3


async def test_cache_survives_restart_and_expires(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Results are cached 30 days: no request on reload, a new one after."""
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    mock_search(
        aioclient_mock, "Bosch SMV4HCX48E", "en", load_fixture("search_bosch_smv4hcx48e_en.json")
    )
    await setup_entry(hass, mock_entry)
    assert aioclient_mock.call_count == 1

    assert await hass.config_entries.async_reload(mock_entry.entry_id)
    await drain(hass)
    assert aioclient_mock.call_count == 1
    assert hass.states.get(_manual_entity_id(hass, device)).state == "BOSCH SMV4HCX48E"

    freezer.tick(timedelta(days=29))
    async_fire_time_changed(hass)
    await drain(hass)
    assert aioclient_mock.call_count == 1

    freezer.tick(timedelta(days=2))
    async_fire_time_changed(hass)
    await drain(hass)
    assert aioclient_mock.call_count == 2


async def test_new_and_removed_devices(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """Devices added later get a sensor; removed devices lose it."""
    mock_search(aioclient_mock, "Sonos Era 100", "en", load_fixture("search_sonos_era_100_en.json"))
    await setup_entry(hass, mock_entry)
    assert aioclient_mock.call_count == 0

    device = add_device(hass, other_entry, "era", "Sonos", "Era 100")
    await drain(hass)
    entity_id = _manual_entity_id(hass, device)
    assert entity_id is not None
    assert hass.states.get(entity_id).attributes["manual_id"] == 624562

    dr.async_get(hass).async_remove_device(device.id)
    await hass.async_block_till_done()
    assert _manual_entity_id(hass, device) is None


async def test_rate_limit_pauses_and_retries(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """A 429 answer pauses the lookups for the requested delay, then retries."""
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    aioclient_mock.get(SEARCH_URL, status=429, headers={"Retry-After": "30"})
    pauses: list[float] = []

    async def _fake_pause(seconds: float) -> None:
        pauses.append(seconds)
        aioclient_mock.clear_requests()
        mock_search(
            aioclient_mock,
            "Bosch SMV4HCX48E",
            "en",
            load_fixture("search_bosch_smv4hcx48e_en.json"),
        )

    with patch("custom_components.notice_facile.manager._pause", _fake_pause):
        await setup_entry(hass, mock_entry)

    assert pauses == [30]
    assert _manual_entity_id(hass, device) is not None


async def test_unload(hass: HomeAssistant, mock_entry: MockConfigEntry) -> None:
    """The entry unloads cleanly."""
    await setup_entry(hass, mock_entry)
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.NOT_LOADED


async def test_reload_after_startup_logs_no_error(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Set up before Home Assistant started, then reloaded: no listener error.

    Seen in a real instance: every option change after a restart logged
    "Unable to remove unknown job listener" for the startup listener.
    """
    hass.set_state(CoreState.not_running)
    await setup_entry(hass, mock_entry)
    hass.set_state(CoreState.running)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await drain(hass)
    assert mock_entry.runtime_data._started

    assert await hass.config_entries.async_reload(mock_entry.entry_id)
    await drain(hass)
    assert mock_entry.state is ConfigEntryState.LOADED
    assert "Unable to remove unknown job listener" not in caplog.text


async def test_removing_the_integration_removes_the_cache(
    hass: HomeAssistant, hass_storage: dict, mock_entry: MockConfigEntry
) -> None:
    """Nothing of ours is left in .storage once the integration is removed."""
    await setup_entry(hass, mock_entry)
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    assert "notice_facile.cache" in hass_storage
    assert await hass.config_entries.async_remove(mock_entry.entry_id)
    await hass.async_block_till_done()
    assert "notice_facile.cache" not in hass_storage


async def test_old_cache_entries_are_purged(
    hass: HomeAssistant,
    hass_storage: dict,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """Entries older than 90 days are forgotten at startup."""
    hass_storage["notice_facile.cache"] = {
        "version": 1,
        "key": "notice_facile.cache",
        "data": {
            "entries": {
                "en|old|x": {
                    "status": "not_found",
                    "match": None,
                    "checked": "2020-01-01T00:00:00+00:00",
                },
                "en|bad|x": {"status": "found", "match": None},
            }
        },
    }
    await setup_entry(hass, mock_entry)
    assert mock_entry.runtime_data.cache_summary() == {}


async def test_orphan_sensors_removed_at_startup(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_entry: MockConfigEntry
) -> None:
    """A sensor whose device was removed while Notice Facile was stopped is removed."""
    mock_entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    orphan = ent_reg.async_get_or_create(
        "sensor", DOMAIN, "gone_manual", config_entry=mock_entry, suggested_object_id="gone"
    )
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await drain(hass)
    assert ent_reg.async_get(orphan.entity_id) is None
