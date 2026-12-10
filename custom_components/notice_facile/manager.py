"""Find and cache the manual of every device known to Home Assistant."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import NoticeFacileClient, NoticeFacileError, NoticeFacileRateLimited
from .compat import all_devices, device_config_entries
from .const import (
    CACHE_PURGE_AFTER,
    CACHE_TTL_ERROR,
    CACHE_TTL_FOUND,
    CACHE_TTL_NOT_FOUND,
    DOMAIN,
    FALLBACK_LANGUAGE,
    REFRESH_INTERVAL,
    SIGNAL_MANUAL_FOUND,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .matching import Match, _compact, model_candidates, normalize_brand, pick_best

if TYPE_CHECKING:
    from .home_keeper import HomeKeeperLinks

_LOGGER = logging.getLogger(__name__)

STATUS_FOUND = "found"
STATUS_NOT_FOUND = "not_found"
STATUS_ERROR = "error"


async def _pause(seconds: float) -> None:
    """Wait after a rate limit answer (patched in tests)."""
    await asyncio.sleep(seconds)


def cache_key(language: str, brand: str, candidates: list[str]) -> str:
    """Key shared by every device with the same brand and model."""
    return "|".join([language, _compact(brand), *(_compact(c) for c in candidates)])


class ManualFinder:
    """Search logic: strict matching, language fallback, URL localisation."""

    def __init__(self, client: NoticeFacileClient) -> None:
        """Initialize the finder."""
        self.client = client

    async def async_find(self, brand: str, candidates: list[str], language: str) -> Match | None:
        """Return the manual for ``brand`` + one of the model candidates.

        One request per model candidate in the chosen language; if nothing
        matches exactly, the same in English, then one request to get the page
        URL in the chosen language. Most devices need a single request.
        """
        languages = [language]
        if language != FALLBACK_LANGUAGE:
            languages.append(FALLBACK_LANGUAGE)
        best: Match | None = None
        best_language = language
        for search_language in languages:
            for model in candidates:
                results = await self.client.async_search(
                    f"{brand} {model}", search_language, limit=10
                )
                match = pick_best(brand, model, results, language)
                if match and (best is None or match.score > best.score):
                    best, best_language = match, search_language
                if best and best.score >= 90:
                    break
            # A close match in the chosen language is kept unless the
            # fallback language has a strictly better (exact) one.
            if best and best.score >= 90:
                break
        if best and best_language != language:
            best = await self._async_localize(best, language)
        return best

    async def _async_localize(self, match: Match, language: str) -> Match:
        """Return the same manual with its page URL in ``language``."""
        try:
            details = await self.client.async_manual(match.manual_id, language)
        except NoticeFacileRateLimited:
            raise
        except NoticeFacileError as err:
            _LOGGER.debug("Keeping the fallback URL for %s: %s", match.manual_id, err)
            return match
        data = match.as_dict()
        data["url"] = details.get("url") or match.url
        return Match.from_dict(data)


class NoticeFacileManager:
    """Keep one manual per device, with a persistent 30-day cache."""

    def __init__(
        self,
        hass: HomeAssistant,
        client: NoticeFacileClient,
        language: str,
        entry_id: str,
    ) -> None:
        """Initialize the manager."""
        self.hass = hass
        self.language = language
        self.entry_id = entry_id
        self.finder = ManualFinder(client)
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._cache: dict[str, dict[str, Any]] = {}
        # device_id -> manual (None when the device has no known manual)
        self.matches: dict[str, Match | None] = {}
        # Ordered set of device ids waiting for a lookup.
        self._queue: dict[str, None] = {}
        self._started = False
        self._worker: asyncio.Task[None] | None = None
        # Set before the task is created: Home Assistant starts tasks eagerly.
        self._worker_running = False
        self._unsubs: list[CALLBACK_TYPE] = []
        self.stats = {"requests_saved_by_cache": 0, "lookups": 0, "errors": 0}
        # Optional links in Home Keeper (set up next to the manager).
        self.home_keeper: HomeKeeperLinks | None = None

    # ------------------------------------------------------------------ setup

    async def async_setup(self) -> None:
        """Load the cache and attach known manuals without any network call."""
        stored = await self._store.async_load()
        self._cache = (stored or {}).get("entries", {})
        # Forget entries nobody refreshed for a long time (removed devices,
        # previous language).
        horizon = dt_util.utcnow() - CACHE_PURGE_AFTER
        for key in [
            key
            for key, entry in self._cache.items()
            if (checked := dt_util.parse_datetime(entry.get("checked", ""))) is None
            or checked < horizon
        ]:
            del self._cache[key]
        for device in all_devices(dr.async_get(self.hass)):
            self._async_consider(device, from_startup=True)

    @callback
    def async_start(self) -> None:
        """Start background lookups and registry listeners."""
        self._started = True
        self._async_kick()
        self._unsubs.append(
            self.hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, self._async_device_event)
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._async_periodic_refresh, REFRESH_INTERVAL)
        )

    async def async_shutdown(self) -> None:
        """Stop background work and persist the cache."""
        self._started = False
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._worker and not self._worker.done():
            self._worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker
            self._worker = None
        await self._store.async_save(self._data_to_save())

    # ------------------------------------------------------------- devices

    @staticmethod
    def device_query(device: dr.DeviceEntry) -> tuple[str, list[str]] | None:
        """Return (brand, model candidates) for a device, or None to skip it."""
        if device.entry_type is dr.DeviceEntryType.SERVICE:
            return None
        brand = normalize_brand(device.manufacturer)
        if not brand:
            return None
        candidates = model_candidates(
            device.manufacturer, device.model, getattr(device, "model_id", None)
        )
        if not candidates:
            return None
        return brand, candidates

    @callback
    def _async_consider(self, device: dr.DeviceEntry, from_startup: bool = False) -> None:
        """Use a fresh cache entry for a device, or queue a lookup."""
        if device.disabled or device_config_entries(device) == {self.entry_id}:
            return
        query = self.device_query(device)
        if query is None:
            return
        key = cache_key(self.language, *query)
        entry = self._cache.get(key)
        if entry and not self._expired(entry):
            if entry.get("match"):
                self._set_match(device.id, Match.from_dict(entry["match"]))
            if from_startup:
                self.stats["requests_saved_by_cache"] += 1
            return
        if entry and entry.get("match"):
            # Keep showing the previous manual while it is being refreshed.
            self._set_match(device.id, Match.from_dict(entry["match"]))
        self._enqueue(device.id)

    @callback
    def _enqueue(self, device_id: str) -> None:
        self._queue[device_id] = None
        self._async_kick()

    @callback
    def _async_kick(self) -> None:
        """Start the worker if there is work and it is not running."""
        if not self._started or not self._queue or self._worker_running:
            return
        self._worker_running = True
        self._worker = self.hass.async_create_background_task(
            self._async_worker(), f"{DOMAIN} lookups"
        )

    @callback
    def _async_device_event(self, event: Event[dr.EventDeviceRegistryUpdatedData]) -> None:
        action = event.data["action"]
        device_id = event.data["device_id"]
        if action == "remove":
            # Home Assistant detaches the manual sensor from the removed device;
            # the sensor then removes itself (see ManualSensor).
            self.matches.pop(device_id, None)
            self._queue.pop(device_id, None)
            return
        if action == "update" and not {
            "manufacturer",
            "model",
            "model_id",
            "disabled_by",
        } & set(event.data.get("changes", {})):
            return
        if device := dr.async_get(self.hass).async_get(device_id):
            self._async_consider(device)

    @callback
    def _async_periodic_refresh(self, _now: datetime) -> None:
        for device in all_devices(dr.async_get(self.hass)):
            self._async_consider(device)

    @callback
    def _set_match(self, device_id: str, match: Match | None) -> None:
        known = device_id in self.matches
        previous = self.matches.get(device_id)
        self.matches[device_id] = match
        if not known or match != previous:
            async_dispatcher_send(self.hass, SIGNAL_MANUAL_FOUND, device_id)

    # --------------------------------------------------------------- worker

    async def _async_worker(self) -> None:
        """Process queued devices one by one, then stop."""
        try:
            while self._queue:
                device_id = next(iter(self._queue))
                del self._queue[device_id]
                pause = 0.0
                try:
                    await self._async_process(device_id)
                except NoticeFacileRateLimited as err:
                    _LOGGER.warning(
                        "Notice Facile rate limit reached, pausing %.0f s",
                        err.retry_after,
                    )
                    self._queue[device_id] = None
                    pause = err.retry_after
                except Exception:
                    _LOGGER.exception("Unexpected error while looking up %s", device_id)
                if pause:
                    await _pause(pause)
        finally:
            self._worker_running = False

    async def _async_process(self, device_id: str) -> None:
        device = dr.async_get(self.hass).async_get(device_id)
        if device is None or (query := self.device_query(device)) is None:
            return
        brand, candidates = query
        key = cache_key(self.language, brand, candidates)
        entry = self._cache.get(key)
        if entry is None or self._expired(entry):
            entry = await self._async_lookup(key, brand, candidates)
        match = Match.from_dict(entry["match"]) if entry.get("match") else None
        if match or entry["status"] != STATUS_ERROR:
            self._set_match(device_id, match)

    async def _async_lookup(self, key: str, brand: str, candidates: list[str]) -> dict[str, Any]:
        self.stats["lookups"] += 1
        previous = self._cache.get(key)
        try:
            match = await self.finder.async_find(brand, candidates, self.language)
        except NoticeFacileRateLimited:
            raise
        except NoticeFacileError as err:
            self.stats["errors"] += 1
            _LOGGER.debug("Lookup failed for %s %s: %s", brand, candidates, err)
            entry = {
                "status": STATUS_ERROR,
                "match": previous.get("match") if previous else None,
                "checked": dt_util.utcnow().isoformat(),
            }
        else:
            entry = {
                "status": STATUS_FOUND if match else STATUS_NOT_FOUND,
                "match": match.as_dict() if match else None,
                "checked": dt_util.utcnow().isoformat(),
            }
        self._cache[key] = entry
        self._store.async_delay_save(self._data_to_save, 30)
        return entry

    # ---------------------------------------------------------------- cache

    @staticmethod
    def _expired(entry: dict[str, Any]) -> bool:
        ttl: timedelta = {
            STATUS_FOUND: CACHE_TTL_FOUND,
            STATUS_NOT_FOUND: CACHE_TTL_NOT_FOUND,
        }.get(entry.get("status", ""), CACHE_TTL_ERROR)
        checked = dt_util.parse_datetime(entry.get("checked", ""))
        return checked is None or dt_util.utcnow() - checked > ttl

    def _data_to_save(self) -> dict[str, Any]:
        return {"entries": self._cache}

    @property
    def pending(self) -> int:
        """Number of devices waiting for a lookup."""
        return len(self._queue)

    def cache_summary(self) -> dict[str, int]:
        """Count cache entries per status (for diagnostics)."""
        summary: dict[str, int] = {}
        for entry in self._cache.values():
            summary[entry.get("status", "?")] = summary.get(entry.get("status", "?"), 0) + 1
        return summary
