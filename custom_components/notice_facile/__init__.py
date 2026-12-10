"""The Notice Facile integration: user manuals for your devices."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .api import NoticeFacileClient
from .const import (
    CONF_HOME_KEEPER,
    CONF_LANGUAGE,
    CONF_MANUAL_DEVICES,
    DEFAULT_HOME_KEEPER,
    DEFAULT_LANGUAGE,
    DEFAULT_MANUAL_DEVICES,
    DOMAIN,
    STORAGE_KEY,
    STORAGE_VERSION,
)
from .devices import ManualDevices, parent_device_id
from .home_keeper import HomeKeeperLinks, async_remove_our_documents
from .manager import NoticeFacileManager
from .services import async_setup_services

PLATFORMS: list[Platform] = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type NoticeFacileConfigEntry = ConfigEntry[NoticeFacileManager]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the integration actions."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: NoticeFacileConfigEntry) -> bool:
    """Set up Notice Facile from a config entry."""
    integration = await async_get_integration(hass, DOMAIN)
    client = NoticeFacileClient(
        async_get_clientsession(hass),
        user_agent=(
            f"HomeAssistant-NoticeFacile/{integration.version} "
            "(+https://github.com/noticefacile/ha-notice-facile)"
        ),
    )
    language = entry.options.get(CONF_LANGUAGE, entry.data.get(CONF_LANGUAGE, DEFAULT_LANGUAGE))
    manager = NoticeFacileManager(hass, client, language, entry.entry_id)
    await manager.async_setup()
    entry.runtime_data = manager

    manual_devices = ManualDevices(hass, manager, entry.entry_id)
    if entry.options.get(CONF_MANUAL_DEVICES, DEFAULT_MANUAL_DEVICES):
        await manual_devices.async_setup()
        entry.async_on_unload(manual_devices.async_unload)
    else:
        manual_devices.async_remove_all()

    # Optional links in Home Keeper: no call at all when the option is off and
    # none of our links is left there.
    home_keeper = HomeKeeperLinks(
        hass, manager, entry.options.get(CONF_HOME_KEEPER, DEFAULT_HOME_KEEPER)
    )
    await home_keeper.async_setup()
    manager.home_keeper = home_keeper
    entry.async_on_unload(home_keeper.async_unload)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Network lookups only start once Home Assistant is fully started, so
    # that every integration has registered its devices and startup is not
    # slowed down. ``async_at_started`` runs the callback at once when Home
    # Assistant already runs, and its unsubscribe stays valid after the event
    # has fired (a bare ``async_listen_once`` logs an error when it is removed
    # at unload after having fired, i.e. on every reload or option change).
    @callback
    def _async_start(_hass: HomeAssistant) -> None:
        if entry.runtime_data is manager:
            manager.async_start()
            home_keeper.async_start()

    entry.async_on_unload(async_at_started(hass, _async_start))

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: NoticeFacileConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow removing a manual device only when its device has no manual any more."""
    parent_id = parent_device_id(device_entry)
    return parent_id is None or entry.runtime_data.matches.get(parent_id) is None


async def _async_update_listener(hass: HomeAssistant, entry: NoticeFacileConfigEntry) -> None:
    """Reload when an option is changed."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_remove_entry(hass: HomeAssistant, entry: NoticeFacileConfigEntry) -> None:
    """Clean up when the integration is removed: our links in Home Keeper, the cache."""
    await async_remove_our_documents(hass)
    await Store(hass, STORAGE_VERSION, STORAGE_KEY).async_remove()


async def async_unload_entry(hass: HomeAssistant, entry: NoticeFacileConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_shutdown()
    return unloaded
