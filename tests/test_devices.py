"""Tests of the "<device> manual" devices and of the dashboard card template."""

from __future__ import annotations

from pathlib import Path
import re

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
import yaml

from custom_components.notice_facile import async_remove_config_entry_device
from custom_components.notice_facile.compat import device_config_entries
from custom_components.notice_facile.const import CONF_LANGUAGE, CONF_MANUAL_DEVICES, DOMAIN
from custom_components.notice_facile.devices import find_manual_device

from .conftest import add_device, drain, load_fixture, mock_search, setup_entry

BOSCH_URL = "https://www.notice-facile.com/en/manual/321212/bosch+smv4hcx48e"
README = Path(__file__).parent.parent / "README.md"


def _manual_device(hass: HomeAssistant, device: dr.DeviceEntry) -> dr.DeviceEntry | None:
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    return find_manual_device(hass, entry.entry_id, device.id)


def _mock_bosch(aioclient_mock: AiohttpClientMocker, language: str = "en") -> None:
    mock_search(
        aioclient_mock,
        "Bosch SMV4HCX48E",
        language,
        load_fixture("search_bosch_smv4hcx48e_en.json"),
    )


async def test_manual_device_links_to_the_manual(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """A connected device with the manual page as configuration URL."""
    area = ar.async_get(hass).async_create("Kitchen")
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    dr.async_get(hass).async_update_device(device.id, area_id=area.id, name_by_user="Dishwasher")
    _mock_bosch(aioclient_mock)

    await setup_entry(hass, mock_entry)

    manual = _manual_device(hass, device)
    assert manual is not None
    assert manual.configuration_url == BOSCH_URL
    assert manual.via_device_id == device.id
    assert manual.name == "Dishwasher manual"
    assert manual.manufacturer == "Notice Facile"
    assert manual.model == "BOSCH SMV4HCX48E"
    assert manual.entry_type is dr.DeviceEntryType.SERVICE
    assert manual.area_id == area.id
    assert device_config_entries(manual) == {mock_entry.entry_id}
    # The original device is untouched and still belongs to its integration only.
    device = dr.async_get(hass).async_get(device.id)
    assert device_config_entries(device) == {other_entry.entry_id}
    assert device.configuration_url is None
    # The manual device itself is never looked up.
    assert aioclient_mock.call_count == 1


async def test_manual_device_name_is_translated(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    other_entry: MockConfigEntry,
) -> None:
    """The device name follows the language of Home Assistant."""
    hass.config.language = "fr"
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    _mock_bosch(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, title="Notice Facile", data={CONF_LANGUAGE: "en"})

    await setup_entry(hass, entry)

    assert _manual_device(hass, device).name == "Notice Bosch SMV4HCX48E"


async def test_no_manual_device_without_manual(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """Devices without a manual get no manual device."""
    device = add_device(hass, other_entry, "plug", "Shelly", "Plus 1PM")
    mock_search(aioclient_mock, "Shelly Plus 1PM", "en")

    await setup_entry(hass, mock_entry)

    assert _manual_device(hass, device) is None
    assert dr.async_entries_for_config_entry(dr.async_get(hass), mock_entry.entry_id) == []


async def test_manual_device_follows_its_device(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """Renamed, lost manual, removed device."""
    registry = dr.async_get(hass)
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    _mock_bosch(aioclient_mock)
    await setup_entry(hass, mock_entry)

    registry.async_update_device(device.id, name_by_user="Old dishwasher")
    await hass.async_block_till_done()
    assert _manual_device(hass, device).name == "Old dishwasher manual"

    # The manual is no longer found.
    mock_entry.runtime_data._set_match(device.id, None)
    await hass.async_block_till_done()
    assert _manual_device(hass, device) is None

    registry.async_remove_device(device.id)
    await hass.async_block_till_done()
    assert dr.async_entries_for_config_entry(registry, mock_entry.entry_id) == []


async def test_removed_device_removes_manual_device(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """Removing the original device removes its manual device."""
    registry = dr.async_get(hass)
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    _mock_bosch(aioclient_mock)
    await setup_entry(hass, mock_entry)
    assert _manual_device(hass, device) is not None

    registry.async_remove_device(device.id)
    await hass.async_block_till_done()
    assert _manual_device(hass, device) is None


async def test_stale_manual_devices_removed_at_startup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
) -> None:
    """A manual device left over from a removed device is cleaned up."""
    mock_entry.add_to_hass(hass)
    dr.async_get(hass).async_get_or_create(
        config_entry_id=mock_entry.entry_id,
        identifiers={(DOMAIN, "gone")},
        name="Gone manual",
    )
    assert await hass.config_entries.async_setup(mock_entry.entry_id)
    await drain(hass)
    assert dr.async_entries_for_config_entry(dr.async_get(hass), mock_entry.entry_id) == []


async def test_option_off_removes_manual_devices(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """The manual devices can be turned off in the options; the sensor stays."""
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    _mock_bosch(aioclient_mock)
    await setup_entry(hass, mock_entry)
    assert _manual_device(hass, device) is not None

    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_LANGUAGE: "en", CONF_MANUAL_DEVICES: False}
    )
    await drain(hass)

    assert _manual_device(hass, device) is None
    assert hass.states.get("sensor.bosch_smv4hcx48e_manual").attributes["url"] == BOSCH_URL
    # Lookups came from the cache.
    assert aioclient_mock.call_count == 1


async def test_remove_config_entry_device(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """A manual device can only be deleted by hand once it is stale."""
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    _mock_bosch(aioclient_mock)
    await setup_entry(hass, mock_entry)
    manual = _manual_device(hass, device)

    assert not await async_remove_config_entry_device(hass, mock_entry, manual)
    mock_entry.runtime_data.matches[device.id] = None
    assert await async_remove_config_entry_device(hass, mock_entry, manual)


def _readme_card() -> dict:
    block = re.search(r"```yaml\n(type: markdown\n.*?)```", README.read_text(), re.S)
    assert block, "Markdown card example missing from the README"
    return yaml.safe_load(block.group(1))


async def test_readme_dashboard_card(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    mock_entry: MockConfigEntry,
    other_entry: MockConfigEntry,
) -> None:
    """The Markdown card of the README lists every manual with a link."""
    assert await async_setup_component(hass, "homeassistant", {})
    dishwasher = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    dr.async_get(hass).async_update_device(dishwasher.id, name_by_user="Dishwasher")
    add_device(hass, other_entry, "era", "Sonos", "Era 100")
    add_device(hass, other_entry, "plug", "Shelly", "Plus 1PM")
    _mock_bosch(aioclient_mock)
    mock_search(aioclient_mock, "Sonos Era 100", "en", load_fixture("search_sonos_era_100_en.json"))
    mock_search(aioclient_mock, "Shelly Plus 1PM", "en")
    await setup_entry(hass, mock_entry)

    card = _readme_card()
    assert card["type"] == "markdown"
    rendered = Template(card["content"], hass).async_render(parse_result=False)
    lines = [line for line in rendered.splitlines() if line.strip()]
    assert lines == [
        f"- [Dishwasher]({BOSCH_URL}) BOSCH SMV4HCX48E",
        "- [Sonos Era 100](https://www.notice-facile.com/en/manual/624562/sonos+era+100)"
        " SONOS Era 100",
    ]
