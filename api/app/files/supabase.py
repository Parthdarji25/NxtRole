"""Private files in a Supabase Storage bucket, for production (D-029, D-069).

Only ids make up a path. The key is the server's own secret and never reaches a browser: a
browser that uploads gets a one-time address for one new file. Routes checked on 30 Nov 2026
in Supabase's documentation and the storage server's source.
"""

from typing import Any
from urllib.parse import quote

import httpx
import structlog

from app.core.errors import AppError

TIMEOUT_SECONDS = 20.0
PAGE = 100
# A person's folder holds a handful of files; this stops an endless loop.
MOST_PAGES = 100

log = structlog.get_logger("nxtrole.storage")


def unavailable() -> AppError:
    return AppError(
        "storage_unavailable",
        "The file store could not be reached. Try again in a moment.",
        status_code=502,
    )


class SupabaseStorage:
    def __init__(
        self,
        address: str,
        key: str,
        bucket: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base = f"{address.rstrip('/')}/storage/v1"
        self.bucket = bucket
        self.transport = transport
        self._headers = {"apikey": key}
        # The older keys are tokens and are also sent as one; the new secret keys are not.
        if key.startswith("eyJ"):
            self._headers["Authorization"] = f"Bearer {key}"

    def _object(self, path: str) -> str:
        return f"{self.base}/object/{self.bucket}/{quote(path)}"

    async def _send(
        self, method: str, address: str, *, tries: int = 1, **options: Any
    ) -> httpx.Response:
        """`tries` is 2 for calls that are safe to repeat."""
        headers = self._headers | options.pop("headers", {})
        for attempt in range(1, tries + 1):
            try:
                async with httpx.AsyncClient(
                    transport=self.transport, timeout=TIMEOUT_SECONDS
                ) as client:
                    response = await client.request(method, address, headers=headers, **options)
            except httpx.HTTPError as error:
                log.warning("storage_unreachable", error_type=type(error).__name__)
            else:
                if response.status_code < 500:
                    return response
                log.warning("storage_error", status=response.status_code)
            if attempt == tries:
                break
        raise unavailable()

    @staticmethod
    def _missing(response: httpx.Response) -> bool:
        return response.status_code == 404 or (
            response.status_code == 400 and "not found" in response.text.casefold()
        )

    def _refused(self, response: httpx.Response) -> AppError:
        # Only the number: the answer can name the bucket and the path.
        log.warning("storage_refused", status=response.status_code)
        return unavailable()

    async def create(self, path: str, data: bytes) -> bool:
        response = await self._send(
            "POST",
            self._object(path),
            content=data,
            headers={"Content-Type": "application/octet-stream"},
        )
        if response.is_success:
            return True
        text = response.text.casefold()
        if response.status_code == 409 or "already exists" in text or "duplicate" in text:
            return False
        raise self._refused(response)

    async def read(self, path: str) -> bytes | None:
        response = await self._send("GET", self._object(path), tries=2)
        if response.is_success:
            return response.content
        if self._missing(response):
            return None
        raise self._refused(response)

    async def delete(self, path: str) -> None:
        response = await self._send("DELETE", self._object(path), tries=2)
        if not response.is_success and not self._missing(response):
            raise self._refused(response)

    async def list(self, folder: str) -> list[str]:
        """The names directly under a folder, one page of them."""
        response = await self._send(
            "POST",
            f"{self.base}/object/list/{self.bucket}",
            tries=2,
            json={"prefix": folder, "limit": PAGE, "offset": 0},
        )
        if not response.is_success:
            raise self._refused(response)
        return [str(row["name"]) for row in response.json() if row.get("name")]

    async def delete_folder(self, folder: str) -> None:
        for _ in range(MOST_PAGES):
            names = await self.list(folder)
            if not names:
                return
            response = await self._send(
                "DELETE",
                f"{self.base}/object/{self.bucket}",
                tries=2,
                json={"prefixes": [f"{folder}/{name}" for name in names]},
            )
            if not response.is_success:
                raise self._refused(response)
        raise unavailable()

    async def upload_address(self, path: str) -> str | None:
        """A one-time address a browser can send one new file to, past the host's size limit."""
        response = await self._send(
            "POST", f"{self.base}/object/upload/sign/{self.bucket}/{quote(path)}", json={}
        )
        address = response.json().get("url") if response.is_success else None
        if not isinstance(address, str) or not address.startswith("/"):
            raise self._refused(response)
        return f"{self.base}{address}"
