"""A "<device> manual" device next to each device that has a manual.

Home Assistant shows a "Visit" button on the page of a device that has a
``configuration_url``. Each manual device carries the link to the manual page
and is connected to the original device (``via_device_id``), so it is listed
under "Connected devices" on the page of that device, and under the Notice
Facile integration. The original device, owned by another integration, is never
modified.
"""

from __future__ import annotations

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.translation import async_get_translations

from .compat import device_config_entries
from .const import DOMAIN, MANUFACTURER, SIGNAL_MANUAL_FOUND
from .manager import NoticeFacileManager
from .matching import Match

DEFAULT_NAME_TEMPLATE = "{device} manual"


def manual_device_identifier(device_id: str) -> tuple[str, str]:
    """Identifier of the manual device of a device."""
    return (DOMAIN, device_id)


def parent_device_id(device: dr.DeviceEntry) -> str | None:
    """Return the id of the device a manual device belongs to."""
    for domain, identifier in device.identifiers:
        if domain == DOMAIN:
            return identifier
    return None


def find_manual_device(hass: HomeAssistant, entry_id: str, device_id: str) -> dr.DeviceEntry | None:
    """Return the manual device of ``device_id`` among the devices of ``entry_id``."""
    identifier = manual_device_identifier(device_id)
    for device in dr.async_entries_for_config_entry(dr.async_get(hass), entry_id):
        if identifier in device.identifiers:
            return device
    return None


class ManualDevices:
    """Create, update and remove the manual devices."""

    def __init__(self, hass: HomeAssistant, manager: NoticeFacileManager, entry_id: str) -> None:
        """Initialize."""
        self.hass = hass
        self.manager = manager
        self.entry_id = entry_id
        self._name_template = DEFAULT_NAME_TEMPLATE
        self._unsubs: list[CALLBACK_TYPE] = []

    async def async_setup(self) -> None:
        """Sync every manual device and follow the changes."""
        translations = await async_get_translations(
            self.hass, self.hass.config.language, "device", {DOMAIN}
        )
        self._name_template = translations.get(
            f"component.{DOMAIN}.device.manual.name", DEFAULT_NAME_TEMPLATE
        )
        registry = dr.async_get(self.hass)
        # Manual devices whose device is gone, or has no manual any more.
        for device in dr.async_entries_for_config_entry(registry, self.entry_id):
            parent_id = parent_device_id(device)
            if parent_id is None or self.manager.matches.get(parent_id) is None:
                registry.async_remove_device(device.id)
        for device_id in list(self.manager.matches):
            self.async_sync(device_id)
        self._unsubs.append(
            async_dispatcher_connect(self.hass, SIGNAL_MANUAL_FOUND, self.async_sync)
        )
        self._unsubs.append(
            self.hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, self._async_device_event)
        )

    @callback
    def async_unload(self) -> None:
        """Stop following the changes (the devices are kept)."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    @callback
    def find(self, device_id: str) -> dr.DeviceEntry | None:
        """Return the manual device of ``device_id``, if any."""
        return find_manual_device(self.hass, self.entry_id, device_id)

    @callback
    def async_remove_all(self) -> None:
        """Remove every manual device (option turned off)."""
        registry = dr.async_get(self.hass)
        for device in dr.async_entries_for_config_entry(registry, self.entry_id):
            registry.async_remove_device(device.id)

    @callback
    def _async_device_event(self, event: Event[dr.EventDeviceRegistryUpdatedData]) -> None:
        device_id = event.data["device_id"]
        action = event.data["action"]
        if action == "remove" or (
            action == "update"
            and {"name", "name_by_user", "disabled_by"} & set(event.data.get("changes", {}))
        ):
            self.async_sync(device_id)

    @callback
    def async_sync(self, device_id: str) -> None:
        """Create, update or remove the manual device of ``device_id``."""
        registry = dr.async_get(self.hass)
        manual_device = self.find(device_id)
        parent = registry.async_get(device_id)
        match: Match | None = self.manager.matches.get(device_id)
        if (
            parent is None
            or parent.disabled
            or match is None
            or not match.url
            or device_config_entries(parent) == {self.entry_id}
        ):
            if manual_device is not None:
                registry.async_remove_device(manual_device.id)
            return

        name = self._name_template.format(device=parent.name_by_user or parent.name or match.title)
        is_new = manual_device is None
        manual_device = registry.async_get_or_create(
            config_entry_id=self.entry_id,
            identifiers={manual_device_identifier(device_id)},
            name=name,
            manufacturer=MANUFACTURER,
            model=match.title or None,
            configuration_url=match.url,
            entry_type=dr.DeviceEntryType.SERVICE,
        )
        changes: dict[str, str | None] = {}
        if manual_device.via_device_id != parent.id:
            changes["via_device_id"] = parent.id
        if is_new and manual_device.area_id is None and parent.area_id:
            changes["area_id"] = parent.area_id
        if changes:
            registry.async_update_device(manual_device.id, **changes)
