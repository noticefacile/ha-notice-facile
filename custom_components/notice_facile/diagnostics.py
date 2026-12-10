"""Diagnostics for Notice Facile (no personal data: brands and models only)."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import NoticeFacileConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: NoticeFacileConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    manager = entry.runtime_data
    return {
        "language": manager.language,
        "devices_with_manual": sum(1 for m in manager.matches.values() if m),
        "devices_without_manual": sum(1 for m in manager.matches.values() if not m),
        "pending_lookups": manager.pending,
        "cache": manager.cache_summary(),
        "stats": dict(manager.stats),
        "home_keeper": manager.home_keeper.as_diagnostics() if manager.home_keeper else None,
    }
