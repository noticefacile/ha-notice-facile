"""Actions (services) of the Notice Facile integration."""

from __future__ import annotations

from typing import Any

from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
import voluptuous as vol

from .api import NoticeFacileError
from .const import (
    ATTR_BRAND,
    ATTR_DEVICE_ID,
    ATTR_LANGUAGE,
    ATTR_MODEL,
    DOMAIN,
    LANGUAGES,
    SERVICE_LOOKUP,
)
from .manager import NoticeFacileManager
from .matching import model_candidates, normalize_brand

LOOKUP_SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Exclusive(ATTR_DEVICE_ID, "target"): cv.string,
            vol.Exclusive(ATTR_BRAND, "target"): cv.string,
            vol.Optional(ATTR_MODEL): cv.string,
            vol.Optional(ATTR_LANGUAGE): vol.In(LANGUAGES),
        }
    ),
    cv.has_at_least_one_key(ATTR_DEVICE_ID, ATTR_BRAND),
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the ``notice_facile.lookup`` action."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_LOOKUP,
        _async_lookup,
        schema=LOOKUP_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )


def _manager(hass: HomeAssistant) -> NoticeFacileManager:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
    return entries[0].runtime_data


async def _async_lookup(call: ServiceCall) -> ServiceResponse:
    """Return the manual of a device, or of a brand and model."""
    hass = call.hass
    manager = _manager(hass)
    language: str = call.data.get(ATTR_LANGUAGE, manager.language)

    if device_id := call.data.get(ATTR_DEVICE_ID):
        device = dr.async_get(hass).async_get(device_id)
        if device is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_device",
                translation_placeholders={"device_id": device_id},
            )
        query = manager.device_query(device)
        if query is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="no_brand_model",
                translation_placeholders={
                    "device": device.name_by_user or device.name or device_id
                },
            )
        brand, candidates = query
        if language == manager.language and (match := manager.matches.get(device_id)):
            return _response(brand, candidates, language, match.as_dict(), cached=True)
    else:
        brand_raw: str = call.data[ATTR_BRAND]
        model_raw: str | None = call.data.get(ATTR_MODEL)
        brand = normalize_brand(brand_raw) or ""
        candidates = model_candidates(brand_raw, model_raw)
        if not brand or not candidates:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="no_brand_model",
                translation_placeholders={"device": f"{brand_raw} {model_raw or ''}".strip()},
            )

    try:
        match = await manager.finder.async_find(brand, candidates, language)
    except NoticeFacileError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="api_error",
            translation_placeholders={"error": str(err)},
        ) from err
    return _response(brand, candidates, language, match.as_dict() if match else None)


def _response(
    brand: str,
    candidates: list[str],
    language: str,
    manual: dict[str, Any] | None,
    cached: bool = False,
) -> dict[str, Any]:
    if manual is not None:
        manual = {**manual, "match": "exact" if manual.get("score", 0) >= 100 else "close"}
        manual.pop("score", None)
    return {
        "brand": brand,
        "model": candidates[0] if candidates else None,
        "language": language,
        "found": manual is not None,
        "cached": cached,
        "manual": manual,
    }
