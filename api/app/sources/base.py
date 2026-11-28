"""What every job source gives NxtRole, whatever its own format looks like.

An adapter turns one source's answer into `Posting`s. Cleaning them (salary, city, plain
text) is shared and happens afterwards, in app/jobs.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol
from urllib.parse import quote

Workplace = Literal["onsite", "hybrid", "remote"]
Interval = Literal["year", "month", "week", "day", "hour"]

# A board's name in its address, such as "acme" or "Acme Labs".
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,99}")


@dataclass(frozen=True)
class Pay:
    """Pay a source states as numbers."""

    minimum: float | None
    maximum: float | None
    currency: str
    interval: Interval | None


@dataclass(frozen=True)
class Posting:
    """One job as a source lists it, before cleaning."""

    external_id: str
    title: str
    # HTML or plain text, as `description_is_html` says.
    description: str
    description_is_html: bool
    url: str | None
    apply_url: str | None
    # The first is the main one.
    locations: tuple[str, ...] = ()
    posted_at: datetime | None = None
    workplace: Workplace | None = None
    # A two-letter country code or a country name, when the source gives one.
    country: str | None = None
    # Pay in words, and as numbers.
    salary_text: str | None = None
    pay: Pay | None = None
    company_name: str | None = None


class SourceError(Exception):
    """A source gave no usable answer. The message is safe to show and to store."""

    message = "The source could not be read."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or type(self).message


class BoardNotFound(SourceError):
    message = "That job board was not found."


class SourceRateLimited(SourceError):
    message = "The source asked NxtRole to slow down."

    def __init__(self, retry_after_seconds: float) -> None:
        super().__init__()
        self.retry_after_seconds = retry_after_seconds


class SourceUnavailable(SourceError):
    message = "The source did not answer."


class BadResponse(SourceError):
    message = "The source answered in an unexpected form."


class JsonGetter(Protocol):
    async def get_json(self, url: str) -> Any: ...


class Adapter(Protocol):
    kind: str

    async def fetch(self, client: JsonGetter, token: str) -> list[Posting]:
        """Every job the board lists now. Raises `SourceError`."""
        ...


def path_part(token: str) -> str:
    """A board name made safe to put in an address."""
    if not TOKEN.fullmatch(token) or ".." in token:
        raise BoardNotFound
    return quote(token, safe="")


def listed(data: Any, key: str | None = None) -> list[dict[str, Any]]:
    """The list of jobs in an answer, or `BadResponse` if it is not one."""
    if key is not None:
        data = data.get(key) if isinstance(data, dict) else None
    if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
        raise BadResponse
    return data


def words(value: Any) -> str | None:
    """A non-empty piece of text, or nothing."""
    if not isinstance(value, str):
        return None
    return value.strip() or None


def web_address(value: Any) -> str | None:
    """Only https addresses are kept, so no other kind of link can reach the screen."""
    text = words(value)
    return text if text and text.startswith("https://") else None


def iso_time(value: Any) -> datetime | None:
    text = words(value)
    if text is None:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None
