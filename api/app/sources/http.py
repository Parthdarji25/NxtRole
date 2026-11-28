"""Calls to the job sources' own APIs: slow, patient and limited to their addresses.

At most one request a second to each address, with a time limit, a size limit and a few
retries (FR-030). Addresses a person types are read by `safe_fetch` instead.
"""

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

import httpx
import structlog

from app.sources.base import BadResponse, BoardNotFound, SourceRateLimited, SourceUnavailable

HOSTS = frozenset(
    {"boards-api.greenhouse.io", "api.lever.co", "api.eu.lever.co", "api.ashbyhq.com"}
)
USER_AGENT = "NxtRole/0.1 (personal job search assistant)"
TIMEOUT_SECONDS = 20.0
# A large company's whole board is a few megabytes.
MAX_BYTES = 25 * 1024 * 1024
SECONDS_BETWEEN_REQUESTS = 1.0
ATTEMPTS = 3
FIRST_BACKOFF_SECONDS = 1.0
# A longer wait is reported instead, so one source cannot hold up a run.
LONGEST_WAIT_SECONDS = 30.0
DEFAULT_RETRY_AFTER_SECONDS = 60.0

log = structlog.get_logger("nxtrole.sources")


def _retry_after(response: httpx.Response) -> float:
    try:
        return max(1.0, float(response.headers.get("retry-after", "")))
    except ValueError:
        return DEFAULT_RETRY_AFTER_SECONDS


class SourceClient:
    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._client = httpx.AsyncClient(
            transport=transport,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=TIMEOUT_SECONDS,
            follow_redirects=False,
        )
        self._clock = clock
        self._sleep = sleep
        self._locks: dict[str, asyncio.Lock] = {}
        self._last: dict[str, float] = {}

    async def close(self) -> None:
        await self._client.aclose()

    async def _take_turn(self, host: str) -> None:
        async with self._locks.setdefault(host, asyncio.Lock()):
            last = self._last.get(host)
            if last is not None:
                wait = last + SECONDS_BETWEEN_REQUESTS - self._clock()
                if wait > 0:
                    await self._sleep(wait)
            self._last[host] = self._clock()

    async def get_json(self, url: str) -> Any:
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in HOSTS:
            raise ValueError("not a job source address")
        for attempt in range(1, ATTEMPTS + 1):
            await self._take_turn(parts.hostname)
            wait = FIRST_BACKOFF_SECONDS * 2 ** (attempt - 1)
            try:
                return await self._once(url)
            except SourceRateLimited as error:
                wait = error.retry_after_seconds
                if attempt == ATTEMPTS or wait > LONGEST_WAIT_SECONDS:
                    raise
            except SourceUnavailable:
                if attempt == ATTEMPTS:
                    raise
            log.warning("source_retry", host=parts.hostname, attempt=attempt)
            await self._sleep(wait)
        raise SourceUnavailable  # Not reached: the last attempt raises.

    async def _once(self, url: str) -> Any:
        try:
            async with self._client.stream("GET", url) as response:
                status = response.status_code
                if status == 404:
                    raise BoardNotFound
                if status == 429:
                    raise SourceRateLimited(_retry_after(response))
                if status >= 500:
                    raise SourceUnavailable
                if status != 200:
                    raise BadResponse
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise BadResponse("The source's answer was too large to read.")
        except (httpx.HTTPError, TimeoutError):
            raise SourceUnavailable from None
        try:
            return json.loads(body)
        except ValueError:
            raise BadResponse from None
