"""Device registry access that works before and after the 2026.10 device split.

Since Home Assistant 2026.10, a device belongs to a single config entry
(``DeviceEntry.config_entry_id``) and ``DeviceRegistry.devices`` is a collection
to iterate; the former mapping use and ``DeviceEntry.config_entries`` are
deprecated. Older versions only have the mapping and ``config_entries``.
"""

from __future__ import annotations

from collections.abc import Mapping

from homeassistant.helpers import device_registry as dr


def all_devices(registry: dr.DeviceRegistry) -> list[dr.DeviceEntry]:
    """Return every device of the registry."""
    devices = registry.devices
    if isinstance(devices, Mapping):
        return list(devices.values())
    return list(devices)


def device_config_entries(device: dr.DeviceEntry) -> set[str]:
    """Return the config entries a device belongs to."""
    if (entry_id := getattr(device, "config_entry_id", None)) is not None:
        return {entry_id}
    return set(device.config_entries)
