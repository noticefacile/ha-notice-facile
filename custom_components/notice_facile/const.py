"""Constants for the Notice Facile integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "notice_facile"

API_BASE_URL: Final = "https://www.notice-facile.com/api/v1"
ATTRIBUTION: Final = "Manuals provided by notice-facile.com"

CONF_LANGUAGE: Final = "language"
# Add a "<device> manual" device, connected to each device that has a manual,
# whose "Visit" button opens the manual page.
CONF_MANUAL_DEVICES: Final = "manual_devices"
DEFAULT_MANUAL_DEVICES: Final = True
# Add a "User manual (Notice Facile)" link to each Home Keeper appliance whose
# device has a manual (see home_keeper.py). Off by default.
CONF_HOME_KEEPER: Final = "home_keeper_links"
DEFAULT_HOME_KEEPER: Final = False
MANUFACTURER: Final = "Notice Facile"

# Languages offered in the configuration flow (manual page language).
LANGUAGES: Final = ["en", "fr", "de", "es", "it", "nl", "pl", "pt"]
DEFAULT_LANGUAGE: Final = "en"
# Fallback search language when nothing is found in the chosen one.
FALLBACK_LANGUAGE: Final = "en"

# The public API allows 120 requests per minute and per IP. We stay far below:
# at most one request every 2 seconds (30 per minute).
MIN_REQUEST_INTERVAL: Final = 2.0
REQUEST_TIMEOUT: Final = 20

# How long a lookup result is kept before being refreshed.
CACHE_TTL_FOUND: Final = timedelta(days=30)
CACHE_TTL_NOT_FOUND: Final = timedelta(days=7)
CACHE_TTL_ERROR: Final = timedelta(hours=6)
# Entries not refreshed for this long are dropped at startup.
CACHE_PURGE_AFTER: Final = timedelta(days=90)
# How often expired cache entries are looked for.
REFRESH_INTERVAL: Final = timedelta(hours=12)

STORAGE_KEY: Final = f"{DOMAIN}.cache"
STORAGE_VERSION: Final = 1

SIGNAL_MANUAL_FOUND: Final = f"{DOMAIN}_manual_found"

SERVICE_LOOKUP: Final = "lookup"
ATTR_DEVICE_ID: Final = "device_id"
ATTR_BRAND: Final = "brand"
ATTR_MODEL: Final = "model"
ATTR_LANGUAGE: Final = "language"
