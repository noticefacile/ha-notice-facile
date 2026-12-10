"""Optional: add the manual link to the appliances of Home Keeper.

Home Keeper (https://github.com/prestomation/ha-home-keeper) keeps a list of
documents on each appliance. When the option is on, every appliance whose
device has a manual gets one link document, "User manual (Notice Facile)",
through the public ``home_keeper.*_asset_document`` actions. Nothing is
imported from Home Keeper and nothing is needed on its side.

Our document always has the same id (``DOCUMENT_ID``) on every appliance, which
makes the sync idempotent: a document with this id is ours, any other document
belongs to the user and is never touched. Each cycle lists the appliances,
compares them with the manuals we know and makes at most one call per device:
add the link, change its URL, or remove it.

When the option is turned off, our documents (and only them) are removed. The
ids of the appliances that have one are kept in a small store, so that nothing
at all is called when the option is off and nothing was ever added.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN, SIGNAL_MANUAL_FOUND

if TYPE_CHECKING:
    from .manager import NoticeFacileManager

_LOGGER = logging.getLogger(__name__)

HK_DOMAIN = "home_keeper"
SERVICE_LIST = "list_assets"
SERVICE_ADD = "add_asset_document"
SERVICE_UPDATE = "update_asset_document"
SERVICE_REMOVE = "remove_asset_document"
# Fired by Home Keeper at its own setup and reload.
EVENT_HK_READY = f"{HK_DOMAIN}_register_companions"
EVENT_HK_ASSET_CREATED = f"{HK_DOMAIN}_asset_created"
EVENT_HK_ASSET_UPDATED = f"{HK_DOMAIN}_asset_updated"

# The id of our document on every appliance (ids are scoped to one appliance).
DOCUMENT_ID = "notice_facile_manual"
DEFAULT_DOCUMENT_NAME = "User manual (Notice Facile)"

# Lookups and Home Keeper edits come in bursts: one sync after the burst.
SYNC_COOLDOWN = 30.0

STORAGE_KEY = f"{DOMAIN}.home_keeper"
STORAGE_VERSION = 1
LOCK_KEY = f"{DOMAIN}_home_keeper_lock"


@dataclass(frozen=True, slots=True)
class DocumentCall:
    """One Home Keeper action to call."""

    service: str
    data: dict[str, Any]
    asset_id: str


def home_keeper_available(hass: HomeAssistant) -> bool:
    """Whether Home Keeper is loaded and offers the document actions."""
    return all(
        hass.services.has_service(HK_DOMAIN, service)
        for service in (SERVICE_LIST, SERVICE_ADD, SERVICE_UPDATE, SERVICE_REMOVE)
    )


def _documents(asset: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    documents = asset.get("documents")
    if not isinstance(documents, list):
        return []
    return [d for d in documents if isinstance(d, Mapping)]


def our_document(asset: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """Return the document we added to ``asset``, if any."""
    for document in _documents(asset):
        if document.get("id") == DOCUMENT_ID:
            return document
    return None


def _documents_locked(asset: Mapping[str, Any]) -> bool:
    """Whether another integration manages this appliance and owns its documents."""
    managed_by = asset.get("managed_by")
    if not isinstance(managed_by, Mapping):
        return False
    locked = managed_by.get("locked_fields")
    return isinstance(locked, list | tuple) and "documents" in locked


def _valid_assets(assets: Iterable[Any]) -> list[Mapping[str, Any]]:
    return [a for a in assets if isinstance(a, Mapping) and isinstance(a.get("id"), str)]


def assets_with_our_document(assets: Iterable[Any]) -> set[str]:
    """Ids of the appliances that carry our document."""
    return {a["id"] for a in _valid_assets(assets) if our_document(a) is not None}


def removed_by_user(assets: Iterable[Any], placed: set[str]) -> set[str]:
    """Appliances that had our document at the last sync and lost it since.

    Only the user (or another tool) removes it: we do not add it back.
    """
    valid = _valid_assets(assets)
    existing = {a["id"] for a in valid}
    return (placed & existing) - assets_with_our_document(valid)


def plan_calls(
    assets: Iterable[Any],
    manual_urls: Mapping[str, str | None],
    *,
    enabled: bool,
    name: str = DEFAULT_DOCUMENT_NAME,
    skip: set[str] | None = None,
) -> list[DocumentCall]:
    """Return the calls that bring Home Keeper in line with the known manuals.

    ``manual_urls`` maps a device id to the URL of its manual, or to None when
    the device is known to have no manual. A device that is not in it has not
    been looked up yet and is left alone. ``skip`` holds appliances where the
    user removed our document. At most one call per device and per appliance.

    - Option off: remove our document wherever it is, nothing else.
    - Option on: add the link when it is missing, change its URL when the
      manual changed, remove it when the device has no manual any more. An
      appliance that already has a link to the same URL (added by the user) is
      left as it is. Archived appliances, and appliances whose documents are
      locked by the integration that manages them, are not touched.
    """
    calls: list[DocumentCall] = []
    devices_done: set[str] = set()
    skip = skip or set()
    for asset in _valid_assets(assets):
        asset_id: str = asset["id"]
        ours = our_document(asset)
        if not enabled:
            if ours is not None:
                calls.append(
                    DocumentCall(
                        SERVICE_REMOVE, {"asset_id": asset_id, "document_id": DOCUMENT_ID}, asset_id
                    )
                )
            continue
        device_id = asset.get("device_id")
        if (
            asset_id in skip
            or asset.get("archived_at")
            or _documents_locked(asset)
            or not isinstance(device_id, str)
            or device_id not in manual_urls
            or device_id in devices_done
        ):
            continue
        url = manual_urls[device_id]
        call: DocumentCall | None = None
        if not url:
            if ours is not None:
                call = DocumentCall(
                    SERVICE_REMOVE, {"asset_id": asset_id, "document_id": DOCUMENT_ID}, asset_id
                )
        elif ours is not None:
            if str(ours.get("url") or "").strip() != url:
                call = DocumentCall(
                    SERVICE_UPDATE,
                    {"asset_id": asset_id, "document_id": DOCUMENT_ID, "changes": {"url": url}},
                    asset_id,
                )
        elif not any(
            str(d.get("url") or "").strip() == url
            for d in _documents(asset)
            if d.get("kind", "link") == "link"
        ):
            call = DocumentCall(
                SERVICE_ADD,
                {
                    "asset_id": asset_id,
                    "document": {"id": DOCUMENT_ID, "kind": "link", "name": name, "url": url},
                },
                asset_id,
            )
        if call is not None:
            calls.append(call)
            devices_done.add(device_id)
    return calls


class HomeKeeperLinks:
    """Keep one "User manual (Notice Facile)" link on each Home Keeper appliance."""

    def __init__(
        self, hass: HomeAssistant, manager: NoticeFacileManager | None, enabled: bool
    ) -> None:
        """Initialize."""
        self.hass = hass
        self.manager = manager
        self.enabled = enabled
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        # Appliances that had our document at the last sync.
        self.placed: set[str] = set()
        # Appliances where the user removed our document: never added back.
        self.dismissed: set[str] = set()
        self._name = DEFAULT_DOCUMENT_NAME
        # Shared by every instance (a reload makes a new one while the previous
        # sync may still run): two syncs at once could add the link twice.
        self._lock: asyncio.Lock = hass.data.setdefault(LOCK_KEY, asyncio.Lock())
        self._unsubs: list[CALLBACK_TYPE] = []
        self._debouncer: Debouncer | None = None
        self.stats = {"added": 0, "updated": 0, "removed": 0, "errors": 0}

    async def async_setup(self) -> None:
        """Load what we added before (no call to Home Keeper)."""
        stored = await self._store.async_load() or {}
        self.placed = set(stored.get("placed", []))
        self.dismissed = set(stored.get("dismissed", []))
        if self.enabled:
            # The document name follows the language of Home Assistant when it
            # is added; it is never renamed afterwards (the user may rename it).
            translations = await async_get_translations(
                self.hass, self.hass.config.language, "device", {DOMAIN}
            )
            self._name = translations.get(
                f"component.{DOMAIN}.device.home_keeper_document.name", DEFAULT_DOCUMENT_NAME
            )

    @property
    def active(self) -> bool:
        """Whether there is anything to do with Home Keeper."""
        return self.enabled or bool(self.placed)

    @callback
    def async_start(self) -> None:
        """Sync now and after every change (nothing when there is nothing to do)."""
        if not self.active:
            return
        self._debouncer = Debouncer(
            self.hass,
            _LOGGER,
            cooldown=SYNC_COOLDOWN,
            immediate=False,
            function=self.async_sync,
        )
        self._unsubs.append(self.hass.bus.async_listen(EVENT_HK_READY, self._async_schedule))
        if self.enabled:
            self._unsubs.append(
                async_dispatcher_connect(self.hass, SIGNAL_MANUAL_FOUND, self._async_schedule)
            )
            self._unsubs.append(
                self.hass.bus.async_listen(EVENT_HK_ASSET_CREATED, self._async_schedule)
            )
            self._unsubs.append(
                self.hass.bus.async_listen(EVENT_HK_ASSET_UPDATED, self._async_asset_updated)
            )
        self._async_schedule()

    async def async_unload(self) -> None:
        """Stop following the changes."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._debouncer is not None:
            self._debouncer.async_shutdown()
            self._debouncer = None

    @callback
    def _async_schedule(self, *_args: Any) -> None:
        if self._debouncer is not None:
            self._debouncer.async_schedule_call()

    @callback
    def _async_asset_updated(self, event: Event) -> None:
        # A change of documents only (ours included) needs no sync: this is
        # what stops a loop. A new device on the appliance does.
        changed = event.data.get("changed_fields")
        if isinstance(changed, list) and set(changed) <= {"documents"}:
            return
        self._async_schedule()

    def _manual_urls(self) -> dict[str, str | None]:
        if self.manager is None:
            return {}
        return {
            device_id: (match.url or None) if match else None
            for device_id, match in self.manager.matches.items()
        }

    async def async_sync(self) -> None:
        """One sync cycle. Errors are logged, never raised."""
        if not self.active or not home_keeper_available(self.hass):
            return
        async with self._lock:
            try:
                response = await self.hass.services.async_call(
                    HK_DOMAIN, SERVICE_LIST, {}, blocking=True, return_response=True
                )
            except Exception as err:  # never break the integration
                self.stats["errors"] += 1
                _LOGGER.warning("Could not list the Home Keeper appliances: %s", err)
                return
            assets = (response or {}).get("assets")
            if not isinstance(assets, list):
                _LOGGER.warning("Unexpected answer from home_keeper.list_assets")
                return

            before = (set(self.placed), set(self.dismissed))
            if self.enabled:
                self.dismissed |= removed_by_user(assets, self.placed)
            else:
                # Turning the option off is a fresh start.
                self.dismissed.clear()
            placed = assets_with_our_document(assets)
            calls = plan_calls(
                assets,
                self._manual_urls(),
                enabled=self.enabled,
                name=self._name,
                skip=self.dismissed,
            )
            for call in calls:
                if await self._async_call(call):
                    if call.service == SERVICE_ADD:
                        placed.add(call.asset_id)
                    elif call.service == SERVICE_REMOVE:
                        placed.discard(call.asset_id)
            # Forget the appliances deleted from Home Keeper.
            self.dismissed &= {a["id"] for a in _valid_assets(assets)}
            self.placed = placed
            if (self.placed, self.dismissed) != before:
                await self._store.async_save(
                    {"placed": sorted(self.placed), "dismissed": sorted(self.dismissed)}
                )

    async def _async_call(self, call: DocumentCall) -> bool:
        try:
            await self.hass.services.async_call(HK_DOMAIN, call.service, call.data, blocking=True)
        except Exception as err:  # never break the integration
            self.stats["errors"] += 1
            _LOGGER.warning(
                "Home Keeper: %s failed for appliance %s: %s", call.service, call.asset_id, err
            )
            return False
        key = {SERVICE_ADD: "added", SERVICE_UPDATE: "updated", SERVICE_REMOVE: "removed"}
        self.stats[key[call.service]] += 1
        return True

    async def async_remove_store(self) -> None:
        """Delete the store (integration removed)."""
        await self._store.async_remove()

    def as_diagnostics(self) -> dict[str, Any]:
        """Counts only, no ids."""
        return {
            "enabled": self.enabled,
            "available": home_keeper_available(self.hass),
            "appliances_with_link": len(self.placed),
            "links_removed_by_user": len(self.dismissed),
            "stats": dict(self.stats),
        }


async def async_remove_our_documents(hass: HomeAssistant) -> None:
    """Remove our documents from Home Keeper (the integration is being removed)."""
    links = HomeKeeperLinks(hass, None, enabled=False)
    await links.async_setup()
    if links.placed:
        await links.async_sync()
    if not links.placed:
        await links.async_remove_store()
