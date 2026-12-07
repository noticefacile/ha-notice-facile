"""Manual sensor attached to each device that has a known manual."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import ATTRIBUTION, SIGNAL_MANUAL_FOUND
from .matching import Match

if TYPE_CHECKING:
    from . import NoticeFacileConfigEntry
    from .manager import NoticeFacileManager

PARALLEL_UPDATES = 0
MAX_STATE_LENGTH = 255


async def async_setup_entry(
    hass: HomeAssistant,
    entry: NoticeFacileConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create a manual sensor for every device with a manual."""
    manager = entry.runtime_data
    created: set[str] = set()

    # Sensors of devices removed while the integration was not running.
    ent_reg = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if entity.domain == "sensor" and entity.device_id is None:
            ent_reg.async_remove(entity.entity_id)

    @callback
    def _async_add(device_ids: list[str]) -> None:
        registry = dr.async_get(hass)
        new: list[ManualSensor] = []
        for device_id in device_ids:
            if device_id in created or not manager.matches.get(device_id):
                continue
            if (device := registry.async_get(device_id)) is None:
                continue
            created.add(device_id)
            new.append(ManualSensor(manager, device))
        if new:
            async_add_entities(new)

    @callback
    def _async_on_match(device_id: str) -> None:
        _async_add([device_id])

    _async_add(list(manager.matches))
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_MANUAL_FOUND, _async_on_match))


class ManualSensor(SensorEntity):
    """The manual of a device: title as state, link and details as attributes."""

    _attr_has_entity_name = True
    _attr_translation_key = "manual"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_should_poll = False
    _attr_attribution = ATTRIBUTION

    def __init__(self, manager: NoticeFacileManager, device: dr.DeviceEntry) -> None:
        """Attach the sensor to an existing device of another integration."""
        self._manager = manager
        self._device_id = device.id
        self._attr_unique_id = f"{device.id}_manual"
        # Link to the device without adding this config entry to it.
        self.device_entry = device

    @property
    def _match(self) -> Match | None:
        return self._manager.matches.get(self._device_id)

    @property
    def available(self) -> bool:
        """Unavailable when the device no longer has a known manual."""
        return self._match is not None

    @property
    def native_value(self) -> str | None:
        """Title of the manual (brand and model as printed on it)."""
        if (match := self._match) is None:
            return None
        return match.title[:MAX_STATE_LENGTH]

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Link to the manual page and details."""
        if (match := self._match) is None:
            return None
        return {
            "url": match.url,
            "manual_id": match.manual_id,
            "brand": match.brand,
            "model": match.model[:MAX_STATE_LENGTH],
            "category": match.category or None,
            "document_languages": list(match.languages),
            "match": "exact" if match.score >= 100 else "close",
            "language": self._manager.language,
        }

    @callback
    def async_registry_entry_updated(self) -> None:
        """Remove the sensor once Home Assistant detached it from a removed device."""
        if self.registry_entry is not None and self.registry_entry.device_id is None:
            # Not right away: Home Assistant is still processing this update.
            self.hass.loop.call_soon(self._async_remove_from_registry)

    @callback
    def _async_remove_from_registry(self) -> None:
        ent_reg = er.async_get(self.hass)
        if ent_reg.async_get(self.entity_id) is not None:
            ent_reg.async_remove(self.entity_id)

    async def async_added_to_hass(self) -> None:
        """Follow updates of the manager."""
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_MANUAL_FOUND, self._async_signal)
        )

    @callback
    def _async_signal(self, device_id: str) -> None:
        if device_id == self._device_id:
            self.async_write_ha_state()
