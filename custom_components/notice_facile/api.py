"""Minimal asynchronous client for the public Notice Facile API."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import aiohttp

from .const import API_BASE_URL, MIN_REQUEST_INTERVAL, REQUEST_TIMEOUT

_LOGGER = logging.getLogger(__name__)


class NoticeFacileError(Exception):
    """The API could not be reached or returned an unexpected answer."""


class NoticeFacileRateLimited(NoticeFacileError):
    """The API answered 429 Too Many Requests."""

    def __init__(self, retry_after: float) -> None:
        """Store the delay requested by the server."""
        super().__init__(f"Rate limited, retry after {retry_after:.0f} s")
        self.retry_after = retry_after


class NoticeFacileClient:
    """Client for ``search.php`` and ``manual.php``.

    All requests go through a lock and are spaced by ``min_interval`` seconds,
    which keeps a single Home Assistant instance far below the public limit of
    120 requests per minute.
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        user_agent: str,
        *,
        base_url: str = API_BASE_URL,
        min_interval: float | None = None,
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._headers = {"User-Agent": user_agent, "Accept": "application/json"}
        self._min_interval = MIN_REQUEST_INTERVAL if min_interval is None else min_interval
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    async def async_search(
        self, query: str, language: str, limit: int = 10
    ) -> list[dict[str, Any]]:
        """Search manuals. Returns the ``results`` list (possibly empty)."""
        data = await self._async_get(
            "search.php",
            {"q": query, "lang": language, "limit": str(max(1, min(limit, 25)))},
        )
        results = data.get("results")
        if not isinstance(results, list):
            raise NoticeFacileError("Malformed search response")
        return [r for r in results if isinstance(r, dict)]

    async def async_manual(self, manual_id: int, language: str) -> dict[str, Any]:
        """Return the details of one manual (localized URL, FAQ, specs)."""
        data = await self._async_get("manual.php", {"id": str(int(manual_id)), "lang": language})
        if "url" not in data:
            raise NoticeFacileError("Malformed manual response")
        return data

    async def _async_get(self, endpoint: str, params: dict[str, str]) -> dict[str, Any]:
        url = f"{self._base_url}/{endpoint}"
        async with self._lock:
            wait = self._last_request + self._min_interval - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request = time.monotonic()
            try:
                async with asyncio.timeout(REQUEST_TIMEOUT):
                    response = await self._session.get(url, params=params, headers=self._headers)
                    async with response:
                        if response.status == 429:
                            raise NoticeFacileRateLimited(
                                _retry_after(response.headers.get("Retry-After"))
                            )
                        if response.status >= 400:
                            raise NoticeFacileError(f"HTTP {response.status} from {endpoint}")
                        data = await response.json(content_type=None)
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise NoticeFacileError(f"Error calling {endpoint}: {err}") from err
        if not isinstance(data, dict):
            raise NoticeFacileError(f"Unexpected payload from {endpoint}")
        _LOGGER.debug("GET %s %s -> %s", endpoint, params, data.get("count", "ok"))
        return data


def _retry_after(value: str | None) -> float:
    try:
        return max(1.0, min(float(value or 60), 3600.0))
    except ValueError:
        return 60.0
