"""Tests of the optional links in Home Keeper, against a fake Home Keeper."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
import uuid

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.notice_facile.const import (
    CONF_HOME_KEEPER,
    CONF_LANGUAGE,
    CONF_MANUAL_DEVICES,
    DOMAIN,
)
from custom_components.notice_facile.home_keeper import (
    DEFAULT_DOCUMENT_NAME,
    DOCUMENT_ID,
    SERVICE_ADD,
    SERVICE_REMOVE,
    SERVICE_UPDATE,
    SYNC_COOLDOWN,
    plan_calls,
    removed_by_user,
)

from .conftest import add_device, load_fixture, mock_search, setup_entry

BOSCH_URL = "https://www.notice-facile.com/en/manual/321212/bosch+smv4hcx48e"
OTHER_URL = "https://www.notice-facile.com/en/manual/1/other"
USER_DOC = {"id": "user-1", "kind": "link", "name": "Warranty", "url": "https://example.com/w"}


# ---------------------------------------------------------------- pure logic


def _asset(asset_id: str, device_id: str | None, *documents: dict, **extra: Any) -> dict:
    return {"id": asset_id, "device_id": device_id, "documents": list(documents), **extra}


def _ours(url: str) -> dict:
    return {"id": DOCUMENT_ID, "kind": "link", "name": DEFAULT_DOCUMENT_NAME, "url": url}


def test_plan_adds_missing_link() -> None:
    """A device with a manual and no link gets one, with our fixed id."""
    calls = plan_calls([_asset("a1", "d1", USER_DOC)], {"d1": BOSCH_URL}, enabled=True)
    assert len(calls) == 1
    assert calls[0].service == SERVICE_ADD
    assert calls[0].data == {
        "asset_id": "a1",
        "document": {
            "id": DOCUMENT_ID,
            "kind": "link",
            "name": DEFAULT_DOCUMENT_NAME,
            "url": BOSCH_URL,
        },
    }


def test_plan_is_idempotent() -> None:
    """Nothing to do when our link is there with the right URL."""
    assets = [_asset("a1", "d1", USER_DOC, _ours(BOSCH_URL))]
    assert plan_calls(assets, {"d1": BOSCH_URL}, enabled=True) == []


def test_plan_updates_changed_url() -> None:
    """A new manual URL updates our link, never adds a second one."""
    calls = plan_calls([_asset("a1", "d1", _ours(OTHER_URL))], {"d1": BOSCH_URL}, enabled=True)
    assert [(c.service, c.data) for c in calls] == [
        (
            SERVICE_UPDATE,
            {"asset_id": "a1", "document_id": DOCUMENT_ID, "changes": {"url": BOSCH_URL}},
        )
    ]


def test_plan_removes_link_when_manual_is_gone() -> None:
    """Our link goes when the device is known to have no manual any more."""
    calls = plan_calls([_asset("a1", "d1", USER_DOC, _ours(BOSCH_URL))], {"d1": None}, enabled=True)
    assert [(c.service, c.data) for c in calls] == [
        (SERVICE_REMOVE, {"asset_id": "a1", "document_id": DOCUMENT_ID})
    ]
    # Nothing at all without our link.
    assert plan_calls([_asset("a1", "d1", USER_DOC)], {"d1": None}, enabled=True) == []


@pytest.mark.parametrize(
    "asset",
    [
        _asset("a1", "unknown"),  # not looked up yet
        _asset("a1", None),  # virtual appliance not provisioned yet
        _asset("a1", "d1", archived_at="2026-12-01T00:00:00+00:00"),
        _asset("a1", "d1", managed_by={"integration": "x", "locked_fields": ["documents"]}),
        _asset("a1", "d1", {**USER_DOC, "url": BOSCH_URL}),  # the user linked it already
    ],
)
def test_plan_leaves_asset_alone(asset: dict) -> None:
    """Appliances that must not be touched."""
    assert plan_calls([asset], {"d1": BOSCH_URL}, enabled=True) == []


def test_plan_skips_dismissed_and_odd_entries() -> None:
    """Dismissed appliances and malformed entries are ignored."""
    assets = [_asset("a1", "d1"), "junk", {"no": "id"}, {"id": "a2", "documents": "junk"}]
    assert plan_calls(assets, {"d1": BOSCH_URL}, enabled=True, skip={"a1"}) == []


def test_plan_one_call_per_device() -> None:
    """Two appliances on the same device: a single call per cycle."""
    assets = [_asset("a1", "d1"), _asset("a2", "d1")]
    calls = plan_calls(assets, {"d1": BOSCH_URL}, enabled=True)
    assert [c.asset_id for c in calls] == ["a1"]


def test_plan_off_removes_only_ours() -> None:
    """Option off: our documents are removed, the user's are never touched."""
    assets = [
        _asset("a1", "d1", USER_DOC, _ours(BOSCH_URL)),
        _asset("a2", "d2", USER_DOC),
        _asset("a3", None, _ours(OTHER_URL)),
    ]
    calls = plan_calls(assets, {"d1": BOSCH_URL, "d2": OTHER_URL}, enabled=False)
    assert [(c.service, c.data) for c in calls] == [
        (SERVICE_REMOVE, {"asset_id": "a1", "document_id": DOCUMENT_ID}),
        (SERVICE_REMOVE, {"asset_id": "a3", "document_id": DOCUMENT_ID}),
    ]


def test_removed_by_user() -> None:
    """Our link missing from an existing appliance means the user removed it."""
    assets = [_asset("a1", "d1"), _asset("a2", "d2", _ours(BOSCH_URL))]
    assert removed_by_user(assets, {"a1", "a2", "deleted"}) == {"a1"}


# ---------------------------------------------------------- fake Home Keeper


class FakeHomeKeeper:
    """The document actions of Home Keeper, with its id rules (assets.py)."""

    def __init__(self, hass: HomeAssistant, assets: list[dict]) -> None:
        self.hass = hass
        self.assets = {a["id"]: a for a in assets}
        self.calls: list[tuple[str, dict]] = []
        self.fail: set[str] = set()
        for service, handler, response in (
            ("list_assets", self._list, SupportsResponse.ONLY),
            ("add_asset_document", self._add, SupportsResponse.NONE),
            ("update_asset_document", self._update, SupportsResponse.NONE),
            ("remove_asset_document", self._remove, SupportsResponse.NONE),
        ):
            hass.services.async_register(
                "home_keeper", service, handler, supports_response=response
            )

    def _record(self, call: ServiceCall) -> None:
        self.calls.append((call.service, dict(call.data)))
        if call.service in self.fail:
            raise HomeAssistantError("boom")

    async def _list(self, call: ServiceCall) -> dict[str, Any]:
        self._record(call)
        return {"assets": [dict(a, documents=list(a["documents"])) for a in self.assets.values()]}

    def _documents_changed(self, asset_id: str) -> None:
        self.hass.bus.async_fire(
            "home_keeper_asset_updated",
            {"asset_id": asset_id, "changed_fields": ["documents"]},
        )

    async def _add(self, call: ServiceCall) -> None:
        self._record(call)
        asset = self.assets[call.data["asset_id"]]
        document = dict(call.data["document"])
        # Like assets.append_document: a taken id gets a new uuid.
        if not document.get("id") or document["id"] in {d["id"] for d in asset["documents"]}:
            document["id"] = str(uuid.uuid4())
        asset["documents"].append(document)
        self._documents_changed(asset["id"])

    async def _update(self, call: ServiceCall) -> None:
        self._record(call)
        asset = self.assets[call.data["asset_id"]]
        document = next(d for d in asset["documents"] if d["id"] == call.data["document_id"])
        document.update(call.data["changes"])
        self._documents_changed(asset["id"])

    async def _remove(self, call: ServiceCall) -> None:
        self._record(call)
        asset = self.assets[call.data["asset_id"]]
        before = len(asset["documents"])
        asset["documents"] = [d for d in asset["documents"] if d["id"] != call.data["document_id"]]
        if len(asset["documents"]) == before:
            raise HomeAssistantError("document_not_found")
        self._documents_changed(asset["id"])

    def writes(self) -> list[str]:
        return [service for service, _ in self.calls if service != "list_assets"]

    def ours(self, asset_id: str) -> list[dict]:
        return [d for d in self.assets[asset_id]["documents"] if d["id"] == DOCUMENT_ID]


def _entry(home_keeper: bool) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Notice Facile",
        data={CONF_LANGUAGE: "en"},
        options={CONF_LANGUAGE: "en", CONF_MANUAL_DEVICES: False, CONF_HOME_KEEPER: home_keeper},
    )


async def _setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    other_entry: MockConfigEntry,
    home_keeper: bool,
    *documents: dict,
) -> tuple[MockConfigEntry, FakeHomeKeeper]:
    device = add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    mock_search(
        aioclient_mock, "Bosch SMV4HCX48E", "en", load_fixture("search_bosch_smv4hcx48e_en.json")
    )
    fake = FakeHomeKeeper(
        hass,
        [
            _asset("a1", device.id, *documents),
            _asset("a2", "device-without-brand"),
        ],
    )
    entry = _entry(home_keeper)
    await setup_entry(hass, entry)
    return entry, fake


async def _sync(entry: MockConfigEntry) -> None:
    await entry.runtime_data.home_keeper.async_sync()


async def _unload(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_link_added_once(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, other_entry: MockConfigEntry
) -> None:
    """One link, no duplicate after more syncs and a reload."""
    entry, fake = await _setup(hass, aioclient_mock, other_entry, True, USER_DOC)

    # The sync runs on its own, after the cool-down.
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=SYNC_COOLDOWN + 1))
    await hass.async_block_till_done()
    assert fake.writes() == [SERVICE_ADD]
    assert fake.ours("a1") == [
        {"id": DOCUMENT_ID, "kind": "link", "name": DEFAULT_DOCUMENT_NAME, "url": BOSCH_URL}
    ]
    assert fake.assets["a1"]["documents"][0] == USER_DOC
    assert fake.assets["a2"]["documents"] == []

    await _sync(entry)
    await _sync(entry)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await _sync(entry)
    assert fake.writes() == [SERVICE_ADD]
    assert len(fake.assets["a1"]["documents"]) == 2
    assert entry.runtime_data.home_keeper.as_diagnostics()["appliances_with_link"] == 1
    await _unload(hass, entry)


async def test_url_change_updates_link(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, other_entry: MockConfigEntry
) -> None:
    """A link with an old URL is updated in place."""
    entry, fake = await _setup(hass, aioclient_mock, other_entry, True, USER_DOC, _ours(OTHER_URL))
    await _sync(entry)
    assert fake.writes() == [SERVICE_UPDATE]
    assert fake.ours("a1")[0]["url"] == BOSCH_URL
    assert fake.assets["a1"]["documents"][0] == USER_DOC

    # A manual that is no longer found: our link goes, the user's stays.
    device_id = fake.assets["a1"]["device_id"]
    entry.runtime_data.matches[device_id] = None
    await _sync(entry)
    assert fake.writes() == [SERVICE_UPDATE, SERVICE_REMOVE]
    assert fake.assets["a1"]["documents"] == [USER_DOC]
    await _unload(hass, entry)


async def test_link_removed_by_user_is_not_added_back(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, other_entry: MockConfigEntry
) -> None:
    """The user's choice wins."""
    entry, fake = await _setup(hass, aioclient_mock, other_entry, True)
    await _sync(entry)
    fake.assets["a1"]["documents"] = []
    await _sync(entry)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await _sync(entry)
    assert fake.writes() == [SERVICE_ADD]
    assert entry.runtime_data.home_keeper.as_diagnostics()["links_removed_by_user"] == 1
    await _unload(hass, entry)


async def test_option_off_removes_only_ours(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, other_entry: MockConfigEntry
) -> None:
    """Turning the option off removes our link and nothing else."""
    entry, fake = await _setup(hass, aioclient_mock, other_entry, True, USER_DOC)
    await _sync(entry)
    assert fake.ours("a1")

    hass.config_entries.async_update_entry(
        entry, options={**entry.options, CONF_HOME_KEEPER: False}
    )
    await hass.async_block_till_done()
    await _sync(entry)
    assert fake.writes() == [SERVICE_ADD, SERVICE_REMOVE]
    assert fake.assets["a1"]["documents"] == [USER_DOC]

    # Nothing left to remove: no more calls, not even a listing.
    fake.calls.clear()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await _sync(entry)
    assert fake.calls == []
    await _unload(hass, entry)


async def test_option_off_makes_no_call(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, other_entry: MockConfigEntry
) -> None:
    """Off by default: Home Keeper is never called."""
    entry, fake = await _setup(hass, aioclient_mock, other_entry, False, USER_DOC)
    await _sync(entry)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=SYNC_COOLDOWN + 1))
    await hass.async_block_till_done()
    assert fake.calls == []
    await _unload(hass, entry)


async def test_errors_are_logged_not_raised(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    other_entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A failing Home Keeper never breaks the integration."""
    entry, fake = await _setup(hass, aioclient_mock, other_entry, True)
    fake.fail = {"add_asset_document"}
    await _sync(entry)
    assert "add_asset_document failed for appliance a1" in caplog.text
    assert fake.ours("a1") == []

    fake.fail = {"list_assets"}
    await _sync(entry)
    assert "Could not list the Home Keeper appliances" in caplog.text

    # It works again on the next cycle.
    fake.fail = set()
    await _sync(entry)
    assert len(fake.ours("a1")) == 1
    assert entry.runtime_data.home_keeper.stats["errors"] == 2
    await _unload(hass, entry)


async def test_without_home_keeper(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, other_entry: MockConfigEntry
) -> None:
    """Option on but Home Keeper not installed: nothing happens."""
    add_device(hass, other_entry, "dw", "Bosch", "SMV4HCX48E")
    mock_search(
        aioclient_mock, "Bosch SMV4HCX48E", "en", load_fixture("search_bosch_smv4hcx48e_en.json")
    )
    entry = _entry(True)
    await setup_entry(hass, entry)
    await _sync(entry)
    assert entry.runtime_data.home_keeper.as_diagnostics()["available"] is False
    await _unload(hass, entry)


async def test_document_name_is_translated(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, other_entry: MockConfigEntry
) -> None:
    """The link takes the name in the language of Home Assistant."""
    hass.config.language = "fr"
    entry, fake = await _setup(hass, aioclient_mock, other_entry, True)
    await _sync(entry)
    assert fake.ours("a1")[0]["name"] == "Mode d'emploi (Notice Facile)"
    await _unload(hass, entry)


async def test_removing_the_integration_removes_our_links(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, other_entry: MockConfigEntry
) -> None:
    """Removing Notice Facile removes our links only."""
    entry, fake = await _setup(hass, aioclient_mock, other_entry, True, USER_DOC)
    await _sync(entry)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert fake.assets["a1"]["documents"] == [USER_DOC]


async def test_options_flow_shows_option_only_with_home_keeper(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, other_entry: MockConfigEntry
) -> None:
    """The option is offered only when Home Keeper is loaded, off by default."""
    entry = MockConfigEntry(domain=DOMAIN, title="Notice Facile", data={CONF_LANGUAGE: "en"})
    await setup_entry(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert CONF_HOME_KEEPER not in result["data_schema"].schema
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_LANGUAGE: "en", CONF_MANUAL_DEVICES: True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_HOME_KEEPER] is False
    await hass.async_block_till_done()

    FakeHomeKeeper(hass, [])
    result = await hass.config_entries.options.async_init(entry.entry_id)
    key = next(k for k in result["data_schema"].schema if k == CONF_HOME_KEEPER)
    assert key.default() is False
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_LANGUAGE: "en", CONF_MANUAL_DEVICES: True, CONF_HOME_KEEPER: True},
    )
    assert result["data"][CONF_HOME_KEEPER] is True
    await hass.async_block_till_done()
    assert entry.runtime_data.home_keeper.enabled is True
    await _unload(hass, entry)
